"""Public schema 1 coherence checks shared by writer and standalone public mirror."""
from pathlib import Path
from hashlib import sha256
import json
import boundary,reported,events,projection
from feed_checks import require,instant,day,read,link,label,wire
SCHEDULE=read(Path(__file__).with_name('schedule_2026-12-19.json'))

def verify_set(d,now,*,parent=False):
    import run
    today=now.date()
    run.validate(d,today)
    boundary.audit(d)
    f,h,c=d['fred'],d['sports_health'],d['calendar']
    require(c['updated']==f['calendar_updated'] and day(c['updated'])<=today,'calendar clock')
    for key in ('calendar','chess','badminton_rankings','badminton_recent','fred','sports_health'):
        v=d[key]['version' if key in ('calendar','chess') else 'schema']
        require(type(v) is int and v==1,'version')
    selected=events.selected(c['events'],day(c['updated']) if parent else today,SCHEDULE)
    require(len(wire(c))<512000 and material(f['events'])==material(selected),'event selection mismatch')
    capacity([],f['events'])
    compact=projection.chess_compact(d['chess'],today)
    # A previously admitted schema-1 snapshot can have exactly five compact rows.
    if f['chess']!=compact and all('standings' in t for t in compact) and not any(
            events.status(e) in events.STOP for e in c['events']):
        compact=[dict(t,standings=t['standings'][:5]) for t in compact]
    require(f['chess']==compact and
            h['held_tables']==len(d['chess'].get('retained',[])),'standings mismatch')
    for t in d['chess']['tournaments']+d['chess'].get('retained',[]):
        if t.get('broadcast_id') and t['status']=='available':
            raw=t.get('source_name',t['name'])
            require(run.safe_section(raw) and run.safe_section(t['name']) and
                    all(p['score']<=p['played'] for p in t['standings']),'unsafe live table')
        if t.get('broadcast_id') or t['status'] in run.TABLE_STOPS:
            require(instant(t['fetched_at'])<=now,'future standings')
    require(h['feed_events']=={s:sum(r['sport']==s and events.status(r) not in events.STOP for r in f['events']) for s in ('badminton','chess')}
            and h['ranking_issue']==d['badminton_rankings']['date'],'health mismatch')
    rows=d['badminton_recent']['matches']
    require(h['final_dates']=={s:max(r['date'] for r in rows if r['discipline']==s)
            for s in reported.DISC},'finals mismatch')
    require(len({reported.final(r,today)['id'] for r in rows})==len(rows),'duplicate final')
    require(h['news']==f['news']['status'] and f['credits']==[projection.CREDIT] and
            len(f['news']['items'])<=8,'news mismatch')
    for item in f['news']['items']:
        link(item['url'])
        label(item['title'],190)
        require(day(item['published'][:10])<=today,'future news')
    require(set(h['checks'])<={'chess','badminton','rankings'} and
            set(h['issues'])<={'chess','badminton','rankings','calendar-conflict'},'unknown health signal')
    for key in ('chess','badminton','rankings'):
        row=h['checks'].get(key)
        if row is None:
            require(key in h['issues'],'absent observation')
            continue
        attempt=instant(row['attempt'])
        require(attempt<=now,'future check')
        if 'success' in row:require(instant(row['success'])<=attempt,'impossible observation')
        if key not in h['issues']:require(row['attempt']==row.get('success'),'unconfirmed check')

def migration_digest(root):
    """External review pins the legacy files, including absence of optional health."""
    hashes={}
    for name in (*boundary.ORDER,'manual_events'):
        f=root/(name+'.json')
        require(not f.is_symlink(),'indirect input')
        hashes[name]=None if name=='sports_health' and not f.exists() else sha256(f.read_bytes()).hexdigest()
    return sha256(wire(hashes)).hexdigest()

def parent_set(root,now,migration=None):
    if migration is None:
        data=boundary.load_stage(root)
        verify_set(data,now,parent=True)
        return data
    # Deliberately separate bootstrap path. Scheduled jobs never supply this.
    require(migration_digest(root)==migration,'unreviewed migration')
    get=lambda name:read(root/(name+'.json'))
    cal,feed=get('calendar'),get('fred')
    manual=get('manual_events')
    require(all('calendar_revision' not in doc for doc in (cal,feed)) and
            not manual.get('table_notices'),'already versioned or pending controls')
    for doc in (cal,feed,manual):
        boundary.distinct(doc['events'])
        require(all(events.status(e) in events.LIVE and 'reinstated_revision' not in e
                    and 'reinstate_after' not in e for e in doc['events']),'review legacy calendar controls')
    require(all('standings' in t and t.get('status') not in events.STOP
                for t in get('chess')['tournaments']+feed['chess']),'review legacy table controls')
    return {'calendar':cal,'fred':feed}

