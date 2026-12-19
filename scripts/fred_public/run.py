"""Single writer for the six public outputs. Preview is the default. No publication code here."""
import argparse
import os
import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
from http.client import HTTPException
from feed_checks import require, read, day, instant, label, link, wire, size
from transport import Public, LIST
import badmintok as bm
import events
import standings as pro
import reported
from projection import build, tables, HOLD

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=('calendar','chess','badminton_recent','badminton_rankings','fred','sports_health')
FAULT=(OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError,HTTPException,RecursionError)


def valid_tables(doc,today):
    require(doc['version']==1,'chess envelope')
    rows=doc['tournaments']+doc.get('retained',[])
    require(len(rows)<=5 and len({t['id'] for t in rows})==len(rows),'standing keys')
    for t in rows:
        require(day(t['start'])<=today and day(t['start'])<=day(t['end']) and
                day(t['fetched_at'][:10])<=today and t['standings_available'] is True,'table date')
        if t['id']==pro.OFFICIAL_FINAL['id']:
            require(dict(t,status='final')==pro.OFFICIAL_FINAL,'changed seed')
        else:
            bid=t['broadcast_id']
            require(pro.BID.fullmatch(bid) and t['id']=='lichess-'+bid and
                    t['source_url']==pro.BASE+'/broadcast/'+bid+'/players' and
                    t['status'] in ('available','stale'),'untrusted standing')
            label(t['name'],90)
            instant(t['fetched_at'])
        pro.checked(t['standings'])
    return rows


def validate(d,today):
    require(tuple(d)==OUT,'output set')
    valid_tables(d['chess'],today)
    events.validate(d['calendar']['events'])
    reported.rankings(d['badminton_rankings'],today)
    recent=d['badminton_recent']
    require(recent['schema']==1 and 5<=len(recent['matches'])<=24 and
            {m['discipline'] for m in recent['matches']}==set(reported.DISC),'finals coverage')
    for r in recent['matches']:reported.final(r,today)
    f=d['fred']
    require(f['schema']==1 and f['frs']==HOLD and not f['tournament_predictions'] and
            not f['badminton']['matches'] and f['badminton']['status']=='not_published','public boundary')
    require([x['id'] for x in f['chess']]==[t['id'] for t in d['chess']['tournaments'][:3]],'chess drift')
    for key in ('fred','chess','badminton_recent','badminton_rankings'):size(d[key],63999)
    size(recent,7000)
    size(d['sports_health'],8192)


def chess_dates(listing,today):
    rows=[]
    for group in ('active','upcoming'):
        for entry in listing.get(group,[]):
            t=entry.get('tour',{})
            bid=t.get('id'); raw=t.get('name','')
            if not isinstance(bid,str) or not pro.BID.fullmatch(bid) or not isinstance(raw,str):continue
            name=pro.display_name(raw)
            if pro.board_subset(raw):continue
            if not pro.priority(name) or not t.get('dates'):continue
            dates=sorted(datetime.fromtimestamp(v/1000,timezone.utc).date() for v in t['dates'])
            if dates[-1]<today or dates[0]>today+timedelta(days=400):continue
            state=str(t.get('status','scheduled')).lower()
            if state not in events.STOP|events.LIVE:continue
            e=dict(id='lichess-'+bid,source='lichess',broadcast_id=bid,source_url=LIST,
                   sport='chess',priority=pro.priority(name),name=label(raw,100),
                   start=dates[0].isoformat(),end=dates[-1].isoformat())
            if state in events.STOP|{'rescheduled','finished'}:e['status']=state
            rows.append(e)
    return rows


def reconcile(manual,existing,new,issues):
    # Reject conflicting IDs without discarding independent events. Multiple
    # unequal rows for one ID in one poll cannot establish a correction.
    by_id={}
    for e in new:by_id.setdefault(e['id'],[]).append(e)
    filtered=[]
    for k,rows in by_id.items():
        if any(x!=rows[0] for x in rows):
            issues.add('calendar-conflict')
            continue
        row=rows[0]
        old=next((x for x in existing if x['id']==k),None)
        if old and (old['name']!=row['name'] or
                    (old['start'],old['end'])!=(row['start'],row['end']) and
                    events.status(row)!='rescheduled'):
            issues.add('calendar-conflict')
            continue
        if row.get('source')=='badmintok' and any(
                x['sport']=='badminton' and x['id']!=k and
                events.badminton_match(dict(x,location=''),dict(row,location='')) for x in existing):
            continue
        filtered.append(row)
    return events.merge(manual,existing,filtered)


