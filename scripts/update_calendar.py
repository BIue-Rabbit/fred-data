"""Fred calendar builder. Manual dates take precedence over broadcast dates."""
import json
import re
from html.parser import HTMLParser
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://lichess.org/api/broadcast/top'
MAJOR = ('world chess championship','world rapid','world blitz','world rapid & blitz','candidates','world cup','grand swiss','tata steel','norway chess','grand chess tour','sinquefield','superbet','chess olympiad','total chess','london chess classic','freestyle chess world','vugar gashimov memorial','sunway sitges','freestyle friday finals','naroditsky memorial')
EXCLUDE = ('junior','youth','cadet','amateur','senior','challengers','under-','u16','u18','u20','u12','u14')

def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def validate(events):
    ids = set()
    for e in events:
        assert e['id'] not in ids, f"Duplicate ID: {e['id']}"
        ids.add(e['id'])
        assert e['sport'] in ('chess','badminton')
        assert e['name'].strip()
        assert date.fromisoformat(e['start']) <= date.fromisoformat(e['end'])
        assert e['priority'] in (1,2,3)
    return events

def discover(data):
    if not isinstance(data, dict) or not all(isinstance(data.get(k),list) for k in ('active',)):
        raise ValueError('Unexpected Lichess response structure')
    events=[]
    for item in data['active'] + data.get('upcoming',[]):
        tour=item.get('tour',{})
        name=tour.get('name',''); low=name.lower()
        if not any(x in low for x in MAJOR) or any(x in low for x in EXCLUDE): continue
        dates=tour.get('dates',[])
        if not dates or not tour.get('id'): continue
        try:
            ds=sorted(datetime.fromtimestamp(int(x)/1000,timezone.utc).date().isoformat() for x in dates)
        except (ValueError,TypeError,OverflowError,OSError): continue
        events.append(dict(id='lichess-'+tour['id'],sport='chess',name=name,start=ds[0],end=ds[-1],priority=3 if any(x in low for x in ('sunway sitges','freestyle friday finals')) else 2,source='lichess',source_url=URL,broadcast_id=tour['id']))
    return events


FIDE_URL = 'https://www.fide.com/fide-circuit-2026-2027/'
MONTHS = 'January February March April May June July August September October November December'.split()
MONTH = '(?:' + '|'.join(MONTHS) + ')'
DATE = re.compile(rf'(?P<m1>{MONTH})\s+(?P<d1>\d{{1,2}})(?:\s*[-–—]\s*(?:(?P<m2>{MONTH})\s+)?(?P<d2>\d{{1,2}}))?,?\s+(?P<year>20\d{{2}})', re.I)

class Blocks(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]; self.rows=[]; self.hidden=0
    def flush(self):
        row=' '.join(' '.join(self.parts).split())
        if row: self.rows.append(row)
        self.parts=[]
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'): self.hidden+=1
        elif not self.hidden and tag in ('li','p','div','h2','h3'): self.flush()
    def handle_endtag(self, tag):
        if tag in ('script','style'): self.hidden=max(0,self.hidden-1)
        elif not self.hidden and tag in ('li','p','div','h2','h3'): self.flush()
    def handle_data(self,data):
        if not self.hidden: self.parts.append(data)

def fide_discover(html):
    parser=Blocks(); parser.feed(html); parser.flush()
    rows=parser.rows; events=[]
    for i,row in enumerate(rows):
        if '(' not in row and i+1<len(rows) and rows[i+1].startswith('('): row+=' '+rows[i+1]
        if '(' not in row: continue
        name, details=row.rsplit('(',1); name=name.strip(); details=details.rstrip(') ')
        m=DATE.search(details)
        if not m or not name or not any(x in name.lower() for x in MAJOR+('floripa',)): continue
        if any(x in name.lower() for x in EXCLUDE): continue
        year=int(m['year']); years=re.findall(r'20\d{2}',name)
        if years and str(year) not in years:
            print('WARNING: FIDE year conflict:',name); continue
        try:
            start=date(year,MONTHS.index(m['m1'].title())+1,int(m['d1']))
            end=date(year,MONTHS.index((m['m2'] or m['m1']).title())+1,int(m['d2'] or m['d1']))
        except ValueError: continue
        if end<start or end<datetime.now(timezone.utc).date(): continue
        location=(details[:m.start()]+details[m.end():]).strip(' ,')
        provisional='*' in name
        name=name.strip(' *')
        events.append(dict(id='fide-'+norm(name),sport='chess',name=name,start=start.isoformat(),end=end.isoformat(),location=location,priority=3 if provisional else 2,source='fide',source_url=FIDE_URL,provisional=provisional))
    return events

def event_key(e):
    n=norm(e['name']); y=e['start'][:4]
    if 'tatasteel' in n and 'masters' in n: n='tatasteelmasters'
    elif 'worldrapid' in n and 'blitz' in n: n='worldrapidblitz'
    else: n=re.sub(r'20[0-9]{2}', '', n)
    return e['sport'],n,y

def merge(manual, previous, fresh):
    result=[dict(e) for e in manual]
    for e in [x for x in previous if x.get('source') in ('lichess','fide')] + fresh:
        same=next((x for x in result if x['id']==e['id'] or event_key(x)==event_key(e)),None)
        if same is None: result.append(dict(e))
        elif same.get('source')==e.get('source') and e.get('source') in ('lichess','fide'): same.update(e)
        elif e.get('source')=='fide' and (same['start'],same['end'])!=(e['start'],e['end']):
            print('WARNING: date disagreement; retaining existing dates:',same['name'],same['start'],e['start'])
        elif e.get('broadcast_id'): same['broadcast_id']=e['broadcast_id']
    return validate(sorted(result,key=lambda x:(x['start'],x['priority'],x['id'])))

def main():
    path=ROOT/'calendar.json'
    manual=validate(json.loads((ROOT/'manual_events.json').read_text())['events'])
    old=json.loads(path.read_text()) if path.exists() else {'version':1,'events':[]}
    fresh=[]
    try:
        with urlopen(Request(URL,headers={'User-Agent':'Fred-calendar/2.0','Accept':'application/json'}),timeout=30) as r: fresh=discover(json.load(r))
        print('Lichess major events:',len(fresh))
    except Exception as exc:
        print('WARNING: Lichess unavailable or invalid:',exc)
    try:
        with urlopen(Request(FIDE_URL,headers={'User-Agent':'Fred-calendar/3.0'}),timeout=30) as r:
            fide=fide_discover(r.read().decode('utf-8',errors='replace'))
        print('FIDE events:',len(fide)); fresh.extend(fide)
    except Exception as exc:
        print('WARNING: FIDE unavailable or invalid:',exc)
    events=merge(manual,old['events'],fresh)
    print('Manual:',len(manual),'Published:',len(events))
    if events!=old['events']:
        output={'version':1,'updated':datetime.now(timezone.utc).date().isoformat(),'events':events}
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n'); tmp.replace(path)
        print('Calendar updated')
    else: print('No changes needed')

if __name__=='__main__': main()
