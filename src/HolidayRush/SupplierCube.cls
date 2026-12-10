Class HolidayRush.SupplierCube Extends %DeepSee.CubeDefinition [ DependsOn = HolidayRush.SupplierFact ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="HolidayRushSuppliers" caption="Warehouse supplier performance" owner="_SYSTEM" sourceClass="HolidayRush.SupplierFact">
    <measure name="Orders" sourceProperty="OrderCount" aggregate="SUM" />
    <dimension name="Supplier">
        <hierarchy name="H1">
            <level name="Supplier ID" sourceProperty="SupplierId" />
        </hierarchy>
    </dimension>
    <dimension name="Warehouse">
        <hierarchy name="H1">
            <level name="Warehouse ID" sourceProperty="WarehouseId" />
        </hierarchy>
    </dimension>
    <dimension name="Snapshot">
        <hierarchy name="H1">
            <level name="Day" sourceProperty="SnapshotDay" />
        </hierarchy>
    </dimension>
    <dimension name="Outcome">
        <hierarchy name="H1">
            <level name="Disposition" sourceProperty="Outcome" />
        </hierarchy>
    </dimension>
    <dimension name="Coverage">
        <hierarchy name="H1">
            <level name="Scorable" sourceProperty="Coverage" />
        </hierarchy>
    </dimension>
</cube>
}

}
