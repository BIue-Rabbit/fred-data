"""Fixed single-elimination draw probabilities. No invented tournament entries.

Input: {"slots":["unique player/pair IDs", null for byes, ...],
        "probabilities":{"A":{"B":0.65},...}}.
Only one orientation of each pair is needed; if both are supplied they must
complement each other. Every possible matchup must be supplied.
"""
import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path


def validate(data):
    slots=data['slots']; n=len(slots)
    if n<2 or n>128 or n&(n-1): raise ValueError('draw size must be a power of two, 2–128')
    ids=[x for x in slots if x is not None]
    if not ids or any(not isinstance(x,str) or not x for x in ids) or len(set(ids))!=len(ids):
        raise ValueError('invalid draw IDs')
    matrix=data['probabilities']; lookup={}
    for i,a in enumerate(ids):
        for b in ids[i+1:]:
            p=matrix.get(a,{}).get(b); q=matrix.get(b,{}).get(a)
            if p is None and q is None: raise ValueError(f'missing probability: {a} vs {b}')
            for v in (p,q):
                if v is not None and (not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1): raise ValueError('invalid probability')
            if p is not None and q is not None and abs(p+q-1)>1e-8: raise ValueError('asymmetric probability')
            p=p if p is not None else 1-q
            lookup[a,b]=p; lookup[b,a]=1-p
    return slots,lookup


def exact(data):
    slots,p=validate(data)
    levels=[{a:1.} if a is not None else {None:1.} for a in slots]
    output={a:{} for a in slots if a is not None}
    while len(levels)>1:
        nxt=[]
        for left,right in zip(levels[::2],levels[1::2]):
            winners=Counter()
            for a,x in left.items():
                for b,y in right.items():
                    if a is None: winners[b]+=x*y
                    elif b is None: winners[a]+=x*y
                    else:
                        winners[a]+=x*y*p[a,b]
                        winners[b]+=x*y*(1-p[a,b])
            nxt.append(dict(winners))
            for a,v in winners.items():
                if a is not None: output[a][f'last_{len(levels)//2}']=v
        levels=nxt
    return output


def simulate(data,n=20000,seed=2026):
    slots,p=validate(data); rng=random.Random(seed)
    out={a:Counter() for a in slots if a is not None}
    for _ in range(n):
        live=slots[:]
        while len(live)>1:
            nxt=[]
            for a,b in zip(live[::2],live[1::2]):
                w=b if a is None else a if b is None else a if rng.random()<p[a,b] else b
                if w is not None: out[w][f'last_{len(live)//2}']+=1
                nxt.append(w)
            live=nxt
    return {a:{k:v/n for k,v in c.items()} for a,c in out.items()}


def demo():
    return {
        'slots':['A','B','C','D','E',None,'F',None],
        'probabilities':{a:{b:.65 for b in 'ABCDEF'[i+1:]} for i,a in enumerate('ABCDEF')}}


def self_test():
    d=demo(); e=exact(d); s=simulate(d,30000)
    assert abs(sum(v.get('last_1',0) for v in e.values())-1)<1e-10
    assert e['E']['last_4']==1
    assert all(abs(v-s[a].get(k,0))<.025 for a,rs in e.items() for k,v in rs.items())
    print('Tournament simulation tests passed.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--draw',type=Path); ap.add_argument('--output',type=Path); ap.add_argument('--self-test',action='store_true'); a=ap.parse_args()
    if a.self_test: self_test()
    else:
        d=json.loads(a.draw.read_text()) if a.draw else demo()
        result={'demo':not bool(a.draw),'exact':exact(d),'monte_carlo_20000':simulate(d),
                'assumption':'fixed match probabilities, independent conditional outcomes; null slots are byes'}
        body=json.dumps(result,indent=2); print(body)
        if a.output: a.output.write_text(body+'\n')
