# Lotline for CrunchCo

[Open the interactive desk](https://lweiqi878.github.io/lotline-for-crunchco/) · No sign-in or installation required. [Watch the 87-second walkthrough](https://youtu.be/5n-8VoyAldI)

## TL;DR

Lotline gives the CrunchCo warehouse operator three decisions on native InterSystems Supply Chain Orchestrator data. Find the next safe lot, open the outstanding lines to discuss with a supplier, and follow up on elevated outdoor humidity. The warehouse desk reads directly from IRIS. Its two analytics cubes drive SCO business KPIs, and the weather workflow opens native SCO issues.

![Holiday Rush Desk on a desktop](https://raw.githubusercontent.com/Lweiqi878/lotline-for-crunchco/3112801b5e7f295c6f8d64736839e72b75115a0a/evidence/desk-desktop-20261207.png)

## Try a supplier call

1. In the [online desk](https://lweiqi878.github.io/lotline-for-crunchco/), select **Review Golden Oven orders**. The first order is short 300 Gingerbread House Kits. Check the December 6 due date and the supplier's history of 215 completed orders before calling.
2. Close the order list and choose **Peppermint Bark (8 oz)**. The first lot that clears the 21-day hold has 1,560 units and expires on January 2.
3. Change **Review date** from December 11 to December 25. Outstanding orders rise from 32 to 138 if no further receipts arrive. The moisture card has no reading for that date.

The hosted desk uses the application’s interface with read-only responses exported from a local SCO instance. The export covers all 24 products and six suppliers. The December 25 projection holds receipts fixed at the December 11 snapshot. Humidity readings come from a synthetic replay. The public page makes no live requests to IRIS or a weather service.

## Run the isolated demo

Use Docker Compose with Linux amd64 containers, Python 3.11 or newer, and Git. Run the commands from this directory. Reuse the organizer repository if it is already present. The SCO container has no external network, published ports, or mounts.

The Compose file pins the organizer's Linux amd64 image. The loader resolves the pin and the running container through the local Docker engine, so it works with engines that use an image configuration ID or a manifest ID.

```text
git clone https://github.com/isc-chlangle/sc-developer-contest-setup.git ../official-challenge
git -C ../official-challenge checkout 90f15b90705043aab2cd79092db925acc3604a62
docker compose up --detach --wait --wait-timeout 120
```

After the container reports `healthy`, compile the application and load the organizer snapshot into the `SC` namespace. The loader requires the isolated demo container and leaves any existing warehouse data untouched.

```text
python tools/load_demo.py holiday-rush-demo ../official-challenge/dataset
python tools/check_native.py holiday-rush-demo ../official-challenge/dataset
python tools/serve_desk.py holiday-rush-demo
```

Open the local URL printed by `serve_desk.py`. Choose **Peppermint Bark (8 oz)** with the December 11 scenario date. The next eligible lot expires on January 2, 2027 and has 1,560 units available. Select **Orders still short**, then open **Golden Oven Bakery**. The oldest outstanding line is for 300 Gingerbread House Kits due December 6. Check the replay issue under **Moisture watch** before moving stock. Stop the local desk with Ctrl+C and finish the demo with `docker compose down`.

The installation builds `HolidayRushSuppliers` and `HolidayRushWeather` and registers their KPI definitions through the SCO Analytics API. The check exercises the authenticated routes using temporary readers and validates the results with a separate calculation over the organizer CSVs. The local desk serves the fictional snapshot on a loopback address and uses a temporary, read-only IRIS user. For a shared deployment, configure the authenticated web application behind a TLS web gateway and assign `HolidayRushDeskReader` to the operator accounts.

## Install the SCO server components with IPM

The `lotline-for-crunchco` module installs the `HolidayRush` ObjectScript classes and analytics cube definitions into the current namespace. Use the `SC` namespace of Supply Chain Orchestrator on IRIS 2026.1 or later with [InterSystems Package Manager](https://github.com/intersystems/ipm/wiki/01.-Getting-started) available.

On a fresh SCO Community image, install IPM in `%SYS` using the package manager’s installation guide. Then run `zpm "enable -map -ns SC"` from `%SYS` to enable IPM in the warehouse namespace. [SCO Community image guidance](https://community.intersystems.com/post/installing-ipm-supply-chain-orchestrator-community-image-and-packaging-sco-app-it)

With the community registry enabled, install the published module from `SC` using `zpm "install lotline-for-crunchco"`. To install offline, download and unpack the [registry archive for v1.2.0](https://pm.community.intersystems.com/download/lotline-for-crunchco/-/lotline-for-crunchco-1.2.0.tgz). Pass the absolute path of that directory or a source checkout to IPM on the IRIS host.

```objectscript
zn "SC"
zpm "load /path/to/lotline-for-crunchco -v"
zpm "list"
write ##class(%Dictionary.CompiledClass).%ExistsId("HolidayRush.Supplier"),!
```

Check the module name and version in the list and confirm the final command prints `1`. The module deploys server code. An administrator can then call `Do $SYSTEM.Status.DisplayError(##class(HolidayRush.Setup).Provision())` from `SC` to create the authenticated endpoint and its reader role. For the contest snapshot in the isolated Docker environment, use `python tools/load_demo.py holiday-rush-demo ../official-challenge/dataset --use-installed-classes`, then run `tools/check_native.py` as shown above. That flag exercises the IPM-installed classes during the fixture load and API checks.

[Clean SCO installation of the published registry archive](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/ipm-registry-verification-20261212.json).

## Decide what to pick

`GET /holiday-rush/inventory/next-lot/PART001?warehouse=LOC-WARE-001&asOf=2026-12-11`

The warehouse date anchors an inclusive 21-day holding window. On December 11, 2026, the first acceptable expiry date is January 2, 2027. The API orders eligible lots by expiry timestamp and returns the available quantity and source UID. It keeps the physical lot number empty when the source does not provide one. Held stock, missing expiry dates, incompatible reservations, and nonpositive available quantities each have their own count.

## See which orders arrived on time

`GET /holiday-rush/suppliers/performance?warehouse=LOC-WARE-001&asOf=2026-12-11`

The denominator is the number of due, scorable purchase orders placed by the warehouse date. Each line must be delivered in full by its due date. The calculation uses the committed delivery date when available and the requested delivery date otherwise. It combines partial receipts for matching order lines only when the supplier, destination, product, and unit agree. Open orders that are still short appear separately from orders completed late. Due orders with missing or invalid order lines are unscored.

The cube stores the count in each supplier outcome for a warehouse and snapshot day. The installed KPI uses December 11 and `LOC-WARE-001`. `GET /api/SC/scbi/v1/kpi/values/HolidayRushSupplierOnTime?expandDimension=supplier` gives the SCO KPI output, including exact numerators and denominators. The desk endpoint uses these counts to show a rate with one decimal place.

The organizer spreadsheet snapshot describes a fictional warehouse on December 11, 2026. The scenario date is explicit in both endpoints, and the check also uses December 25 to verify date-sensitive behavior. [Organizer dataset](https://openexchange.intersystems.com/package/sc-developer-contest-setup)

## Follow up on a purchase order

`GET /holiday-rush/suppliers/outstanding?supplier=SUP-0002&warehouse=LOC-WARE-001&asOf=2026-12-11`

The queue shares the KPI's order and receipt matching rules. It lists the outstanding lines for a single supplier, oldest due orders first, with original order and line IDs, product, unit, ordered quantity, receipts through the chosen date, and the remaining quantity. A partially received line keeps its exact balance. The read-only desk can show Sam what to ask for when calling the bakery.

![Six outstanding Golden Oven orders opened in the desk](https://raw.githubusercontent.com/Lweiqi878/lotline-for-crunchco/3112801b5e7f295c6f8d64736839e72b75115a0a/evidence/action-queue-desktop-20261208.png)

## Set a practical supplier follow-up window

`GET /holiday-rush/suppliers/lead-times?supplier=SUP-0002&warehouse=LOC-WARE-001&asOf=2026-12-11`

Open a supplier with outstanding purchase orders to see its receipt history alongside the remaining quantities. The history reports how many completed due orders were observed and the median calendar time from placement to full receipt. The 90th percentile appears once at least five orders have completed. The history is pinned to the review date.

An Embedded Python method in `HolidayRush.Supplier` accumulates the matching deliveries until each line first reaches its ordered quantity. The full receipt date is the latest of those line dates. This handles split deliveries and ignores additional receipts after a line is already full. The 90th percentile uses nearest rank.

![Supplier receipt history and outstanding lines from the running SCO demo](https://raw.githubusercontent.com/Lweiqi878/lotline-for-crunchco/main/evidence/receipt-history-desktop-20261211.png)

[Mobile view](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/receipt-history-mobile-20261211.png) · [Native and browser verification](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/receipt-history-verification-20261211.json)

## Respond to outdoor humidity

The default replay contains six synthetic observations for the scenario. A reading of at least 80% opens an SCO issue for the warehouse. Later elevated readings reuse the same episode. The episode resets at 75% or below, and the previously opened issue stays available for the operator to resolve after checking indoor conditions. The `HolidayRushPeakOutdoorHumidity` KPI reports the peak from the replay.

The NWS view uses a separate history for live outdoor observations at Harrisburg station KMDT. To collect the latest verified value, run `python tools/collect_weather.py holiday-rush-demo` in another terminal. The replay works offline. A live lookup needs network access from the host, and a value older than three hours is marked stale. [NWS observations](https://api.weather.gov/stations/KMDT/observations/latest)

## Development and evidence

Development and verification were assisted by OpenAI Codex. The walkthrough and screenshots are from the verified evaluation build, labeled Holiday Rush Desk in the application.

To reproduce the hosted demo, leave the isolated container running after loading the organizer snapshot. The exporter checks the fixture digest, reconciles the results with the organizer CSVs and writes a self-contained page plus the data license. The tests also check that the published page matches the application source.

```text
python tools/export_review.py holiday-rush-demo ../official-challenge/dataset --out review
python -m unittest discover -s tools -p "test_*.py"
```

## Bonus Table

| Bonus Title | Proof | Added |
| --- | --- | --- |
| Build Your Own Dataset | [Six original synthetic humidity observations](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/fixtures/weather-replay.json) loaded into the SCO replay, with independent checks of the alert and reset | + |
| Embedded Python | [Receipt history calculation](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/src/HolidayRush/Supplier.cls) and [12 comparisons with the organizer CSVs](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/receipt-history-verification-20261211.json) | + |
| Docker Container Usage | [Compose configuration](https://github.com/Lweiqi878/lotline-for-crunchco/blob/3112801b5e7f295c6f8d64736839e72b75115a0a/compose.yaml) and [steps for trying the warehouse workflow](https://github.com/Lweiqi878/lotline-for-crunchco#run-the-isolated-demo) | + |
| Video | [87-second SCO walkthrough with English captions](https://youtu.be/5n-8VoyAldI) | + |
| IPM Package Deployment | [Open Exchange registry package v1.2.0](https://pm.community.intersystems.com/download/lotline-for-crunchco/-/lotline-for-crunchco-1.2.0.tgz) and [Clean SCO installation of the published registry archive](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/ipm-registry-verification-20261212.json) | + |
| Online Demo | [Try the interactive desk](https://lweiqi878.github.io/lotline-for-crunchco/) with read-only SCO responses. No credentials required. [Export and browser checks](https://github.com/Lweiqi878/lotline-for-crunchco/blob/main/evidence/online-demo-verification-20261214.json) | + |
