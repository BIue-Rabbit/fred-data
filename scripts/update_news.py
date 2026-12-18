"""Fred badminton news: dated links and evidence candidates, not rating changes.

Fetch public indexes and RSS at a small fixed request budget. Retain only
headline, source, link, publication date and conservative topic tags.
No article text is stored; no generated medical or match predictions.
"""
import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
import xml.etree.ElementTree as ET
from urllib.parse import urljoin
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from test_news_sources import Index, parse_feed, parse_date, allowed, clean, AGENT, MAX_BYTES

SOURCES = (
    ('BWF','https://bwfbadminton.com/',None),
    ('BWF World Tour','https://bwfworldtour.bwfbadminton.com/',None),
    ('Badminton Europe','https://badmintoneurope.com/',None),
    ('Badminton World Tour (independent)',None,'https://badmintonworldtour.com/feed/'),
    ('Olympics','https://www.olympics.com/ioc/badminton-world-federation',None),
)
HOSTS={'bwfbadminton.com','bwfworldtour.bwfbadminton.com',
       'bwfworldtourfinals.bwfbadminton.com','badmintoneurope.com',
       'badmintonworldtour.com','www.olympics.com'}
BWF_HOSTS={'bwfbadminton.com','bwfworldtour.bwfbadminton.com','bwfworldtourfinals.bwfbadminton.com'}
MAX_REQUESTS=32
INDEX_LIMIT=5
MAX_AGE=30
TOPICS={
    'withdrawal':r'\b(?:withdraws?|withdrawn|withdrawals?|pulls? out|pulled out|walkover)\b',
    'injury':r'\b(?:injur(?:y|ies|ed)|surgery|injury layoff)\b',
    'return':r'\b(?:comeback|returns? to (?:action|competition|court)|back on court)\b',
    'retirement':r'\b(?:announces retirement|retires? from badminton|ends? (?:his|her|their) career)\b',
    'partnership':r'\b(?:new partner(?:ship)?|split partnership|pair up|new pairing)\b',
    'results':r'\b(?:wins?|won|defeats?|downs?|beats?|champions?|finals?|semifinals?|title|silver|gold|results?|victory)\b',
    'tournament':r'\b(?:tournament|championships?|masters|open|world tour|schedule|draw|qualif(?:y|ication)|olympics?)\b',
    'ranking':r'\b(?:rankings?|world number one|seeding|seeds?)\b',
    'administrative':r'\b(?:sponsor(?:ship)?|equipment partner|title sponsor|named .* partner)\b',
}
SIGNALS={'withdrawal','injury','return','retirement','partnership'}


def canonical(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in HOSTS or p.username or p.password or p.port not in (None,443):
        return None
    return urlunsplit(('https',p.hostname,p.path.rstrip('/')+'/' if p.path!='/' else '/', '', ''))


def article_url(url):
    u=canonical(url)
    if not u: return None
    p=urlsplit(u); path=p.path
    if p.hostname in BWF_HOSTS: good=bool(re.match(r'/news-single/\d{4}/\d{2}/\d{2}/[^/]+/',path))
    elif p.hostname=='badmintoneurope.com': good=bool(re.match(r'/(?:en/web/guest/)?w/[^/]+/',path))
    elif p.hostname=='www.olympics.com': good=bool(re.match(r'/en/(?:la28/)?news/[^/]+/',path))
    else: good=bool(re.fullmatch(r'/[a-z0-9]+(?:-[a-z0-9]+){2,}/',path,re.I))
    return u if good else None


class GuardedRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not canonical(newurl) or not allowed(newurl):
            raise PermissionError('redirect outside permitted public sources')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class Client:
    def __init__(self):
        self.opener=build_opener(GuardedRedirect())
        self.requests=0
    def fetch(self,url):
        if self.requests>=MAX_REQUESTS: raise RuntimeError('request budget reached')
        if not canonical(url) or not allowed(url): raise PermissionError('URL or robots policy disallows fetch')
        self.requests+=1
        time.sleep(.5)
        with self.opener.open(Request(url,headers={'User-Agent':AGENT,
                   'Accept':'application/rss+xml, application/atom+xml, text/html, application/xml;q=0.9'}),
                   timeout=15) as r:
            data=r.read(MAX_BYTES+1)
            if len(data)>MAX_BYTES: raise ValueError('response too large')
            if not canonical(r.geturl()): raise PermissionError('unexpected final URL')
            return r.geturl(),data


def published(raw):
    if not raw: return None
    timestamp=parse_date(raw)
    if timestamp: return timestamp,'timestamp'
    # Accept a stated calendar date but do not invent timezone or hour.
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?)?',raw):
        try: return datetime.fromisoformat(raw).date().isoformat(),'date'
        except ValueError: pass
    return None


