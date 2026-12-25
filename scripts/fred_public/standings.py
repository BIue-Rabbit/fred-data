"""Fred: verified published broadcast standings plus explicitly dated reported finals."""

import math
import re
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

from http.client import HTTPException
from urllib.error import HTTPError

from feed_checks import require, label, day, instant
import sys
sys.path.append(str(Path(__file__).resolve().parents[1]))
from chess_focus import priority as device_priority, standings_key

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

def priority(name):
    # The additional invitationals retain their real names. Older clients
    # can use their calendar dates but filter their tables by name.
    t=words(name)
    if re.search(r'\b(junior|youth|cadet|amateur|senior|challengers|qualif\w*|u\d{1,2}|under \d+|o1[0-9])\b',t):
        return 0
    if re.search(r'\b(gashimov memorial|tata steel chess india|speed chess championship finals|prague chess festival masters|super rapid blitz (poland|croatia)|super chess classic romania)\b',t):
        return 2
    return device_priority(name)

def format_supported(t):
    fmt=t.get('info',{}).get('format','')
    return (not t.get('teamTable') and isinstance(fmt,str) and not re.search(
        r'\b(knock ?out|elimination|ko|cup|team|play ?offs?|armageddon)\b',words(fmt))
        and (not fmt or bool(re.search(r'\b(swiss|round robin|match)\b',words(fmt)))))

def board_subset(name):
    return bool(re.search(r'\b(?:(?:boards?|tables?|part)\s*(?:no\.?\s*)?#?\s*\d+|(?:top|featured|selected|first|live)\s*(?:\d+\s*)?boards?\b|(?:boards?|tables?)\s*[a-z]\b)',name,re.I))

def section_format(name):
    # Lichess may put both formats in the brand and repeat one after a bar.
    parts=[words(x) for x in name.split('|')[1:]]
    kinds={x for x in parts if x in ('rapid','blitz')}
    return kinds.pop() if len(kinds)==1 else None

def display_name(name):
    """Keep rapid/blitz and Open/Women distinct, including names with intervening words."""
    t=words(name)
    if re.search(r'\b(junior|youth|cadet|amateur|senior|challengers|qualifiers?|u\d{1,2}|under \d+)\b',t):
        return name
    # Keep the source identity and section while using the consumer's title vocabulary.
    for pattern,title in ((r"^fide women(?: s|s)? grand prix\b","FIDE Grand Prix Women"),
                          (r"^(?:fide )?women(?: s|s)? world chess championship\b","World Chess Championship Women"),
                          (r"^fide women(?: s|s)? candidates(?: tournament)?\b","FIDE Candidates Women")):
        m=re.match(pattern,t)
        if m:return title+t[m.end():].title()
    tokens=set(t.split())
    if ('world' not in tokens or not ({'fide','championship','championships'} & tokens)
        or tokens.intersection({'team','teams','cup','school','schools','youth','seniors','junior','juniors','amateurs','cadets'})):
        return name
    formats=tokens & {'rapid','blitz'}
    if len(formats)==2 and section_format(name):
        formats={section_format(name)}
    if len(formats)!=1:
        return name
    kind=next(iter(formats)).title()
    section=' Women' if ('women' in tokens or 'womens' in tokens) else ' Open' if 'open' in tokens else ''
    # Keep the original in source_name so the displayed abbreviation does not
    # become a new source identity. Never infer Open where it is not stated.
    years=re.findall(r'\b20\d{2}\b',t)
    stage=re.search(r'\bstage (\d+)\b',t)
    return ('FIDE World '+kind+section+(' '+years[0] if years else '')+
            (' Stage '+stage[1] if stage else ''))

def same_section(a,b):
    """One broadcast under two titles. A changed section, format, stage or year is a different event."""
    def marks(name):
        t=words(name).replace('womens','women').replace('women s','women')
        return ({w for w in t.split() if w in ('open','women','rapid','blitz','classical','bullet','freestyle')},
                re.findall(r'\b(?:stage|group|part|boards?|section) \w+',t),re.findall(r'\b20\d\d\b',t))
    x,y=words(a).split(),words(b).split()
    return marks(a)==marks(b) and any(len(w)>=4 and not w.isdigit() for w in set(x)&set(y))

def is_official_final(e):
    return (words(e.get('source_name',e['name'])) in FINAL_ALIASES
            and e['start'][:4]=='2026' and e['end'][:4]=='2026'
            and e['start']<='2026-12-12' and e['end']>='2026-11-22')

