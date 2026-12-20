"""Fred calendar v6 aliases and review rules, projected for schema 1."""
import re
from feed_checks import require, day, label, link
from standings import display_name, priority
def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def badminton_priority(level,default=3):
    """Editorial priority only. Never discard a season row based on its grade."""
    key=norm(level or '')
    if key in {'major','olympics','olympicgames','summerolympics','worldchampionships',
               'bwfworldchampionships','finals','worldtourfinals','bwfworldtourfinals',
               'hsbcbwfworldtourfinals'}:return 1
    match=re.fullmatch(r'(?:(?:hsbc)?bwf(?:world)?tour)?super(1000|750|500|300|100)',key)
    return {'1000':1,'750':2,'500':2,'300':3,'100':3}[match[1]] if match else default


def validate(events):
    ids=set()
    for e in events:
        key=label(e['id'],120)
        require(key==e['id'] and key not in ids,'duplicate calendar ID')
        ids.add(key)
        require(status(e) in STOP|LIVE,'unknown status')
        require(e['sport'] in ('chess','badminton') and type(e['priority']) is int
                and e['priority'] in (1,2,3),'calendar category')
        label(e['name'],100)
        require(day(e['start'])<=day(e['end']),'date order')
    return events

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
    if a.get('location') and b.get('location') and norm(a['location'])!=norm(b['location']): return False
    # A qualifier and its main draw may share a venue and date span.
    if any(re.search(r'\b(qualif\w*|prelim\w*|junior|youth|para|u[0-9]+)\b',r['name'],re.I)
           for r in (a,b)):return x==y
    if min(len(x),len(y))>=8 and (x==y or x.endswith(y) or y.endswith(x)):
        return True
    # Avoid merging different venues or distinct tournaments with similar names.
    loc_a=norm(a.get('location') or '')
    loc_b=norm(b.get('location') or '')
    return bool(loc_a and loc_a==loc_b and BADMINTON_ALIASES.get(x,x)==BADMINTON_ALIASES.get(y,y))

STOP={'cancelled','canceled','postponed','suspended','withdrawn','revoked','disputed'}
LIVE={'scheduled','active','finished','confirmed','rescheduled'}
def status(e):
    return str(e.get('status','scheduled')).strip().casefold()

def equivalent(a,b):
    if a['sport']!=b['sport'] or (a['start'],a['end'])!=(b['start'],b['end']):
        return False
    if a.get('location') and b.get('location') and norm(a['location'])!=norm(b['location']):
        return False
    if a['sport']=='badminton':
        return badminton_match(a,b)
    # Never collapse two broadcast IDs merely because their names coincide.
    if a.get('broadcast_id') and b.get('broadcast_id') and a['broadcast_id']!=b['broadcast_id']:
        return False
    def key(e):
        t=re.sub('20[0-9]{2}', '', norm(e['name']))
        return {'tatasteelchessmasters':'tatasteelmasters','worldrapidandblitz':'worldrapidblitz'}.get(t,t)
    return key(a)==key(b)

def merge(manual, previous, fresh):
    # Manual is an authoritative set. Carry previous non-manual entries, even if a provider is empty.
    # A previous suspension persists until an explicit, reviewed reschedule with dates.
    validate(manual); validate(previous)
    result={x['id']:dict(x) for x in manual}
    for e in previous:
        if e['id'] in result:
            current=result[e['id']]
            require(e['sport']==current['sport'],'manual ID reused across sports')
            if status(current) in STOP:
                # The ID identifies the event even after a display-name change.
                # Preserve the last published name and start for older ID-less caches.
                result[e['id']]=dict(e,status=status(current))
                continue
            if status(e)=='rescheduled' and current.get('status')=='scheduled' and all(
                    e.get(k)==current.get(k) for k in ('start','end','name','source_url')):
                continue  # explicit reviewed confirmation of the moved dates
            if status(e) in STOP|{'rescheduled','finished'} and status(result[e['id']]) not in STOP|{'rescheduled','finished'}:
                result[e['id']]=dict(e)
            elif equivalent(result[e['id']],e) and e.get('broadcast_id'):
                result[e['id']]['broadcast_id']=e['broadcast_id']
        else:
            result[e['id']]=dict(e)
    changes={}
    for e in fresh:
        validate([e])
        k=e['id']
        require(k not in changes or changes[k]==e,'conflicting calendar changes')
        changes[k]=e
    for k,e in sorted(changes.items()):
        s=status(e)
        require(s in LIVE|STOP,'unknown event status')
        old=result.get(k)
        if old:
            require(old['sport']==e['sport'] and old['name']==e['name'],'event ID reused')
            if status(old) in STOP|{'finished'} and s not in STOP|{'rescheduled'}: continue
            if s!='rescheduled':
                require((old['start'],old['end'])==(e['start'],e['end']),'unconfirmed date change')
            if status(old)=='rescheduled' and s=='scheduled' and e.get('status')!='scheduled':continue
            if old.get('source')=='manual' and s not in STOP|{'rescheduled','finished'}: continue
        result[k]=dict(e)
        if old and old.get('broadcast_id') and 'broadcast_id' not in e:
            result[k]['broadcast_id']=old['broadcast_id']
    # Manual rows win the identity. Apply a matching cancellation even when sent via an alias.
    out=[]
    for e in sorted(result.values(),key=lambda x:(x.get('source')!='manual',x['id'])):
        same=next((x for x in out if equivalent(x,e)),None)
        if same is None: out.append(e)
        elif status(e) in STOP:
            same.update(status=status(e),source_url=e['source_url'])
        elif e.get('broadcast_id') and not same.get('broadcast_id'):
            same['broadcast_id']=e['broadcast_id']
    for row in out:
        if row['sport']=='badminton':
            row['priority']=badminton_priority(row.get('level'),row['priority'])
    return validate(sorted(out,key=lambda x:(x['start'],x['priority'],x['id'])))


