Class HolidayRush.WeatherCube Extends %DeepSee.CubeDefinition [ DependsOn = HolidayRush.WeatherReading ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="HolidayRushWeather" caption="Warehouse outdoor humidity" owner="_SYSTEM" sourceClass="HolidayRush.WeatherReading">
    <measure name="Peak RH" sourceProperty="Humidity" aggregate="MAX" />
    <dimension name="Mode">
        <hierarchy name="H1">
            <level name="Source" sourceProperty="SourceMode" />
        </hierarchy>
    </dimension>
</cube>
}

}