def eligible(raw,name):
    t=set(words(raw).split())
    if t & {'junior','juniors','seniors','amateurs','cadets','team','teams','school','schools','olympiad'}:
        return False  # no team table in the .25 player schema
    if 'world' in t and t.intersection({'rapid','blitz'}) and t.intersection({'cup','schools','champions','amateur','masters'}):
        return False
    if board_subset(raw):return False
    if t & {'ko','knockout','knockouts','elimination','armageddon','playoff','playoffs','semifinal',
            'quarterfinal','arena','freestyle','chess960','bullet','qualifying','qualifications'}:return False
    if re.search(r'\b(knock out|play offs?|tie breaks?|tiebreaks?|world cup|speed chess|semi final|quarter final|group [a-z]|u\d{1,2}|o1[0-9])\b',words(raw)):return False
    if 'stage' in t and not re.search(r'\bstage 1\b',words(raw)):return False
    if t.intersection({'final','finals'}) and 'match' not in t:return False
    if {'rapid','blitz'}<=t and not section_format(raw):
        return False  # never assign a four-section umbrella to an individual standings list
    if {'open','women'}<=t or {'open','womens'}<=t:
        return False
    return bool(priority(name)) and len(name.encode())<=90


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
    found={}; conflicts=set()
    for entry in [e for g in groups for e in g]:
        if not isinstance(entry,dict) or not isinstance(entry.get('tour'),dict):continue
        tour=entry['tour']; raw=tour.get('name'); bid=tour.get('id'); dates=tour.get('dates')
        if not isinstance(raw,str) or not isinstance(bid,str) or not BID.fullmatch(bid) or tour.get('teamTable'):continue
        if len(raw.encode())>180 or not raw.isprintable():continue
        name=display_name(raw)
        if str(tour.get('status','')).strip().casefold() in ('postponed','cancelled','canceled','suspended','withdrawn','revoked'):continue
        if not eligible(raw,name) or not isinstance(dates,list) or not dates:continue
        if not format_supported(tour) or len(name.encode())>90:continue
        from discovery import civil_dates
        try:ds=civil_dates(tour)
        except (ValueError,TypeError,KeyError,OverflowError,OSError):continue
        e={'id':'lichess-'+bid,'name':name,'source_name':raw,'start':ds[0].isoformat(),
           'end':ds[-1].isoformat(),'priority':priority(name),'broadcast_id':bid}
        if not 2024<=ds[0].year<=ds[-1].year<=2099: continue
        e['first_ms']=min(dates)
        rnd=entry.get('round')
        fmt=tour.get('info',{}).get('format','')
        expected=re.search(r'\b(\d+) player (?:double )?round robin\b',words(fmt))
        if expected:e['roster']=int(expected[1])
        if isinstance(rnd,dict) and isinstance(rnd.get('name'),str) and re.fullmatch(r'Round [1-9][0-9]{0,2} complete',rnd['name']):
            e['round']=rnd['name'].strip()[:50]
        if bid in found and e!=found[bid]: conflicts.add(bid)
        found.setdefault(bid,e)
    if conflicts: raise ValueError('conflicting broadcast identity')
    found={k:v for k,v in found.items() if in_window(v,today)}
    return found

def retained(old,today):
    records={}
    final_available=date.fromisoformat(OFFICIAL_FINAL['fetched_at'])<=today<=date.fromisoformat(OFFICIAL_FINAL['end'])+timedelta(days=30)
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

def checked(rows):
    data=compact(rows)
    require(data['standings_available'],'no ranked rows')
    require(len(data['standings'])==min(20,sum(bool(p.get('played')) for p in rows)),'incomplete projection')
    # Preserve published ties, including non-alphabetical order. Reject a missing leader.
    require(data['standings'][0]['rank']==1,'partial standings')
    seen=set()
    for p in rows:
        if not p.get('played'):continue
        name=label(p['name'],60)
        require(name==p['name'],'noncanonical player name')
        key=(words(name) or name.casefold(),str(p.get('fed','')))
        require(key not in seen and p['rank']<=len(rows) and p['rank']<=999 and
                0<p['played']<=999 and 0<=p['score']<=999 and p['score']*2==int(p['score']*2),
                'ambiguous or unsupported standing')
        seen.add(key)
    ordered=sorted((r for r in rows if r.get('played')),key=lambda r:r['rank'])
    for position,p in enumerate(ordered,1):
        if position>1:
            prev=ordered[position-2]
            require(p['rank']!=prev['rank'] or p['score']==prev['score'],'inconsistent tie')
        require(p['rank']<=position,'missing higher ranks')
    data['standings']=[{k:p[k] for k in ('name','rank','score','played')} for p in data['standings']]
    data.pop('players')
    return data

