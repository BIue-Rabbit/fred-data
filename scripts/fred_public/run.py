"""Single writer for the six public outputs. Preview is the default. No publication code here."""
import argparse
import os
import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from feed_checks import require, read, day, instant, label, link, wire, size
from transport import Public
import badmintok as bm
import events
import standings as pro
import discovery
import reported
from projection import build, tables, HOLD

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=('calendar','chess','badminton_recent','badminton_rankings','fred','sports_health')
FAULT=(OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError,HTTPException,RecursionError)


TABLE_STOPS={'withdrawn','cancelled','canceled','revoked','suspended','postponed','disputed'}

def hold_time(t,today):
    # The reader also parses day-only historical results. Control records
    # require an exact UTC second so that same-day ordering is meaningful.
    import re
    key=label(t['id'],120)
    require(key==t['id'] and (key==pro.OFFICIAL_FINAL['id'] or
            re.fullmatch(r'lichess-[a-zA-Z0-9]{8}',key)),'unknown table identity')
    raw=t['fetched_at']
    require(isinstance(raw,str) and re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|\+00:00)',raw)
            and day(raw[:10])<=today,'authoritative UTC second required')
    return instant(raw)

def valid_tables(doc,today):
    require(doc['version']==1,'chess envelope')
    visible=doc['tournaments']
    stops=[t for t in visible if t.get('status') in TABLE_STOPS]
    rows=[t for t in visible if t.get('status') not in TABLE_STOPS]+doc.get('retained',[])
    require(len(stops)<=8 and len(rows)<=5 and
            len({t['id'] for t in rows+stops})==len(rows)+len(stops),'standing keys or hold overflow')
    for t in stops:
        require(set(t)=={'id','status','fetched_at'},'hold must not contain standings')
        hold_time(t,today)
    for t in rows:
        require(day(t['start'])<=today and day(t['start'])<=day(t['end']) and
                day(t['fetched_at'][:10])<=today and t['standings_available'] is True,'table date')
        if t['id']==pro.OFFICIAL_FINAL['id']:
            require(t['status'] in ('final','stale') and dict(t,status='final')==pro.OFFICIAL_FINAL,'changed seed')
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
    from boundary import calendar_check
    require(tuple(d)==OUT,'output set')
    calendar_check(d['calendar'],d['fred'])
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
    full=d['chess']['tournaments']
    stops=[t for t in full if t['status'] in TABLE_STOPS]
    live=[t for t in full if t['status'] not in TABLE_STOPS]
    require(full==live+stops and (not stops or all(t['status']!='stale' for t in live)),
            'unsafe hold batch')
    require([t['id'] for t in f['chess']]==[t['id'] for t in live[:3]+stops] and
            [t for t in f['chess'] if t.get('status') in TABLE_STOPS]==stops,'chess drift')
    for key in ('fred','chess','badminton_recent','badminton_rankings'):size(d[key],63999)
    size(recent,7000)
    size(d['sports_health'],8192)


def safe_section(name):
    # The compact reader cannot inspect source_name. Filter the original
    # section with the device's fragment rules before projecting either copy.
    return len(name.encode())<=160 and not pro.board_subset(name) and not any(
        key in name.casefold() for key in ('board','table ','tables ','part ','group ','knockout',
            'team event','cancelled','canceled','withdrawn','postponed','suspended','revoked'))


