# Aurora alert bot for Telegram group

A small Python bot that checks every evening whether the northern lights might be visible
over Piła, Poland, and posts the result to a Telegram group. It runs on GitHub Actions trigerred by cron-job.org schedule.

## What it does

- **Evening report (18:00):** max Kp index for tonight, average cloud cover and the chance of seeing an aurora
- **"Go outside!" alert (20:00, 22:00, 00:00):** sent only when the chance is high, at most once per night

![Evening report](images/01_telegram_screen.jpeg)
*Telegram app example message screenshot*

![Cron schedule](images/02_cron_schedule.jpg)
*cron-job.org schedule*

## How it works

```mermaid
flowchart LR
    A["GitHub Actions<br/>schedule"] --> B["aurora.py"]
    B --> C["NOAA SWPC<br/>Kp forecast"]
    B --> D["Open-Meteo<br/>cloud cover"]
    C --> E{"Chance"}
    D --> E
    E --> T["Telegram group"]
```

| Chance | Rule (thresholds in `config.json`) |
| --- | --- |
| High | Kp ≥ 6 and cloud cover ≤ 40% |
| Possible | Kp ≥ 5 and cloud cover ≤ 60% |
| Low | everything else |

The bot checks the night window 20:00–02:00 local time. `state.json` remembers the night of
the last alert, so the group gets at most one alert per night


## Run locally

```bash
python -m venv .venv
source .venv/Scripts/activate      # Windows (Git Bash)
pip install -r requirements.txt
```

Create a `.env` file:

```
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_group_chat_id
```

```bash
python aurora.py --mode report --dry-run   # print the message only
python aurora.py --mode report             # send the evening report
python aurora.py --mode alert              # send an alert if the chance is high
```

On GitHub, the same two values are stored as repository secrets

## Tech stack

Python (requests), NOAA SWPC and Open-Meteo APIs, Telegram Bot API, GitHub Actions, cron-job.org

## Further development
- Implement visual interpretation of report values (icons, graph, chart)
- ...