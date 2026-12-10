Include %occStatus

Class HolidayRush.Setup Extends %RegisteredObject
{

/// Add a password-authenticated endpoint and a read-only role for the desk.
ClassMethod Provision() As %Status
{
    If $Namespace '= "SC" {
        Quit $$$ERROR($$$GeneralError, "Run provisioning from the SC namespace.")
    }
    New $Namespace
    Set $Namespace = "%SYS"
    Set role = "HolidayRushDeskReader"
    If '##class(Security.Roles).Exists(role) {
        Set resources = "%DB_SC:R,%DB_IRISLOCALDATA:R,%DB_IRISTEMP:RW,%Service_SQL:U"
        $$$ThrowOnError(##class(Security.Roles).Create(role, "Holiday Rush Desk read-only access", resources, ""))
    }
    Set $Namespace = "SC"
    Set tables = "Product,Location,ProductInventory,Supplier,PurchaseOrder,PurchaseOrderLine,SupplyShipment,SupplyShipmentLine,Issue"
    For number = 1:1:$Length(tables, ",") {
        Set table = $Piece(tables, ",", number)
        Set answer = ##class(%SQL.Statement).%ExecDirect(, "GRANT SELECT ON SC_Data." _ table _ " TO " _ role)
        If answer.%SQLCODE < 0 {
            Throw ##class(%Exception.General).%New("Table grant failed for " _ table _ ": " _ answer.%Message)
        }
    }
    Set answer = ##class(%SQL.Statement).%ExecDirect(, "GRANT SELECT ON HolidayRush.WeatherReading TO " _ role)
    If answer.%SQLCODE < 0 {
        Throw ##class(%Exception.General).%New("Weather read grant failed: " _ answer.%Message)
    }
    Set $Namespace = "%SYS"
    Set path = "/holiday-rush"
    Set properties("AutheEnabled") = 32
    Set properties("NameSpace") = "SC"
    Set properties("DispatchClass") = "HolidayRush.Api"
    Set properties("Description") = "Holiday Rush Desk"
    If ##class(Security.Applications).Exists(path) {
        $$$ThrowOnError(##class(Security.Applications).Get(path, .existing))
        If $Get(existing("DispatchClass")) '= "HolidayRush.Api" {
            Quit $$$ERROR($$$GeneralError, "The /holiday-rush URL already belongs to a different app.")
        }
        Quit ##class(Security.Applications).Modify(path, .properties)
    }
    Quit ##class(Security.Applications).Create(path, .properties)
}

}
