"""Local, one-way Sports Feed adapter. No network, private inputs or publication."""
from datetime import datetime, date, timezone, timedelta
import json
import re

HOLD = dict(status='research_validated_runtime_pending_live_data', rankings=[], predictions=[],
            source='FRS research; no live rankings published')
DISC = 'MS WS MD WD XD'
TABLE = 'id name priority start end fetched_at round source_url status standings_available standings'
EVENT = 'reinstated_revision id sport start end level priority name source_url location status provisional source_published'
# Closed nested field sets for managed-v1 only. The producer's domain validation is still required.
FIELDS = {
    'calendar': 'version updated calendar_revision events',
    'calendar.events': EVENT+' source disciplines broadcast_id',
    'chess': 'version tournaments retained',
    'table': TABLE+' players player_count broadcast_id source_name source_kind',
    'table.players': 'name',
    'standing': 'name played rank score',
    'badminton_recent': 'schema matches',
    'badminton_recent.matches': 'date discipline id p1 p2 round s1 s2 source source_url tournament scoring',
    'badminton_rankings': 'schema kind date lists',
    'badminton_rankings.lists': DISC,
    'ranking': 'sources rows',
    'ranking.rows': 'country move name points rank',
    'fred': 'schema calendar_revision calendar_updated events chess badminton news credits frs tournament_predictions',
    'fred.chess': TABLE,
    'fred.events': EVENT,
    'fred.frs': 'status rankings predictions source',
    'fred.badminton': 'matches source status',
    'fred.news': 'items status prediction_adjustments_enabled',
    'fred.news.items': 'id title published date_precision source url kind excerpt review_candidate date_basis source_published',
    'fred.credits': 'changes licence source url',
    'sports_health': 'schema checks issues ranking_issue final_dates feed_events held_tables news',
    'sports_health.checks': 'badminton chess rankings',
    'check': 'attempt success first_page_only partial_boards',
    'sports_health.feed_events': 'badminton chess',
    'sports_health.final_dates': DISC,
}
ORDER = ('calendar','chess','badminton_recent','badminton_rankings','fred','sports_health')
OUTPUTS = set(ORDER)
ALIASES = {'chess.tournaments':'table','chess.retained':'table',
           'table.standings':'standing','fred.chess.standings':'standing',
           **{'badminton_rankings.lists.'+k:'ranking' for k in DISC.split()},
           **{'sports_health.checks.'+k:'check' for k in ('chess','badminton','rankings')}}
ARRAYS = set(('calendar.events chess.tournaments chess.retained table.players table.standings '
              'calendar.events.disciplines ranking.sources ranking.rows badminton_recent.matches '
              'fred.events fred.chess fred.chess.standings fred.badminton.matches fred.credits '
              'fred.news.items fred.frs.rankings fred.frs.predictions fred.tournament_predictions '
              'sports_health.issues').split())

def need(test):
    if not test:
        raise ValueError('sports boundary held')

def fields(path, obj):
    path = ALIASES.get(path, path)
    if path not in FIELDS:
        need(type(obj) in (str,int,float,bool,type(None)))
        return
    need(type(obj) is dict and set(obj) <= set(FIELDS[path].split()))
    for key, value in obj.items():
        name = path+'.'+key
        if name in ARRAYS:
            need(type(value) is list)
            for item in value:
                fields(name,item)
        else:
            fields(name,value)

def revision(n):
    need(type(n) is int and 1<=n<=4294967295)
    return n

def calendar_check(cal,feed):
    n=revision(cal['calendar_revision'])
    need(revision(feed['calendar_revision'])==n and cal['updated']==feed['calendar_updated'])
    full=distinct(cal['events'])
    compact=distinct(feed['events'])
    need(len(compact)<=40 and len({(e['sport'],e['name'],e['start']) for e in compact.values()})==len(compact))
    for row in list(full.values())+list(compact.values()):
        if 'reinstated_revision' in row:
            need(revision(row['reinstated_revision'])<=n and
                 str(row.get('status','scheduled')).strip().lower() in
                 ('scheduled','active','confirmed','rescheduled','finished'))
    for k,row in compact.items():
        src=full.get(k)
        if src is None and k in ('world-rapid-2026','world-blitz-2026'):
            src=full.get('world-rapid-blitz-2026')
        need(src and src['sport']==row['sport'] and
             src.get('reinstated_revision')==row.get('reinstated_revision'))
    return n