def selected(events,today,schedule):
    # Apply the verified schedule only to the 2026 Istanbul umbrella. No standings IDs inferred.
    pool=[]
    parent=next((x for x in events if x['id']==schedule['parent']),None)
    split=parent and day(schedule['confirmed_on'])<=today and (
        (parent['start'],parent['end'])==('2026-12-26','2026-12-30') or
        status(parent) in STOP|{'rescheduled','finished'})
    if split and status(parent) in LIVE-{'finished'} and (parent['start'],parent['end'])==('2026-12-26','2026-12-30'):
        for e in schedule['events']:
            if day(e['end'])<today:continue
            if any(row['id']==e['id'] and status(row) in STOP|{'finished'} for row in events): continue
            marker={k:parent[k] for k in ('reinstated_revision',) if k in parent}
            pool.append({**e,**marker,'sport':'chess','source_url':schedule['source_url'],'location':'Istanbul',
                         'priority':1,'source_published':schedule['published']})
    for e in events:
        s=status(e)
        if s not in LIVE or s=='finished' or e.get('provisional') or e['priority']>2 or day(e['end'])<today:continue
        name=e['name']
        if e['sport']=='chess':
            if e.get('source')=='lichess' and re.search(
                    r'\b(qualif\w*|junior|challengers|u[0-9]+|team|teams)\b',name,re.I):continue
            name=display_name(name)
            if split and (e['id']==parent['id'] or
                (e['start'][:4]=='2026' and any(v in name.casefold() for v in ('world rapid','world blitz'))
                 and e['start']<='2026-12-30' and e['end']>='2026-12-26')):
                if e['id']!=parent['id'] or status(parent)!='rescheduled': continue
            # Calendar-only selection. Do not relabel an invitational to bypass .25 standings policy.
            if not priority(name) and e['id'] not in {'fide-tatasteelchessindia2027',
                'super-chess-classic-romania-2027','super-rapid-blitz-poland-2027','super-rapid-blitz-croatia-2027'}: continue
        link(e['source_url'])
        pool.append({**{k:e[k] for k in ('id','sport','start','end','priority','location','level','source_url','reinstated_revision') if k in e},
                     'name':label(name,100)})
    pool.sort(key=lambda e:(e['start'],e['priority'],e['id']))
    out=[]; seen=set()
    for e in pool:
        k=(e['sport'],e['start'],e['end'],e['name'].casefold(),norm(e.get('location') or ''))
        if k in seen:continue
        seen.add(k)
        out.append(e)
    # Ongoing windows still drive device sync. Reserve space for two new
    # starts per sport because the Home view skips past starts.
    keep=set()
    for sport,cap in (('chess',3),('badminton',4)):
        rows=[e for e in out if e['sport']==sport]
        future=[e for e in rows if day(e['start'])>=today]
        ongoing=[e for e in rows if day(e['start'])<today]
        slots=cap-min(len(future),2)
        kept=ongoing[:slots]
        keep.update(e['id'] for e in kept+future[:cap-len(kept)])
    out=[e for e in out if e['id'] in keep]
    # Cancellation records do not take any active display slots. A calendar
    # state is never a timestamped standings decision. Omission emits nothing.
    cancelled={}
    for e in events:
        if status(e) not in STOP or e.get('provisional') or e['priority']>2:continue
        link(e['source_url'])
        if split and e['id']==parent['id']:
            for child in schedule['events']:
                cancelled[child['id']]=dict(child,sport='chess',status=status(e))
        name=display_name(e['name']) if e['sport']=='chess' else e['name']
        cancelled[e['id']]=dict(id=e['id'],sport=e['sport'],name=name,
                                start=e['start'],end=e['end'],status=status(e))
    out.extend(cancelled[k] for k in sorted(cancelled))
    require(len({x['id'] for x in out})==len(out),'duplicate calendar ID')
    return out


# BWF World Tour edition pages and date ranges checked on 20 December 2026.
# Preserve the curated ID and the original source for any unreviewed change.
BWF_CALENDAR = ('https://res.cloudinary.com/badminton/images/v1782784055/wordpress_assets_test/'
                'BWF-World-Tour-Calendar-2027-2028/BWF-World-Tour-Calendar-2027-2028.pdf')
BWF_TOUR = 'https://bwfworldtour.bwfbadminton.com/tournament/'
EDITIONS = {
    'malaysia-open-2027': ('Malaysia Open','Kuala Lumpur','2027-01-21','2027-01-31',
                           '5945/petronas-malaysia-open-2027/'),
    'india-open-2027': ('India Open','Delhi','2027-02-02','2027-02-07',
                        '5947/yonex-india-open-2027/'),
    'all-england-2027': ('All England Open','Birmingham','2027-03-04','2027-03-14',
                         '5966/all-england-open-badminton-championships-2027/'),
    'hong-kong-open-2027': ('Hong Kong Open','Hong Kong','2027-05-18','2027-05-23',
                            '5962/hong-kong-open-2027/'),
}

def edition_source(row):
    binding=EDITIONS.get(row['id'])
    if (binding and row['sport']=='badminton' and row.get('source')=='manual'
            and row.get('source_url')==BWF_CALENDAR and not row.get('provisional')
            and status(row) in ('scheduled','confirmed','active','finished')
            and tuple(row.get(k) for k in ('name','location','start','end'))==binding[:4]):
        return dict(row,source_url=BWF_TOUR+binding[4])
    return row
