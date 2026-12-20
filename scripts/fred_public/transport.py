"""Only fixed public HTTPS origins, no authentication, redirects, cookies or provider APIs with keys."""
import json
import re
import time
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError, URLError
from feed_checks import require, unique
from badmintok import BASE, EVENT
from standings import BID

LIST='https://lichess.org/api/broadcast/top'
AGENT='FredSports/1.0 (+https://github.com/BIue-Rabbit/fred-data)'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('redirect blocked')


class Public:
    def __init__(self):
        self.open=build_opener(NoRedirect()).open
        self.last=0
        self.denied=set()
        self.robots=None
        self.budget=15
        self.table_retry=True

    def get(self,url,limit):
        host=url.split('/')[2]
        require(host not in self.denied and self.budget>0,'paused')
        self.budget-=1
        time.sleep(max(0,self.last+1.25-time.monotonic()))
        req=Request(url,headers={'User-Agent':AGENT,'Accept-Encoding':'identity',
                   'Accept':'application/json' if host=='lichess.org' else 'text/html,text/plain'})
        try:
            with self.open(req,timeout=14) as r:
                require(r.status==200 and r.geturl()==url,'status')
                b=r.read(limit+1)
                require(0<len(b)<=limit and b'\0' not in b,'body')
                if r.getheader('Content-Length') is not None:
                    require(len(b)==int(r.getheader('Content-Length')),'short read')
                return b.decode('utf-8-sig')
        except HTTPError as e:
            if e.code in (401,403,429):self.denied.add(host)
            raise
        finally:
            self.last=time.monotonic()

    def chess(self,bid=None):
        require(bid is None or BID.fullmatch(bid),'bad ID')
        url=LIST if bid is None else 'https://lichess.org/broadcast/'+bid+'/players'
        return json.loads(self.get(url,2_000_000),object_pairs_hook=unique)

    def _table_get(self,path,limit):
        # One spare attempt across the whole badminton check. Never retry
        # HTTP responses, policy errors, invalid bodies or TLS refusals.
        try:
            return self.get(BASE+path,limit)
        except (URLError,TimeoutError,ConnectionResetError) as err:
            reason=err.reason if isinstance(err,URLError) else err
            if (isinstance(err,HTTPError) or not self.table_retry or self.budget<=0 or
                    not isinstance(reason,(TimeoutError,ConnectionResetError))):
                raise
            self.table_retry=False
            time.sleep(15)
            return self.get(BASE+path,limit)

    def table(self,path):
        require(path=='/rankings' or re.fullmatch('/tournaments/20[0-9]{2}',path)
                or EVENT.fullmatch(path),'table path')
        if self.robots is None:
            self.robots=RobotFileParser()
            text=self._table_get('/robots.txt',64000)
            # Fail closed on changes to the current simple public policy, including
            # any new restriction that urllib's first-match parser might overlook.
            rules=[l.split('#')[0].strip().lower() for l in text.splitlines() if l.split('#')[0].strip()]
            require('user-agent: *' in rules and 'allow: /' in rules and all(
                l.startswith(('user-agent:','sitemap:')) or l in ('allow: /','disallow: /api/')
                for l in rules),'robots policy changed')
            self.robots.parse(text.splitlines())
        require(self.robots.can_fetch(AGENT,BASE+path),'robots refusal')
        return self._table_get(path,4_000_000)

    def second_page(self):
        return json.loads(self.get(LIST+'?page=2',2_000_000),object_pairs_hook=unique)

    def tour(self,bid):
        require(isinstance(bid,str) and BID.fullmatch(bid),'bad ID')
        return json.loads(self.get('https://lichess.org/api/broadcast/'+bid,400_000),
                          object_pairs_hook=unique)