def chess_dates(listing,today):
    rows=[]
    for group in ('active','upcoming','past'):
        for entry in listing.get(group,[]):
            t=entry.get('tour',{})
            bid=t.get('id'); raw=t.get('name','')
            if not isinstance(bid,str) or not pro.BID.fullmatch(bid) or not isinstance(raw,str):continue
            name=pro.display_name(raw)
            if pro.board_subset(raw) or t.get('teamTable'):continue
            stopped=str(t.get('status','')).strip().casefold() in events.STOP
            if (not stopped and not pro.priority(name)) or not t.get('dates'):continue
            if group=='past' and not stopped:continue
            if len(raw.encode())>100:continue
            dates=discovery.civil_dates(t)
            if dates[0]>today+timedelta(days=400):continue
            if dates[-1]<today and not stopped:continue
            state=str(t.get('status','scheduled')).strip().casefold()
            if state in ('ongoing','started','live'):state='active'
            if state=='completed':state='finished'
            if state not in events.STOP|events.LIVE:continue
            e=dict(id='lichess-'+bid,source='lichess',broadcast_id=bid,source_url=f'{pro.BASE}/broadcast/{bid}/players',
                   sport='chess',priority=pro.priority(name),name=label(raw,100),
                   start=dates[0].isoformat(),end=dates[-1].isoformat())
            if state in events.STOP|{'rescheduled','finished'}:e['status']=state
            venue=t.get('info',{}).get('location')
            if isinstance(venue,str) and venue.strip() and venue.isprintable() and len(venue.encode())<=80:
                e['location']=venue.strip()
            rows.append(e)
    return rows


def corrected(old,row):
    """A source may move or rename its own event. Keep our name for it and take the new dates."""
    if (not old or old.get('source')!=row.get('source') or old['source'] not in ('lichess','badmintok') or
            events.status(old) in events.STOP|{'finished'} or old.get('provisional') or events.status(row) in events.STOP):return row
    if abs((day(old['start'])-day(row['start'])).days)>14 or not pro.same_section(old['name'],row['name']):return row
    row=dict(row,name=old['name'])
    if (old['start'],old['end'])!=(row['start'],row['end']) or (old.get('location') and row.get('location') and
            events.norm(old['location'])!=events.norm(row['location'])):row['status']='rescheduled'
    return row


def reconcile(manual,existing,new,issues,blocked=None,report=lambda *args:None):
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
        if row.get('source')=='badmintok':
            match=bm.EVENT.fullmatch(row['source_url'][len(bm.BASE):])
            require(match and row['id']=='badmintok-'+match[2],'provider identity')
        old=next((x for x in existing if x['id']==k),None)
        row=corrected(old,row)
        if not old and events.status(row) in events.STOP and row.get('source')=='lichess':
            # A previously verified manual calendar alias may have its own ID.
            bound=[x for x in existing if x['sport']=='chess' and x.get('broadcast_id')==k[8:]]
            if len(bound)==1 and events.equivalent(bound[0],row):
                filtered.append(dict(bound[0],status=events.status(row)))
                continue
        if events.status(row) in events.STOP and not old:
            if row['sport']=='badminton' and events.badminton_priority(row.get('level'),None)==3:
                continue  # Unbound lower-tier notice has no authority over the main draw.
            # A different issuer or a similar title cannot withdraw a published ID.
            issues.add('calendar-conflict')
            continue
        if old and events.status(old) in events.STOP and events.status(row)=='rescheduled':
            # Undated provider replays cannot reinstate a withdrawn edition.
            # An explicit reviewed reschedule in manual_events is merged first.
            continue
        if old and events.status(row) in events.STOP and old['sport']==row['sport'] and (
                old['name']==row['name'] or (old.get('source')==row.get('source')=='lichess' and
                old.get('broadcast_id')==row.get('broadcast_id')==k[8:] and
                old['start']==row['start'] and old['end']==row['end'])):
            # Withdraw the known window even when supplied replacement dates differ.
            filtered.append(dict(old,status=events.status(row),source_url=row['source_url']))
            continue
        if old and (old['sport']!=row['sport'] or old['name']!=row['name'] or
                    ((old['start'],old['end'])!=(row['start'],row['end']) or
                     old.get('location') and row.get('location') and
                     events.norm(old['location'])!=events.norm(row['location'])) and
                    events.status(row)!='rescheduled'):
            issues.add('calendar-conflict')
            if blocked is not None and row.get('broadcast_id'):blocked.add(row['broadcast_id'])
            continue
        if old and old.get('location') and not row.get('location'):
            row=dict(row,location=old['location'])
        if row['sport']=='badminton' and not old:
            aliases=[x for x in existing if x['sport']=='badminton' and
                     events.badminton_match(dict(x,location=''),dict(row,location=''))]
            if aliases:
                # Same tournament, same dates. Our entry stands, however the place is written.
                if len(aliases)>1:issues.add('calendar-conflict')
                continue
            # A renamed provider key or shifted date cannot introduce a second
            # copy of the same annual tournament without a reviewed binding.
            apart=[abs((day(x['start'])-day(row['start'])).days) for x in existing
                   if x['sport']=='badminton' and x['start'][:4]==row['start'][:4] and
                   events.badminton_match(dict(x,location=''),dict(row,start=x['start'],end=x['end'],location=''))]
            if apart:
                # A few days apart is a difference in listing. Our reviewed dates stand.
                if min(apart)>7 and row['priority']<=2:issues.add('calendar-conflict')
                else:report('Calendar entry kept over a slightly different listing',k)
                continue
        filtered.append(row)
    return events.merge(manual,existing,filtered)


