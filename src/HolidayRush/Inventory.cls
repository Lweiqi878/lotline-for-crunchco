Include %occStatus

Class HolidayRush.Inventory Extends %RegisteredObject
{

Parameter SHIPWINDOWDAYS = 21;

/// Pick the first eligible lot in FEFO order and provide an explanation of the excluded stock.
ClassMethod NextLot(product As %String, site As %String, asOf As %String) As %DynamicObject
{
    Set product = $ZStrip(product, "<>W"), site = $ZStrip(site, "<>W")
    If (product = "") || ($Length(product) > 128) || (site = "") || ($Length(site) > 128) {
        Quit {"status":"invalid_request","message":"Provide a product ID and a warehouse ID."}
    }
    If asOf'?4N1"-"2N1"-"2N {
        Quit {"status":"invalid_date","message":"Use an ISO calendar date (YYYY-MM-DD)."}
    }
    Try {
        Set day = $ZDateH(asOf, 3)
        Set endOfWindow = $ZDate(day + ..#SHIPWINDOWDAYS, 3)
    } Catch error {
        Set endOfWindow = ""
    }
    If endOfWindow = "" {
        Quit {"status":"invalid_date","message":"The asOf date and shipping window must exist on the calendar."}
    }

    Set productLookup = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(productLookup.%Prepare("SELECT TOP 1 name FROM SC_Data.Product WHERE uid = ?"))
    Set item = productLookup.%Execute(product)
    Do ..CheckQuery(item)
    If 'item.%Next() {
        Do ..CheckQuery(item)
        Quit {"status":"unknown_product","productId":(product)}
    }
    Set productName = item.%Get("name")

    Set siteLookup = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(siteLookup.%Prepare("SELECT TOP 1 name FROM SC_Data.Location WHERE uid = ?"))
    Set facility = siteLookup.%Execute(site)
    Do ..CheckQuery(facility)
    If 'facility.%Next() {
        Do ..CheckQuery(facility)
        Quit {"status":"unknown_warehouse","warehouseId":(site)}
    }
    Set siteName = facility.%Get("name")

    Set sql = "SELECT uid, lotNumber, expirationDate, quantityUom, quantity - COALESCE(quantityReserved, 0) AS available,"
    Set sql = sql _ " CASE WHEN quantity IS NULL OR quantity <= 0 THEN 'noStock'"
    Set sql = sql _ " WHEN COALESCE(quantityReserved, 0) < 0 THEN 'invalidReservation'"
    Set sql = sql _ " WHEN COALESCE(quantityReserved, 0) > 0 AND NULLIF(TRIM(quantityReservedUom), '') IS NOT NULL AND UPPER(TRIM(quantityReservedUom)) <> UPPER(TRIM(COALESCE(quantityUom, ''))) THEN 'invalidReservation'"
    Set sql = sql _ " WHEN quantity - COALESCE(quantityReserved, 0) <= 0 THEN 'noStock'"
    Set sql = sql _ " WHEN COALESCE(LOWER(TRIM(status)), '') NOT IN ('', 'active', 'available', 'onhand', 'in stock') THEN 'held'"
    Set sql = sql _ " WHEN expirationDate IS NULL THEN 'missingExpiry'"
    Set sql = sql _ " WHEN CAST(expirationDate AS DATE) < CAST(? AS DATE) THEN 'expired'"
    Set sql = sql _ " WHEN CAST(expirationDate AS DATE) <= CAST(? AS DATE) THEN 'insideShipWindow'"
    Set sql = sql _ " ELSE 'eligible' END AS disposition"
    Set sql = sql _ " FROM SC_Data.ProductInventory WHERE productId = ? AND siteLocationId = ? ORDER BY expirationDate, uid"
    Set statement = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(statement.%Prepare(sql))
    Set rows = statement.%Execute(asOf, endOfWindow, product, site)
    Do ..CheckQuery(rows)

    Set summary = {"eligible":0,"noStock":0,"invalidReservation":0,"held":0,"missingExpiry":0,"expired":0,"insideShipWindow":0}
    Set answer = {"status":"no_eligible_lot","productId":(product),"productName":(productName),"warehouseId":(site),"warehouseName":(siteName),"asOf":(asOf),"holdThrough":(endOfWindow),"lots":(summary),"selected":null}
    While rows.%Next() {
        Set disposition = rows.%Get("disposition")
        Do summary.%Set(disposition, summary.%Get(disposition) + 1, "number")
        If disposition = "eligible", answer.status = "no_eligible_lot" {
            Set uid = rows.%Get("uid"), expiry = rows.%Get("expirationDate")
            Set lot = rows.%Get("lotNumber"), quantity = rows.%Get("available"), unit = rows.%Get("quantityUom")
            Set answer.selected = {"recordUid":(uid),"expirationTimestamp":(expiry),"availableQuantity":0,"unit":(unit),"lotNumber":null}
            Do answer.selected.%Set("availableQuantity", quantity, "number")
            If lot '= "" { Set answer.selected.lotNumber = lot }
            Set answer.status = "pick"
        }
    }
    Do ..CheckQuery(rows)
    Quit answer
}

ClassMethod CheckQuery(result As %SQL.StatementResult)
{
    If result.%SQLCODE < 0 {
        Throw ##class(%Exception.General).%New("Inventory SQL returned " _ result.%SQLCODE _ ": " _ result.%Message)
    }
}

}
