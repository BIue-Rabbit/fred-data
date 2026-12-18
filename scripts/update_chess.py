"""Fred: published broadcast standings, not reconstructed tournament scores."""
import json
import re
import time
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from chess_focus import priority,standings_key

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://lichess.org'
FIELDS = ('name','title','fideId','fed','rank','score','played','rating','ratingsMap','ratingDiffs','performances','tiebreaks')

def get_players(bid):
    url = f'{BASE}/broadcast/{bid}/players'
    req = Request(url, headers={'Accept':'application/json','User-Agent':'FredResults/1.0'})
    with urlopen(req, timeout=30) as response:
        return json.load(response)

def compact(raw):
    if not isinstance(raw, list) or not raw or any(not isinstance(p, dict) or not isinstance(p.get('name'), str) for p in raw):
        raise ValueError('No usable player list')
    ranked = [p for p in raw if isinstance(p.get('rank'), int) and p['rank'] > 0 and isinstance(p.get('score'), (int,float)) and p.get('played',0)>0]
    ranked.sort(key=lambda p:p['rank'])
    return {'player_count':len(raw), 'standings_available':bool(ranked), 'standings':[{k:p[k] for k in FIELDS if k in p} for p in ranked[:20]], 'players':[{k:p[k] for k in ('name','title','fideId','fed','rating','ratingsMap') if k in p} for p in raw[:20]]}

def main():
    now = datetime.now(timezone.utc)
    today = now.date()
    stamp = now.isoformat(timespec='seconds')
    events = json.loads((ROOT/'calendar.json').read_text())['events']
    out = ROOT/'chess.json'
    old = json.loads(out.read_text()).get('tournaments',[]) if out.exists() else []
    records = {r['id']:r for r in old if priority(r['name']) and date.fromisoformat(r['end']) >= today-timedelta(days=30)}
    candidates = [e for e in events if e['sport']=='chess' and priority(e['name']) and date.fromisoformat(e['start'])<=today+timedelta(days=2) and date.fromisoformat(e['end'])>=today-timedelta(days=21)]
    # Recover major recent broadcasts that have already left the upcoming calendar.
    try:
        req=Request(f'{BASE}/api/broadcast/top',headers={'Accept':'application/json','User-Agent':'FredResults/1.1'})
        with urlopen(req,timeout=20) as response: listing=json.load(response)
        past=listing.get('past',[])
        if isinstance(past,dict): past=past.get('currentPageResults',[])
        for entry in listing.get('active',[])+listing.get('upcoming',[])+past:
            t=entry.get('tour',{}); name=t.get('name',''); bid=t.get('id'); dates=t.get('dates',[])
            if not priority(name) or not bid or not dates or t.get('teamTable'): continue
            ds=sorted(datetime.fromtimestamp(x/1000,timezone.utc).date() for x in dates)
            if ds[-1]<today-timedelta(days=21) or ds[0]>today+timedelta(days=2): continue
            if any(e.get('broadcast_id')==bid for e in candidates): continue
            candidates.append({'id':'lichess-'+bid,'name':name,'start':ds[0].isoformat(),'end':ds[-1].isoformat(),'priority':priority(name),'broadcast_id':bid})
    except Exception as e: print('Major broadcast discovery unavailable:',type(e).__name__)
    candidates.sort(key=lambda e:standings_key(e,today))
    count=0
    for e in candidates:
        bid=e.get('broadcast_id','')
        if not isinstance(bid,str) or not re.fullmatch(r'[A-Za-z0-9]{8}',bid):
            print('No linked broadcast:',e['name']); continue
        if count>=6: break
        prev=records.get(e['id'],{})
        if date.fromisoformat(e['end'])<today and prev.get('fetched_at') and datetime.fromisoformat(prev['fetched_at']).date()>date.fromisoformat(e['end']): continue
        count+=1
        try:
            data=compact(get_players(bid))
            if prev.get('standings_available') and not data['standings_available']:
                raise ValueError('Previously available standings missing')
            records[e['id']]={**{k:e[k] for k in ('id','name','start','end','priority')},'broadcast_id':bid,'source_url':f'{BASE}/broadcast/{bid}/players','fetched_at':stamp,'status':'available',**data}
            print(e['name'],':',data['player_count'],'players;',len(data['standings']),'ranked rows')
        except Exception as err:
            print('WARNING:',e['name'],str(err))
            if prev: records[e['id']]={**prev,'status':'stale'}
            if isinstance(err,HTTPError) and err.code==429: break
        time.sleep(1)
    payload={'version':1,'tournaments':sorted(records.values(),key=lambda r:standings_key(r,today))[:5]}
    tmp=out.with_suffix('.tmp'); tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n'); tmp.replace(out)
    print('Chess tournaments stored:',len(records),'Requests:',count)

if __name__=='__main__': main()
