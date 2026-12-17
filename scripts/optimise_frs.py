"""FRS research: chronological Elo parameter selection. No player data published."""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from itertools import product
from pathlib import Path
from import_history import load
from frs import DISCIPLINES

VALIDATION = '2019-01-01'
TEST = '2024-01-01'
MINIMUM = 5
GRID = list(product((8,16,24,32,48,64), (300,400,500,600)))


def prepare(matches):
    groups = {d: defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        groups[m['discipline']][m['date']].append((tuple(m['a']), tuple(m['b']), int(m['winner']=='a')))
    return {d: sorted(days.items()) for d,days in groups.items()}


def evaluate(days, k, scale, end=None):
    ratings, counts = {}, {}
    metrics = {p: [0,0.,0.,0.] for p in ('validation','test')}
    for day, rows in days:
        if end and day >= end: break
        period = 'test' if day >= TEST else 'validation' if day >= VALIDATION else None
        delta = defaultdict(list)
        for a,b,y in rows:
            diff = (ratings.get(b,1500.)-ratings.get(a,1500.))/scale
            p = 1/(1+10**max(-300,min(300,diff)))
            if period and min(counts.get(a,0),counts.get(b,0)) >= MINIMUM:
                s=metrics[period]; s[0]+=1; s[1]+=(p-y)**2
                s[2]-=math.log(max(1e-15,p if y else 1-p))
                s[3]+=0.5 if p==0.5 else int((p>0.5)==bool(y))
            change=k*(y-p)
            delta[a].append(change); delta[b].append(-change)
        for entity,changes in delta.items():
            ratings[entity]=ratings.get(entity,1500.)+math.fsum(changes)
            counts[entity]=counts.get(entity,0)+len(changes)
    return {p: dict(matches=n,brier=b/n if n else None,log_loss=l/n if n else None,accuracy=a/n if n else None) for p,(n,b,l,a) in metrics.items()}


def experiment(matches):
    output={}
    for d,days in prepare(matches).items():
        candidates=[]
        for k,scale in GRID:
            v=evaluate(days,k,scale,end=TEST)['validation']
            if v['matches']: candidates.append((v['log_loss'],abs(scale-400),k,scale,v))
        if not candidates: raise ValueError(f'No validation matches: {d}')
        _,_,k,scale,v=min(candidates,key=lambda x:x[:4])
        baseline=evaluate(days,32,400)
        chosen=evaluate(days,k,scale)
        if not chosen['test']['matches']: raise ValueError(f'No test matches: {d}')
        assert baseline['test']['matches']==chosen['test']['matches']
        output[d]={'k':k,'scale':scale,'effective_k_at_scale_400':k*400/scale,'baseline':baseline,'selected':chosen}
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('csv',type=Path); args=p.parse_args()
    print('Dataset SHA256:',hashlib.sha256(args.csv.read_bytes()).hexdigest())
    matches=load(args.csv)
    print('Training: before',VALIDATION,'Validation:',VALIDATION,'to 2023-12-31','Test:',TEST,'onwards')
    for d,result in experiment(matches).items(): print(d,json.dumps(result))
    print('Research only; no rankings published.')

if __name__=='__main__': main()
