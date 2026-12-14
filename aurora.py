#Import packages
 
import argparse
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from dotenv import load_dotenv
 
CONFIG_PATH = Path(__file__).with_name("config.json")
STATE_PATH = Path(__file__).with_name("state.json") #Remembers for which night the alert was already sent
TIMEOUT_SECONDS = 20 #How long wait for API response
 
#Chance levels and their Polish labels used in Telegram messages
CHANCE_LOW, CHANCE_POSSIBLE, CHANCE_HIGH = "low", "possible", "high"
CHANCE_LABELS = {CHANCE_LOW: "niska", CHANCE_POSSIBLE: "możliwa", CHANCE_HIGH: "DUŻA"}
 
# Read json and parse to python dict
def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
 
# Read state.json (last night with sent alert)
def load_state() -> dict:
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))
 
# Save state.json after the alert was sent
def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
 
# set proper nigh window to check for api reponse
def night_window(config: dict, now: datetime) -> tuple[datetime, datetime]:
#Return tonight's observation window in local time, e.g. 20:00 today -> 02:00 tomorrow
 
 
    start_day = now - timedelta(days=1) if now.hour < config["night_end_hour"] else now
    start = start_day.replace(hour=config["night_start_hour"], minute=0, second=0, microsecond=0)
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
        "forecast_days": 3, #3 days, so the window is covered also when the script runs after midnight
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
 
#Combine geomagnetic activity (Kp) and sky conditions (clouds) into one chance level
def assess_chance(config: dict, max_kp: float, cloud_cover: float) -> str:
    if max_kp >= config["kp_high"] and cloud_cover <= config["cloud_max_high"]:
        return CHANCE_HIGH
    if max_kp >= config["kp_possible"] and cloud_cover <= config["cloud_max_possible"]:
        return CHANCE_POSSIBLE
    return CHANCE_LOW
 
#Build the daily evening report (Polish text for the Telegram group)
def build_report(config: dict, start: datetime, end: datetime,
                 max_kp: float, cloud_cover: float, chance: str) -> str:
    comments = {
        CHANCE_LOW: "Dziś bez zorzy.",
        CHANCE_POSSIBLE: "Warto zerknąć na północny horyzont, najlepiej przez aparat.",
        CHANCE_HIGH: "Dobre warunki, wyjdź za miasto i patrz na północ!",
    }
    return (
        f"Raport zorzy – {config['location_name']}, {start:%d.%m.%Y}\n"
        f"Noc {start:%H:%M}–{end:%H:%M}\n"
        f"Maks. Kp: {max_kp:.1f}\n"
        f"Zachmurzenie: {cloud_cover:.0f}%\n"
        f"Szansa: {CHANCE_LABELS[chance]}\n\n"
        f"{comments[chance]}"
    )
 
#Build the "go outside" alert (sent only when the chance is high)
def build_alert(config: dict, max_kp: float, cloud_cover: float) -> str:
    return (
        f"🚨 Wyjdź dziś! Duża szansa na zorzę – {config['location_name']}\n"
        f"Kp do {max_kp:.1f}, zachmurzenie {cloud_cover:.0f}%.\n"
        f"Patrz na północ, z dala od świateł miasta."
    )
 
#Send a message to the Telegram group (token and chat id from environment variables, never from code)
def send_telegram(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
 
#Main - fetch data, assess chance, send report or alert
def main() -> None:
    #Command line parameters: --mode report|alert and optional --dry-run (print instead of send)
    parser = argparse.ArgumentParser(description="Aurora forecast bot for Telegram")
    parser.add_argument("--mode", choices=["report", "alert"], required=True)
    parser.add_argument("--dry-run", action="store_true", help="print the message instead of sending it")
    args = parser.parse_args()
 
    load_dotenv() #Reads .env locally; on GitHub Actions secrets come from the environment
    config = load_config()
    now = datetime.now(ZoneInfo(config["timezone"]))
    start, end = night_window(config, now)
 
    max_kp = fetch_max_kp(config, start, end)
    cloud_cover = fetch_cloud_cover(config, start, end)
    chance = assess_chance(config, max_kp, cloud_cover)
 
    print(f"Location: {config['location_name']}")
    print(f"Night window: {start:%Y-%m-%d %H:%M} - {end:%Y-%m-%d %H:%M}")
    print(f"Max Kp tonight: {max_kp:.2f}")
    print(f"Average cloud cover: {cloud_cover:.0f}%")
    print(f"Chance: {chance}")
 
    #Report is always sent; alert only when chance is high and not yet sent this night
    if args.mode == "report":
        message = build_report(config, start, end, max_kp, cloud_cover, chance)
    else:
        state = load_state()
        night_key = start.date().isoformat()
        if chance != CHANCE_HIGH:
            print("Alert not sent: chance is not high")
            return
        if state.get("last_alert_night") == night_key:
            print("Alert not sent: already sent for this night")
            return
        message = build_alert(config, max_kp, cloud_cover)
 
    if args.dry_run:
        print("--- DRY RUN, message not sent ---")
        print(message)
        return
 
    send_telegram(message)
    print("Message sent")
 
    #Save state only after successful sending, so a network error does not "use up" the alert
    if args.mode == "alert":
        state["last_alert_night"] = night_key
        save_state(state)
 
 
if __name__ == "__main__":
    main()
 