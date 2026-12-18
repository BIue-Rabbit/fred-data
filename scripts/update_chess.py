"""Fred: verified published broadcast standings plus explicitly dated reported finals."""
import argparse
import json
import math
import re
import time
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from chess_focus import priority, standings_key

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://lichess.org'
BID = re.compile(r'[A-Za-z0-9]{8}\Z')
FIELDS = ('name','title','fideId','fed','rank','score','played','rating','ratingsMap','ratingDiffs','performances','tiebreaks')
# Dated, official final match facts, not a reconstruction from individual games.
# Expires naturally under the same retention rule as other records.
OFFICIAL_FINAL = {
    'id':'reported-fide-world-2026',
    'name':'World Chess Championship 2026',
    'start':'2026-11-22', 'end':'2026-12-12', 'priority':1,
    'source_url':'https://worldchampionship.fide.com/',
    'source_kind':'official_reported_final', 'fetched_at':'2026-12-19',
    'status':'final', 'player_count':2, 'standings_available':True,
    'standings':[
        {'rank':1,'name':'Javokhir Sindarov','score':7.5,'played':13},
        {'rank':2,'name':'Gukesh D','score':5.5,'played':13},
    ],
    'players':[{'name':'Javokhir Sindarov'},{'name':'Gukesh D'}],
}
FINAL_ALIASES = {'fide world chess championship 2026',
                 'fide world championship 2026',
                 'world chess championship 2026',
                 'salesforce fide world championship match 2026',
                 'salesforce fide world championship 2026',
                 'salesforce fide world chess championship 2026',
                 'fide world championship match 2026'}

def words(name):
    return re.sub(r'[^a-z0-9]+',' ',name.casefold()).strip()

def display_name(name):
    """Keep rapid/blitz and Open/Women distinct, including names with intervening words."""
    t=words(name)
    if re.search(r'\b(junior|youth|cadet|amateur|senior|challengers|qualifiers?|u\d{1,2}|under \d+)\b',t):
        return name
    tokens=set(t.split())
    if 'world' not in tokens or not ({'fide','championship','championships'} & tokens):
        return name
    formats=tokens & {'rapid','blitz'}
    if len(formats)!=1:
        return name
    kind=next(iter(formats)).title()
    section=' Women' if ('women' in tokens or 'womens' in tokens) else ' Open' if 'open' in tokens else ''
    # Keep the original in source_name so the displayed abbreviation does not
    # become a new source identity. Never infer Open where it is not stated.
    years=re.findall(r'\b20\d{2}\b',t)
    return 'FIDE World '+kind+section+(' '+years[0] if years else '')

def is_official_final(e):
    return (words(e.get('source_name',e['name'])) in FINAL_ALIASES
            and e['start'][:4]=='2026' and e['end'][:4]=='2026'
            and e['start']<='2026-12-12' and e['end']>='2026-11-22')

def get_json(url,timeout):
    req=Request(url,headers={'Accept':'application/json','User-Agent':'FredResults/1.2'})
    with urlopen(req,timeout=timeout) as response:
        return json.load(response)

def get_players(bid):
    if not isinstance(bid,str) or not BID.fullmatch(bid): raise ValueError('Invalid broadcast ID')
    return get_json(f'{BASE}/broadcast/{bid}/players',30)

def compact(raw):
    if not isinstance(raw,list) or not raw or any(
        not isinstance(p,dict) or not isinstance(p.get('name'),str) or not p['name'].strip()
        for p in raw):
        raise ValueError('No usable player list')
    ranked=[]; seen=set()
    for p in raw:
        played=p.get('played')
        if played is None or type(played) is int and played==0: continue
        if type(played) is not int or played<0: raise ValueError('Invalid games played')
        rank,score=p.get('rank'),p.get('score')
        if type(rank) is not int or rank<=0 or type(score) not in (int,float) or not math.isfinite(score) or score<0:
            raise ValueError('Invalid published rank/score')
        pid=p.get('fideId')
        ident=('fide',pid) if type(pid) is int and pid>0 else ('name',p['name'].strip().casefold(),str(p.get('fed','')))
        if ident in seen: raise ValueError('Duplicate player in ranked rows')
        seen.add(ident); ranked.append(p)
    ranked.sort(key=lambda p:p['rank'])  # preserve source ranks and ties; never fabricate them
    return {'player_count':len(raw),'standings_available':bool(ranked),
            'standings':[{k:p[k] for k in FIELDS if k in p} for p in ranked[:20]],
            'players':[{k:p[k] for k in ('name','title','fideId','fed','rating','ratingsMap') if k in p} for p in raw[:20]]}

def in_window(e,today,ahead=2,behind=21):
    return (date.fromisoformat(e['start'])<=today+timedelta(days=ahead)
            and date.fromisoformat(e['end'])>=today-timedelta(days=behind))

