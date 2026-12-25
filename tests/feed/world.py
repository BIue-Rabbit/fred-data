"""An invented badminton site and chess site for offline tests. Names are made up. Nothing here uses the network."""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[2]
if not any(p.endswith('fred_public') for p in sys.path):
    sys.path[:0]=[str(ROOT/'scripts/fred_public'),str(ROOT/'scripts')]
import transport
import badmintok as bm

OLD_ROBOTS='User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: https://badmintok.my/sitemap.xml\n'
# The layout seen on 24 December 2026, with fewer names.
NEW_ROBOTS='''User-Agent: *
Allow: /
Disallow: /api/

User-Agent: Claude-User
User-Agent: bingbot
Allow: /
Disallow: /api/

User-Agent: GPTBot
User-Agent: ClaudeBot
User-Agent: CCBot
Disallow: /

Sitemap: https://badmintok.my/sitemap.xml
'''


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)

def civil(d):
    return f'{d.day} {d:%b %Y}'

def tile(path,name,start,end,level,extra=''):
    return (f'<a class="tile" href="{path}"{extra}><span class="ttl">{name}</span>'
            f'<span class="sub">{civil(start)} to {civil(end)} · Town, Country</span><span class="chip">{level}</span></a>')

def finals(name,end,score='21-15 21-10',only=bm.DISC,odd=''):
    page=f'<main><h1>{name}</h1>'
    left,right=[sum(int(g.split('-')[i])>int(g.split('-')[1-i]) for g in score.split()) for i in (0,1)]
    for d in only:
        def side(n,won):
            words=('amber','birch','cedar','dogwood')[0 if n==10 else 2:][:2 if d[1]=='D' else 1]
            people=''.join(f'<a href="/players/{w}-example-{n+i}">x</a>' for i,w in enumerate(words))
            return f'<span class="team {"won" if won else "lost"}">{people}</span>'
        page+=(f'<li class="match {odd if d=="MS" else ""}"><div class="meta"><span>a</span><span>b</span><span>{d} Final</span>'
               f'<span>{civil(end)}</span></div>{side(10,left>right)}{side(20,right>left)}'
               f'<span class="score">{score}<span class="games">games {left}-{right}</span></span></li>')
    return page+'</main>'

def rankings(issue,shift=0,doc=None):
    """Invented names, or the rows of a published file when doc is given."""
    page=f'<main><p class="lede">The ranking, published {civil(issue)}.</p>'
    for d,title in zip(bm.DISC,bm.HEADINGS):
        page+=f'<h2 class="h3">{title} · top 50</h2><ol class="rows">'
        rows=doc['lists'][d]['rows'] if doc else [
            dict(rank=i,name=f'Player {d} {i}'+(f' / Partner {d} {i}' if d[1]=='D' else ''),country='DEN',points=100000-i*100+shift,move=0)
            for i in range(1,11 if d=='MS' else 6)]
        for r in rows:
            move=('▲' if r['move']>0 else '▼')+str(abs(r['move'])) if r['move'] else '–'
            page+=(f'<li><span class="pos">{r["rank"]}</span><span class="t">{r["name"]}<span class="sub">{r["country"]} · {r["points"]:,} pts</span></span>'
                   f'<span class="mv">{move}</span></li>')
        page+='</ol>'
    return page+'</main>'


class Answer:
    status=200
    def __init__(self,url,body):
        self.url,self.body=url,body if isinstance(body,bytes) else body.encode()
    def geturl(self):return self.url
    def getheader(self,key):return str(len(self.body)) if key=='Content-Length' else None
    def read(self,n):return self.body[:n]
    def __enter__(self):return self
    def __exit__(self,*args):pass


class Web:
    """pages maps a full URL to text, bytes, a status code or an exception. A list there gives one answer per visit."""
    def __init__(self,pages,strict=True):
        self.pages,self.calls,self.strict=pages,[],strict
    def __call__(self,request,timeout):
        url=request.full_url
        self.calls.append(url)
        found=self.pages(url) if callable(self.pages) else self.pages.get(url,404)
        if isinstance(found,list) and not callable(self.pages):found=found.pop(0) if len(found)>1 else found[0]
        if isinstance(found,int):raise HTTPError(url,found,'refused',{},None)
        if isinstance(found,BaseException):raise found
        return Answer(url,found if isinstance(found,(str,bytes)) else json.dumps(found))

def client(pages):
    c=transport.Public()
    c.open=Web(pages)
    return c


class Clock:
    """Stands in for the time module inside transport, so tests never wait."""
    def __init__(self):self.now,self.slept=1000.0,[]
    def monotonic(self):return self.now
    def sleep(self,n):self.slept.append(n);self.now+=n