def table_controls(old,previous,notices,now,report):
    """Only operator-reviewed public notices. A schedule or poll time has no authority here."""
    stops={t['id']:t for t in old['tournaments'] if t['status'] in TABLE_STOPS}
    old['tournaments']=[t for t in old['tournaments'] if t['id'] not in stops]
    require(all(instant(t['fetched_at'])<=now for t in stops.values()),'future hold')
    known={t['id']:t for t in previous}
    approve=set()
    seen=set()
    require(isinstance(notices,list),'notices')
    for t in notices:
        if isinstance(t,dict) and not t.get('fetched_at'):
            report('No reviewed table timestamp. Decision withheld.')
            continue
        require(isinstance(t,dict) and set(t)=={'id','status','fetched_at','source_url'},
                'incomplete reviewed decision')
        k=t['id']
        require(k not in seen,'duplicate decision')
        seen.add(k)
        stamp=hold_time(t,now.date())
        url=(pro.OFFICIAL_FINAL['source_url'] if k==pro.OFFICIAL_FINAL['id']
             else pro.BASE+'/broadcast/'+k[8:]+'/players')
        require(stamp<=now and t['source_url']==url and
                t['status'] in TABLE_STOPS|{'available'},'invalid authority')
        prior=stops.get(k) or known.get(k)
        if not prior:
            report('Unmatched table notice withheld')
            continue
        before=instant(prior['fetched_at']) if len(prior['fetched_at'])>10 else instant(prior['fetched_at']+'T00:00:00Z')
        if t['status']=='available':
            # A reviewed release is permission to retry, never a new score.
            if k in stops and stamp>before and k!=pro.OFFICIAL_FINAL['id']:approve.add(k)
            continue
        if stamp<before or (stamp==before and k in stops and prior['status']!=t['status']):
            report('Older or conflicting notice withheld')
            continue
        stops[k]={key:t[key] for key in ('id','status','fetched_at')}
    require(len(stops)<=8,'hold overflow: preserve prior snapshot')
    return stops,approve

def apply_controls(doc,stops,approve,now):
    if not stops:return
    visible=[]
    retained=[t for t in doc.get('retained',[]) if t['id'] not in stops]
    for t in doc['tournaments']:
        k=t['id']
        if k in stops:
            if (k not in approve or len(visible)>=3 or t['status']!='available' or instant(t['fetched_at'])!=now or
                instant(t['fetched_at'])<=instant(stops[k]['fetched_at'])):continue
            del stops[k]
        # A stale sibling vetoes the entire .31 warm-cache transaction.
        if t['status']=='stale':retained.append(t)
        else:visible.append(t)
    doc['tournaments']=visible+[stops[k] for k in sorted(stops)]
    doc['retained']=retained


