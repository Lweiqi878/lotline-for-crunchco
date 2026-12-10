Include %occStatus

Class HolidayRush.Snapshot Extends %RegisteredObject
{

/// Load the organizer snapshot into a clean SC namespace. The transaction covers all tables.
ClassMethod Install(path As %String, digest As %String) As %DynamicObject
{
    If ($Namespace '= "SC") || ($TLevel '= 0) {
        Throw ##class(%Exception.General).%New("Install the demo snapshot directly in the SC namespace.")
    }
    Set file = ##class(%Stream.FileCharacter).%New()
    $$$ThrowOnError(file.LinkToFile(path))
    Set snapshot = {}.%FromJSON(file)
    Lock +^HolidayRush.Demo:10
    If '$Test { Throw ##class(%Exception.General).%New("Another snapshot install is running.") }
    Try {
        Set installed = $Get(^HolidayRush.Demo("digest"))
        If (installed '= "") && (installed '= digest) {
            Throw ##class(%Exception.General).%New("Use a clean namespace to load a different snapshot.")
        }
        If installed = digest {
            Set counts = {}.%FromJSON(^HolidayRush.Demo("counts"))
        } Else {
            TStart
            Set counts = ..Load(snapshot)
            Set ^HolidayRush.Demo("digest") = digest
            Set ^HolidayRush.Demo("counts") = counts.%ToJSON()
            TCommit
        }
    } Catch error {
        If $TLevel { TRollback }
        Lock -^HolidayRush.Demo
        Throw error
    }
    Lock -^HolidayRush.Demo
    Quit counts
}

ClassMethod Load(snapshot As %DynamicObject) As %DynamicObject [ Private ]
{
    Set counts = {}
    Do ..InsertRows(snapshot.locations, "Location", "uid,name,type,city,stateProvince,latitude,longitude", counts)
    Do ..InsertRows(snapshot.products, "Product", "uid,name,type,productCategory,productFamily", counts)
    Do ..InsertRows(snapshot.suppliers, "Supplier", "uid,name,type,primaryLocationId", counts)
    Do ..InsertRows(snapshot.inventory, "ProductInventory", "uid,siteLocationId,productId,quantity,quantityUom,expirationDate", counts)
    Do ..InsertRows(snapshot.purchaseOrders, "PurchaseOrder", "uid,supplierId,orderStatus,shipToLocationId,orderPlacedDate,requestedDeliveryDate", counts)
    Do ..InsertRows(snapshot.orderLines, "PurchaseOrderLine", "uid,purchaseOrderId,lineNumber,productId,quantity,unitOfMeasure", counts)
    Do ..InsertRows(snapshot.shipments, "SupplyShipment", "uid,supplierId,status,deliveredDateTime,destinationLocationId,actualShipDate", counts)
    Do ..InsertRows(snapshot.shipmentLines, "SupplyShipmentLine", "uid,supplyShipmentId,purchaseOrderLineId,purchaseOrderId,productId,lineNumber,quantityShipped,unitOfMeasure", counts)
    Quit counts
}

ClassMethod InsertRows(rows As %DynamicArray, table As %String, columns As %String, counts As %DynamicObject) [ Private ]
{
    Set query = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(query.%Prepare("SELECT TOP 1 ID FROM SC_Data." _ table))
    Set current = query.%Execute()
    If current.%Next() {
        Throw ##class(%Exception.General).%New("Demo loading needs an empty " _ table _ " table.")
    }
    Do ..Check(current, table)

    Set width = $Length(columns, ","), marks = "?"
    For column = 2:1:width { Set marks = marks _ ",?" }
    Set insert = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(insert.%Prepare("INSERT INTO SC_Data." _ table _ " (" _ columns _ ") VALUES (" _ marks _ ")"))
    For index = 0:1:(rows.%Size()-1) {
        Set row = rows.%Get(index), args = width
        If row.%Size() '= width { Throw ##class(%Exception.General).%New("Incorrect snapshot row width for " _ table) }
        For column = 1:1:width { Set args(column) = row.%Get(column-1) }
        Set inserted = insert.%Execute(args...)
        Do ..Check(inserted, table)
    }
    Do counts.%Set(table, rows.%Size(), "number")
}

ClassMethod Check(result As %SQL.StatementResult, table As %String) [ Private ]
{
    If result.%SQLCODE < 0 {
        Throw ##class(%Exception.General).%New(table _ " returned SQL " _ result.%SQLCODE _ ": " _ result.%Message)
    }
}

}
