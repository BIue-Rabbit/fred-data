
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

FILE = Path("calendar.json")
URL = "https://lichess.org/api/broadcast/top"

MAJOR_CHESS = (
    "world chess championship",
    "world rapid",
    "world blitz",
    "candidates tournament",
    "world cup",
    "grand swiss",
    "tata steel",
    "norway chess",
    "grand chess tour",
    "sinquefield cup",
    "superbet chess",
    "chess olympiad",
    "total chess",
    "london chess classic",
    "shamkir chess"
)

EXCLUDE = (
    "junior", "youth", "under-",
    "amateur", "challengers",
    "u16", "u18", "u20"
)

def important(name):
    name = name.lower()
    return (
        any(x in name for x in MAJOR_CHESS)
        and not any(x in name for x in EXCLUDE)
    )

def date_from_ms(value):
    return datetime.fromtimestamp(
        int(value) / 1000,
        tz=timezone.utc
    ).date().isoformat()

def normalise(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())

def fetch_chess():
    request = Request(URL, headers={
        "User-Agent": "Fred-calendar/1.0",
        "Accept": "application/json"
    })

    with urlopen(request, timeout=30) as response:
        data = json.load(response)

    events = []

    for item in data.get("active", []) + data.get("upcoming", []):
        tour = item.get("tour", {})
        name = tour.get("name", "")
        dates = tour.get("dates", [])
        event_id = tour.get("id")

        if not important(name) or not dates or not event_id:
            continue

        try:
            start = date_from_ms(dates[0])
            end = date_from_ms(dates[-1])
        except (ValueError, TypeError, OverflowError):
            continue

        events.append({
            "id": "lichess-" + event_id,
            "sport": "chess",
            "name": name,
            "start": start,
            "end": end,
            "priority": 2,
            "source": "lichess",
            "broadcast_id": event_id
        })

    return events

def main():
    calendar = json.loads(FILE.read_text(encoding="utf-8"))
    events = calendar["events"]
    original = json.dumps(events, sort_keys=True)

    try:
        discovered = fetch_chess()
        print("Discovered chess events:", len(discovered))
    except Exception as error:
        print("Lichess unavailable:", error)
        return

    for event in discovered:
        existing = next((
            e for e in events
            if e["id"] == event["id"]
            or (
                e["sport"] == event["sport"]
                and normalise(e["name"]) == normalise(event["name"])
                and e["start"] == event["start"]
            )
        ), None)

        if existing is None:
            events.append(event)
            print("Added:", event["name"])
        elif existing.get("source") == "lichess":
            existing.update(event)
        else:
            existing["broadcast_id"] = event["broadcast_id"]

    events.sort(key=lambda e: (
        e["start"], e.get("priority", 3), e["name"]
    ))

    if json.dumps(events, sort_keys=True) != original:
        calendar["updated"] = datetime.now(
            timezone.utc
        ).date().isoformat()

        FILE.write_text(
            json.dumps(calendar, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

        print("Calendar updated:", len(events), "events")
    else:
        print("No changes needed")

if __name__ == "__main__":
    main()
