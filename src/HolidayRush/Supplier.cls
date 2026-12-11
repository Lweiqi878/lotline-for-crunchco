Include %occStatus

Class HolidayRush.Supplier Extends %RegisteredObject
{

/// Count an order as on time when every order line is received in full by its due date.
ClassMethod Performance(site As %String, asOf As %String) As %DynamicObject
{
    Set scope = ..ReviewScope(site, asOf)
    If scope.status '= "ok" { Quit scope }
    Set site = scope.warehouseId, day = scope.asOf
    Set text = ..ReceiptQuery() _ ", supplierTotals AS ("
    Set text = text _ " SELECT supplierId, COUNT(*) AS dueCount, SUM(scorable) AS scorableCount,"
    Set text = text _ " SUM(CASE WHEN scorable=1 THEN onTime ELSE 0 END) AS onTimeCount, SUM(CASE WHEN scorable=1 THEN complete ELSE 0 END) AS completeCount"
    Set text = text _ " FROM orderVerdicts GROUP BY supplierId"
    Set text = text _ ") SELECT v.supplierId, s.name AS supplierName, v.dueCount, v.scorableCount, v.onTimeCount, v.completeCount"
    Set text = text _ " FROM supplierTotals v LEFT JOIN SC_Data.Supplier s ON s.uid = v.supplierId ORDER BY v.supplierId"

    Set query = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(query.%Prepare(text))
    Set result = query.%Execute(site, day, day, site, day)
    Do ..Check(result)
    Set suppliers = []
    While result.%Next() {
        Set supplierId = result.%Get("supplierId"), supplier = result.%Get("supplierName")
        Set due = result.%Get("dueCount"), scored = result.%Get("scorableCount"), onTime = result.%Get("onTimeCount"), complete = result.%Get("completeCount")
        Set row = {"supplierId":(supplierId),"supplierName":(supplier),"dueOrders":0,"scoredOrders":0,"onTimeOrders":0,"deliveredLate":0,"stillIncomplete":0,"unscored":0,"onTimePercent":null}
        Do row.%Set("dueOrders", due, "number"), row.%Set("scoredOrders", scored, "number"), row.%Set("onTimeOrders", onTime, "number")
        Do row.%Set("deliveredLate", complete - onTime, "number"), row.%Set("stillIncomplete", scored - complete, "number"), row.%Set("unscored", due - scored, "number")
        If scored { Do row.%Set("onTimePercent", $FNumber(100 * onTime / scored, "", 1), "number") }
        Do suppliers.%Push(row)
    }
    Do ..Check(result)
    Quit {"status":"ok","warehouseId":(site),"asOf":(day),"suppliers":(suppliers)}
}

/// Show only the lines that keep a scored purchase order incomplete at the review date.
ClassMethod Outstanding(site As %String, asOf As %String, supplierId As %String) As %DynamicObject
{
    Set supplierId = $ZStrip(supplierId, "<>W")
    If (supplierId = "") || ($Length(supplierId) > 128) { Quit {"status":"invalid_request"} }
    Set scope = ..ReviewScope(site, asOf)
    If scope.status '= "ok" { Quit scope }
    Set site = scope.warehouseId, day = scope.asOf
    Set text = ..ReceiptQuery() _ " SELECT po.uid AS orderUid, sourceLine.uid AS lineUid, l.lineNumber, l.dueDay, sourceLine.productId,"
    Set text = text _ " p.name AS productName, sourceLine.unitOfMeasure, l.ordered, l.received"
    Set text = text _ " FROM lineTotals l JOIN orderVerdicts o ON o.orderUid = l.orderUid"
    Set text = text _ " JOIN SC_Data.PurchaseOrder po ON po.uid = l.orderUid"
    Set text = text _ " JOIN SC_Data.PurchaseOrderLine sourceLine ON sourceLine.uid = l.lineUid AND sourceLine.purchaseOrderId = po.uid"
    Set text = text _ " LEFT JOIN SC_Data.Product p ON p.uid = sourceLine.productId"
    Set text = text _ " WHERE o.supplierId = ? AND o.scorable = 1 AND o.complete = 0 AND l.received < l.ordered"
    Set text = text _ " ORDER BY l.dueDay, l.orderUid, l.lineNumber, l.lineUid"

    Set query = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(query.%Prepare(text))
    Set result = query.%Execute(site, day, day, site, day, supplierId)
    Do ..Check(result)
    Set orders = [], lastOrder = ""
    While result.%Next() {
        Set orderId = result.%Get("orderUid"), due = result.%Get("dueDay")
        If orderId '= lastOrder {
            Set lines = []
            Do orders.%Push({"orderId":(orderId),"dueDate":(due),"lines":(lines)})
            Set lastOrder = orderId
        }
        Set lineId = result.%Get("lineUid"), number = result.%Get("lineNumber"), product = result.%Get("productId")
        Set name = result.%Get("productName"), unit = result.%Get("unitOfMeasure")
        Set wanted = result.%Get("ordered"), received = result.%Get("received")
        Set row = {"lineId":(lineId),"lineNumber":null,"productId":(product),"productName":(name),"unit":(unit)}
        If number '= "" { Do row.%Set("lineNumber", number, "number") }
        Do row.%Set("ordered", wanted, "number")
        Do row.%Set("received", received, "number"), row.%Set("short", wanted - received, "number")
        Do lines.%Push(row)
    }
    Do ..Check(result)
    Quit {"status":"ok","warehouseId":(site),"asOf":(day),"supplierId":(supplierId),"orders":(orders)}
}

