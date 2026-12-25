"""Only fixed public HTTPS origins, no authentication, redirects, cookies or provider APIs with keys."""
import json
import re
import socket
import time
from http.client import IncompleteRead
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError
from robots import Rules, LIMIT as ROBOTS_LIMIT
from feed_checks import require, unique
from badmintok import BASE, EVENT
from standings import BID

LIST='https://lichess.org/api/broadcast/top'
AGENT='FredSports/1.0 (+https://github.com/BIue-Rabbit/fred-data)'
TOKEN=AGENT.split('/')[0]  # The name a site would use in robots.txt.
GAP=1.25  # Seconds between any two requests, unless a site asks for longer.
PATIENCE=180  # Most seconds one run may spend waiting because a site asked for it.


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('redirect blocked')


class Public:
    def __init__(self):
        self.open=build_opener(NoRedirect()).open
        self.last=0
        self.denied=set()
        self.robots=None
        self.robots_failed=False
        self.gap={}
        self.patience=PATIENCE
        self.budget=15
        self.spare={'badmintok.my','lichess.org'}  # One repeat each per run.

    def pause(self,host):
        wait=max(0,self.last+max(GAP,self.gap.get(host,0))-time.monotonic())
        if wait>GAP:
            require(wait<=self.patience,'site asks for a slower pace than this run allows')
            self.patience-=wait
        time.sleep(wait)

    def get(self,url,limit):
        host=url.split('/')[2]
        rules=url.endswith('/robots.txt')
        require(host not in self.denied and self.budget>0,'paused')
        self.pause(host)
        self.budget-=1
        req=Request(url,headers={'User-Agent':AGENT,'Accept-Encoding':'identity',
                   'Accept':'application/json' if host=='lichess.org' else 'text/html,text/plain'})
        try:
            with self.open(req,timeout=14) as r:
                require(r.status==200 and r.geturl()==url,'status')
                b=r.read(limit+1)
                size=r.getheader('Content-Length')
                if rules:
                    # Odd bytes and extra length must not stop the rules being read.
                    require(size is None or len(b)>=min(int(size),limit+1),'short read')
                    # Unreadable rules are no answer, not permission.
                    require(b'\0' not in b and b[:2]!=b'\x1f\x8b','robots.txt is not text')
                    return b.decode('utf-8-sig','replace')
                require(0<len(b)<=limit and b'\0' not in b,'body')
                require(size is None or len(b)==int(size),'short read')
                return b.decode('utf-8-sig')
        except HTTPError as e:
            if e.code in (401,403,429):self.denied.add(host)
            raise
        finally:
            self.last=time.monotonic()

    def fetch(self,url,limit):
        # One spare attempt per site and run, for a dropped connection or a
        # server fault only. Never for a refusal, bad data or a TLS problem.
        try:
            return self.get(url,limit)
        except (OSError,IncompleteRead) as err:
            reason=err.reason if type(err) is URLError else err
            passing=(err.code in (500,502,503,504) and not (err.headers or {}).get('Retry-After')
                     if isinstance(err,HTTPError) else
                     isinstance(reason,(TimeoutError,ConnectionError,socket.gaierror,IncompleteRead)))
            host=url.split('/')[2]
            if not passing or host not in self.spare or self.budget<=0:raise
            self.spare.discard(host)
            time.sleep(15)
            return self.get(url,limit)

    def chess(self,bid=None):
        require(bid is None or BID.fullmatch(bid),'bad ID')
        url=LIST if bid is None else 'https://lichess.org/broadcast/'+bid+'/players'
        return json.loads(self.fetch(url,2_000_000),object_pairs_hook=unique)

    def policy(self):
        """Read the rules once per run (RFC 9309). No answer means no access, no file means no rules."""
        require(not self.robots_failed,'robots.txt unavailable')
        if self.robots is None:
            self.robots_failed=True
            try:
                text=self.fetch(BASE+'/robots.txt',ROBOTS_LIMIT)
            except HTTPError as err:
                # 401, 403 and 429 are refusals, so they stop the run like a server fault.
                if not 400<=err.code<500 or err.code in (401,403,429):raise
                text=''
            # A web page here is a fault page or a catch-all, not the rules.
            require(not text.lstrip().startswith('<'),'robots.txt is a web page')
            self.robots=Rules(text,TOKEN)
            self.gap[BASE.split('/')[2]]=self.robots.delay
            self.robots_failed=False
        return self.robots

    def table(self,path):
        require(path=='/rankings' or re.fullmatch('/tournaments/20[0-9]{2}',path)
                or EVENT.fullmatch(path),'table path')
        require(self.policy().allows(path),'robots refusal')
        return self.fetch(BASE+path,4_000_000)

    def second_page(self):
        return json.loads(self.fetch(LIST+'?page=2',2_000_000),object_pairs_hook=unique)

    def tour(self,bid):
        require(isinstance(bid,str) and BID.fullmatch(bid),'bad ID')
        return json.loads(self.fetch('https://lichess.org/api/broadcast/'+bid,400_000),
                          object_pairs_hook=unique)
