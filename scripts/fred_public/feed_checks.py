"""Shared schema-1 constraints. No network or credentials."""
from datetime import datetime, date, timezone
from urllib.parse import urlsplit
import json

def require(test, reason):
    if not test:
        raise ValueError(reason)

def wire(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')

def size(x,cap):
    require(len(wire(x))<=cap,'size limit')
    return x

def label(x,n):
    require(isinstance(x,str) and x.strip() and x.isprintable() and len(x.encode())<=n,'invalid text')
    return x.strip()

def link(x):
    u=urlsplit(label(x,300))
    require(u.scheme=='https' and u.hostname and not (u.username or u.password or '@' in u.netloc)
            and u.port in (None,443) and not u.query and not u.fragment and not any(c in x for c in ' \\'),'invalid link')
    host=u.hostname.lower().rstrip('.')
    require(host!='badmintonapi.com' and not host.endswith('.badmintonapi.com'),'no API redistribution')
    return x

def day(x):
    d=date.fromisoformat(x)
    require(d.isoformat()==x and 2024<=d.year<=2099,'civil date')
    return d

def instant(x):
    t=datetime.fromisoformat(x)
    require(t.utcoffset() is not None,'missing UTC offset')
    return t.astimezone(timezone.utc)

def observation(x,now):
    t=instant(x)
    require(t<=now,'future observation')
    return t

def unique(items):
    result={}
    for k,v in items:
        require(k not in result,'duplicate key')
        result[k]=v
    return result

def read(p):
    require(p.stat().st_size<=4_000_000,'local input too large')
    def invalid(_):
        raise ValueError('non-finite JSON')
    return json.loads(p.read_bytes(),object_pairs_hook=unique,parse_constant=invalid)