class Article(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titles=[]; self.dates=[]; self.descriptions=[]; self.ld=[]; self.in_ld=False; self.parts=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='meta':
            k=(a.get('property') or a.get('name') or a.get('itemprop') or '').lower()
            v=a.get('content') or ''
            if k in ('description','og:description','twitter:description') and v: self.descriptions.append(v)
            if k in ('og:title','twitter:title','headline') and v: self.titles.append(v)
            if k in ('article:published_time','datepublished','date.published','pubdate') and v: self.dates.append(v)
        if tag=='time' and (a.get('itemprop') or '').lower()=='datepublished' and a.get('datetime'):
            self.dates.append(a['datetime'])
        if tag=='script' and (a.get('type') or '').lower()=='application/ld+json':
            self.in_ld=True; self.parts=[]
    def handle_data(self,data):
        if self.in_ld: self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.in_ld:
            self.in_ld=False
            try: self.ld.append(json.loads(''.join(self.parts)))
            except (ValueError,RecursionError): pass
            self.parts=[]
    def fields(self):
        def walk(v):
            if isinstance(v,list):
                for i in v: yield from walk(i)
            elif isinstance(v,dict):
                types=v.get('@type',[])
                if isinstance(types,str): types=[types]
                if isinstance(types,list) and any(t in ('NewsArticle','Article','BlogPosting','ReportageNewsArticle','SportsArticle') for t in types):
                    yield v
                if '@graph' in v: yield from walk(v['@graph'])
        for root in self.ld:
            for a in walk(root):
                if isinstance(a.get('description'),str): self.descriptions.insert(0,a['description'])
                if isinstance(a.get('headline'),str): self.titles.insert(0,a['headline'])
                if isinstance(a.get('datePublished'),str): self.dates.insert(0,a['datePublished'])
        dates=[d for v in self.dates if (d:=published(v))]
        # Conflicting publication dates are not suitable for a dated feed.
        dayset={d[0][:10] for d in dates}
        date_value=next((d for d in dates if d[1]=='timestamp'),dates[0] if dates else None)
        if len(dayset)>1: date_value=None
        return clean(self.titles[0]) if self.titles else '',date_value


def url_date(url):
    p=urlsplit(url)
    if p.hostname not in BWF_HOSTS: return None
    m=re.match(r'/news-single/(\d{4})/(\d{2})/(\d{2})/',p.path)
    if not m: return None
    try: return datetime(*map(int,m.groups())).date().isoformat(),'url_date'
    except ValueError: return None


def topics(title):
    return [k for k,pat in TOPICS.items() if re.search(pat,title,re.I)]


class PlainText(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.parts=[]
    def handle_data(self,data): self.parts.append(data)

def excerpt(title,candidates):
    title_words=set(re.findall(r'\w+',title.casefold()))
    for candidate in candidates:
        parser=PlainText(); parser.feed(candidate[:4000]); plain=clean(' '.join(parser.parts))
        words=plain.split()
        if len(words)<7: continue
        if len(set(re.findall(r'\w+',plain.casefold()))-title_words)<5: continue
        if re.search(r'\b(read more|all rights reserved|subscribe|cookie policy)\b',plain,re.I): continue
        text=' '.join(words[:18])
        return text[:210]+('…' if len(words)>18 or len(text)>210 else '')
    return ''

def feed_descriptions(content,base):
    if b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper(): return {}
    root=ET.fromstring(content); out={}
    for node in root.iter():
        if node.tag.rsplit('}',1)[-1].lower() not in ('item','entry'): continue
        link=''; descriptions=[]
        for field in node:
            key=field.tag.rsplit('}',1)[-1].lower()
            if key=='link' and field.get('rel','alternate')=='alternate':
                link=field.get('href') or (field.text or '').strip()
            if key in ('description','summary'): descriptions.append(''.join(field.itertext()))
        if link:
            u=article_url(urljoin(base,link))
            if u: out[u]=descriptions
    return out

def context_label(tags):
    if SIGNALS.intersection(tags): return 'Player status report - needs verification'
    if 'ranking' in tags: return 'Ranking or seeding context'
    if 'results' in tags: return 'Recent competition context'
    if 'tournament' in tags: return 'Tournament or draw context'
    return 'General badminton context'

def record(source,title,url,dt,now,descriptions=()):
    if not dt or not article_url(url): return None
    title=clean(title)
    if not 8<=len(title)<=250: return None
    value,precision=dt
    when=datetime.fromisoformat(value)
    if when.tzinfo is None: when=when.replace(tzinfo=timezone.utc)
    if when>now+timedelta(minutes=5) or when<now-timedelta(days=MAX_AGE): return None
    tags=topics(title)
    if 'administrative' in tags and not SIGNALS.intersection(tags): return None
    if not tags: tags=['general']
    u=article_url(url)
    return {'id':hashlib.sha256(u.encode()).hexdigest()[:20],
            'source':source,'title':title,'url':u,'published':value,
            'date_precision':precision,'topics':tags,
            'review_candidate':bool(SIGNALS.intersection(tags)) and precision!='url_date',
            'excerpt':excerpt(title,descriptions),'context':context_label(tags)}


def collect(client,now):
    items={}; seen=set(); status=[]
    for source,index,feed in SOURCES:
        results={'source':source,'candidates':0,'accepted':0,'undated':0,'errors':0}
        try:
            if feed:
                url,body=client.fetch(feed)
                candidates=parse_feed(body,url)[:12]
                descriptions_by_url=feed_descriptions(body,url)
            else:
                url,body=client.fetch(index)
                p=Index(url); p.feed(body.decode('utf-8','replace'))
                candidates=list({article_url(r['url']):r for r in p.links if article_url(r['url'])}.values())[:INDEX_LIMIT]
        except Exception as e:
            results['errors']+=1
            print(source,'index/feed error:',type(e).__name__,str(e)[:160],flush=True)
            status.append(results); continue
        results['candidates']=len(candidates)
        for candidate in candidates:
            u=article_url(candidate['url'])
            if not u or u in seen: continue
            title=candidate['title']; dt=None; descriptions=[]
            try:
                if feed:
                    dt=published(candidate.get('published')); descriptions=descriptions_by_url.get(u,[])
                else:
                    final,body=client.fetch(u)
                    if not article_url(final): raise ValueError('not an article')
                    u=article_url(final)
                    parser=Article(); parser.feed(body.decode('utf-8','replace'))
                    official_title,dt=parser.fields()
                    title=official_title or title; descriptions=parser.descriptions
                    if not dt: dt=url_date(u)
                if not dt: results['undated']+=1; continue
                r=record(source,title,u,dt,now,descriptions)
                if r:
                    seen.add(u)
                    items[r['id']]=r; results['accepted']+=1
            except Exception as e:
                results['errors']+=1
                print(source,'article error:',type(e).__name__,str(e)[:160],flush=True)
                if getattr(e,'code',None) in (403,429) or isinstance(e,PermissionError): break
        status.append(results)
    # Exact URL deduplication (cross-publisher headlines are separate evidence).
    rows=sorted(items.values(),key=lambda r:(r['published'],r['id']),reverse=True)[:30]
    return {'schema':1,'generated_at':now.isoformat(),'status':status,
            'items':rows,'prediction_adjustments_enabled':False}


def self_test():
    now=datetime(2026,12,18,tzinfo=timezone.utc)
    p=Article()
    p.feed('<meta property="og:title" content="Player withdraws from final"><script type="application/ld+json">{"@type":"NewsArticle","datePublished":"2026-12-17T14:00:00+02:00"}</script>')
    title,dt=p.fields()
    url='https://bwfbadminton.com/news-single/2026/12/17/player-withdraws/'
    r=record('BWF',title,url,dt,now)
    assert r['review_candidate'] and r['published']=='2026-12-17T12:00:00+00:00'
    assert record('BWF',title,url,None,now) is None
    assert record('BWF',title,url,('2027-01-01','date'),now) is None
    assert record('BWF','BWF names equipment partner',url,dt,now) is None
    assert article_url('https://bwfbadminton.com.evil.example/news-single/2026/12/17/a/') is None
    assert article_url('https://www.olympics.com/ioc/badminton-world-federation') is None
    assert url_date(url)==('2026-12-17','url_date')
    assert not record('BWF',title,url,url_date(url),now)['review_candidate']
    assert published('2026-12-17')==('2026-12-17','date')
    p=Article(); p.feed('<meta property="article:published_time" content="2026-12-16T00:00:00Z"><meta itemprop="datePublished" content="2026-12-17">')
    assert p.fields()[1] is None
    assert excerpt('Player wins', ['The player won after three closely contested games in the opening round of the tournament.'])
    assert not excerpt('Player wins', ['Player wins'])
    print('News updater self-tests passed.')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test',action='store_true')
    ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    if args.self_test: self_test(); return
    if args.output is None: ap.error('--output required for collection')
    client=Client(); data=collect(client,datetime.now(timezone.utc))
    print('Requests:',client.requests,flush=True)
    for result in data['status']: print(json.dumps(result),flush=True)
    print('Accepted headlines:',len(data['items']),flush=True)
    for item in data['items']: print(json.dumps(item,ensure_ascii=False),flush=True)
    if not data['items']: raise RuntimeError('No dated news; no output written')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(args.output)
    print('Preview written; no GitHub data updates or prediction adjustments.')


if __name__=='__main__': main()
