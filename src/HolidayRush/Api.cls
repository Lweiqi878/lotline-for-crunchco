Class HolidayRush.Api Extends %CSP.REST
{

Parameter UseSession = 0;

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
    <Route Url="/desk" Method="GET" Call="Desk" />
    <Route Url="/desk.css" Method="GET" Call="Styles" />
    <Route Url="/desk.js" Method="GET" Call="Script" />
    <Route Url="/health" Method="GET" Call="Health" />
    <Route Url="/catalog" Method="GET" Call="Catalog" />
    <Route Url="/inventory/next-lot/:product" Method="GET" Call="NextLot" />
    <Route Url="/suppliers/performance" Method="GET" Call="SupplierPerformance" />
    <Route Url="/suppliers/outstanding" Method="GET" Call="SupplierOutstanding" />
    <Route Url="/suppliers/lead-times" Method="GET" Call="SupplierLeadTimes" />
    <Route Url="/weather" Method="GET" Call="Weather" />
</Routes>
}

ClassMethod Health() As %Status
{
    Set endpoint = {"status":"ok","namespace":($Namespace)}
    Quit ..Respond(endpoint, "200 OK")
}

ClassMethod Desk() As %Status
{
    Quit ..Asset("desk.html", "text/html; charset=utf-8")
}

ClassMethod Styles() As %Status
{
    Quit ..Asset("desk.css", "text/css; charset=utf-8")
}

ClassMethod Script() As %Status
{
    Quit ..Asset("desk.js", "text/javascript; charset=utf-8")
}

ClassMethod Asset(name As %String, mediaType As %String) As %Status [ Private ]
{
    Set contents = ##class(%Stream.FileCharacter).%New()
    Set contents.TranslateTable = "UTF8"
    Set status = contents.LinkToFile("/usr/irissys/mgr/holiday-rush-desk/" _ name)
    If status '= 1 { Quit ..Respond({"status":"asset_unavailable"}, "503 Service Unavailable") }
    Set %response.ContentType = mediaType
    Do %response.SetHeader("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
    Do %response.SetHeader("X-Content-Type-Options", "nosniff")
    Do %response.SetHeader("Cache-Control", "no-store")
    While 'contents.AtEnd { Write contents.Read(8192) }
    Quit 1
}

ClassMethod Catalog() As %Status
{
    Set products = []
    Set rows = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid,name,type FROM SC_Data.Product ORDER BY name,uid")
    While rows.%Next() {
        Set id = rows.%Get("uid"), name = rows.%Get("name"), kind = rows.%Get("type")
        Do products.%Push({"id":(id),"name":(name),"kind":(kind)})
    }
    If rows.%SQLCODE < 0 { Quit ..Respond({"status":"catalog_unavailable"}, "503 Service Unavailable") }
    Quit ..Respond({"status":"ok","products":(products)}, "200 OK")
}

ClassMethod Weather() As %Status
{
    Set source = %request.Get("source", "replay"), asOf = %request.Get("asOf", "2026-12-11")
    Try {
        Set answer = ##class(HolidayRush.Weather).Status(source, asOf)
    } Catch error {
        Set answer = {"status":"weather_unavailable"}
    }
    Set code = $Case(answer.status, "invalid_source":"400 Bad Request", "invalid_day":"400 Bad Request", "weather_unavailable":"503 Service Unavailable", :"200 OK")
    Quit ..Respond(answer, code)
}

ClassMethod NextLot(product As %String) As %Status
{
    Set warehouseId = %request.Get("warehouse", "LOC-WARE-001")
    Set asOf = %request.Get("asOf", "2026-12-11")
    Try {
        Set answer = ##class(HolidayRush.Inventory).NextLot(product, warehouseId, asOf)
    } Catch error {
        Set answer = {"status":"inventory_unavailable"}
    }
    Set code = $Case(answer.status, "invalid_request":"400 Bad Request", "invalid_date":"400 Bad Request", "unknown_product":"404 Not Found", "unknown_warehouse":"404 Not Found", "inventory_unavailable":"503 Service Unavailable", :"200 OK")
    Quit ..Respond(answer, code)
}

ClassMethod SupplierPerformance() As %Status
{
    Set warehouseId = %request.Get("warehouse", "LOC-WARE-001")
    Set asOf = %request.Get("asOf", "2026-12-11")
    Try {
        Set answer = ##class(HolidayRush.Supplier).Performance(warehouseId, asOf)
    } Catch error {
        Set answer = {"status":"supplier_data_unavailable"}
    }
    Set code = $Case(answer.status, "invalid_request":"400 Bad Request", "invalid_date":"400 Bad Request", "supplier_data_unavailable":"503 Service Unavailable", :"200 OK")
    Quit ..Respond(answer, code)
}

ClassMethod SupplierOutstanding() As %Status
{
    Set site = %request.Get("warehouse", "LOC-WARE-001"), asOf = %request.Get("asOf", "2026-12-11")
    Set supplier = %request.Get("supplier", "")
    Try {
        Set answer = ##class(HolidayRush.Supplier).Outstanding(site, asOf, supplier)
    } Catch error {
        Set answer = {"status":"supplier_data_unavailable"}
    }
    Set code = $Case(answer.status, "invalid_request":"400 Bad Request", "invalid_date":"400 Bad Request", "supplier_data_unavailable":"503 Service Unavailable", :"200 OK")
    Quit ..Respond(answer, code)
}

ClassMethod SupplierLeadTimes() As %Status
{
    Set site = %request.Get("warehouse", "LOC-WARE-001"), asOf = %request.Get("asOf", "2026-12-11")
    Set supplier = %request.Get("supplier", "")
    Try {
        Set answer = ##class(HolidayRush.Supplier).LeadTimes(site, asOf, supplier)
    } Catch error {
        Set answer = {"status":"supplier_data_unavailable"}
    }
    Set code = $Case(answer.status, "invalid_request":"400 Bad Request", "invalid_date":"400 Bad Request", "supplier_data_unavailable":"503 Service Unavailable", :"200 OK")
    Quit ..Respond(answer, code)
}

ClassMethod Respond(answer As %DynamicObject, code As %String) As %Status [ Private ]
{
    Set %response.Status = code
    Set %response.ContentType = "application/json; charset=utf-8"
    Do %response.SetHeader("Cache-Control", "no-store")
    Write answer.%ToJSON()
    Quit 1
}

}