def cycle(root,now,source,force=False,report=lambda *args:None,*,role='all',approved=(),migration=None):
    require(role in ('cached','all','chess','badminton','calendar'),'role')
    require(now.utcoffset() is not None,'UTC offset required')
    now=now.astimezone(timezone.utc).replace(microsecond=0)
    today=now.date()
    def load(key):return read(root/(key+'.json'))
    import integrity
    require(migration is None or role=='cached','migration is offline only')
    parent=integrity.parent_set(root,now,migration)
    cal=parent['calendar']
    old=load('chess')
    reviewed=load('manual_events')
    manual,releases=integrity.reviewed_events(cal,reviewed['events'])
    feed=parent['fred']
    require(feed['schema']==1 and cal['version']==1 and day(cal['updated'])<=today and
            not feed['badminton'].get('matches'),'unexpected previous data')
    dates=events.merge(manual,cal['events'],[])
    previous=valid_tables(old,today)
    notices=reviewed.get('table_notices',[]) if role in ('all','chess') else []
    stops,approve=table_controls(old,previous,notices,now,report)
    previous=[t for t in previous if t['id'] not in stops]
    require(all(t['id']==pro.OFFICIAL_FINAL['id'] or instant(t['fetched_at'])<=now for t in previous),'future table')
    # Migrate optional provider metadata from the independent standings writer.
    # Run the existing full validation first. Never send provider IDs to the reader.
    for t in previous:
        if t.get('broadcast_id'):
            t['standings']=pro.checked(t['standings'])['standings']
            t.pop('players',None)
    ranks=reported.rankings(load('badminton_rankings'),today)
    recent=load('badminton_recent')
    health=load('sports_health') if (root/'sports_health.json').exists() else {}
    checks=health.get('checks',{})
    issues=set(health.get('issues',[]))
    require(issues<={'rankings','calendar-conflict','chess','badminton'},'unknown health issue')
    require(set(checks)<={'rankings','chess','badminton'},'unknown source')
    for row in checks.values():
        require('attempt' in row and set(row)<={'attempt','success','first_page_only','partial_boards'},'health data')
        for k in ('attempt','success'):
            if k in row:require(instant(row[k])<=now,'future check')
    for key in ('chess','rankings','badminton'):
        if key not in checks:issues.add(key)
    # Calendar can still discover broadcasts when a separate chess job is delayed.
    last=checks.get('chess',{}).get('success')
    if role=='calendar' and (not last or now-instant(last)>=timedelta(hours=1)):
        try:
            listing=discovery.collect(source,source.chess(),now,False,report)
            dates=reconcile(manual,dates,chess_dates(listing,today),set())
        except FAULT:report('Calendar discovery unavailable, retaining dated entries')
    # A chess-only update cannot clear a badminton or official calendar dispute.
    if role in ('calendar','all') and approved:
        from calendar_sources import refresh
        for rows in refresh(source,today,approved):
            if not rows:
                report('Optional calendar source unavailable, retaining dated entries')
                continue
            try:dates=reconcile(manual,dates,rows,issues)
            except FAULT:issues.add('calendar-conflict')
    def has_board_split(listing):
        return any(isinstance(i,dict) and isinstance(i.get('tour'),dict)
                   and isinstance(i['tour'].get('name'),str) and pro.board_subset(i['tour']['name'])
                   and pro.priority(pro.display_name(i['tour']['name']))
                   for group in ('active','upcoming') for i in listing.get(group,[]))
    def due(key,hours):
        if force or key not in checks:return True
        elapsed=now-instant(checks[key]['attempt'])
        require(elapsed>=timedelta(0),'clock regression')
        if key in issues:
            # Try again soon after a failure, then ease off. Scheduled runs are often late or dropped.
            last=checks[key].get('success')
            recent_success=last and now-instant(last)<timedelta(hours=30)
            hours=min(hours,1 if recent_success else 3)
        return elapsed>=timedelta(hours=hours,minutes=-1)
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
    if role in ('all','chess') and due('chess',0.33 if near else 5.5):
        listing=None
        try:
            listing=discovery.collect(source,source.chess(),now,force or not near,report)
            found=chess_dates(listing,today)
            unclear=set()
            dates=reconcile(manual,dates,found,set(),unclear)
            listing['blocked'].update(unclear)
            # An event that starts next week, or one nobody follows, is no reason to call chess failed.
            disputed=any(e.get('broadcast_id') in unclear and e['priority'] and
                         day(e['start'])<=today<=day(e['end']) for e in found)
            # Do not request one event twice, even if it is in multiple groups.
            def players(bid):
                # Leave room for robots, rankings, season(s) and two finals.
                reserve=(6 if today.timetuple().tm_yday<=14 else 5) if role=='all' else 0
                require(getattr(source,'budget',15)>reserve,'provider budget')
                data=source.chess(bid)
                require(isinstance(data,list) and 1<len(data)<=4000,'player listing')
                require(all(isinstance(x,dict) and type(x.get('score')) in (int,float)
                            and type(x.get('played')) is int and x['score']<=x['played']
                            for x in data),'score beyond games played')
                return data
            # Skip unresolved holds without marking an unrelated source as failed.
            split=has_board_split(listing)
            suppressed={k[8:] for k in stops.keys()-approve if k.startswith('lichess-')}
            suppressed.update(e['broadcast_id'] for e in dates if e.get('broadcast_id')
                              and events.status(e) in events.STOP)
            for group in ('active','upcoming','past'):
                listing[group]=[e for e in listing[group] if e['tour']['id'] not in suppressed
                                and safe_section(e['tour']['name'])]
            doc,n=pro.update(dates,previous,listing,now,players,report=report)
            got=sum(t['status']=='available' for t in doc['tournaments'])
            report('Chess player checks / accepted visible tables',n,got)
            missing=any(t['status']=='stale' and day(t['start'])<=today<=day(t['end'])
                        for t in doc['tournaments'])
            mark('chess',got>=n and not (listing['partial'] or disputed or missing))
            checks['chess']['partial_boards']=split
            checks['chess']['first_page_only']=listing['page_one_only']
        except FAULT:
            report('Chess discovery unavailable. Dated fallback retained.')
            doc,_=pro.update([],previous,None,now,lambda _:[])
            mark('chess',False)
        old=tables(doc)

    # Tuesday is the expected issue weekday. Retry a missed issue through the week.
    expected=today-timedelta(days=(today.weekday()-1)%7)
    behind=day(ranks['date'])<expected
    # A late or skipped week is normal, for example at Christmas. Keep looking,
    # but only call it a fault when two issues in a row have not appeared.
    overdue=lambda:(today-day(ranks['date'])).days>16
    # One midweek confirmation catches corrected weekly issues. Also
    # exercise the parser on first deployment, even with a current seed.
    confirm=(today-expected).days>=2 and ('rankings' not in checks or
             instant(checks['rankings']['attempt']).date()<expected+timedelta(days=2))
    if role in ('all','badminton') and (force or 'rankings' not in checks or confirm or ((behind or 'rankings' in issues) and due('rankings',11))):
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
            mark('rankings',not overdue())
        except FAULT:mark('rankings',False)

    if overdue():issues.add('rankings')

    # The reader needs a good season check every 24 hours and scheduled runs can
    # be eight hours apart, so allow for one failure in between. Two eligible
    # event pages per cycle, ordered by level and end date. No history rebuild.
    def awaited(e):
        # A final can take a day or two to appear. That is waiting, not a fault.
        return 0<=(today-day(e['end'])).days<=3
    waiting=any(e['sport']=='badminton' and e['priority']<=2 and awaited(e) and events.status(e) not in events.STOP
                and any(r['date']<e['start'] for r in recent['matches']) for e in dates)
    if role in ('all','badminton') and due('badminton',4 if waiting else 10):
        seasons=[]
        good=True
        # The new year's page appears with its first events. Until a main event of
        # this year has finished, last year's page shows the source is healthy.
        begun=any(e['sport']=='badminton' and e['priority']<=2 and e['start'][:4]==str(today.year) and
                  events.status(e) not in events.STOP and day(e['end'])<today-timedelta(days=3) for e in dates)
        years=[today.year]+([today.year-1] if today.timetuple().tm_yday<=14 else [])
        for year in years:
            try:
                faults=[]
                protected={e['id'] for e in dates if e['sport']=='badminton' and e['priority']<=2}
                page=bm.season(source.table('/tournaments/'+str(year)),year,faults,protected)
                if faults:
                    good=False
                    report('Season entries withheld',len(faults))
                require(not {e['id'] for e in page}.intersection(e['id'] for e in seasons),'cross-year tournament key collision')
                seasons.extend(page)
            except FAULT as err:
                missing=isinstance(err,HTTPError) and err.code in (404,410) or str(err)=='empty season'
                if missing and year==today.year and not begun:
                    report('No season page yet for',year)
                    if today.year-1 not in years:years.append(today.year-1)
                else:good=False
        if seasons:
            try:
                # A dispute lasts only as long as the season page still shows one.
                disputes=set()
                dates=reconcile(manual,dates,[x for x in seasons if day(x['end'])>=today or
                                events.status(x) in events.STOP],disputes,report=report)
                if good:issues.discard('calendar-conflict')
                issues.update(disputes)
            except FAULT:good=False
            # Recheck recent finals for late corrections. A manual seed on
            # the same date is held until a newer issue or reviewed migration.
            stopped={x['id'] for x in dates if events.status(x) in events.STOP}
            # Omission of an observed final is a gap, never evidence of revocation.
            lower={e['source_url'] for e in dates if e.get('source')=='badmintok' and
                   events.badminton_priority(e.get('level'),None)==3}
            if any(r['source']=='Badmintok' and r['source_url'] not in lower and (today-day(r['date'])).days<=7
                   and not any(e['source_url']==r['source_url'] for e in seasons)
                   for r in recent['matches']):
                good=False
                report('Recent tournament missing from season. Prior results held.')
            def needed(e):
                return any(e['end']>r['date'] or
                           (e['end']==r['date'] and r['source']=='Badmintok' and
                            all(x['source_url']!=e['source_url'] for x in recent['matches'])) or
                           (e['source_url']==r['source_url'] and day(e['end'])>=today-timedelta(days=7))
                           for r in recent['matches'])
            candidates=[e for e in seasons if today-timedelta(days=14)<=day(e['end'])<=today
                        and e['id'] not in stopped and events.status(e) not in events.STOP
                        and not any(events.status(x) in events.STOP and events.badminton_match(
                            dict(x,location=''),dict(e,location='')) for x in dates)
                        and e['priority']<=2 and (force or needed(e))]
            candidates.sort(key=lambda e:(e['end'],-e['priority'],e['id']),reverse=True)
            if len(candidates)>2:
                # Keep the latest, rotate the second slot across delayed finals.
                candidates=[candidates[0],candidates[1+today.toordinal()%(len(candidates)-1)]]
                report('Finals rotation active. Coverage incomplete.')
                good=False
            report('Season rows / selected tournaments',len(seasons),len(candidates[:2]))
            batch=[]
            for e in candidates[:2]:
                shown,bad=set(),set()
                age=(today-day(e['end'])).days
                try:
                    rows=bm.event_results(source.table(e['source_url'][len(bm.BASE):]),e,today,shown,bad)
                    report('Validated final disciplines',len(rows),'event ending',e['end'])
                    batch.extend(rows)
                except ValueError as err:
                    # One unreadable old page must not mark the source as failed for ever.
                    if str(err)!='no verified final' and age<=6:good=False
                except FAULT:good=False
                else:
                    if len(rows)<5:report('Finals missing or unusable',5-len(rows),'event ending',e['end'])
                # Unusable finals count as a fault for three days, late ones from day four to six.
                if (bad and age<=3) or (len(shown)<5 and 3<age<=6):good=False
            if batch:
                try:
                    changed=[]
                    for d in reported.DISC:
                        prior=[r for r in recent['matches'] if r['discipline']==d]
                        latest=max(r['date'] for r in prior+batch if r['discipline']==d)
                        changed.extend(r for r in batch if r['discipline']==d and r['date']==latest and
                                       (latest>max(p['date'] for p in prior) or
                                        any(p['source_url']==r['source_url'] for p in prior) or
                                        all(p['source']=='Badmintok' for p in prior)))
                    if changed:
                        candidate,held=reported.finals(recent,changed,today)
                        if held:good=False
                        recent=candidate
                except FAULT:good=False
        if any(events.status(x) in events.STOP and
               any(r['source_url']==x['source_url'] or
                   (x['start']<=r['date']<=x['end'] and events.norm(r['tournament'])==events.norm(x['name']))
                   for r in recent['matches']) for x in dates if x['sport']=='badminton'):
            good=False
            report('Prior finals disputed. Retain dated cache for review.')
        mark('badminton',good and bool(seasons))

    # A badminton-only refresh must not keep an old chess observation looking live.
    for t in old['tournaments']:
        if t['status']=='available' and now-instant(t['fetched_at'])>=timedelta(hours=24):
            t['status']='stale'
            issues.add('chess')
    if role!='cached' and any(t['status']=='stale' for t in old['tournaments']):
        old=tables({'tournaments':old['tournaments']+old.get('retained',[])})
    # Calendar evidence alone may quarantine a table, never timestamp a hold.
    withdrawn={x['broadcast_id'] for x in dates if x.get('broadcast_id') and events.status(x) in events.STOP}
    for t in old['tournaments'][:]:
        if t.get('broadcast_id') in withdrawn:
            old['tournaments'].remove(t)
            old.setdefault('retained',[]).append(dict(t,status='stale'))
            issues.add('chess')
    if any(t.get('broadcast_id') in withdrawn and t['id'] not in stops for t in previous):
        report('No reviewed table timestamp. Calendar only, standings withdrawal withheld.')
    apply_controls(old,stops,approve,now)
    # Bound rolling calendars. Retain curated entries, future events and a month of results.
    protected={e['id'] for e in cal['events'] if 'reinstated_revision' in e or events.status(e) in events.STOP}
    dates=[e for e in dates if e['id'] in protected or events.status(e) in events.STOP or
           e.get('source') not in ('lichess','badmintok') or
           day(e['end'])>=today-timedelta(days=31)]
    if not dates:dates=cal['events']
    dates=[events.edition_source(e) for e in dates]
    cal=integrity.next_calendar(parent,dates,today,releases)
    combined=build(feed,cal,old,ranks,recent,now,read(HERE/'schedule_2026-12-19.json'))
    if combined['news']['items'] and (any(k in checks and k in issues for k in ('rankings','badminton'))
            or overdue()):
        # Never refresh the device's warm headlines from disputed scores.
        combined['news']['status']='stale'
    health={'schema':1,'checks':checks,'issues':sorted(issues),
            'ranking_issue':ranks['date'],'final_dates':{d:max(r['date'] for r in recent['matches']
                  if r['discipline']==d) for d in reported.DISC},
            'feed_events':{s:sum(e['sport']==s and events.status(e) not in events.STOP for e in combined['events']) for s in ('chess','badminton')},
            'held_tables':len(old.get('retained',[])),'news':combined['news']['status']}
    result=dict(zip(OUT,[cal,old,recent,ranks,combined,health]))
    integrity.check_step(parent,result,reviewed['events'],now)
    return result


