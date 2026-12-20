"""Public schema 1 coherence checks shared by writer and standalone public mirror."""
from pathlib import Path
import boundary,reported,events,projection
from feed_checks import require,instant,day,read,link,label,wire
SCHEDULE=read(Path(__file__).with_name('schedule_2026-12-19.json'))

def verify_set(d,now):
    import run
    today=now.date()
    run.validate(d,today)
    boundary.audit(d)
    f,h,c=d['fred'],d['sports_health'],d['calendar']
    require(c['updated']==f['calendar_updated'] and day(c['updated'])<=today,'calendar clock')
    for key in ('calendar','chess','badminton_rankings','badminton_recent','fred','sports_health'):
        v=d[key]['version' if key in ('calendar','chess') else 'schema']
        require(type(v) is int and v==1,'version')
    require(len(wire(c))<512000 and f['events']==events.selected(c['events'],today,SCHEDULE),
            'event selection mismatch')
    require(f['chess']==projection.chess_compact(d['chess'],today) and
            h['held_tables']==len(d['chess'].get('retained',[])),'standings mismatch')
    for t in d['chess']['tournaments']+d['chess'].get('retained',[]):
        if t.get('broadcast_id'):require(instant(t['fetched_at'])<=now,'future standings')
    require(h['feed_events']=={s:sum(r['sport']==s for r in f['events']) for s in ('badminton','chess')}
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
