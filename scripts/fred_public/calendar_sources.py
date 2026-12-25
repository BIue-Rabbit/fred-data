"""Independent daily calendar job. Optional previous federation pages require reviewed permission."""
from http.client import HTTPException
from urllib.parse import urlsplit
from feed_checks import require
from robots import Rules, LIMIT
from transport import TOKEN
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
                raw=source.get('https://'+host+'/robots.txt',LIMIT)
                require(not raw.lstrip().startswith('<'),'robots.txt is a web page')
                robots[host]=Rules(raw,TOKEN)
                if hasattr(source,'gap'):source.gap[host]=robots[host].delay
            path=urlsplit(url)
            require(robots[host] and robots[host].allows(path.path+('?'+path.query if path.query else '')),'source not approved')
            yield parse(source.get(url,4_000_000))
        except (ValueError,TypeError,OSError,HTTPException,AttributeError,IndexError,KeyError,OverflowError):
            yield None