def discover(listing,today):
    if not isinstance(listing,dict) or not isinstance(listing.get('active'),list): raise ValueError('Invalid listing')
    past=listing.get('past',[])
    if isinstance(past,dict):past=past.get('currentPageResults',[])
    groups=[listing['active'],listing.get('upcoming',[]),past]
    if any(not isinstance(g,list) for g in groups): raise ValueError('Invalid broadcast groups')
    found={}
    for entry in [e for g in groups for e in g]:
        if not isinstance(entry,dict) or not isinstance(entry.get('tour'),dict):continue
        tour=entry['tour']; raw=tour.get('name'); bid=tour.get('id'); dates=tour.get('dates')
        if not isinstance(raw,str) or not isinstance(bid,str) or not BID.fullmatch(bid) or tour.get('teamTable'):continue
        name=display_name(raw)
        if not priority(name) or not isinstance(dates,list) or not dates:continue
        try:
            if any(type(x) not in (int,float) or not math.isfinite(x) for x in dates):continue
            ds=sorted(datetime.fromtimestamp(x/1000,timezone.utc).date() for x in dates)
        except (ValueError,TypeError,OverflowError,OSError):continue
        e={'id':'lichess-'+bid,'name':name,'source_name':raw,'start':ds[0].isoformat(),
           'end':ds[-1].isoformat(),'priority':priority(name),'broadcast_id':bid}
        if in_window(e,today): found.setdefault(bid,e)
    return found

def choose_candidates(events,discovered,today):
    by_id=dict(discovered)
    # A linked ID on a merged MANUAL calendar umbrella can be only one of
    # four sections. Standings must use the actual individual broadcast name.
    for e in events:
        bid=e.get('broadcast_id')
        if (e.get('sport')!='chess' or e.get('source')!='lichess' or not isinstance(bid,str)
            or not BID.fullmatch(bid) or e.get('id')!='lichess-'+bid or bid in by_id):continue
        name=display_name(e['name'])
        if priority(name) and in_window(e,today):
            by_id[bid]={**e,'name':name,'source_name':e['name'],'priority':priority(name)}
    return sorted(by_id.values(),key=lambda e:standings_key(e,today))

def retained(old,today):
    records={}
    final_available=date.fromisoformat(OFFICIAL_FINAL['end'])<=today<=date.fromisoformat(OFFICIAL_FINAL['end'])+timedelta(days=30)
    for r in old:
        if not priority(r['name']) or date.fromisoformat(r['end'])<today-timedelta(days=30):continue
        if final_available and (is_official_final(r) or r['id']==OFFICIAL_FINAL['id']):continue
        bid=r.get('broadcast_id')
        # Migrate old linked calendar aliases onto one canonical broadcast ID.
        if isinstance(bid,str) and BID.fullmatch(bid):
            if r['id']!='lichess-'+bid and not r.get('source_name') and words(r['name'])=='world rapid blitz':continue
            record={**r,'id':'lichess-'+bid}
            prev=records.get(record['id'])
            if prev and (bool(prev.get('standings_available')),prev.get('fetched_at','')) >= (bool(record.get('standings_available')),record.get('fetched_at','')):continue
            records[record['id']]=record
        else:records[r['id']]=r
    if final_available:records[OFFICIAL_FINAL['id']]=OFFICIAL_FINAL
    return records

def update(events,old,listing,now,fetch_players=get_players,pause=time.sleep):
    today=now.date(); stamp=now.isoformat(timespec='seconds')
    records=retained(old,today)
    candidates=choose_candidates(events,discover(listing,today) if listing is not None else {},today)
    count=0
    for e in candidates:
        if OFFICIAL_FINAL['id'] in records and is_official_final(e):continue
        if count>=6:break
        bid=e['broadcast_id']; prev=records.get(e['id'],{})
        # Upcoming calendar already carries dates; don't create empty
        # standings screens or fetch a player list before the event starts.
        if date.fromisoformat(e['start'])>today:continue
        if (date.fromisoformat(e['end'])<today and prev.get('standings_available')
            and prev.get('fetched_at') and datetime.fromisoformat(prev['fetched_at']).date()>date.fromisoformat(e['end'])):continue
        count+=1
        try:
            data=compact(fetch_players(bid))
            if prev.get('standings_available') and not data['standings_available']:
                raise ValueError('Previously available standings missing')
            if not data['standings_available']:
                print(e['name'],': no played standings yet');continue
            records[e['id']]={**{k:e[k] for k in ('id','name','start','end','priority','source_name')},
                'broadcast_id':bid,'source_url':f'{BASE}/broadcast/{bid}/players','fetched_at':stamp,'status':'available',**data}
            print(e['name'],':',data['player_count'],'players;',len(data['standings']),'ranked rows')
        except Exception as err:
            print('WARNING:',e['name'],type(err).__name__)
            if prev:records[e['id']]={**prev,'status':'stale'}
            if isinstance(err,HTTPError) and err.code in (401,403,429):break
        pause(1)
    # Existing device consumes only the highest-priority recent/active entries.
    # Do not publish upcoming or unplayed standings as fake ranks.
    ranked=[r for r in records.values() if r.get('standings_available') and r.get('standings')
            and date.fromisoformat(r['start'])<=today]
    return {'version':1,'tournaments':sorted(ranked,key=lambda r:standings_key(r,today))[:5]},count

