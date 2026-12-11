"""Check the authenticated IRIS endpoints with independent expectations from the organizer CSVs."""

import argparse
import csv
import json
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import accumulate
from math import ceil
from pathlib import Path
from urllib.parse import urlencode

from load_demo import WEATHER_REPLAY, ingest_weather, inspect, local_http, session, temporary_user


APPLICATION = "/holiday-rush"
WAREHOUSE = "LOC-WARE-001"


def records(dataset, name):
    with (dataset / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def request(container, path, auth=None, **query):
    url = APPLICATION + path
    if query:
        url += "?" + urlencode(query)
    return local_http(container, url, auth)


def first_lot(rows, current):
    enabled = Counter(eligible=0, noStock=0, invalidReservation=0, held=0, missingExpiry=0, expired=0, insideShipWindow=0)
    cutoff = current + timedelta(days=21)
    candidates = []
    for row in rows:
        expiry = date.fromisoformat(row["ExpirationDate"][:10])
        if Decimal(row["Quantity"]) <= 0:
            enabled["noStock"] += 1
        elif expiry < current:
            enabled["expired"] += 1
        elif expiry <= cutoff:
            enabled["insideShipWindow"] += 1
        else:
            enabled["eligible"] += 1
            candidates.append(row)
    selected = min(candidates, key=lambda row: (row["ExpirationDate"], row["id"]), default=None)
    return cutoff, dict(enabled), selected


def verify_boundaries(container, auth):
    product = "DESK-CHECK-" + secrets.token_hex(5)
    rows = (
        ("expired", "2026-12-10 23:59:59", 5, 0, "Each", "Active"),
        ("current-day", "2026-12-11 01:00:00", 5, 0, "Each", "Active"),
        ("last-hold-day", "2027-01-01 23:59:59", 5, 0, "Each", "Active"),
        ("first-pick", "2027-01-02 00:00:00", 5, 2, "Each", "Active"),
        ("second-pick", "2027-01-03 00:00:00", 50, 0, "Each", "Active"),
        ("quarantine", "2027-01-02 00:00:00", 5, 0, "Each", "Quarantine"),
        ("reserved", "2027-01-02 00:00:00", 5, 5, "Each", "Active"),
        ("mixed-unit", "2027-01-02 00:00:00", 5, 1, "Box", "Active"),
        ("negative-reserve", "2027-01-02 00:00:00", 5, -1, "Each", "Active"),
        ("no-date", "", 5, 0, "Each", "Active"),
    )
    program = ["TStart", f'Set r=##class(%SQL.Statement).%ExecDirect(,"INSERT INTO SC_Data.Product (uid,name) VALUES (?,?)","{product}","Shipment cutoff QA")',
               'If r.%SQLCODE<0 Write "RUSH_INSERT_ERROR=",r.%Message,! TRollback Halt',
               'Set stmt=##class(%SQL.Statement).%New(1)',
               'Set sc=stmt.%Prepare("INSERT INTO SC_Data.ProductInventory (uid,productId,siteLocationId,lotNumber,expirationDate,quantity,quantityReserved,quantityUom,quantityReservedUom,status) VALUES (?,?,?,?,?,?,?,?,?,?)")',
               'If sc\'=1 Do $SYSTEM.Status.DisplayError(sc) TRollback Halt']
    for lot, expiry, quantity, reserved, reserved_unit, state in rows:
        program.extend([
            f'Set r=stmt.%Execute("{product}-{lot}","{product}","{WAREHOUSE}","{lot}","{expiry}",{quantity},{reserved},"Each","{reserved_unit}","{state}")',
            'If r.%SQLCODE<0 Write "RUSH_INSERT_ERROR=",r.%Message,! TRollback Halt',
        ])
    program.extend(['TCommit', 'Write "RUSH_BOUNDARY_DATA",!'])
    try:
        receipt = session(container, "SC", program)
        assert "RUSH_BOUNDARY_DATA" in receipt, receipt
        code, actual = request(container, f"/inventory/next-lot/{product}", auth, asOf="2026-12-11")
        assert code == 200 and actual["status"] == "pick", actual
        expected = {"eligible": 2, "noStock": 1, "invalidReservation": 2, "held": 1, "missingExpiry": 1,
                    "expired": 1, "insideShipWindow": 2}
        assert actual["lots"] == expected, actual
        assert actual["selected"]["lotNumber"] == "first-pick" and actual["selected"]["availableQuantity"] == 3, actual
        return len(rows)
    finally:
        session(container, "SC", [
            f'Set r=##class(%SQL.Statement).%ExecDirect(,"DELETE FROM SC_Data.ProductInventory WHERE productId=?","{product}")',
            f'Set r=##class(%SQL.Statement).%ExecDirect(,"DELETE FROM SC_Data.Product WHERE uid=?","{product}")',
        ])


def supplier_truth(dataset, current):
    orders = {row["ID"]: row for row in records(dataset, "purchaseOrders")}
    product_names = {row["ID"]: row["Name"] for row in records(dataset, "products")}
    deliveries = {row["ID"]: row for row in records(dataset, "supplyShipments")}
    received = defaultdict(list)
    for receipt in records(dataset, "supplyShipmentLines"):
        shipment = deliveries[receipt["ShipmentId"]]
        if shipment["Status"] == "Delivered" and shipment["DeliveryDate"][:10] <= current and shipment["DestinationId"] == WAREHOUSE:
            received[receipt["OrderLineId"]].append((shipment, receipt))
    lines = defaultdict(list)
    for order_line in records(dataset, "purchaseOrderLines"):
        lines[order_line["OrderId"]].append(order_line)

    truth = defaultdict(Counter)
    outstanding = defaultdict(list)
    lead_times = defaultdict(list)
    for oid, order in orders.items():
        due = order["RequestedDeliveryDate"]
        if (order["ShipTo"] != WAREHOUSE or order["PlacedDate"] > current or due > current
                or order["Status"].lower() in {"canceled", "cancelled"}):
            continue
        supplier = order["SupplierId"]
        tally = truth[supplier]
        tally["dueOrders"] += 1
        booleans = []
        full_receipts = []
        placed = date.fromisoformat(order["PlacedDate"])
        shortages = []
        active_lines = [line for line in lines[oid] if line["Status"].lower() not in {"canceled", "cancelled"}]
        if not active_lines or any(Decimal(line["Quantity"]) <= 0 or not line["ProductId"].strip()
                                   or not line["UoM"].strip() for line in active_lines):
            tally["unscored"] += 1
            continue
        for line in active_lines:
            needed = Decimal(line["Quantity"])
            valid = [(date.fromisoformat(shipment["DeliveryDate"][:10]), Decimal(receipt["Quantity"]))
                     for shipment, receipt in received[line["ID"]] if shipment["SupplierId"] == supplier
                     and receipt["OrderId"] == oid and receipt["ProductId"] == line["ProductId"]
                     and receipt["UoM"] == line["UoM"] and Decimal(receipt["Quantity"]) > 0]
            on_time = sum(quantity for arriving, quantity in valid if arriving.isoformat() <= due) >= needed
            actual = sum((quantity for _, quantity in valid), Decimal(0))
            complete = actual >= needed
            booleans.append((on_time, complete))
            chronological = sorted((day, quantity) for day, quantity in valid if day >= placed)
            first_full = next((arriving for (arriving, _), total in
                               zip(chronological, accumulate(q for _, q in chronological))
                               if total >= needed), None)
            if first_full is not None:
                full_receipts.append(first_full)
            if not complete:
                shortages.append({"lineId": line["ID"], "lineNumber": int(line["lineNumber"]) if line["lineNumber"] else None,
                                  "productId": line["ProductId"], "productName": product_names[line["ProductId"]],
                                  "unit": line["UoM"], "ordered": needed, "received": actual, "short": needed - actual})
        if len(full_receipts) == len(active_lines):
            lead_times[supplier].append((max(full_receipts) - placed).days)
        tally["scoredOrders"] += 1
        if all(on_time for on_time, complete in booleans):
            tally["onTimeOrders"] += 1
        elif all(complete for on_time, complete in booleans):
            tally["deliveredLate"] += 1
        else:
            tally["stillIncomplete"] += 1
            outstanding[supplier].append({"orderId": oid, "dueDate": due, "lines": sorted(
                shortages, key=lambda line: (line["lineNumber"] is not None, line["lineNumber"], line["lineId"]))})
    for queue in outstanding.values():
        queue.sort(key=lambda order: (order["dueDate"], order["orderId"]))
    return truth, outstanding, lead_times


def summarize_lead_days(days):
    ordered = sorted(days)
    count = len(ordered)
    median = (ordered[(count - 1) // 2] + ordered[count // 2]) / 2 if count else None
    return {"completedOrders": count, "medianDays": median,
            "p90Days": ordered[ceil(count * 0.9) - 1] if count >= 5 else None}


def verify_native_kpi(container, supplier_rows):
    path = "/api/SC/scbi/v1/kpi/values/HolidayRushSupplierOnTime"
    by_supplier = {row["supplierId"]: (row["onTimeOrders"], row["scoredOrders"]) for row in supplier_rows}
    with temporary_user(container, "SC_SC_API_Analytics") as auth:
        code, summary = local_http(container, path, auth)
        assert code == 200, (code, summary)
        total = summary["values"][0]["details"]
        assert total["rawValue"] == sum(pair[0] for pair in by_supplier.values()), total
        assert total["baseValue"] == sum(pair[1] for pair in by_supplier.values()), total
        code, detail = local_http(container, path + "?expandDimension=supplier", auth)
        assert code == 200, (code, detail)
        reported = {value["label"]: (value["details"]["rawValue"], value["details"]["baseValue"]) for value in detail["values"]}
        assert reported == by_supplier, (reported, by_supplier)
        weather_code, weather_kpi = local_http(container, "/api/SC/scbi/v1/kpi/values/HolidayRushPeakOutdoorHumidity", auth)
        assert weather_code == 200 and weather_kpi["values"][0]["value"] == 87, (weather_code, weather_kpi)
    return {"name": summary["kpiName"], "on_time_orders": total["rawValue"], "scored_orders": total["baseValue"],
            "displayed_vendor_percentage": summary["values"][0]["value"], "verified_suppliers": len(reported),
            "peak_replay_humidity_percent": weather_kpi["values"][0]["value"]}


def verify_weather(container, auth):
    code, data = request(container, "/weather", auth, asOf="2026-12-11", source="replay")
    assert code == 200 and data["mode"] == "replay" and data["status"] == "elevated", data
    assert data["currentRh"] == 84 and len(data["readings"]) == 6 and data["issueStatus"] == "open", data
    original_issue = data["issueUid"]
    assert original_issue == "desk-humidity-replay-20261211T150000Z", data
    assert request(container, "/weather", auth, asOf="2026-12-25", source="replay")[1]["status"] == "missing"
    assert request(container, "/weather", auth, asOf="2026-02-30", source="replay")[0] == 400
    requested = json.loads(WEATHER_REPLAY.read_text(encoding="utf-8"))["readings"]
    duplicate = ingest_weather(container, "replay", requested)
    assert all(item["status"] == "duplicate" for item in duplicate), duplicate

    test_day = "2097-12-12"
    records = [{"at": f"{test_day}T{hour}:00:00Z", "rh": rh} for hour, rh in [("13", 77), ("14", 75), ("15", 82)]]
    issue_id = "desk-humidity-replay-20971212T150000Z"
    try:
        answers = ingest_weather(container, "replay", records)
        assert [answer["openedIssue"] for answer in answers] == [False, False, True], answers
        assert [answer["issueUid"] for answer in answers] == [original_issue, "", issue_id], answers
        _, later = request(container, "/weather", auth, asOf=test_day, source="replay")
        assert later["issueUid"] == issue_id and later["issueStatus"] == "open", later
        changed = session(container, "SC", [
            'Set a=##class(HolidayRush.Weather).Ingest("replay","2026-12-11T12:00:00Z",62) Write "RUSH_CONFLICT=",a.status,!',
            'Set a=##class(HolidayRush.Weather).Ingest("replay","2026-12-11T12:30:00Z",71) Write "RUSH_OLDER=",a.status,!',
        ])
        assert "RUSH_CONFLICT=conflicting_observation" in changed and "RUSH_OLDER=older_than_latest" in changed, changed
    finally:
        receipt = session(container, "SC", [
            f'Set r=##class(%SQL.Statement).%ExecDirect(,"DELETE FROM HolidayRush.WeatherReading WHERE SourceMode=\'replay\' AND ObservedAt %STARTSWITH ?","{test_day}T") Write "RUSH_WEATHER_CLEAN=",r.%SQLCODE,!',
            f'Set r=##class(%SQL.Statement).%ExecDirect(,"DELETE FROM SC_Data.Issue WHERE uid=? AND source=\'HolidayRushDesk\'","{issue_id}") Write "RUSH_ISSUE_CLEAN=",r.%SQLCODE,!',
        ])
        assert "RUSH_WEATHER_CLEAN=0" in receipt and "RUSH_ISSUE_CLEAN=0" in receipt, receipt
    return {"mode": data["mode"], "readings": len(data["readings"]), "current_rh": data["currentRh"], "native_issue_uid": original_issue,
            "duplicate_readings_suppressed": len(duplicate), "threshold_recovery_and_reopen_cases": len(answers), "conflict_and_old_observation_cases": 2}


def verify(container, dataset):
    inspect(container)
    with temporary_user(container, "HolidayRushDeskReader") as auth:
        observed = request(container, "/health")
        assert observed == (401, None), observed
        assert request(container, "/health", auth) == (200, {"status": "ok", "namespace": "SC"})
        bad_code, bad_date = request(container, "/inventory/next-lot/PART001", auth, asOf="2026-02-30")
        assert bad_code == 400 and bad_date["status"] == "invalid_date", (bad_code, bad_date)
        unknown_product = request(container, "/inventory/next-lot/not-a-product", auth)
        assert unknown_product[0] == 404, unknown_product
        unknown_site = request(container, "/inventory/next-lot/PART001", auth, warehouse="nowhere")
        assert unknown_site[0] == 404, unknown_site
        assert request(container, "/suppliers/outstanding", supplier="SUP-0002") == (401, None)
        assert request(container, "/suppliers/outstanding", auth) == (400, {"status": "invalid_request"})
        assert request(container, "/suppliers/outstanding", auth, supplier="SUP-0002", asOf="2026-02-30") == (400, {"status": "invalid_date"})
        assert request(container, "/suppliers/outstanding", auth, supplier="unknown")[1]["orders"] == []

        assert request(container, "/suppliers/lead-times", supplier="SUP-0002") == (401, None)
        assert request(container, "/suppliers/lead-times", auth) == (400, {"status": "invalid_request"})
        assert request(container, "/suppliers/lead-times", auth, supplier="SUP-0002", asOf="2026-02-30") == (400, {"status": "invalid_date"})
        empty_code, empty = request(container, "/suppliers/lead-times", auth, supplier="unknown")
        assert empty_code == 200 and empty["leadTimes"] == summarize_lead_days([]), (empty_code, empty)

        inventory = defaultdict(list)
        for row in records(dataset, "productInventory"):
            if row["LocationId"] == WAREHOUSE:
                inventory[row["ProductId"]].append(row)
        lot_checks = 0
        supplier_checks = 0
        outstanding_checks = 0
        outstanding_lines = 0
        bakery_first = None
        lead_time_checks = []
        supplier_snapshot = None
        for day in (date(2026, 12, 11), date(2026, 12, 25)):
            iso = day.isoformat()
            for product in records(dataset, "products"):
                product_id = product["ID"]
                cutoff, cases, selected = first_lot(inventory[product_id], day)
                code, actual = request(container, f"/inventory/next-lot/{product_id}", auth, asOf=iso)
                assert code == 200 and actual["holdThrough"] == cutoff.isoformat() and actual["lots"] == cases, (product_id, actual, cases)
                if selected:
                    assert actual["status"] == "pick" and actual["selected"]["recordUid"] == selected["id"], actual
                    assert actual["selected"]["expirationTimestamp"] == selected["ExpirationDate"], actual
                    assert actual["selected"]["availableQuantity"] == Decimal(selected["Quantity"]), actual
                    assert actual["selected"]["lotNumber"] is None, actual
                else:
                    assert actual["status"] == "no_eligible_lot" and actual["selected"] is None, actual
                lot_checks += 1
            code, result = request(container, "/suppliers/performance", auth, asOf=iso)
            expected, outstanding, lead_times = supplier_truth(dataset, iso)
            assert code == 200 and {row["supplierId"] for row in result["suppliers"]} == set(expected), result
            for row in result["suppliers"]:
                tally = expected[row["supplierId"]]
                for key in ("dueOrders", "scoredOrders", "onTimeOrders", "deliveredLate", "stillIncomplete", "unscored"):
                    assert row[key] == tally[key], (iso, row, tally)
                solver_rate = round(100 * tally["onTimeOrders"] / tally["scoredOrders"], 1)
                assert row["onTimePercent"] == solver_rate, (row, solver_rate)
                supplier_checks += 1
                supplier = row["supplierId"]
                order_code, queue = request(container, "/suppliers/outstanding", auth, asOf=iso, supplier=supplier)
                assert order_code == 200 and queue["supplierId"] == supplier and queue["asOf"] == iso, (order_code, queue)
                assert len(queue["orders"]) == row["stillIncomplete"], (row, queue)
                if day.day == 11 and supplier == "SUP-0002":
                    bakery_first = queue["orders"][0]
                compared = []
                for order in queue["orders"]:
                    quantities = []
                    for line in order["lines"]:
                        exact = {key: Decimal(str(line[key])) for key in ("ordered", "received", "short")}
                        quantities.append({**line, **exact})
                    outstanding_lines += len(quantities)
                    compared.append({**order, "lines": quantities})
                assert compared == outstanding[supplier], (iso, supplier, compared, outstanding[supplier])
                outstanding_checks += 1
                lead_code, history = request(container, "/suppliers/lead-times", auth, asOf=iso, supplier=supplier)
                lead_expected = summarize_lead_days(lead_times[supplier])
                assert lead_code == 200 and history["supplierId"] == supplier and history["asOf"] == iso, (lead_code, history)
                assert history["leadTimes"] == lead_expected, (iso, supplier, history, lead_expected)
                lead_time_checks.append({"date": iso, "supplier": supplier, **history["leadTimes"]})
            if day.day == 11:
                supplier_snapshot = result["suppliers"]
        boundary_rows = verify_boundaries(container, auth)
        weather = verify_weather(container, auth)
    kpi = verify_native_kpi(container, supplier_snapshot)
    return {"anonymous_health_http": 401, "authorized_health_http": 200, "bad_request_checks": 3,
            "inventory_decisions": lot_checks, "synthetic_inventory_boundary_rows": boundary_rows,
            "supplier_rollups": supplier_checks, "supplier_snapshot": supplier_snapshot,
            "outstanding": {"supplier_date_comparisons": outstanding_checks, "short_line_comparisons": outstanding_lines,
                            "golden_oven_first_order": bakery_first}, "receipt_history": lead_time_checks, "native_kpi": kpi, "weather": weather}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.container, args.dataset), indent=2))
