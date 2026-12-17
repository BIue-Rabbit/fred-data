"""Probe public badminton news sources. No article bodies or publication.
Reports RSS/Atom availability, dated headlines and article-link candidates.
No API keys, paid endpoints, login or anti-bot bypass.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,urlopen
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

AGENT='FredNewsResearch/1.0'
MAX_BYTES=2_000_000
SOURCES=[
    ('BWF','https://bwfbadminton.com/','https://bwfbadminton.com/feed/'),
    ('BWF World Tour','https://bwfworldtour.bwfbadminton.com/','https://bwfworldtour.bwfbadminton.com/feed/'),
    ('Badminton Europe','https://badmintoneurope.com/',''),
    ('Badminton World Tour (independent)','https://badmintonworldtour.com/category/news/','https://badmintonworldtour.com/category/news/feed/'),
    ('BadmintonPeople','https://www.badmintonpeople.com/badminton-news/',''),
    ('BadmintonPlanet','https://www.badmintonplanet.com/','https://www.badmintonplanet.com/feed/'),
    ('Olympics badminton','https://www.olympics.com/ioc/badminton-world-federation',''),
]
ROBOTS={}


def clean(s): return ' '.join(s.split())


def allowed(url):
    p=urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname: return False
    root=f'{p.scheme}://{p.netloc}'
    if root not in ROBOTS:
        parser=RobotFileParser(); parser.set_url(root+'/robots.txt')
        try:
            with urlopen(Request(parser.url,headers={'User-Agent':AGENT}),timeout=10) as r:
                body=r.read(128_000)
                parser.parse(body.decode('utf-8','replace').splitlines())
        except HTTPError as e:
            if e.code in (404,410): parser.parse([])
            else: return False
        except (OSError,ValueError): return False
        ROBOTS[root]=parser
    return ROBOTS[root].can_fetch(AGENT,url)


def fetch(url):
    if not allowed(url): raise PermissionError('robots unavailable or disallows URL')
    req=Request(url,headers={'User-Agent':AGENT,'Accept':'application/rss+xml, application/atom+xml, text/html, application/xml;q=0.9,*/*;q=0.2'})
    with urlopen(req,timeout=18) as r:
        content=r.read(MAX_BYTES+1)
        if len(content)>MAX_BYTES: raise ValueError('response exceeds probe size limit')
        return r.geturl(),r.headers.get('Content-Type',''),content


class Index(HTMLParser):
    def __init__(self,base):
        super().__init__(convert_charrefs=True)
        self.base=base; self.feeds=[]; self.links=[]; self.link=None; self.parts=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='link' and 'alternate' in (a.get('rel') or '').split() and any(x in (a.get('type') or '') for x in ('rss','atom')):
            if a.get('href'): self.feeds.append(urljoin(self.base,a['href']))
        if tag=='a' and a.get('href'):
            self.link=urljoin(self.base,a['href']); self.parts=[]
    def handle_data(self,data):
        if self.link: self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.link:
            title=clean(' '.join(self.parts))
            url=self.link; path=urlsplit(url).path.lower()
            if 12<=len(title)<=180 and urlsplit(url).scheme=='https' and re.search(r'/news-single/|/news/[^/]+|/en/web/guest/w/|/w/[^/]+|/\d{4}/\d{2}/|/[a-z0-9]+(?:-[a-z0-9]+){3,}/?$',path):
                self.links.append({'title':title,'url':url})
            self.link=None; self.parts=[]


def local(tag): return tag.rsplit('}',1)[-1].lower()


def parse_date(s):
    if not s: return None
    try:
        try: d=parsedate_to_datetime(s)
        except (ValueError,TypeError): d=datetime.fromisoformat(s.replace('Z','+00:00'))
        # A timezone-less timestamp is treated as unknown, not guessed.
        if d.tzinfo is None: return None
        return d.astimezone(timezone.utc).isoformat()
    except (ValueError,TypeError,OverflowError): return None


def parse_feed(content,base):
    # Reject DTD/entity declarations before XML parsing.
    if b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():
        raise ValueError('XML declarations not supported')
    root=ET.fromstring(content)
    if local(root.tag) not in ('rss','feed','rdf'): raise ValueError('not RSS or Atom')
    rows=[]
    for node in root.iter():
        if local(node.tag) not in ('item','entry'): continue
        fields={local(n.tag):n for n in node}
        def value(k):
            n=fields.get(k)
            return clean(''.join(n.itertext())) if n is not None else ''
        title=value('title'); link=''
        for n in node:
            if local(n.tag)=='link' and n.attrib.get('rel','alternate')=='alternate':
                link=n.attrib.get('href') or (n.text or '').strip()
                if link: break
        link=urljoin(base,link) if link else ''
        published=parse_date(value('pubdate') or value('published') or value('date'))
        if title and urlsplit(link).scheme=='https':
            rows.append({'title':title[:180],'url':link,'published':published})
    return rows


def probe(name,index,fallback):
    print('\nSOURCE:',name,flush=True)
    links=[]; feeds=[]
    try:
        url,kind,content=fetch(index)
        p=Index(url); p.feed(content.decode('utf-8','replace'))
        links=list({x['url']:x for x in p.links}.values())
        print('Index:',kind,'bytes',len(content),'link candidates',len(links),flush=True)
        print('Sample links (dates unverified):',json.dumps(links[:4],ensure_ascii=False),flush=True)
        feeds=p.feeds
    except Exception as e:
        print('Index unavailable:',type(e).__name__,str(e)[:200],flush=True)
    if fallback: feeds.append(fallback)
    # Limit to two same-publisher feed candidates. Don't follow arbitrary feed
    # discovery URLs to unrelated domains.
    hostname=urlsplit(index).hostname
    candidates=[u for u in dict.fromkeys(feeds) if urlsplit(u).scheme=='https' and urlsplit(u).hostname==hostname][:2]
    for feed in candidates:
        try:
            url,kind,body=fetch(feed); rows=parse_feed(body,url)
            dated=[r for r in rows if r['published']]
            print('Feed:',feed,'items',len(rows),'dated',len(dated),flush=True)
            print('Sample dated headlines:',json.dumps(dated[:5],ensure_ascii=False),flush=True)
        except Exception as e:
            print('Feed unavailable:',feed,type(e).__name__,str(e)[:200],flush=True)


def self_test():
    sample=b'<rss version="2.0"><channel><item><title>Player returns</title><link>https://example.com/news/player-returns</link><pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
    assert parse_feed(sample,'https://example.com')[0]['published']=='2026-12-16T10:00:00+00:00'
    atom=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Final result</title><link href="https://example.com/result"/><published>2026-12-16T12:00:00+02:00</published></entry></feed>'
    assert parse_feed(atom,'https://example.com')[0]['published']=='2026-12-16T10:00:00+00:00'
    assert parse_date('2026-12-16') is None
    p=Index('https://example.com/'); p.feed('<link rel="alternate" type="application/rss+xml" href="/feed/"><a href="/news-single/title">An interesting article</a>')
    assert p.feeds==['https://example.com/feed/'] and len(p.links)==1
    print('News parser tests passed.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--self-test',action='store_true'); args=ap.parse_args()
    self_test()
    if not args.self_test:
        for source in SOURCES: probe(*source)
        print('Probe only. No news published.')