def audit(data):
    """Call after run.validate and before stage. Reject drift without logging input."""
    need(set(data)==OUTPUTS)
    calendar_check(data['calendar'],data['fred'])
    for k in data:
        fields(k,data[k])
    f = data['fred']
    need(type(f['schema']) is int and f['schema']==1 and f['frs']==HOLD
         and f['tournament_predictions']==[] and f['news']['prediction_adjustments_enabled'] is False
         and f['badminton']==dict(status='not_published',matches=[],source='See badminton_recent.json'))

def utc(t):
    t = datetime.fromisoformat(t) if isinstance(t,str) else t
    need(t.utcoffset() is not None)
    return t.astimezone(timezone.utc)

def civil(s):
    d = date.fromisoformat(s)
    need(d.isoformat()==s)
    return d

def distinct(rows):
    index = {}
    for e in rows:
        key = e['id']
        need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}',key) and key not in index)
        index[key] = e
    return index

def advisory(data, now, *, trusted, high_water, last_success):
    """Ephemeral FRS input. Use a single checked revision. Recompute on every use.
    high_water is the last trusted read time and last_success the last admitted season poll.
    Return no document on a hold. Never fall back to an old mirror.
    """
    try:
        audit(data)
        f,cal,h = (data[k] for k in ('fred','calendar','sports_health'))
        now = utc(now)
        need(trusted is True and utc(high_water)<=now)
        need(type(h['schema']) is int and h['schema']==1 and type(cal['version']) is int and cal['version']==1)
        need(cal['updated']==f['calendar_updated'] and civil(cal['updated'])<=now.date())
        check = h['checks']['badminton']
        stamp = utc(check['success'])
        need(utc(last_success)<=stamp==utc(check['attempt'])<=now and now-stamp<timedelta(days=1))
        need(set(h['issues']) <= {'rankings','chess'})
        index = distinct(cal['events'])
        selected = distinct(f['events'])
        rows = []
        for e in selected.values():
            if e['sport']!='badminton':continue
            if e.get('status') in ('withdrawn','cancelled','canceled','revoked','suspended','postponed','disputed'):
                src=index[e['id']]
                need(all(e[k]==src[k] for k in ('sport','start','end','name')) and
                     str(src.get('status','')).strip().casefold()==e['status'])
                continue
            rows.append(e)
        need(0<len(rows)<=4 and type(h['feed_events']['badminton']) is int
             and h['feed_events']['badminton']==len(rows))
        events = []
        for e in rows:
            src = index[e['id']]
            need(all(src[k]==e[k] for k in ('sport','start','end')))
            if any(r.get('provisional',False) is not False or r.get('status','scheduled')!='scheduled'
                   for r in (src,e)):
                continue
            need(civil(e['start'])<=civil(e['end']))
            if civil(e['end']) >= now.date():
                events.append({k:e[k] for k in ('id','sport','start','end')})
        need(events)
        return dict(schema=1,events=events,frs={**HOLD,'rankings':[],'predictions':[]},tournament_predictions=[])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return None

def unique(items):
    result = dict(items)
    need(len(result)==len(items))
    return result

def load_stage(folder):
    """Read only the managed writer's six fixed paths from a trusted local snapshot."""
    data = {}
    for key in ORDER:
        p = folder/(key+'.json')
        limit = {'calendar':512000,'sports_health':8193}.get(key,64000)
        need(p.is_file() and not p.is_symlink())
        with p.open('rb') as handle:
            raw = handle.read(limit+1)
        need(0<len(raw)<=limit)
        data[key] = json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda _:need(False))
    audit(data)
    return data

def read_advisory(folder, now, *, validate, trusted, high_water, last_success):
    """Read an immutable local revision. validate is the managed run.validate callable."""
    try:
        data = load_stage(folder)
        validate(data,utc(now).date())
        return advisory(data,now,trusted=trusted,high_water=high_water,last_success=last_success)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError,RecursionError):
        return None
