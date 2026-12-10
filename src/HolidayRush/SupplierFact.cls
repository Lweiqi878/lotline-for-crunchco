Include %occStatus

Class HolidayRush.SupplierFact Extends %Persistent
{

Property SnapshotDay As %String(MAXLEN = 10) [ Required ];

Property WarehouseId As %String(MAXLEN = 128) [ Required ];

Property SupplierId As %String(MAXLEN = 128) [ Required ];

Property SupplierName As %String(MAXLEN = 256);

Property Outcome As %String(MAXLEN = 32) [ Required ];

Property Coverage As %String(MAXLEN = 16) [ Required ];

Property OrderCount As %Integer(MINVAL = 1) [ Required ];

Index SnapshotKey On (SnapshotDay, WarehouseId, SupplierId, Outcome) [ Unique ];

/// Store a single warehouse snapshot from the same order-line calculation used by the desk.
ClassMethod Refresh(warehouse As %String, asOf As %String) As %Status
{
    Set snapshot = ##class(HolidayRush.Supplier).Performance(warehouse, asOf)
    If snapshot.status '= "ok" { Quit $$$ERROR($$$GeneralError, "Invalid supplier snapshot parameters.") }
    Set day = snapshot.asOf, site = snapshot.warehouseId
    Lock +^HolidayRush.SupplierFacts(site, day):10
    If '$Test { Quit $$$ERROR($$$GeneralError, "A supplier snapshot is refreshing.") }
    Set status = $$$OK
    Try {
        TStart
        Set removed = ##class(%SQL.Statement).%ExecDirect(, "DELETE FROM HolidayRush.SupplierFact WHERE SnapshotDay=? AND WarehouseId=?", day, site)
        If removed.%SQLCODE < 0 { Throw ##class(%Exception.General).%New(removed.%Message) }
        Set suppliers = snapshot.suppliers
        For i = 0:1:(suppliers.%Size() - 1) {
            Set row = suppliers.%Get(i)
            Do ..SaveCell(day, site, row, "On time", "Scored", row.onTimeOrders)
            Do ..SaveCell(day, site, row, "Delivered late", "Scored", row.deliveredLate)
            Do ..SaveCell(day, site, row, "Still incomplete", "Scored", row.stillIncomplete)
            Do ..SaveCell(day, site, row, "Unscored", "Unscored", row.unscored)
        }
        TCommit
    } Catch error {
        TRollback 1
        Set status = error.AsStatus()
    }
    Lock -^HolidayRush.SupplierFacts(site, day)
    Quit status
}

ClassMethod SaveCell(day As %String, site As %String, supplier As %DynamicObject, outcome As %String, coverage As %String, count As %Integer) [ Private ]
{
    Quit:count=0
    Set fact = ..%New()
    Set fact.SnapshotDay = day
    Set fact.WarehouseId = site
    Set fact.SupplierId = supplier.supplierId
    Set fact.SupplierName = supplier.supplierName
    Set fact.Outcome = outcome
    Set fact.Coverage = coverage
    Set fact.OrderCount = count
    $$$ThrowOnError(fact.%Save())
}

}
