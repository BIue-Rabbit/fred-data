import re
from urllib.request import Request, urlopen
from html.parser import HTMLParser

SOURCES = {
    'BWF Corporate 2027': 'https://corporate.bwfbadminton.com/events/calendar/2027/all/0/-1/',
    'Badminton Calendar 2027': 'https://badminton-calendar.com/year/2027',
    'Badmintonic': 'https://badmintonic.com/tournaments',
}

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.lines.append(data.strip())

def main():
    for name, url in SOURCES.items():
        print('\n' + '=' * 50, flush=True)
        print('SOURCE:', name, flush=True)
        try:
            request = Request(url, headers={'User-Agent': 'FredCalendar/1.0'})
            with urlopen(request, timeout=30) as response:
                print('HTTP:', response.status)
                body = response.read().decode('utf-8', errors='replace')
            print('Bytes received:', len(body.encode('utf-8')))
            parser = Parser()
            parser.feed(body)
            matches = 0
            for i, line in enumerate(parser.lines):
                if 'malaysia open' in line.lower() or 'all england' in line.lower():
                    matches += 1
                    print('\nTournament found:')
                    print('\n'.join(parser.lines[max(0, i-4):i+12])[:2500])
            print('Matching tournament lines:', matches)
            print('\nCalendar feed references:')
            links = re.findall(r'[^"\'\s<>]{1,250}\.ics[^"\'\s<>]*', body, re.I)
            for link in list(dict.fromkeys(links))[:15]:
                print(link)
            if not links:
                print('No .ics references found')
        except Exception as error:
            print('SOURCE ERROR:', error)

if __name__ == '__main__':
    main()
