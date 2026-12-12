"""Compile the desk and load the published CrunchCo fixture into a disposable SCO container."""

import argparse
import csv
import hashlib
import json
import secrets
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "HolidayRush"
CLASS_FILES = (
    "Inventory.cls", "Supplier.cls", "WeatherReading.cls", "Weather.cls", "Api.cls", "Snapshot.cls",
    "Setup.cls", "SupplierFact.cls", "SupplierCube.cls", "WeatherCube.cls",
)
KPI_FILES = (ROOT / "config" / "supplier-kpi.json", ROOT / "config" / "weather-kpi.json")
WEATHER_REPLAY = ROOT / "fixtures" / "weather-replay.json"
WEB_DIR = "/usr/irissys/mgr/holiday-rush-desk"
TASK_LABEL = "holiday-rush-desk-1207"

FILES = {
    "locations": ("locations.csv", "ID Name Type City State"),
    "products": ("products.csv", "ID Name Type Category Family"),
    "suppliers": ("suppliers.csv", "ID Name Type PrimaryLocation"),
    "inventory": ("productInventory.csv", "id LocationId ProductId Quantity UoM ExpirationDate"),
    "purchaseOrders": ("purchaseOrders.csv", "ID SupplierId Status ShipTo PlacedDate RequestedDeliveryDate"),
    "orderLines": ("purchaseOrderLines.csv", "ID OrderId lineNumber ProductId Quantity UoM"),
    "shipments": ("supplyShipments.csv", "ID SupplierId Status DeliveryDate DestinationId ShipDate"),
    "shipmentLines": ("supplyShipmentLines.csv", "ID ShipmentId OrderLineId OrderId ProductId lineNumber Quantity UoM"),
}


def docker(*args, input_text=None):
    command = ["docker", *map(str, args)]
    return subprocess.run(command, input=input_text, capture_output=True, text=True, encoding="utf-8", check=True, timeout=90).stdout


def inspect(container):
    instance = json.loads(docker("container", "inspect", container))[0]
    labels = instance["Config"].get("Labels") or {}
    if labels.get("org.codex.task") != TASK_LABEL:
        raise ValueError("Select the disposable contest SCO container created by compose.yaml.")
    host = instance["HostConfig"]
    published = host.get("PortBindings") or {}
    loopback = (host["NetworkMode"] == "bridge" and set(published) == {"52773/tcp"}
                and len(published["52773/tcp"]) == 1 and published["52773/tcp"][0]["HostIp"] == "127.0.0.1")
    if (host["NetworkMode"] != "none" and not loopback) or instance["Mounts"]:
        raise ValueError("Use an isolated demo container with only the optional loopback web port.")

    compose = json.loads(docker("compose", "--file", ROOT / "compose.yaml", "config", "--format", "json"))
    pinned_ref = compose["services"]["sco"]["image"]
    try:
        # The manifest digest and the local image ID can differ. Resolve both
        # references through the same Docker engine before comparing IDs.
        actual, expected = json.loads(docker("image", "inspect", instance["Image"], pinned_ref))
    except subprocess.CalledProcessError as error:
        raise ValueError("Start the demo with docker compose up so its pinned SCO image is available.") from error
    if actual["Id"] != expected["Id"]:
        raise ValueError("Select a container whose image matches the SCO image pinned in compose.yaml.")


def build_snapshot(dataset):
    snapshot = {}
    for key, (filename, field_names) in FILES.items():
        with (dataset / filename).open(encoding="utf-8-sig", newline="") as stream:
            records = csv.DictReader(stream)
            rows = []
            for record in records:
                row = [record[field] for field in field_names.split()]
                if key == "locations":
                    row.extend(part.strip() for part in record["Coordinates"].split(",", 1))
                rows.append(row)
            snapshot[key] = rows
    return snapshot


def session(container, namespace, program):
    return docker("exec", "-i", container, "iris", "session", "IRIS", "-U", namespace,
                  input_text="\n".join([*program, "Halt", ""]))


@contextmanager
def temporary_user(container, role):
    if role not in {"HolidayRushDeskReader", "SC_SC_API_Analytics"}:
        raise ValueError("The demo user requires a desk or analytics role.")
    username = "DeskCheck_" + secrets.token_hex(5)
    password = "A0_" + secrets.token_urlsafe(32)
    created = session(container, "%SYS", [
        f'Set sc=##class(Security.Users).Create("{username}","{role}","{password}","Isolated desk check","SC",,,0,1)',
        'If sc\'=1 Do $SYSTEM.Status.DisplayError(sc) Halt',
        'Write "RUSH_USER_READY",!',
    ])
    if "RUSH_USER_READY" not in created:
        raise RuntimeError(created.replace(password, "[redacted]"))
    try:
        yield username + ":" + password
    finally:
        removed = session(container, "%SYS", [f'Set sc=##class(Security.Users).Delete("{username}")',
                                                 'Write "RUSH_USER_REMOVED=",(sc=1),!'])
        if "RUSH_USER_REMOVED=1" not in removed:
            raise RuntimeError("The disposable IRIS user could not be removed.")


def local_http(container, path, auth=None, method="GET", payload=None):
    if not path.startswith("/"):
        raise ValueError("A local IRIS application path is required.")
    options = []
    if payload is not None:
        options += ["--header", "Content-Type: application/json", "--data-binary", "@" + payload]
    config = f'user = "{auth}"\n' if auth else ""
    output = docker("exec", "-i", container, "curl", "--disable", "--silent", "--show-error", "--config", "-",
                    "--max-time", "12", "--write-out", "\n%{http_code}", "--request", method, *options,
                    "http://127.0.0.1:52773" + path, input_text=config)
    body, code = output.rsplit("\n", 1)
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    return int(code), data