def main():
    now=datetime.now(timezone.utc)
    events=json.loads((ROOT/'calendar.json').read_text())['events']
    out=ROOT/'chess.json'
    old=json.loads(out.read_text()).get('tournaments',[]) if out.exists() else []
    try:
        listing=get_json(f'{BASE}/api/broadcast/top',20)
        discover(listing,now.date())  # fail closed on invalid envelope
    except Exception as exc:
        print('Major broadcast discovery unavailable:',type(exc).__name__);listing=None
        if isinstance(exc,HTTPError) and exc.code in (401,403,429):events=[]
    payload,count=update(events,old,listing,now)
    tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n');tmp.replace(out)
    print('Chess tournaments stored:',len(payload['tournaments']),'Requests:',count)

def self_test():
    from unittest.mock import Mock
    def ts(d):return int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp()*1000)
    def event(bid,name,start,end):return {'tour':{'id':bid,'name':name,'dates':[ts(start),ts(end)]}}
    fake_now=datetime(2026,12,27,tzinfo=timezone.utc)
    items=[event('rapidopn','FIDE World Rapid Championship Open 2026','2026-12-26','2026-12-28'),
           event('rapidwom','FIDE World Women’s Rapid Championship 2026','2026-12-26','2026-12-28'),
           event('blitzopn','FIDE World Blitz Championship Open 2026','2026-12-29','2026-12-30'),
           event('blitzwom','FIDE World Women’s Blitz Championship 2026','2026-12-29','2026-12-30'),
           event('worldwcc','FIDE World Chess Championship 2026','2026-11-22','2026-12-12'),
           event('junior01','FIDE World Junior Rapid Championship 2026','2026-12-26','2026-12-28')]
    listing={'active':items[:2]+items[5:],'upcoming':items[2:4],'past':{'currentPageResults':items[4:5]}}
    calendar=[{'id':'world-rapid-blitz-2026','source':'manual','name':'World Rapid & Blitz','sport':'chess','start':'2026-12-26','end':'2026-12-30','broadcast_id':'rapidopn'}]
    raw=[{'name':'Fixture A','rank':1,'score':1.5,'played':2,'fideId':1},{'name':'Fixture B','rank':2,'score':.5,'played':2,'fideId':2}]
    f=Mock(return_value=raw)
    payload,n=update(calendar,[],listing,fake_now,f,lambda _:None)
    assert n==2 and f.call_count==2
    assert {r['id'] for r in payload['tournaments']}=={'lichess-rapidopn','lichess-rapidwom',OFFICIAL_FINAL['id']}
    names=[r['name'] for r in payload['tournaments']]
    assert 'FIDE World Rapid Women 2026' in names and 'FIDE World Rapid Open 2026' in names
    # Failure retains actual prior rows; no linked calendar umbrella fetch.
    f=Mock(side_effect=OSError('fixture'))
    failed,_=update(calendar,payload['tournaments'],listing,fake_now,f,lambda _:None)
    assert [r['status'] for r in failed['tournaments'] if r['id'].startswith('lichess-')]==['stale','stale']
    f=Mock(return_value=raw)
    p,n=update(calendar,[],None,fake_now,f,lambda _:None)
    assert n==0 and f.call_count==0 and len(p['tournaments'])==1
    assert compact([{'name':'Unplayed','rank':1,'score':0,'played':None}])['standings']==[]
    for bad in ([{**raw[0],'score':float('nan')}],[{**raw[0],'rank':True}],[raw[0],raw[0]]):
        try:compact(bad)
        except ValueError:pass
        else:raise AssertionError('Malformed ranked rows accepted')
    assert compact([{**raw[0],'rank':1},{**raw[1],'rank':1}])['standings'][1]['rank']==1
    # Verified final expires without a new official report; no stale claim.
    assert OFFICIAL_FINAL['id'] in retained([],date(2026,12,18))
    assert OFFICIAL_FINAL['id'] not in retained([],date(2027,1,13))
    print('Chess updater fixtures passed: source identity, 4 distinct sections, recent official final, no invented rows, failure retention, rank/score validation and expiry.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--self-test',action='store_true')
    if parser.parse_args().self_test:self_test()
    else:main()
