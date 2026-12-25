"""Parse the credited public compiled tables only. No private API, photos or scripts."""
import re
import unicodedata
from datetime import datetime
from html.parser import HTMLParser
from feed_checks import require, label, day
from events import badminton_priority
from reported import DISC, rankings, final

BASE = 'https://badmintok.my'
LICENCE = 'https://creativecommons.org/licenses/by/4.0/'
RANK = BASE+'/rankings'
EVENT = re.compile(r'/tournaments/(20\d\d)/[a-z0-9-]+-(\d{2,9})')
HEADINGS = ["men's singles","women's singles","men's doubles","women's doubles","mixed doubles"]
DATE = r'\d{1,2} [A-Z][a-z]{2} 20\d\d'


def civil(text):
    return datetime.strptime(text,'%d %b %Y').date()


def display(text,limit):
    text = text.translate(str.maketrans({'ø':'o','Ø':'O','ł':'l','Ł':'L','ß':'ss',
                                       '’':"'",'–':'-','ı':'i','đ':'d','Đ':'D','æ':'ae','Æ':'AE'}))
    text = ''.join(c for c in unicodedata.normalize('NFKD',text) if not unicodedata.combining(c))
    require(text.isascii(),'unsupported display characters')
    return label(' '.join(text.split()),limit)


class Node:
    def __init__(self,tag,attrs=()):
        self.tag=tag
        self.attrs=dict(attrs)
        self.classes=set(self.attrs.get('class','').split())
        self.children=[]
        self.direct=[]

    def text(self):
        return ' '.join(''.join(self.direct).split())

    def find(self,tag='',cls=''):
        for c in self.children:
            if (not tag or c.tag==tag) and (not cls or cls in c.classes):
                yield c
            yield from c.find(tag,cls)

    def one(self,tag='',cls=''):
        (node,)=self.find(tag,cls)
        return node


class Page(HTMLParser):
    """Small semantic subset. Keep direct text to exclude icons, initials and game totals."""
    VOID=set('area base br col embed hr img input link meta param source track wbr'.split())
    def __init__(self,html):
        super().__init__()
        self.stack=[Node('root')]
        self.nodes=0
        self.feed(html)
        self.close()
        require(len(self.stack)==1,'truncated HTML')
        self.main=self.stack[0].one('main')

    def handle_starttag(self,tag,attrs):
        if tag in self.VOID:return
        if tag!='main' and len(self.stack)==1:return
        self.nodes+=1
        require(self.nodes<=60000 and len(self.stack)<80,'HTML limit')
        n=Node(tag,attrs)
        self.stack[-1].children.append(n)
        self.stack.append(n)

    def handle_endtag(self,tag):
        if len(self.stack)>1 and self.stack[-1].tag==tag:self.stack.pop()

    def handle_data(self,data):
        if len(self.stack)>1 and self.stack[-1].tag not in ('style','script'):
            self.stack[-1].direct.append(data)


def rank_table(html,today):
    main=Page(html).main
    issue=re.search(r'published ('+DATE+r')\b',main.one('p','lede').text())
    require(issue,'undated rankings')
    stamp=civil(issue[1])
    groups=list(main.find('ol','rows'))
    headings=[h.text().casefold().split(' ·')[0].replace('’',"'") for h in main.find('h2','h3')]
    require(headings==HEADINGS and len(groups)==5,'ranking sections')
    output={}
    for d,group in zip(DISC,groups):
        rows=[]
        for item in list(group.find('li'))[:10 if d=='MS' else 5]:
            name=item.one('span','t')
            sub=re.fullmatch(r'([A-Z]{3}) · (\d{1,3}(?:,\d{3})*|\d+) pts',name.one('span','sub').text())
            movement=item.one('span','mv').text()
            m=re.fullmatch(r'([▲▼])\s*(\d+)',movement)
            require(sub and (m or movement in ('–','—','-')),'unknown rank or movement')
            delta=int(m[2])*(1 if m[1]=='▲' else -1) if m else 0
            rows.append(dict(rank=int(item.one('span','pos').text()),name=display(name.text(),90),
                             country=sub[1],points=int(sub[2].replace(',','')),move=delta))
        output[d]=dict(sources=[RANK,BASE+'/about',LICENCE],rows=rows)
    return rankings(dict(schema=1,kind='reported_bwf_world_ranking',date=stamp.isoformat(),lists=output),today)


