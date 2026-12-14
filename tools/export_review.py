"""Export a public, read-only demonstration from the isolated CrunchCo contest instance."""

import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from check_native import WAREHOUSE, first_lot, records, request, supplier_truth, summarize_lead_days
from load_demo import ROOT, WEATHER_REPLAY, build_snapshot, inspect, temporary_user


SNAPSHOT = "80f1db17d169c184b44388e53aaedeb821f8e1ccbe1b2edcc2d28e378b4a1e82"
DAYS = ("2026-12-11", "2026-12-25")


def require(condition, where):
    if not condition:
        raise ValueError("Unexpected contest data at " + where)


def capture(container, dataset):
    """Accept only the public organizer fixture and the six original replay readings."""
    inspect(container)
    fixture = json.dumps(build_snapshot(dataset), separators=(",", ":")).encode()
    require(hashlib.sha256(fixture).hexdigest() == SNAPSHOT, "fixture digest")
    products = {row["ID"]: row["Name"] for row in records(dataset, "products")}
    suppliers = {row["ID"]: row["Name"] for row in records(dataset, "suppliers")}
    inventory = defaultdict(list)
    for line in records(dataset, "productInventory"):
        if line["LocationId"] == WAREHOUSE:
            inventory[line["ProductId"]].append(line)
    replay = json.loads(WEATHER_REPLAY.read_text("utf8"))["readings"]
    output = {"snapshot": SNAPSHOT, "days": {}}
    with temporary_user(container, "HolidayRushDeskReader") as auth:
        def read(path, **params):
            status, response = request(container, path, auth, **params)
            require(status == 200 and isinstance(response, dict), path)
            return response

        catalog = read("/catalog")["products"]
        require({row["id"]: row["name"] for row in catalog} == products and len(catalog) == len(products), "products")
        output["products"] = [{"id": row["id"], "name": row["name"]} for row in catalog]
        for day in DAYS:
            inputs = {"warehouse": WAREHOUSE, "asOf": day}
            data = output["days"][day] = {"lots": {}, "suppliers": [], "orders": {}, "history": {}}
            for product in products:
                lot = read("/inventory/next-lot/" + product, **inputs)
                cutoff, reasons, chosen = first_lot(inventory[product], date.fromisoformat(day))
                require(lot["productId"] == product and lot["asOf"] == day and lot["lots"] == reasons
                        and lot["holdThrough"] == cutoff.isoformat(), "cutoff for " + product)
                expected = None if not chosen else {
                    "recordUid": chosen["id"], "expirationTimestamp": chosen["ExpirationDate"],
                    "availableQuantity": Decimal(chosen["Quantity"]), "unit": chosen["UoM"], "lotNumber": None}
                require(lot["selected"] == expected and lot["status"] == ("pick" if chosen else "no_eligible_lot"),
                        "stock selection for " + product)
                data["lots"][product] = {k: lot[k] for k in ("productId", "status", "selected", "holdThrough", "lots")}

            counts, orders, history = supplier_truth(dataset, day)
            rows = read("/suppliers/performance", **inputs)["suppliers"]
            require({r["supplierId"] for r in rows} == set(counts) and len(rows) == len(counts), "suppliers")
            for row in rows:
                sid = row["supplierId"]
                tally = counts[sid]
                columns = ("dueOrders", "scoredOrders", "onTimeOrders", "deliveredLate", "stillIncomplete", "unscored")
                rate = round(100 * tally["onTimeOrders"] / tally["scoredOrders"], 1)
                require(row["supplierName"] == suppliers[sid] and row["onTimePercent"] == rate
                        and all(row[k] == tally[k] for k in columns), "rollup for " + sid)
                data["suppliers"].append({k: row[k] for k in (*columns, "supplierId", "supplierName", "onTimePercent")})
                queue = read("/suppliers/outstanding", supplier=sid, **inputs)["orders"]
                require(queue == orders[sid], "open orders for " + sid)
                data["orders"][sid] = queue
                lead = read("/suppliers/lead-times", supplier=sid, **inputs)["leadTimes"]
                require(lead == summarize_lead_days(history[sid]), "history for " + sid)
                data["history"][sid] = lead

            weather = read("/weather", source="replay", asOf=day)
            samples = [r for r in replay if r["at"].startswith(day)]
            require(weather["readings"] == list(reversed(samples)) and weather["mode"] == "replay", "humidity")
            if samples:
                require(weather["issueUid"] == "desk-humidity-replay-20261211T150000Z" and
                        weather["issueStatus"] == "open" and weather["currentRh"] == samples[-1]["rh"] and
                        weather["observedAt"] == samples[-1]["at"] and weather["openAt"] == 80, "SCO issue")
                data["weather"] = {k: weather[k] for k in ("mode", "readings", "status", "observedAt", "openAt",
                                                          "currentRh", "issueUid", "issueStatus")}
            else:
                require(weather["status"] == "missing", "absent weather")
                data["weather"] = {"mode": "replay", "status": "missing"}
    return output


