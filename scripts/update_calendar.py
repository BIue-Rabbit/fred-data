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

BWF_URL = 'https://corporate.bwfbadminton.com/events/calendar/{year}/all/0/-1/'
DISCIPLINES = ['MS','WS','MD','WD','XD']

class BwfText(HTMLParser):
    def __init__(self):
        super().__init__(); self.lines=[]; self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'): self.hidden+=1
    def handle_endtag(self,tag):
        if tag in ('script','style'): self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden and data.strip(): self.lines.append(' '.join(data.split()))

BWF_DATE = re.compile(rf'^(\d{{1,2}})\s*(?:({MONTH})\s*)?[-–—]\s*(\d{{1,2}})\s+({MONTH})$|^(\d{{1,2}})\s+({MONTH})$',re.I)

def bwf_discover(html, year):
    parser=BwfText(); parser.feed(html); rows=parser.lines; events={}
    for i,level in enumerate(rows):
        super_level=re.search(r'\bSuper\s*(1000|750|500|300|100)\b',level,re.I)
        if super_level:
            tier=int(super_level[1]); priority=1 if tier==1000 else 2 if tier>=500 else 3
        elif re.search(r'world tour finals|world championships|olympic games',level,re.I) and not re.search(r'junior|para|senior',level,re.I): priority=1
        elif re.search(r'thomas|uber|sudirman|continental championships',level,re.I): priority=2
        else: continue
        if i<2 or i+3>=len(rows) or rows[i-1]!='-': continue
        name=rows[i-2]; location=rows[i+1]
        if rows[i+2]!=name: continue
        if re.search(r'junior|youth|para badminton|senior|under.?\d',name,re.I): continue
        years=re.findall(r'20\d{2}',name)
        if years and str(year) not in years: continue
        m=BWF_DATE.fullmatch(rows[i+3]);
        if not m: continue
        try:
            if m[5]: start=end=date(year,MONTHS.index(m[6].title())+1,int(m[5]))
            else:
                em=MONTHS.index(m[4].title())+1; sm=MONTHS.index(m[2].title())+1 if m[2] else em
                if not m[2] and int(m[1])>int(m[3]): sm=em-1 or 12
                start=date(year-(sm>em),sm,int(m[1])); end=date(year,em,int(m[3]))
        except ValueError: continue
        if end<start or (end-start).days>30: continue
        event_id='bwf-'+str(year)+'-'+norm(name)
        e=dict(id=event_id,sport='badminton',name=name,location=location,start=start.isoformat(),end=end.isoformat(),priority=priority,level=level,source='bwf',source_url=BWF_URL.format(year=year),disciplines=DISCIPLINES.copy())
        if event_id in events and events[event_id]!=e: raise ValueError('Conflicting BWF rows: '+name)
        events[event_id]=e
    if not events: raise ValueError('No recognisable BWF event rows')
    return list(events.values())

# Explicit aliases observed in the manual calendar and BWF calendar.
# Only join these records when their full date intervals agree. Keep the
# manual event's ID, dates, priority and source, as for existing matches.
BADMINTON_ALIASES = {
    'singaporebadmintonopen': 'singaporeopen',
    'australianbadmintonopen': 'australianopen',
    'kumamotomastersjapan': 'kumamotomasters',
    'japanmasters': 'kumamotomasters',
}

def badminton_match(a,b):
    if a['sport']!='badminton' or b['sport']!='badminton' or a['start'][:4]!=b['start'][:4]: return False
    if a['start']!=b['start'] or a['end']!=b['end']: return False
    x=re.sub(r'20\d{2}','',norm(a['name'])); y=re.sub(r'20\d{2}','',norm(b['name']))
    if min(len(x),len(y))>=8 and (x in y or y in x):
        return True
    # Avoid merging different venues or distinct tournaments with similar names.
    loc_a=norm(a.get('location') or '')
    loc_b=norm(b.get('location') or '')
    return bool(loc_a and loc_a==loc_b and BADMINTON_ALIASES.get(x,x)==BADMINTON_ALIASES.get(y,y))

def event_key(e):
    n=norm(e['name']); y=e['start'][:4]
    if 'tatasteel' in n and 'masters' in n: n='tatasteelmasters'
    elif 'worldrapid' in n and 'blitz' in n: n='worldrapidblitz'
    else: n=re.sub(r'20[0-9]{2}', '', n)
    return e['sport'],n,y

def merge(manual, previous, fresh):
    result=[dict(e) for e in manual]
    for e in [x for x in previous if x.get('source') in ('lichess','fide','bwf')] + fresh:
        same=next((x for x in result if x['id']==e['id'] or event_key(x)==event_key(e) or badminton_match(x,e)),None)
        if same is None: result.append(dict(e))
        elif same.get('source')==e.get('source') and e.get('source') in ('lichess','fide','bwf'): same.update(e)
        elif e.get('source') in ('fide','bwf') and (same['start'],same['end'])!=(e['start'],e['end']):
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
    year=datetime.now(timezone.utc).year
    for y in range(year,year+3):
        try:
            with urlopen(Request(BWF_URL.format(year=y),headers={'User-Agent':'Fred-calendar/4.0'}),timeout=30) as r:
                bwf=bwf_discover(r.read().decode('utf-8',errors='replace'),y)
            print('BWF events',y,':',len(bwf)); fresh.extend(bwf)
        except Exception as exc:
            print('WARNING: BWF',y,'unavailable or invalid:',exc)
    events=merge(manual,old['events'],fresh)
    print('Manual:',len(manual),'Published:',len(events))
    if events!=old['events']:
        output={'version':1,'updated':datetime.now(timezone.utc).date().isoformat(),'events':events}
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n'); tmp.replace(path)
        print('Calendar updated')
    else: print('No changes needed')

def self_test():
    from copy import deepcopy
    def event(name, source, start='2028-08-15', end='2028-08-20', location='Singapore'):
        return dict(id=source+'-'+norm(name), sport='badminton', name=name,
                    source=source, start=start, end=end, location=location,
                    priority=3 if source=='manual' else 2)
    for manual_name, official_name, location in (
        ('Singapore Open','Singapore Badminton Open 2028','Singapore'),
        ('Australian Open','Australian Badminton Open 2028','Sydney'),
        ('Japan Masters','Kumamoto Masters Japan 2028','Kumamoto'),
    ):
        manual=event(manual_name,'manual',location=location)
        official=event(official_name,'bwf',location=location)
        m=[deepcopy(manual)]
        assert badminton_match(manual,official)
        assert merge(m,[official],[])==[manual]
        assert merge(m,[],[official])==[manual]
        assert merge(m,[official],[official])==[manual]
        different_date={**official,'start':'2028-08-16'}
        assert not badminton_match(manual,different_date)
        assert not badminton_match(manual,{**official,'location':'Different city'})
        assert not badminton_match(manual,{**official,'sport':'chess'})
    assert not badminton_match(event('Thailand Open','manual'),event('Thailand Masters','bwf'))
    print('Calendar alias self-tests passed.')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true')
    if parser.parse_args().self_test: self_test()
    else: main()