def season(html,year,faults=None,protected=()):
    """Quarantine both copies of a conflicting ID, keep independent tiles."""
    events={}
    rejected=set()
    # Only a positively identified lower tier can be non-blocking. A mixed ID,
    # an unknown grade or a previously required edition remains protected.
    required=set(protected)
    for a in Page(html).main.find('a','tile'):
        path=a.attrs.get('href','')
        chips=list(a.find('span','chip'))
        level=chips[0].text() if len(chips)==1 else ''
        optional=badminton_priority(level,None)==3
        match=EVENT.fullmatch(path or '')
        if not match:
            if not optional:rejected.add('unknown')
            continue
        if int(match[1])!=year:continue
        key='badmintok-'+match[2]
        if not optional:required.add(key)
        try:
            dates=re.fullmatch('('+DATE+') to ('+DATE+') · (.+)',a.one('span','sub').text())
            require(dates,'invalid dates')
            start,end=civil(dates[1]),civil(dates[2])
            require(end.year==year and 0<=(end-start).days<=28,'event interval')
            name=display(a.one('span','ttl').text(),100)
            level=a.one('span','chip').text()
            if re.search(r'\b(junior|youth|para|team|thomas|uber|sudirman|qualif\w*)\b',name,re.I):continue
            importance=badminton_priority(level)
            e=dict(id=key,sport='badminton',name=name,priority=importance,
                   start=start.isoformat(),end=end.isoformat(),location=display(dates[3].split(',')[0],80),
                   source='badmintok',source_url=BASE+path,level=display(level,40))
            flags={v.strip().lower() for v in a.classes if v in ('cancelled','canceled','postponed','suspended')}
            if 'data-status' in a.attrs:flags.add(a.attrs['data-status'].strip().lower())
            flags.update(n.text().casefold() for n in a.find('span','status'))
            require(len(flags)<=1 and flags<={'cancelled','canceled','postponed','suspended',
                    'scheduled','active','finished'},'ambiguous state')
            if flags:e['status']=flags.pop()
            require(not re.search(r'\b(cancelled|canceled|postponed|suspended|withdrawn)\b',name,re.I),
                    'unstructured withdrawal')
            require(key not in events or events[key]==e,'event conflict')
            events[key]=e
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
            rejected.add(key)
    valid=[e for k,e in events.items() if k not in rejected]
    if faults is not None:faults.extend(sorted(rejected & (required|{'unknown'})))
    else:require(not rejected,'season conflict')
    require(valid,'empty season')
    return valid


def team(node,d):
    players=[]
    for a in node.find('a'):
        m=re.fullmatch(r'/players/([a-z0-9-]+)-(\d+)',a.attrs.get('href',''))
        require(m,'missing player identity')
        players.append((m[2],m[1].replace('-',' ').title()))
    require(len(players)==(2 if d.endswith('D') else 1),'incomplete side')
    return players


def event_results(html,event,today,shown=None,bad=None):
    """shown receives every final on the page, bad those that are there but unusable."""
    main=Page(html).main
    require(display(main.one('h1').text(),100)==event['name'],'event mismatch')
    rows=[]
    seen=set()
    rejected=set()
    for item in main.find('li','match'):
        meta=next(item.find('div','meta'),None)
        if not meta:continue
        fields=[s.text() for s in meta.find('span')]
        if len(fields)<4 or not fields[2].endswith(' Final'):continue
        if fields[2] not in {d+' Final' for d in DISC}:
            if len(fields[2])==8:rejected.add(fields[2][:2])
            continue
        d=fields[2][:2]
        if d in seen:
            rejected.add(d)
            continue
        seen.add(d)
        # A retirement or walkover has no full score to publish. The page is not at fault.
        if {'retired','walkover'} & item.classes:continue
        try:
            rows.append(scored_final(item,fields,d,event,today))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
            rejected.add(d)
    rows=[row for row in rows if row['discipline'] not in rejected]
    if shown is not None:shown.update(seen|rejected)
    if bad is not None:bad.update(rejected)
    require(rows,'no verified final')
    return rows

def scored_final(item,fields,d,event,today):
    stamp=civil(fields[3])
    require(day(event['start'])<=stamp<=min(today,day(event['end'])),'match date')
    sides=list(item.find('span','team'))
    require(len(sides)==2 and not ({'withdrawn','cancelled','revoked'} & item.classes)
            and item.attrs.get('data-status','finished')=='finished','disputed result')
    require(all(not {'lost','won'}<=v.classes for v in sides),'conflicting result')
    players=[team(v,d) for v in sides]
    ids=[i for side in players for i,_ in side]
    require(len(ids)==len(set(ids)),'repeated player')
    score=item.one('span','score')
    games=score.text().split()
    if not 2<=len(games)<=3 or not all(re.fullmatch(r'\d{1,2}-\d{1,2}',g) for g in games):raise ValueError('unsupported final score')
    values=[tuple(map(int,g.split('-'))) for g in games]
    wins=[sum(a>b for a,b in values),sum(b>a for a,b in values)]
    require(score.one('span','games').text()==f'games {wins[0]}-{wins[1]}' and
            all(('won' in t.classes)==(wins[i]==2) for i,t in enumerate(sides)),'winner conflict')
    r=dict(date=stamp.isoformat(),round='Final',discipline=d,tournament=event['name'],
           source='Badmintok',source_url=event['source_url'])
    for i in range(2):
        r['p'+str(i+1)]=' / '.join(name for _,name in players[i])
        r['s'+str(i+1)]=' '.join(str(g[i]) for g in values)
    # Accept only a completed match fitting a supported scoring system. The change
    # to 15 points on 4 January 2027 decides a score that fits both, such as 21-19 21-19.
    new=dict(r,scoring=15)
    first,second=(new,r) if r['date']>='2027-01-04' else (r,new)
    try: return final(first,today)
    except ValueError:return final(second,today)
