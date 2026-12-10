Class HolidayRush.WeatherReading Extends %Persistent
{

Property WarehouseId As %String(MAXLEN = 128) [ Required ];

Property SourceMode As %String(MAXLEN = 12) [ Required ];

Property ObservedAt As %String(MAXLEN = 20) [ Required ];

Property Humidity As %Numeric(SCALE = 1, MINVAL = 0, MAXVAL = 100) [ Required ];

Property ActiveIssueUid As %String(MAXLEN = 128);

Property LatestIssueUid As %String(MAXLEN = 128);

Index ObservationKey On (WarehouseId, SourceMode, ObservedAt) [ Unique ];

}
