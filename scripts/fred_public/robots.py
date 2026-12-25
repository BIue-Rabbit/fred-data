"""robots.txt rules as RFC 9309 defines them. Standard library only, no network."""
import re

LIMIT=512*1024  # RFC 9309 asks for at least 500 KiB. Anything after it is not read.
_KEEP=frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~')


def _normal(path):
    """Compare paths in one percent-encoded form."""
    def decode(m):
        c=chr(int(m[1],16))
        return c if c in _KEEP else m[0].upper()
    path=re.sub('%([0-9A-Fa-f]{2})',decode,path)
    return ''.join(c if '!'<=c<='~' else ''.join('%%%02X'%b for b in c.encode('utf-8','replace')) for c in path)


def _matches(pattern,path):
    end=pattern.endswith('$')
    parts=(pattern[:-1] if end else pattern).split('*')
    if not path.startswith(parts[0]):return False
    at=len(parts[0])
    for part in parts[1:-1]:
        i=path.find(part,at)
        if i<0:return False
        at=i+len(part)
    if len(parts)==1:return not end or at==len(path)
    last=parts[-1]
    if end:return len(path)-len(last)>=at and path.endswith(last)
    return path.find(last,at)>=0


def _seconds(key,value):
    """Crawl-delay and Request-rate are not in the RFC, but they are still a request to go slowly."""
    if key=='crawl-delay':
        m=re.fullmatch(r'(\d{1,6}(?:\.\d{1,6})?)',value)
        return float(m[1]) if m else 0
    m=re.match(r'(\d{1,6})\s*/\s*(\d{1,6})\s*([smhd]?)(?:\s|$)',value.lower())
    if not m or not int(m[1]):return 0
    return int(m[2])*{'':1,'s':1,'m':60,'h':3600,'d':86400}[m[3]]/int(m[1])


class Rules:
    """The one set of rules that applies to a crawler, chosen by its product token."""
    def __init__(self,text,token):
        token=token.casefold()
        own=dict(found=False,rules=[],delay=0)
        everyone=dict(found=False,rules=[],delay=0)
        agents=[]
        started=True
        data=text.removeprefix('\ufeff').encode('utf-8','replace')
        lines=re.split('\r\n|\r|\n',data[:LIMIT].decode('utf-8','ignore'))
        if len(data)>LIMIT:lines.pop()  # Half a line could mean something else.
        for line in lines:
            key,colon,value=line.split('#',1)[0].partition(':')
            key,value=key.strip().casefold(),value.strip()
            if not colon:continue
            if key=='user-agent':
                if started:agents,started=[],False
                m=re.match('[A-Za-z_-]+',value)
                if value.startswith('*'):agents.append(everyone)
                elif m and m[0].casefold()==token:agents.append(own)
                for group in agents:group['found']=True
            elif key in ('allow','disallow'):
                # Rules before the first user-agent line belong to nobody.
                started=True
                if not value:continue
                if key=='disallow' and value[0] not in '/*':value='/'+value
                for group in agents:group['rules'].append((_normal(value),key=='allow'))
            elif key in ('crawl-delay','request-rate'):
                # Other records must not end a group (RFC 9309, 2.2.4).
                for group in agents:group['delay']=max(group['delay'],_seconds(key,value))
        chosen=own if own['found'] else everyone
        self.rules,self.delay=chosen['rules'],chosen['delay']

    def allows(self,path):
        """The longest matching rule wins. Allow wins a tie. No match means allowed."""
        if path=='/robots.txt':return True
        path=_normal(path)
        best=max(((len(p),allow) for p,allow in self.rules if _matches(p,path)),default=(0,True))
        return best[1]