def cycle(root,now,source,force=False,report=lambda *args:None):
    now=now.astimezone(timezone.utc).replace(microsecond=0)
    today=now.date()
    def load(key):return read(root/(key+'.json'))
    cal=load('calendar')
    old=load('chess')
    manual=load('manual_events')['events']
    feed=load('fred')
    require(feed['schema']==1 and cal['version']==1 and day(cal['updated'])<=today and
            not feed['badminton'].get('matches'),'unexpected previous data')
    dates=events.merge(manual,cal['events'],[])
    previous=valid_tables(old,today)
    require(all(t['id']==pro.OFFICIAL_FINAL['id'] or instant(t['fetched_at'])<=now for t in previous),'future table')
    ranks=reported.rankings(load('badminton_rankings'),today)
    recent=load('badminton_recent')
    health=load('sports_health') if (root/'sports_health.json').exists() else {}
    checks=health.get('checks',{})
    issues=set(health.get('issues',[]))
    require(issues<={'rankings','calendar-conflict','chess','badminton'},'unknown health issue')
    require(set(checks)<={'rankings','chess','badminton'},'unknown source')
    for row in checks.values():
        require(set(row)<={'attempt','success','first_page_only','partial_boards'},'health data')
        for k in ('attempt','success'):
            if k in row:require(instant(row[k])<=now,'future check')
    def has_board_split(listing):
        return any(isinstance(i,dict) and isinstance(i.get('tour'),dict)
                   and isinstance(i['tour'].get('name'),str) and pro.board_subset(i['tour']['name'])
                   and pro.priority(pro.display_name(i['tour']['name']))
                   for group in ('active','upcoming') for i in listing.get(group,[]))
    def due(key,hours):
        if force or key not in checks:return True
        elapsed=now-instant(checks[key]['attempt'])
        require(elapsed>=timedelta(0),'clock regression')
        return elapsed>=timedelta(hours=hours)
    def mark(key,ok):
        row=checks.setdefault(key,{})
        if key=='chess' and ok and key not in issues and 'success' in row and now-instant(row['success'])<timedelta(hours=5.5):
            return
        row['attempt']=now.isoformat()
        if ok:
            row['success']=row['attempt']
            issues.discard(key)
        else:issues.add(key)

    near=any(x['sport']=='chess' and events.status(x) not in events.STOP and pro.priority(pro.display_name(x['name']))
             and day(x['start'])<=today<=day(x['end'])+timedelta(days=1) for x in dates)
    if due('chess',0.33 if near else 5.5):
        listing=None
        issues.discard('calendar-conflict')
        try:
            listing=source.chess()
            pro.discover(listing,today)
            require(any(listing.get(g) for g in ('active','upcoming')) or
                    (listing.get('past',{}).get('currentPageResults') if isinstance(listing.get('past'),dict)
                     else listing.get('past')),'empty discovery')
            dates=reconcile(manual,dates,chess_dates(listing,today),issues)
            # Do not request one event twice, even if it is in multiple groups.
            def players(bid):
                data=source.chess(bid)
                require(isinstance(data,list) and 1<len(data)<=4000,'player listing')
                return data
            doc,n=pro.update(dates,previous,listing,now,players)
            got=sum(t['status']=='available' for t in doc['tournaments'])
            report('Chess player lookups / accepted visible tables',n,got)
            mark('chess',got>=n)
            checks['chess']['partial_boards']=has_board_split(listing)
            past=listing.get('past',{})
            checks['chess']['first_page_only']=bool(isinstance(past,dict) and past.get('nextPage'))
        except FAULT:
            doc,_=pro.update([],previous,None,now,lambda _:[])
            mark('chess',False)
        old=tables(doc)

    # Tuesday is the expected issue weekday. Retry a missed issue through the week.
    expected=today-timedelta(days=(today.weekday()-1)%7)
    behind=day(ranks['date'])<expected
    # One midweek confirmation catches corrected weekly issues. Also
    # exercise the parser on first deployment, even with a current seed.
    confirm=(today-expected).days>=2 and ('rankings' not in checks or
             instant(checks['rankings']['attempt']).date()<expected+timedelta(days=2))
    if force or 'rankings' not in checks or confirm or (behind and due('rankings',11)):
        try:
            new=bm.rank_table(source.table('/rankings'),today)
            report('Parsed five ranking lists for',new['date'])
            require(new['date']>=ranks['date'],'older ranks')
            if new['date']>ranks['date']:ranks=new
            elif new!=ranks:
                # Name conventions can differ in the manual seed. Only compare numbers for migration.
                for d in reported.DISC:
                    def facts(doc):
                        return [(r['rank'],r['country'],r['points'],r['move']) for r in doc['lists'][d]['rows']]
                    require(facts(new)==facts(ranks),'conflicting weekly issue')
                    if ranks['lists'][d]['sources'][0]==bm.RANK:require(new==ranks,'same-date correction')
            mark('rankings',day(ranks['date'])>=expected)
        except FAULT:mark('rankings',False)

    # Read a season index at most daily in normal operation. Two eligible
    # event pages per cycle, ordered by level and end date. No history rebuild.
    if due('badminton',11 if 'badminton' in issues else 23):
        seasons=[]
        good=True
        for year in ([today.year-1,today.year] if today.timetuple().tm_yday<=14 else [today.year]):
            try:
                seasons.extend(bm.season(source.table('/tournaments/'+str(year)),year))
            except FAULT:good=False
        if seasons:
            try:
                dates=reconcile(manual,dates,[x for x in seasons if day(x['end'])>=today],issues)
            except FAULT:good=False
            # Recheck recent finals for late corrections. A manual seed on
            # the same date is held until a newer issue or reviewed migration.
            def needed(e):
                return any(e['end']>r['date'] or
                           (e['source_url']==r['source_url'] and day(e['end'])>=today-timedelta(days=3))
                           for r in recent['matches'])
            candidates=[e for e in seasons if today-timedelta(days=14)<=day(e['end'])<=today
                        and e['priority']<=2 and (force or needed(e))]
            candidates.sort(key=lambda e:(e['end'],-e['priority'],e['id']),reverse=True)
            report('Season rows / selected tournaments',len(seasons),len(candidates[:2]))
            batch=[]
            for e in candidates[:2]:
                try:
                    rows=bm.event_results(source.table(e['source_url'][len(bm.BASE):]),e,today)
                    report('Validated final disciplines',len(rows),'event ending',e['end'])
                    if len(rows)<5:good=False
                    batch.extend(rows)
                except FAULT:good=False
            if batch:
                try:
                    changed=[]
                    for d in reported.DISC:
                        prior=[r for r in recent['matches'] if r['discipline']==d]
                        latest=max(r['date'] for r in prior+batch if r['discipline']==d)
                        changed.extend(r for r in batch if r['discipline']==d and r['date']==latest and
                                       (latest>max(p['date'] for p in prior) or
                                        any(p['source_url']==r['source_url'] for p in prior)))
                    if changed:
                        candidate,held=reported.finals(recent,changed,today)
                        if held:good=False
                        recent=candidate
                except FAULT:good=False
        mark('badminton',good and bool(seasons))

    # Bound rolling calendars. Retain curated entries, future events and a month of results.
    dates=[e for e in dates if e.get('source') not in ('lichess','badmintok') or
           day(e['end'])>=today-timedelta(days=31)]
    if not dates:dates=cal['events']
    if dates!=cal['events']:cal={'version':1,'updated':today.isoformat(),'events':dates}
    combined=build(feed,cal,old,ranks,recent,now,read(HERE/'schedule_2026-12-19.json'))
    health={'schema':1,'checks':checks,'issues':sorted(issues),
            'ranking_issue':ranks['date'],'final_dates':{d:max(r['date'] for r in recent['matches']
                  if r['discipline']==d) for d in reported.DISC},
            'feed_events':{s:sum(e['sport']==s for e in combined['events']) for s in ('chess','badminton')},
            'held_tables':len(old.get('retained',[])),'news':combined['news']['status']}
    result=dict(zip(OUT,[cal,old,recent,ranks,combined,health]))
    validate(result,today)
    return result