def update(events,old,listing,now,fetch_players,pause=lambda _:None,report=lambda *_:None):
    today=now.date(); stamp=now.isoformat(timespec='seconds')
    records=retained(old,today)
    # A quiet off-season must not destroy the last dated observation.
    for r in old:
        if r.get('standings') and priority(r['name']) and (today-day(r['end'])).days>30:
            records.setdefault(r['id'],dict(r,status='stale'))
    found=discover(listing,today) if listing else {}
    stopped={'postponed','cancelled','canceled','suspended','withdrawn','revoked'}
    blocked={e.get('broadcast_id') for e in events if str(e.get('status','')).casefold() in stopped}
    if listing:blocked.update(listing.get('blocked',()))
    # A cached calendar key alone cannot attest current format, withdrawal
    # or field completeness after a provider disappears or changes sections.
    def order(e):
        phase,_,when,key=standings_key(e,today)
        return phase,e['priority'],when,key
    candidates=sorted(found.values(),key=order)
    count=0; accepted=set()
    for e in candidates:
        if OFFICIAL_FINAL['id'] in records and is_official_final(e):continue
        if count>=6:break
        bid=e['broadcast_id']; prev=records.get(e['id'],{})
        if any(x.get('id')=='world-rapid-blitz-2026' and str(x.get('status','')).casefold() in
               ('cancelled','canceled','postponed','suspended') for x in events) and e['start'][:4]=='2026' and (
               'world rapid' in words(e['name']) or 'world blitz' in words(e['name'])):continue
        if bid in blocked or day(e['start'])>today or e.get('first_ms',0)>now.timestamp()*1000:continue
        # A first post-event list can be incomplete. Never infer finality from a fetch date.
        if prev.get('status')=='final':continue
        count+=1
        try:
            label(e['name'],90)
            if prev:
                # The source may retitle its event or add a round day. Same ID and section, nearly the same dates.
                require(same_section(prev['name'],e['name']) and prev['start']==e['start'] and
                        abs((day(prev['end'])-day(e['end'])).days)<=7,'identity conflict')
                e=dict(e,name=prev['name'])
                require(instant(prev['fetched_at'])<=now,'older fetch')
            raw=fetch_players(bid)
            require(all(isinstance(x,dict) and type(x.get('played')) is int and x['played']>0 for x in raw),
                    'unplayed or missing rows')
            require(len(raw)==e.get('roster',len(raw)),'roster mismatch')
            if 'round' in e and any(x['played']<int(e['round'].split()[1]) for x in raw):
                # Byes and delayed updates make a round label ambiguous.
                e=dict(e)
                del e['round']
            data=checked(raw)
            if prev:
                before=prev['standings']
                if len(before)<20:
                    require({p['name'] for p in before}<={p['name'] for p in data['standings']},'lost player')
                require(len(data['standings'])>=len(before) and data['player_count']>=prev.get('player_count',0),'truncated')
                old_by_name={p['name']:p for p in before}
                for p in data['standings']:
                    last=old_by_name.get(p['name'])
                    if last:
                        require(p['played']>=last['played'] and p['score']>=last['score'] and
                                (p['played']!=last['played'] or p['score']==last['score']),'regression or correction')
                require(instant(prev['fetched_at'])<now or before==data['standings'],'same fetch conflict')
            records[e['id']]={**{k:e[k] for k in ('id','name','start','end','priority','source_name','round') if k in e},
                'broadcast_id':bid,'source_url':f'{BASE}/broadcast/{bid}/players','fetched_at':stamp,'status':'available',**data}
            # Within six hours the same publication needs no duplicate commit.
            if prev and prev.get('status')=='available' and now-instant(prev['fetched_at'])<timedelta(hours=6):
                if dict(records[e['id']],fetched_at=prev['fetched_at'])==prev:
                    records[e['id']]=prev
            accepted.add(e['id'])
        except (ValueError,TypeError,KeyError,OSError,OverflowError,HTTPException,RecursionError) as err:
            # Report only fixed categories, never external error text or names.
            why='provider failure' if isinstance(err,(HTTPException,OSError)) else 'invalid or incomplete rows'
            if str(err) in ('regression or correction','lost player','truncated','identity conflict','roster mismatch',
                            'unplayed or missing rows','same fetch conflict'):why=str(err)
            report('Held broadcast',bid,why)
            if isinstance(err,HTTPError) and err.code in (401,403,429):break
        pause(1)
    ranked=[]
    for r in records.values():
        if not r.get('standings_available') or not r.get('standings') or day(r['start'])>today:continue
        if r['id'] not in accepted and (r.get('status')!='final' or (today-day(r['end'])).days>30):
            r=dict(r,status='stale')
        ranked.append(r)
    if accepted:
        ranked=[r for r in ranked if (today-day(r['end'])).days<=30]
    # Keep normal tournament order on total outage, including for cold starts.
    ranked.sort(key=lambda r:(bool(accepted) and r.get('status')=='stale',order(r)))
    report('Chess accepted / official finals / stale',len(accepted),
           sum(r.get('status')=='final' for r in ranked),sum(r.get('status')=='stale' for r in ranked))
    # A stale row blocks the whole warm cache on .25. Keep it in the local
    # state but put only the fresh cohort on the public wire when available.
    return {'version':1,'tournaments':ranked[:5]},count


