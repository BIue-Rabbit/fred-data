"""Fred Rating System v0.1. Independent Elo, not BWF rankings.
Input: normalized JSON list, one completed match per row. No external dependencies.
"""
import argparse
import json
import math
from datetime import date
from pathlib import Path

DISCIPLINES = ('MS', 'WS', 'MD', 'WD', 'XD')

def rate(matches, k=32.0, minimum=5):
    if not math.isfinite(k) or k <= 0 or minimum < 1:
        raise ValueError('Invalid parameters')
    unique = {}
    for m in matches:
        mid = m['id']
        if not isinstance(mid, str) or not mid.strip():
            raise ValueError('Stable match ID required')
        day = date.fromisoformat(m['date']).isoformat()
        d = m['discipline']
        if d not in DISCIPLINES:
            raise ValueError(f'Unknown discipline: {d}')
        size = 1 if d in ('MS','WS') else 2
        sides = []
        for field in ('a','b'):
            ids = m[field]
            if not isinstance(ids,list) or len(ids)!=size or any(not isinstance(x,str) or not x.strip() for x in ids) or len(set(ids))!=size:
                raise ValueError(f'Invalid player IDs: {mid}')
            sides.append(tuple(sorted(ids)))
        if set(sides[0]) & set(sides[1]):
            raise ValueError(f'Player on both sides: {mid}')
        if m['winner'] not in ('a','b'):
            raise ValueError(f'Invalid winner: {mid}')
        winner = sides[0] if m['winner']=='a' else sides[1]
        a,b = sorted(sides)
        row=(day,d,a,b,winner)
        if mid in unique and unique[mid]!=row:
            raise ValueError(f'Conflicting duplicate: {mid}')
        unique[mid]=row
    ratings={}; counts={}; metrics={d:[] for d in DISCIPLINES}
    # Freeze ratings within a day: no invented intraday order or leakage.
    days={}
    for mid,row in sorted(unique.items()):
        days.setdefault(row[0],[]).append(row)
    for day,rows in sorted(days.items()):
        deltas={}
        for _,d,a,b,w in rows:
            ka,kb=(d,a),(d,b)
            ra,rb=ratings.get(ka,1500.),ratings.get(kb,1500.)
            p=1/(1+10**max(-300,min(300,(rb-ra)/400)))
            y=int(w==a); delta=k*(y-p)
            if counts.get(ka,0)>=minimum and counts.get(kb,0)>=minimum:
                metrics[d].append((p,y))
            for key,change in ((ka,delta),(kb,-delta)):
                deltas.setdefault(key,[]).append(change)
        for key,changes in deltas.items():
            ratings[key]=ratings.get(key,1500.)+math.fsum(changes)
            counts[key]=counts.get(key,0)+len(changes)
    out={'version':1,'model':'daily-batched Elo','k':k,'matches':len(unique),'through':max(days,default=None),'disciplines':{}}
    for d in DISCIPLINES:
        rows=[{'players':list(key[1]),'rating':round(r,2),'matches':counts[key],'provisional':counts[key]<minimum} for key,r in ratings.items() if key[0]==d]
        rows.sort(key=lambda r:(-r['rating'],r['players']))
        pred=metrics[d]; n=len(pred)
        out['disciplines'][d]={'rankings':rows,'evaluation':{'matches':n,'brier':sum((p-y)**2 for p,y in pred)/n if n else None,'log_loss':-sum(math.log(max(1e-15,p if y else 1-p)) for p,y in pred)/n if n else None}}
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path); p.add_argument('output',type=Path); p.add_argument('--k',type=float,default=32)
    args=p.parse_args(); data=json.loads(args.input.read_text())
    if not isinstance(data,list) or not data: raise ValueError('Nonempty match list required')
    result=rate(data,args.k); tmp=args.output.with_suffix('.tmp'); tmp.write_text(json.dumps(result,indent=2)+'\n'); tmp.replace(args.output)
    print('Processed',result['matches'],'unique matches through',result['through'])
if __name__=='__main__': main()
