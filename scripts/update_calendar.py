"""Fred calendar builder. Manual dates take precedence over broadcast dates."""
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://lichess.org/api/broadcast/top'
MAJOR = ('world chess championship','world rapid','world blitz','world rapid & blitz','candidates','world cup','grand swiss','tata steel','norway chess','grand chess tour','sinquefield','superbet','chess olympiad','total chess','london chess classic','freestyle chess world')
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
    if not isinstance(data, dict) or not all(isinstance(data.get(k),list) for k in ('active','upcoming')):
        raise ValueError('Unexpected Lichess response structure')
    events=[]
    for item in data['active'] + data['upcoming']:
        tour=item.get('tour',{})
        name=tour.get('name',''); low=name.lower()
        if not any(x in low for x in MAJOR) or any(x in low for x in EXCLUDE): continue
        dates=tour.get('dates',[])
        if not dates or not tour.get('id'): continue
        try:
            ds=sorted(datetime.fromtimestamp(int(x)/1000,timezone.utc).date().isoformat() for x in dates)
        except (ValueError,TypeError,OverflowError,OSError): continue
        events.append(dict(id='lichess-'+tour['id'],sport='chess',name=name,start=ds[0],end=ds[-1],priority=2,source='lichess',source_url=URL,broadcast_id=tour['id']))
    return events

def merge(manual, previous, fresh):
    result=[dict(e) for e in manual]
    for e in [x for x in previous if x.get('source')=='lichess'] + fresh:
        same=next((x for x in result if x['id']==e['id'] or (x['sport']==e['sport'] and norm(x['name'])==norm(e['name']) and x['start'][:4]==e['start'][:4])),None)
        if same is None: result.append(dict(e))
        elif same.get('source')=='lichess': same.update(e)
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
    events=merge(manual,old['events'],fresh)
    print('Manual:',len(manual),'Published:',len(events))
    if events!=old['events']:
        output={'version':1,'updated':datetime.now(timezone.utc).date().isoformat(),'events':events}
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n'); tmp.replace(path)
        print('Calendar updated')
    else: print('No changes needed')

if __name__=='__main__': main()
