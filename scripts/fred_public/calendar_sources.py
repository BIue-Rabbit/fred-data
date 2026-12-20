"""Independent daily calendar job. Optional previous federation pages require reviewed permission."""
from http.client import HTTPException
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit
from feed_checks import require
from transport import AGENT
import update_calendar as legacy

def refresh(source,today,allow):
    tasks=[]
    if 'fide' in allow:tasks.append((legacy.FIDE_URL,legacy.fide_discover))
    if 'bwf' in allow:
        for y in range(today.year,today.year+3):
            tasks.append((legacy.BWF_URL.format(year=y),lambda raw,y=y:legacy.bwf_discover(raw,y)))
    robots={}
    for url,parse in tasks:
        host=urlsplit(url).netloc
        try:
            if host not in robots:
                robots[host]=None
                raw=source.get('https://'+host+'/robots.txt',64000)
                lines=[s.split('#')[0].strip().lower() for s in raw.splitlines() if s.split('#')[0].strip()]
                require('user-agent: *' in lines and all(s in ('user-agent: *','allow: /','disallow:')
                    or s.startswith('sitemap:') for s in lines),'policy requires review')
                policy=RobotFileParser()
                policy.parse(raw.splitlines())
                robots[host]=policy
            require(robots[host] and robots[host].can_fetch(AGENT,url),'source not approved')
            yield parse(source.get(url,4_000_000))
        except (ValueError,TypeError,OSError,HTTPException,AttributeError,IndexError,KeyError,OverflowError):
            yield None
