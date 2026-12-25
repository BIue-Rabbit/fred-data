"""Six invented weeks, 25 December to 7 February, played through the real collector with things going wrong."""
import random
import shutil
from datetime import date, timedelta
from pathlib import Path
from urllib.error import URLError
from world import NEW_ROBOTS, utc, tile, finals, rankings, client, transport
import run

FIXTURE=Path(__file__).with_name('start')  # The published files at commit 42abab9, 25 December 2026.
BM=transport.BASE
LI='https://lichess.org'
WORLD='FIDE World Rapid & Blitz Championships 2026'


class Site:
    """What both sites would show at a moment. trouble(now, host) may replace any answer."""
    def __init__(self,trouble=lambda *a:None):
        self.trouble,self.now=trouble,None

    def __call__(self,url):
        host=url.split('/')[2]
        fault=self.trouble(self.now,url)
        if fault is not None:return fault
        return self.badminton(url[len(BM):]) if host=='badmintok.my' else self.chess(url[len(LI):])

    def badminton(self,path):
        now,today=self.now,self.now.date()
        if path=='/robots.txt':return NEW_ROBOTS
        if path=='/rankings':
            # No issue came out on 22 December. After that, Tuesdays at ten.
            issue=max((d for d in (date(2026,12,29)+timedelta(7*i) for i in range(8)) if utc(d.isoformat()+'T10:00')<=now),
                      default=date(2026,12,15))
            seed=run.read(FIXTURE/'badminton_rankings.json')
            return rankings(issue,issue.toordinal()%50,seed if issue.isoformat()==seed['date'] else None)
        if path=='/tournaments/2026':
            return '<main>'+tile('/tournaments/2026/finals-2026-5602','HSBC BWF World Tour Finals 2026',date(2026,12,9),date(2026,12,13),'Major')+'</main>'
        if path=='/tournaments/2027':
            # The page appears with the first events, and two entries differ a little from our calendar.
            if today<date(2027,1,12):return 404
            return '<main>'+''.join((
                tile('/tournaments/2027/small-open-2027-6000','Small Open 2027',date(2027,1,12),date(2027,1,17),'Super 100'),
                tile('/tournaments/2027/malaysia-open-2027-6001','PETRONAS Malaysia Open 2027',date(2027,1,22),date(2027,1,31),'Super 1000'),
                tile('/tournaments/2027/india-open-2027-6002','YONEX India Open 2027',date(2027,2,2),date(2027,2,7),'Super 750')))+'</main>'
        for code,name,end in (('malaysia-open-2027-6001','PETRONAS Malaysia Open 2027',date(2027,1,31)),
                              ('india-open-2027-6002','YONEX India Open 2027',date(2027,2,7))):
            if path.endswith(code):
                if now<utc(end.isoformat()+'T16:00'):return f'<main><h1>{name}</h1></main>'
                # The men's singles final of the first one ends in a retirement.
                return finals(name,end,'15-11 13-15 21-20','MS WS MD WD XD'.split(),'retired' if 'malaysia' in code else '')
        return 404

    def chess(self,path):
        now=self.now
        ms=lambda t:int(utc(t).timestamp()*1000)
        def tour(key,name,a,b,fmt='15-round Swiss'):
            return dict(tour=dict(id=key,name=name,dates=[ms(a),ms(b)],info=dict(format=fmt,timeZone='Europe/Istanbul')))
        # The organiser adds a day to the rapid once it has begun.
        late='2026-12-28T15:00' if now<utc('2026-12-27T09:00') else '2026-12-29T10:00'
        followed=[tour('ZgU5O7qM',WORLD+' | Rapid | Women','2026-12-26T11:00',late),
                  tour('rsPSCskS',WORLD+' | Blitz | Stage 1 | Women','2026-12-29T11:00','2026-12-30T15:00'),
                  tour('TataMst7','Tata Steel Masters 2027' if now<utc('2027-01-18T00:00') else 'Tata Steel Chess Masters 2027',
                       '2027-01-16T13:00','2027-01-31T12:00','14-player round-robin')]
        others=[tour('amateur1','Village Open','2026-12-24T10:00','2027-02-20T10:00'),
                tour('amateur2','Club league ','2026-12-24T10:00','2027-02-20T10:00')]
        span=lambda t,i:t['tour']['dates'][i]/1000
        at=now.timestamp()
        groups=dict(active=others+[t for t in followed if span(t,0)-86400<=at<=span(t,1)+86400],
                    upcoming=[t for t in followed if span(t,0)-86400>at],past=[t for t in followed if span(t,1)+86400<at<span(t,1)+4*86400])
        if path=='/api/broadcast/top':
            return dict(active=groups['active'],upcoming=groups['upcoming'],past=dict(currentPageResults=groups['past'],nextPage=2,currentPage=1))
        if path=='/api/broadcast/top?page=2':
            return dict(past=dict(currentPage=2,currentPageResults=[tour('oldclub2','Old club night','2026-12-20T10:00','2026-12-20T12:00')]))
        key=path.split('/')[2 if path.endswith('/players') else 3]
        found=next((t for t in followed if t['tour']['id']==key),None)
        if not found:return 404
        if not path.endswith('/players'):return dict(found,rounds=[])
        begun=found['tour']['dates'][0]/1000
        played=int(min(13,max(1,(min(at,found['tour']['dates'][1]/1000)-begun)//10800)))
        size=14 if key=='TataMst7' else 8
        return [dict(name=f'Player {i}',rank=i+1,played=played,score=played-(i*played)//size) for i in range(size)]


def slots(start,end,rng):
    """GitHub starts only some scheduled runs. Gaps here reach about eight hours, as seen on the real repository."""
    at,rows=start,[]
    while at<end:
        for minute,role in ((13,'chess'),(17,'badminton'),(43,'chess'),(47,'badminton')):
            if rng.random()<0.13:rows.append((at.replace(minute=minute),role))
        if at.hour==6 and rng.random()<0.8:rows.append((at.replace(minute=23),'calendar'))
        at+=timedelta(hours=1)
    return sorted(rows,key=lambda r:r[0])


def troubles(rng):
    """Short random faults, plus some long ones on fixed days."""
    def fault(now,url):
        day=now.strftime('%m-%d')
        site='badmintok' if 'badmintok' in url else 'lichess'
        if site=='badmintok':
            if day=='12-28':return 503
            if day in ('01-05','01-06') and url.endswith('/robots.txt'):return 500
            if day=='01-10' and url.endswith('/robots.txt'):return 'User-agent: FredSports\nDisallow: /\n'
            if day=='01-15':return '<html>Down for maintenance</html>'
            if day=='01-20' and url.endswith('/rankings'):return '<main>unfinished'
            if day=='01-25' and url.endswith('/robots.txt'):return NEW_ROBOTS+'\nUser-agent: NewBot\nCrawl-delay: 99\nDisallow: /\nAI-Policy: no\n'
        else:
            if day in ('12-27','01-19'):return 429
            if day=='01-08':return b'not json'
        if rng.random()<0.06:return rng.choice([URLError(TimeoutError()),URLError(ConnectionResetError()),500,502])
    return fault


def snapshot(folder):
    return {k:run.read(folder/(k+'.json')) for k in run.OUT}


def parent_copy(target,source=FIXTURE):
    target.mkdir()
    for name in run.OUT+('manual_events',):shutil.copyfile(source/(name+'.json'),target/(name+'.json'))
    return target


def play(folder,start,end,seed=1,publish=None,parent=FIXTURE,quiet=True):
    """Run every due job in order. publish(folder, when) can hand each accepted snapshot to a reader."""
    rng=random.Random(seed)
    site=Site(troubles(rng))
    rows=[]
    current=parent_copy(folder/'start',parent)
    for n,(when,role) in enumerate(slots(start,end,rng)):
        site.now=when
        source=client(site)
        data=run.cycle(current,when,source,role=role,report=(lambda *a:None) if quiet else print)
        out=folder/f'run{n}'
        run.stage(current,out,data,now=when)
        run.check_output(current,out,when)
        changed=any((out/(k+'.json')).read_bytes()!=(current/(k+'.json')).read_bytes() for k in run.OUT)
        shutil.copyfile(current/'manual_events.json',out/'manual_events.json')
        if changed and publish:publish(out,when)
        rows.append(dict(when=when,role=role,data=data,calls=list(source.open.calls)))
        if current.name!='start':shutil.rmtree(current)
        current=out
    return rows
