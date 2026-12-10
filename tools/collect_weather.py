"""Load the latest quality-checked KMDT outdoor observation into the local SCO demo."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

from load_demo import ingest_weather, inspect


STATION_URL = "https://api.weather.gov/stations/KMDT/observations/latest"


def observation(now):
    request = Request(STATION_URL, headers={"Accept": "application/geo+json", "User-Agent": "Holiday-Rush-Desk/0.1"})
    with urlopen(request, timeout=12) as response:
        payload = json.load(response)
    properties = payload["properties"]
    rh = properties["relativeHumidity"]
    if rh["unitCode"] != "wmoUnit:percent" or rh.get("qualityControl") != "V" or rh["value"] is None:
        raise ValueError("KMDT did not report a quality-checked outdoor humidity value.")
    instant = datetime.fromisoformat(properties["timestamp"])
    if instant.tzinfo is None or not (now-timedelta(hours=3) <= instant <= now+timedelta(minutes=5)):
        raise ValueError("KMDT's most recent observation is outside the live window.")
    utc = instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"at": utc, "rh": rh["value"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    args = parser.parse_args()
    inspect(args.container)
    reading = observation(datetime.now(timezone.utc))
    answer = ingest_weather(args.container, "nws", [reading])[0]
    print(json.dumps({"source": STATION_URL, "measurement": reading, "native": answer}, indent=2))