def reviewed_events(parent,manual):
    """Only a manual reschedule explicitly bound to this held parent can restore an ID."""
    old=boundary.distinct(parent['events'])
    events.validate(manual)
    rows=[]
    releases={}
    for row in manual:
        row=dict(row)
        k=row['id']
        before=old.get(k)
        require('reinstated_revision' not in row,'output marker in input')
        if 'reinstate_after' in row:
            after=boundary.revision(row.pop('reinstate_after'))
            require(before and events.status(row)=='rescheduled' and not row.get('provisional')
                    and before['sport']==row['sport'] and after<=parent['calendar_revision'],
                    'invalid reviewed reschedule')
            if after==parent['calendar_revision']:
                require(events.status(before) in events.STOP and
                        link(row['source_url'])==before['source_url'] and
                        row.get('broadcast_id')==before.get('broadcast_id'),'unbound release')
                releases[k]=row
            elif 'reinstated_revision' not in before or before['reinstated_revision']!=after+1:
                continue  # Obsolete authority cannot be used against a later stop.
        if before and events.status(before) in events.STOP and k not in releases and events.status(row) not in events.STOP:
            continue
        rows.append(row)
    return rows,releases

def markers(parent,rows,releases):
    """Rebuild the authority fields solely from the immediate parent and review."""
    old=boundary.distinct(parent['events'])
    current=boundary.distinct(rows)
    for k,before in old.items():
        if events.status(before) in events.STOP or 'reinstated_revision' in before:
            require(k in current,'lost calendar decision')
    result=[]
    for e in rows:
        row=dict(e)
        row.pop('reinstated_revision',None)
        before=old.get(row['id'])
        if before:
            require(row['sport']==before['sport'],'edition sport changed')
            if events.status(row) not in events.STOP:
                if events.status(before) in events.STOP:
                    decision=releases.get(row['id'])
                    require(decision and events.status(row)=='rescheduled' and
                            all(row.get(k)==decision.get(k) for k in
                                ('name','start','end','source_url','broadcast_id','location')),
                            'unreviewed calendar revival')
                    row['reinstated_revision']=boundary.revision(parent['calendar_revision']+1)
                elif 'reinstated_revision' in before:
                    row['reinstated_revision']=before['reinstated_revision']
        result.append(row)
    return result

def material(rows):
    # Object-key order has no meaning. Array order and JSON types do.
    return json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def next_calendar(parent,rows,today,releases):
    prior=parent['calendar']
    rows=markers(prior,rows,releases)
    n=prior.get('calendar_revision',0)
    changed=(not n or material(rows)!=material(prior['events']) or
             material(events.selected(rows,today,SCHEDULE))!=material(parent['fred']['events']))
    return dict(version=1,events=rows,updated=today.isoformat() if changed else prior['updated'],
                calendar_revision=boundary.revision(n+int(changed)))

def capacity(previous,current):
    # .32 counts new controls before removing reinstated IDs.
    for sport in ('badminton','chess'):
        holds={e['id'] for e in previous+current if e['sport']==sport and events.status(e) in events.STOP}
        require(len(holds)<=8,'calendar hold overflow')

def check_forward(parent,docs):
    """For two independently verified snapshots. A hosted reader may skip commits."""
    prior=parent['calendar']
    cal=docs['calendar']
    before=boundary.calendar_check(prior,parent['fred'])
    after=boundary.calendar_check(cal,docs['fred'])
    require(after>=before and cal['updated']>=prior['updated'],'calendar rollback')
    if before==after:
        require(material(prior)==material(cal) and
                material(parent['fred']['events'])==material(docs['fred']['events']),'calendar fork')
        return
    old=boundary.distinct(prior['events'])
    new=boundary.distinct(cal['events'])
    for k,row in old.items():
        if events.status(row) in events.STOP or 'reinstated_revision' in row:
            require(k in new,'missing calendar authority')
    for k,row in new.items():
        prev=old.get(k)
        if prev:require(row['sport']==prev['sport'],'edition sport changed')
        if events.status(row) in events.STOP:continue
        tag=row.get('reinstated_revision',0)
        if prev and events.status(prev) in events.STOP:
            require(tag>before,'unverified reinstatement')
        elif tag!=(prev or {}).get('reinstated_revision',0):
            require(tag>before,'lost or replayed authority')

def check_step(parent,docs,manual,now):
    verify_set(docs,now)
    if 'calendar_revision' in parent['calendar']:check_forward(parent,docs)
    capacity(parent['fred']['events'],docs['fred']['events'])
    _,releases=reviewed_events(parent['calendar'],manual)
    expected=next_calendar(parent,docs['calendar']['events'],now.date(),releases)
    require(material(docs['calendar'])==material(expected),'wrong calendar transition')
