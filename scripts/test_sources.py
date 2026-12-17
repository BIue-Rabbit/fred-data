
import json
from urllib.request import Request, urlopen
from html.parser import HTMLParser

SOURCES = {
    "FIDE": "https://www.fide.com/fide-circuit-2026-2027/",
    "BWF": "https://bwfbadminton.com/calendar/",
    "Lichess": "https://lichess.org/api/broadcast/top"
}

class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []

    def handle_data(self, data):
        data = data.strip()
        if data:
            self.lines.append(data)

for name, url in SOURCES.items():
    print("\n" + "=" * 50)
    print("SOURCE:", name)

    try:
        request = Request(url, headers={
            "User-Agent": "FredCalendar/1.0"
        })

        with urlopen(request, timeout=30) as response:
            body = response.read().decode(
                "utf-8", errors="replace"
            )
            print("HTTP:", response.status)
            print("Bytes received:", len(body))

        if name == "Lichess":
            data = json.loads(body)
            print("Fields:", list(data.keys()))

            for item in data.get("active", []):
                tour = item.get("tour", {})
                print(tour.get("name"), tour.get("dates"))

        else:
            parser = TextParser()
            parser.feed(body)

            matches = [
                line for line in parser.lines
                if "2027" in line or "2028" in line
            ]

            print("Matching lines:", len(matches))

            for line in matches[:60]:
                print(line[:300])

    except Exception as error:
        print("SOURCE ERROR:", error)