def install_kpis(container, remote):
    route = "/api/SC/scbi/v1/kpi/definitions"
    installed = []
    with temporary_user(container, "SC_SC_API_Analytics") as auth:
        for file in KPI_FILES:
            rule = json.loads(file.read_text(encoding="utf-8"))
            record = route + "/" + rule["name"]
            payload = remote + "/" + file.name
            docker("cp", file, f"{container}:{payload}")
            status, present = local_http(container, record, auth)
            if status == 404:
                status, present = local_http(container, route, auth, method="POST", payload=payload)
            elif status == 200 and present is not None and present.get("deepseeKpiSpec") != rule["deepseeKpiSpec"]:
                status, present = local_http(container, record, auth, method="PUT", payload=payload)
            if status != 200 or present is None or present.get("name") != rule["name"]:
                raise RuntimeError(f"IRIS could not install {rule['name']} ({status}): {present}")
            installed.append(rule["name"])
    return installed


def ingest_weather(container, mode, readings):
    if mode not in {"nws", "replay"}:
        raise ValueError("Use an NWS observation or the scenario replay.")
    program = []
    for record in readings:
        timestamp = record["at"]
        utc = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")
        if utc.strftime("%Y-%m-%dT%H:%M:%SZ") != timestamp:
            raise ValueError("Observation timestamps must use canonical UTC seconds.")
        humidity = Decimal(str(record["rh"]))
        if not humidity.is_finite() or not (0 <= humidity <= 100):
            raise ValueError("Relative humidity must be between 0 and 100.")
        program.append(f'Set outcome=##class(HolidayRush.Weather).Ingest("{mode}","{timestamp}",{humidity:.1f}) Write "RUSH_WEATHER=",outcome.%ToJSON(),!')
    observed = session(container, "SC", program)
    answers = [json.loads(line.removeprefix("RUSH_WEATHER=")) for line in observed.splitlines() if line.startswith("RUSH_WEATHER=")]
    if len(answers) != len(readings) or any(answer["status"] not in {"recorded", "duplicate"} for answer in answers):
        raise RuntimeError(f"IRIS did not accept the weather observations: {observed}")
    return answers


def load(container, dataset, *, use_installed_classes=False):
    inspect(container)
    snapshot = build_snapshot(dataset)
    encoded = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    remote = "/tmp/holiday-rush-" + uuid.uuid4().hex
    docker("exec", container, "mkdir", "-p", remote)
    try:
        with tempfile.TemporaryDirectory() as work:
            fixture = Path(work) / "fixture.json"
            fixture.write_bytes(encoded)
            docker("cp", fixture, f"{container}:{remote}/fixture.json")
        program = []
        if use_installed_classes:
            for filename in CLASS_FILES:
                name = f"HolidayRush.{filename.removesuffix('.cls')}"
                program.append(f'If \'##class(%Dictionary.CompiledClass).%ExistsId("{name}") Write "Missing compiled class {name}",! Halt')
        else:
            docker("cp", SOURCE, f"{container}:{remote}/classes")
            for filename in CLASS_FILES:
                program.extend([
                    f'Set status=$SYSTEM.OBJ.Load("{remote}/classes/{filename}","ck")',
                    "If status'=1 Do $SYSTEM.Status.DisplayError(status) Halt",
                ])
        program.append('Set status=##class(HolidayRush.Setup).Provision() If status\'=1 Do $SYSTEM.Status.DisplayError(status) Halt')
        program.append(f'Set counts=##class(HolidayRush.Snapshot).Install("{remote}/fixture.json","{digest}")')
        program.extend([
            'Set sc=##class(HolidayRush.SupplierFact).Refresh("LOC-WARE-001","2026-12-11") If sc\'=1 Do $SYSTEM.Status.DisplayError(sc) Halt',
            'Set sc=$SYSTEM.DeepSee.BuildCube("HolidayRushSuppliers",0,0) If sc\'=1 Do $SYSTEM.Status.DisplayError(sc) Halt',
            'Write "RUSH_LOADED=",counts.%ToJSON(),!',
        ])
        observed = session(container, "SC", program)
        result = next((line.removeprefix("RUSH_LOADED=") for line in observed.splitlines() if line.startswith("RUSH_LOADED=")), None)
        if result is None:
            raise RuntimeError(observed)
        replay = json.loads(WEATHER_REPLAY.read_text(encoding="utf-8"))
        weather = ingest_weather(container, "replay", replay["readings"])
        built = session(container, "SC", ['Set sc=$SYSTEM.DeepSee.BuildCube("HolidayRushWeather",0,0) If sc\'=1 Do $SYSTEM.Status.DisplayError(sc) Halt',
                                            'Write "RUSH_WEATHER_CUBE",!'])
        if "RUSH_WEATHER_CUBE" not in built:
            raise RuntimeError(built)
        kpis = install_kpis(container, remote)
        docker("exec", container, "mkdir", "-p", WEB_DIR)
        for asset in ("desk.html", "desk.css", "desk.js"):
            docker("cp", ROOT / "web" / asset, f"{container}:{WEB_DIR}/{asset}")
        return {"fixtureSha256": digest, "counts": json.loads(result), "nativeKpis": kpis,
                "scenarioWeather": {"readings": len(weather), "newAlerts": sum(bool(item.get("openedIssue")) for item in weather)}}
    finally:
        docker("exec", "--user", "0", container, "rm", "-r", "--", remote)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--use-installed-classes", action="store_true",
                        help="Use classes already installed in SC and skip the source compile step.")
    args = parser.parse_args()
    print(json.dumps(load(args.container, args.dataset, use_installed_classes=args.use_installed_classes), indent=2))
