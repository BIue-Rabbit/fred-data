
import json
from urllib
from urllib.request import Request, urlopen
from html.parser import HTMLParser

SOURCES = {
    "BWF Corporate 2027":
        "https://corporate.bwfbadminton.com/events/calendar/2027/all/0/-1/",
    "Badminton Calendar 2027":
        "https://badminton-calendar.com/year/2027",
    "Badmintonic":
        "https://badmintonic.com/tournaments"
}

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.lines.append(data.strip())

for name, url in SOURCES.items():
    print("\n" + "=" * 50)
    print("SOURCE:", name)

    try:
        request = Request(url, headers={
            "User-Agent": "FredCalendar/1.0"
        })

        with urlopen(request, timeout=30) as response:
            print("HTTP:", response.status)
            body = response.read().decode(
                "utf-8", errors="replace"
            )

        print("Bytes received:", len(body))

        parser = Parser()
        parser.feed(body)

        for i, line in enumerate(parser.lines):
            if "Malaysia Open" in line or "All England" in line:
                print("\nTournament found:")
                print("\n".join(
                    parser.lines[max(0, i-4):i+12]
                ))

        print("\nCalendar feed references:")
        import re
        for link in re.findall(
            r'[^"\'\s<>]{1,250}\.ics[^"\'\s<>]*',
            body
        )[:15]:
            print(link)

    except Exception as error:
        print("ERROR:", error)
.request import Request, urlopen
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