/// Measure calendar days from order placement to the first full receipt of every line.
ClassMethod LeadTimes(site As %String, asOf As %String, supplierId As %String) As %DynamicObject
{
    Set supplierId = $ZStrip(supplierId, "<>W")
    If (supplierId = "") || ($Length(supplierId) > 128) { Quit {"status":"invalid_request"} }
    Set scope = ..ReviewScope(site, asOf)
    If scope.status '= "ok" { Quit scope }
    Set site = scope.warehouseId, day = scope.asOf

    Set text = ..ReceiptQuery() _ " SELECT o.uid AS orderId, o.placedDay, totals.lineUid, totals.ordered,"
    Set text = text _ " CAST(h.deliveredDateTime AS DATE) AS deliveredDay, SUM(r.quantityShipped) AS receiptQuantity"
    Set text = text _ " FROM orderVerdicts v JOIN dueOrders o ON o.uid = v.orderUid"
    Set text = text _ " JOIN lineTotals totals ON totals.orderUid = o.uid"
    Set text = text _ " JOIN SC_Data.PurchaseOrderLine l ON l.uid = totals.lineUid"
    Set text = text _ ..MatchedReceipts()
    Set text = text _ " WHERE v.supplierId = ? AND v.scorable = 1 AND v.complete = 1 AND h.uid IS NOT NULL"
    Set text = text _ " GROUP BY o.uid, o.placedDay, totals.lineUid, totals.ordered, CAST(h.deliveredDateTime AS DATE)"
    Set text = text _ " ORDER BY o.uid, totals.lineUid, deliveredDay"

    Set query = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(query.%Prepare(text))
    Set result = query.%Execute(site, day, day, site, day, site, day, supplierId)
    Do ..Check(result)
    Set events = []
    While result.%Next() {
        Set row = {}
        Do row.%Set("order", result.%Get("orderId"), "string")
        Do row.%Set("line", result.%Get("lineUid"), "string")
        Do row.%Set("placed", ..IsoDay(result.%Get("placedDay")), "string")
        Do row.%Set("received", ..IsoDay(result.%Get("deliveredDay")), "string")
        Do row.%Set("required", result.%Get("ordered"), "string")
        Do row.%Set("quantity", result.%Get("receiptQuantity"), "string")
        Do events.%Push(row)
    }
    Do ..Check(result)
    Set summary = ##class(%DynamicObject).%FromJSON(..SummarizeLeadTimes(events.%ToJSON()))
    Quit {"status":"ok","warehouseId":(site),"asOf":(day),"supplierId":(supplierId),"leadTimes":(summary)}
}

/// A projected date can be an IRIS day number or display text, depending on the SQL expression.
ClassMethod IsoDay(value As %String) As %String [ Private ]
{
    If (value?1.N) || (value?1"-"1.N) { Quit $ZDate(value, 3) }
    Quit $Extract(value, 1, 10)
}