def render(data):
    page = (ROOT / "web/desk.html").read_text("utf8")
    css = (ROOT / "web/desk.css").read_text("utf8")
    app = (ROOT / "web/desk.js").read_text("utf8")
    adapter = (ROOT / "tools/review.js").read_text("utf8")
    review_css = (ROOT / "tools/review.css").read_text("utf8")
    start = app.index("async function read(")
    end = app.index("function totals(", start)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    script = app[:start] + adapter.rstrip() + "\n\n\n" + app[end:]
    # In an instant replay, scrolling an empty panel can leave the first order
    # below the fold. Align the panel when the complete list is in the document.
    marker = "orders.replaceChildren(...result.orders.map(orderCard));"
    require(script.count(marker) == 1, "order rendering")
    script = script.replace(marker, marker + '\n    if (document.activeElement === header) panel.scrollIntoView({ block: "start" });')
    script = script.replace('${lot.unit.toLowerCase()} available', '${lot.unit === "Each" ? "units" : lot.unit.toLowerCase()} available')
    require("fetch(" not in script and "</script" not in script.lower(), "offline reader")
    head = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
  <link rel="icon" href="data:,">
  <style>""" + css + "\n" + review_css + "</style>"
    replacements = [
        ('<title>Holiday Rush Desk | CrunchCo</title>', '<title>Lotline for CrunchCo · Warehouse demo</title>'),
        ('<link rel="stylesheet" href="/holiday-rush/desk.css">', head),
        ('<script src="/holiday-rush/desk.js" defer></script>', ''),
        ('Harrisburg distribution center', 'Harrisburg · Read-only SCO demo'),
        ('<span>CrunchCo scenario data</span><span>InterSystems Supply Chain Orchestrator</span>',
         '<span>Read-only responses exported from SCO · <a href="https://github.com/Lweiqi878/lotline-for-crunchco#run-the-isolated-demo">Run with IRIS</a></span>'
         '<a href="./DATA-LICENSE.txt">CrunchCo data license</a>'),
        ('<input type="date" id="as-of" value="2026-12-11" required>',
         '<select id="as-of"><option value="2026-12-11">11 Dec 2026 · Snapshot</option>'
         '<option value="2026-12-25">25 Dec 2026 · Projection</option></select>'),
        ('<option value="nws">NWS observation</option>', ''),
        ('<select id="weather-source">', '<select hidden id="weather-source">'),
        ('<label class="mode-label" for="weather-source">Weather source</label>', '<span class="replay-label">Scenario replay</span>'),
        ('<section class="overview"', '<aside class="brief" aria-label="Review notes"><div id="handover" aria-live="polite"></div>'
         '<button id="inspect-bakery" type="button">Review Golden Oven orders</button></aside>\n    <section class="overview"'),
        ('</body>', '<script type="application/json" id="review-data">' + payload + '</script>\n<script>\n' + script + '\n</script>\n</body>'),
    ]
    for source, target in replacements:
        require(page.count(source) == 1, "desk template")
        page = page.replace(source, target)
    return "\n".join(line.rstrip() for line in page.splitlines()) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    captured = capture(opts.container, opts.dataset)
    rendered = render(captured)
    notice = (opts.dataset.parent / "LICENSE").read_text("utf8")
    require("Copyright (c) 2026 InterSystems Corporation" in notice, "sample license")
    opts.out.mkdir(parents=True, exist_ok=True)
    (opts.out / "index.html").write_text(rendered, encoding="utf8", newline="\n")
    (opts.out / "DATA-LICENSE.txt").write_text(notice, encoding="utf8", newline="\n")
    (opts.out / ".nojekyll").write_bytes(b"")
    print(json.dumps({"page_sha256": hashlib.sha256(rendered.encode()).hexdigest(),
                      "fixture_sha256": SNAPSHOT, "dates": DAYS, "catalog_size": len(captured["products"]),
                      "open_lines": sum(len(o["lines"]) for d in captured["days"].values()
                                        for queues in d["orders"].values() for o in queues)}, indent=2))
