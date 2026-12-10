Include %occStatus

Class HolidayRush.Weather Extends %RegisteredObject
{

Parameter RAISEAT = 80;
Parameter RELEASEAT = 75;
Parameter LOCATION = "LOC-WARE-001";

/// Accept an external observation once and use native SCO Issues to record an alert episode.
ClassMethod Ingest(source As %String, observedAt As %String, humidity As %Numeric) As %DynamicObject
{
    If (source '= "replay") && (source '= "nws") { Quit {"status":"invalid_source"} }
    If observedAt'?4N1"-"2N1"-"2N1"T"2N1":"2N1":"2N1"Z" { Quit {"status":"invalid_observation_time"} }
    If (humidity = "") || (humidity < 0) || (humidity > 100) { Quit {"status":"invalid_humidity"} }
    Set instant = ""
    Try {
        Set instant = $ZDateTimeH($Extract(observedAt,1,10) _ " " _ $Extract(observedAt,12,19), 3)
    } Catch error {
        Set instant = ""
    }
    If instant = "" { Quit {"status":"invalid_observation_time"} }
    Set humidity = $FNumber(humidity, "", 1)
    Set site = ..#LOCATION
    Lock +^HolidayRush.WeatherIngest(site, source):10
    If '$Test { Quit {"status":"busy"} }
    Try {
        Set answer = ..Store(site, source, observedAt, humidity)
    } Catch error {
        Lock -^HolidayRush.WeatherIngest(site, source)
        Throw error
    }
    Lock -^HolidayRush.WeatherIngest(site, source)
    Quit answer
}

ClassMethod Store(site As %String, source As %String, observedAt As %String, humidity As %Numeric) As %DynamicObject [ Private ]
{
    Set existing = ..Query("SELECT TOP 1 Humidity,ActiveIssueUid FROM HolidayRush.WeatherReading WHERE WarehouseId=? AND SourceMode=? AND ObservedAt=?", site, source, observedAt)
    If existing.%Next() {
        Set state = $Select(+existing.%Get("Humidity") = +humidity:"duplicate", 1:"conflicting_observation")
        Quit {"status":(state),"issueUid":(existing.%Get("ActiveIssueUid"))}
    }
    Set previous = ..Query("SELECT TOP 1 ObservedAt,ActiveIssueUid,LatestIssueUid FROM HolidayRush.WeatherReading WHERE WarehouseId=? AND SourceMode=? ORDER BY ObservedAt DESC", site, source)
    Set active = "", latest = ""
    If previous.%Next() {
        If previous.%Get("ObservedAt") ] observedAt { Quit {"status":"older_than_latest"} }
        Set active = previous.%Get("ActiveIssueUid"), latest = previous.%Get("LatestIssueUid")
    }

    Set opened = 0
    TStart
    Try {
        If humidity <= ..#RELEASEAT { Set active = "" }
        If (humidity >= ..#RAISEAT) && (active = "") {
            Set active = ..CreateIssue(site, source, observedAt, humidity), latest = active, opened = 1
        }
        Set reading = ##class(HolidayRush.WeatherReading).%New()
        Set reading.WarehouseId = site, reading.SourceMode = source, reading.ObservedAt = observedAt
        Set reading.Humidity = humidity, reading.ActiveIssueUid = active, reading.LatestIssueUid = latest
        $$$ThrowOnError(reading.%Save())
        TCommit
    } Catch error {
        TRollback 1
        Throw error
    }
    Set answer = {"status":"recorded","issueUid":(active),"openedIssue":false}
    Do answer.%Set("openedIssue", opened, "boolean")
    Quit answer
}

ClassMethod CreateIssue(site As %String, source As %String, observedAt As %String, humidity As %Numeric) As %String [ Private ]
{
    Set uid = "desk-humidity-" _ source _ "-" _ $Translate(observedAt, "-:")
    Set issue = ##class(SC.Data.Issue).%New()
    Set issue.uid = uid, issue.status = "open", issue.source = "HolidayRushDesk"
    Set issue.issueCategory = "Humidity", issue.impactedObjectId = site, issue.impactedObjectType = "Location"
    Set issue.triggerType = "externalEvent", issue.triggerObjectId = "KMDT-" _ observedAt
    Set issue.severity = 2, issue.urgency = 2
    Set issue.description = $Select(source="replay":"Scenario replay: ",1:"KMDT outdoor observation: ") _ humidity _ "% RH. Check indoor sensors and inspect draft-prone storage zones before moving stock."
    $$$ThrowOnError(issue.%Save())
    Quit uid
}

ClassMethod Status(source As %String, asOf As %String) As %DynamicObject
{
    If (source '= "replay") && (source '= "nws") { Quit {"status":"invalid_source"} }
    If asOf'?4N1"-"2N1"-"2N { Quit {"status":"invalid_day"} }
    Set day = ""
    Try {
        Set day = $ZDateH(asOf, 3)
    } Catch error {
        Set day = ""
    }
    If day = "" { Quit {"status":"invalid_day"} }
    Set site = ..#LOCATION
    Set prefix = "SELECT TOP 12 ObservedAt,Humidity,ActiveIssueUid,LatestIssueUid FROM HolidayRush.WeatherReading WHERE WarehouseId=? AND SourceMode=?"
    If source = "replay" {
        Set rows = ..Query(prefix _ " AND ObservedAt %STARTSWITH ? ORDER BY ObservedAt DESC", site, source, asOf)
    } Else {
        Set rows = ..Query(prefix _ " ORDER BY ObservedAt DESC", site, source)
    }
    Set values = [], observedAt = "", active = "", issueUid = "", current = "", issueStatus = ""
    While rows.%Next() {
        Set at = rows.%Get("ObservedAt"), rh = rows.%Get("Humidity")
        Set value = {"at":(at),"rh":0}
        Do value.%Set("rh", rh, "number")
        Do values.%Push(value)
        If observedAt = "" {
            Set observedAt = at, current = rh, active = rows.%Get("ActiveIssueUid"), issueUid = rows.%Get("LatestIssueUid")
        }
    }
    If rows.%SQLCODE < 0 { Throw ##class(%Exception.General).%New(rows.%Message) }
    If issueUid '= "" {
        Set issue = ..Query("SELECT TOP 1 status FROM SC_Data.Issue WHERE uid=?", issueUid)
        If issue.%Next() { Set issueStatus = issue.%Get("status") }
    }
    Set status = $Select(observedAt="":"missing", active'="":"elevated", 1:"normal")
    Set answer = {"status":(status),"mode":(source),"asOf":(asOf),"station":"KMDT","warehouseId":(site),"observedAt":(observedAt),"currentRh":null,"openAt":80,"releaseAt":75,"issueUid":(issueUid),"issueStatus":(issueStatus),"readings":(values)}
    Do answer.%Set("openAt", ..#RAISEAT, "number"), answer.%Set("releaseAt", ..#RELEASEAT, "number")
    If current '= "" { Do answer.%Set("currentRh", current, "number") }
    Quit answer
}

ClassMethod Query(sql As %String, args...) As %SQL.StatementResult [ Private ]
{
    Set statement = ##class(%SQL.Statement).%New(1)
    $$$ThrowOnError(statement.%Prepare(sql))
    Set result = statement.%Execute(args...)
    If result.%SQLCODE < 0 { Throw ##class(%Exception.General).%New(result.%Message) }
    Quit result
}

}