def stage(root,out,data):
    require(not out.exists(),'fresh destination required')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        for key in OUT:
            name=key+'.json'
            base=root/name
            # Avoid touching unchanged snapshots or reformatting manual files.
            raw=base.read_bytes() if base.exists() and read(base)==data[key] else wire(data[key])+b'\n'
            if key not in ('calendar','sports_health'):require(len(raw)<=64000,'wire size')
            path=Path(tmp)/name
            path.write_bytes(raw)
            require(read(path)==data[key],'read back')
        os.rename(tmp,out)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--preview',action='store_true',help='Check all sources even when current')
    args=parser.parse_args()
    class Offline:
        def chess(self,*_):raise OSError()
        def table(self,*_):raise OSError()
    docs=cycle(ROOT,datetime.now(timezone.utc),Offline() if args.offline else Public(),force=args.preview,report=print)
    stage(ROOT,args.out,docs)
    print('Validated public files:',', '.join(OUT))
    state=docs['sports_health']
    for name in ('chess','badminton','rankings','calendar-conflict'):
        if name in state['issues']:print('::warning::Held or incomplete '+name)
    print('Readback bytes', {k:(args.out/(k+'.json')).stat().st_size for k in OUT})
    print('Source checks', {k:v.get('success','pending') for k,v in state['checks'].items()})
    print('Rank issue',state['ranking_issue'],'latest final dates',state['final_dates'])
    if state['checks'].get('chess',{}).get('partial_boards'):
        print('::notice::Board-split broadcasts excluded from full standings')
    print('Calendar counts',state['feed_events'],'held chess tables',state['held_tables'])
    if any(not count for count in state['feed_events'].values()):
        print('::warning::No selected dates in at least one sport. Existing device dates may remain cached.')