def stage(root,out,data,*,now=None,migration=None):
    require(not out.exists(),'fresh destination required')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        for key in OUT:
            name=key+'.json'
            base=root/name
            # Avoid touching unchanged snapshots or reformatting manual files.
            raw=base.read_bytes() if base.exists() and read(base)==data[key] else wire(data[key])+b'\n'
            require(len(raw)<={'calendar':512000,'sports_health':8193}.get(key,64000),'wire size')
            path=Path(tmp)/name
            path.write_bytes(raw)
            require(read(path)==data[key],'read back')
        check_output(root,Path(tmp),now or datetime.now(timezone.utc),migration)
        os.rename(tmp,out)


def check_output(root,out,now,migration=None):
    import boundary,integrity
    require({p.name for p in out.iterdir()}=={k+'.json' for k in OUT},'unexpected output files')
    parent=integrity.parent_set(root,now,migration)
    integrity.check_step(parent,boundary.load_stage(out),read(root/'manual_events.json')['events'],now)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--role',choices=['all','chess','badminton','calendar','cached'],default='all')
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--preview',action='store_true',help='Check all sources even when current')
    parser.add_argument('--migrate-from',help='Reviewed SHA-256 for a one-time offline bootstrap')
    parser.add_argument('--check-output',action='store_true')
    args=parser.parse_args()
    clock=datetime.now(timezone.utc)
    if args.check_output:
        require(not args.migrate_from,'no migration in publisher')
        check_output(ROOT,args.out,clock)
        raise SystemExit(0)
    if args.migrate_from is not None:
        require(args.offline and args.role=='cached' and not args.preview and
                not os.environ.get('GITHUB_ACTIONS'),'migration requires reviewed offline preparation')
    class Offline:
        def chess(self,*_):raise OSError()
        def table(self,*_):raise OSError()
    allowed=[k for k in ('fide','bwf') if os.environ.get('FRED_'+k.upper()+'_CALENDAR_APPROVED')=='true']
    docs=cycle(ROOT,clock,Offline() if args.offline or args.role=='cached' else Public(),
               force=args.preview,report=print,role=args.role,approved=() if args.offline else allowed,migration=args.migrate_from)
    stage(ROOT,args.out,docs,now=clock,migration=args.migrate_from)
    print('Calendar revision',docs['calendar']['calendar_revision'])
    print('Validated public files:',', '.join(OUT))
    state=docs['sports_health']
    if args.preview:
        for e in docs['fred']['events']:
            if e['id'] in events.EDITIONS and e.get('source_url')==events.BWF_TOUR+events.EDITIONS[e['id']][4]:
                print('BWF edition',e['id'],e['source_url'])
        print('FRS hold verified. No rankings or predictions from FRS.')
    for name in ('chess','badminton','rankings','calendar-conflict'):
        if name in state['issues']:print('::warning::Held or incomplete '+name)
    print('Readback bytes', {k:(args.out/(k+'.json')).stat().st_size for k in OUT})
    print('Source checks', {k:v.get('success','pending') for k,v in state['checks'].items()})
    print('Rank issue',state['ranking_issue'],'latest final dates',state['final_dates'])
    if state['checks'].get('chess',{}).get('partial_boards'):
        print('::notice::Board-split broadcasts excluded from full standings')
    print('Chess rows by status', {k:sum(t['status']==k for t in docs['chess']['tournaments'])
          for k in ('available','final','stale')})
    print('Explicit table holds',sum(t['status'] in TABLE_STOPS for t in docs['chess']['tournaments']))
    print('News status',state['news'])
    print('Calendar counts',state['feed_events'],'held chess tables',state['held_tables'])
    if any(not count for count in state['feed_events'].values()):
        print('::warning::No selected dates in at least one sport. Existing device dates may remain cached.')
