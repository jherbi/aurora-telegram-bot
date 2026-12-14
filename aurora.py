
#Import packages

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests

CONFIG_PATH = Path(__file__).with_name("config.json")
TIMEOUT_SECONDS = 20 #How long wait for API response

# Read json and parse to python dict
def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

# set proper nigh window to check for api reponse
def night_window(config: dict, now: datetime) -> tuple[datetime, datetime]:
    """Return tonight's observation window in local time, e.g. 20:00 today -> 02:00 tomorrow."""
    start = now.replace(hour=config["night_start_hour"], minute=0, second=0, microsecond=0)
    end = start.replace(hour=config["night_end_hour"])
    if end <= start:
        end += timedelta(days=1)
    return start, end

#Normalise the NOAA Kp forecast to a list of {time_tag, kp, observed} dicts.
def parse_kp_records(payload: list) -> list[dict]:


    if payload and isinstance(payload[0], list):
        header, *rows = payload
        payload = [dict(zip(header, row)) for row in rows]
    return [
        {"time_tag": r["time_tag"], "kp": float(r["kp"]), "observed": r.get("observed", "")}
        for r in payload
    ]


#Highest Kp (forecast or estimate) in 3-hour blocks overlapping the night window
def fetch_max_kp(config: dict, start: datetime, end: datetime) -> float:
    
    response = requests.get(config["kp_forecast_url"], timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    utc = ZoneInfo("UTC")
    values = []
    for record in parse_kp_records(response.json()):
        block_start = datetime.fromisoformat(record["time_tag"].replace(" ", "T")).replace(tzinfo=utc)
        block_end = block_start + timedelta(hours=3)
        if block_start < end and block_end > start:
            values.append(record["kp"])
    if not values:
        raise ValueError("No Kp forecast found for tonight's window")
    return max(values)

#Average total cloud cover (%) during the night window
def fetch_cloud_cover(config: dict, start: datetime, end: datetime) -> float:

    params = {
        "latitude": config["latitude"],
        "longitude": config["longitude"],
        "hourly": "cloud_cover",
        "timezone": config["timezone"],
        "forecast_days": 2,
    }
    response = requests.get(config["weather_url"], params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    hourly = response.json()["hourly"]
    tz = ZoneInfo(config["timezone"])
    values = [
        cover
        for time_str, cover in zip(hourly["time"], hourly["cloud_cover"])
        if cover is not None and start <= datetime.fromisoformat(time_str).replace(tzinfo=tz) < end
    ]
    if not values:
        raise ValueError("No cloud cover forecast found for tonight's window")
    return sum(values) / len(values)

#Main - print results
def main() -> None:
    config = load_config()
    now = datetime.now(ZoneInfo(config["timezone"]))
    start, end = night_window(config, now)

    max_kp = fetch_max_kp(config, start, end)
    cloud_cover = fetch_cloud_cover(config, start, end)

    print(f"Location: {config['location_name']}")
    print(f"Night window: {start:%Y-%m-%d %H:%M} - {end:%Y-%m-%d %H:%M}")
    print(f"Max Kp tonight: {max_kp:.2f}")
    print(f"Average cloud cover: {cloud_cover:.0f}%")


if __name__ == "__main__":
    main()
