"""Fred's editorial policy: world title cycle first, elite invitationals second.
Not an official universal importance ranking. Excludes low-priority filler.
"""
import re
from datetime import date

def priority(name):
    t=re.sub(r'[^a-z0-9]+',' ',name.casefold())
    if re.search(r'\b(junior|youth|cadet|amateur|senior|challengers|qualifiers?|u\d{1,2}|under \d+)\b',t): return 0
    if any(x in t for x in ('world chess championship','fide world championship','world championship match',
            'world rapid','world blitz','candidates tournament','fide candidates','world cup','grand swiss','chess olympiad','fide grand prix')):
        return 1
    if ('tata steel' in t and 'masters' in t) or any(x in t for x in ('norway chess','grand chess tour','sinquefield cup','superbet chess','superbet rapid','london chess classic','total chess world championship')):
        return 2
    return 0

def standings_key(e,today):
    p=priority(e['name'])
    a=date.fromisoformat(e['start']); b=date.fromisoformat(e['end'])
    state=0 if a<=today<=b else 1 if b<today else 2
    return (state,p or 99,-b.toordinal() if state==1 else a.toordinal(),e['id'])

if __name__=='__main__':
    assert priority('FIDE World Rapid & Blitz Championships')==1
    assert priority('Tata Steel Chess Masters')==2
    assert priority('Tata Steel Challengers')==0
    assert priority('Sunway Sitges Group A')==0
    print('Chess focus checks passed.')