ClassMethod SummarizeLeadTimes(payload As %String) As %String [ Language = python, Private ]
{
    import json
    from datetime import date
    from decimal import Decimal
    from itertools import groupby
    from statistics import median

    durations = []
    events = json.loads(payload)
    for _, order_rows in groupby(events, key=lambda row: row["order"]):
        order = list(order_rows)
        placed = date.fromisoformat(order[0]["placed"])
        completed_lines = []
        for _, line_rows in groupby(order, key=lambda row: row["line"]):
            received = Decimal(0)
            for row in line_rows:
                delivered = date.fromisoformat(row["received"])
                if delivered < placed:
                    continue
                received += Decimal(row["quantity"])
                if received >= Decimal(row["required"]):
                    completed_lines.append(delivered)
                    break
            else:
                break
        else:
            durations.append((max(completed_lines) - placed).days)

    durations.sort()
    count = len(durations)
    return json.dumps({
        "completedOrders": count,
        "medianDays": median(durations) if count else None,
        "p90Days": durations[(9 * count + 9) // 10 - 1] if count >= 5 else None,
    }, separators=(",", ":"))
}

ClassMethod ReviewScope(site As %String, asOf As %String) As %DynamicObject [ Private ]
{
    Set site = $ZStrip(site, "<>W")
    If (site = "") || ($Length(site) > 128) { Quit {"status":"invalid_request"} }
    Set day = ""
    If asOf?4N1"-"2N1"-"2N {
        Try {
            Set day = $ZDate($ZDateH(asOf, 3), 3)
        } Catch error {
            Set day = ""
        }
    }
    If day = "" { Quit {"status":"invalid_date"} }
    Quit {"status":"ok","warehouseId":(site),"asOf":(day)}
}

ClassMethod ReceiptQuery() As %String [ Private ]
{
    Set text = "WITH dueOrders AS ("
    Set text = text _ " SELECT uid, supplierId, CAST(orderPlacedDate AS DATE) AS placedDay, CAST(COALESCE(committedDeliveryDate, requestedDeliveryDate) AS DATE) AS dueDay"
    Set text = text _ " FROM SC_Data.PurchaseOrder WHERE shipToLocationId = ? AND CAST(orderPlacedDate AS DATE) <= CAST(? AS DATE)"
    Set text = text _ " AND CAST(COALESCE(committedDeliveryDate, requestedDeliveryDate) AS DATE) <= CAST(? AS DATE)"
    Set text = text _ " AND COALESCE(LOWER(orderStatus), '') NOT IN ('canceled', 'cancelled')"
    Set text = text _ "), lineTotals AS ("
    Set text = text _ " SELECT o.uid AS orderUid, o.supplierId, o.dueDay, l.uid AS lineUid,"
    Set text = text _ " l.lineNumber, l.productId, l.unitOfMeasure, l.quantity AS ordered,"
    Set validLine = "l.uid IS NOT NULL AND l.quantity > 0 AND NULLIF(TRIM(l.productId), '') IS NOT NULL AND NULLIF(TRIM(l.unitOfMeasure), '') IS NOT NULL"
    Set text = text _ " CASE WHEN " _ validLine _ " THEN 1 ELSE 0 END AS scorable,"
    Set text = text _ " SUM(CASE WHEN h.uid IS NOT NULL AND CAST(h.deliveredDateTime AS DATE) <= o.dueDay THEN r.quantityShipped ELSE 0 END) AS receivedByDue,"
    Set text = text _ " SUM(CASE WHEN h.uid IS NOT NULL THEN r.quantityShipped ELSE 0 END) AS received"
    Set text = text _ " FROM dueOrders o LEFT JOIN SC_Data.PurchaseOrderLine l ON l.purchaseOrderId = o.uid AND COALESCE(LOWER(l.status), '') NOT IN ('canceled', 'cancelled')"
    Set text = text _ ..MatchedReceipts()
    Set text = text _ " GROUP BY o.uid, o.supplierId, o.dueDay, l.uid, l.lineNumber, l.quantity, l.productId, l.unitOfMeasure"
    Set text = text _ "), orderVerdicts AS ("
    Set text = text _ " SELECT orderUid, supplierId, MIN(scorable) AS scorable,"
    Set text = text _ " MIN(CASE WHEN scorable=1 AND receivedByDue >= ordered THEN 1 ELSE 0 END) AS onTime,"
    Set text = text _ " MIN(CASE WHEN scorable=1 AND received >= ordered THEN 1 ELSE 0 END) AS complete"
    Set text = text _ " FROM lineTotals GROUP BY orderUid, supplierId)"
    Quit text
}

ClassMethod MatchedReceipts() As %String [ Private ]
{
    Set text = " LEFT JOIN SC_Data.SupplyShipmentLine r ON r.purchaseOrderLineId = l.uid AND r.purchaseOrderId = o.uid AND r.productId = l.productId AND r.unitOfMeasure = l.unitOfMeasure AND r.quantityShipped > 0"
    Set text = text _ " LEFT JOIN SC_Data.SupplyShipment h ON h.uid = r.supplyShipmentId AND h.supplierId = o.supplierId AND h.destinationLocationId = ?"
    Set text = text _ " AND LOWER(h.status) = 'delivered' AND CAST(h.deliveredDateTime AS DATE) <= CAST(? AS DATE)"
    Quit text
}

ClassMethod Check(result As %SQL.StatementResult) [ Private ]
{
    If result.%SQLCODE < 0 {
        Throw ##class(%Exception.General).%New("Supplier SQL returned " _ result.%SQLCODE _ ": " _ result.%Message)
    }
}

}
