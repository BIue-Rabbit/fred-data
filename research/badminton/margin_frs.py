"""Experimental score-sensitive Elo. Research only; no individual data published."""
import argparse, csv, hashlib, json, math, re
from collections import defaultdict
from pathlib import Path
from import_history import load, normalize, name_id
from frs import DISCIPLINES

# was supposed to display badminton results
# anyway here is the statistical methodology

def share(score, winner):
    """Point share of team 1, only for complete standard best-of-three matches."""
    if not re.fullmatch(r'\s*\d+-\d+(?:\s+\d+-\d+){1,2}\s*', score or ''):
        return None
    games=[tuple(map(int,s.split('-'))) for s in score.split()]
    wins=[0,0]
    for a,b in games:
        hi,lo=max(a,b),min(a,b)
        if max(wins)==2 or not (21<=hi<=30 and (hi==21 and lo<=19 or 22<=hi<30 and hi-lo==2 or hi==30 and lo in (28,29))):
            return None
        wins[int(b>a)]+=1
    if wins[winner-1]!=2: return None
    return sum(a for a,b in games)/sum(a+b for a,b in games)

def scores(path):
    out={}; conflicts=set()
    with path.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            m=normalize(row); mid=m['id']
            q=share(row.get('score'),int(row['winner']))
            if q is None: continue
            if sorted(name_id(n) for n in row['team1'].split('/'))!=m['a']: q=1-q
            if mid in out and abs(out[mid]-q)>1e-10: conflicts.add(mid)
            out[mid]=q
    return {i:q for i,q in out.items() if i not in conflicts}

def prob(diff,scale): return 1/(1+10**max(-30,min(30,-diff/scale)))

def evaluate(days,k,weight,point_scale,end=None):
    ratings={}; counts={}; metrics=defaultdict(lambda:[0,0.,0.,0.])
    for day,rows in days:
        if end and day>=end: break
        period='2024+' if day>='2024-01-01' else '2019-2023' if day>='2019-01-01' else None
        changes=defaultdict(list)
        for a,b,y,q in rows:
            diff=ratings.get(a,1500)-ratings.get(b,1500)
            p=prob(diff,400)
            if period and min(counts.get(a,0),counts.get(b,0))>=5:
                s=metrics[period]; s[0]+=1; s[1]+=(p-y)**2; s[2]-=math.log(max(1e-15,p if y else 1-p)); s[3]+=0.5 if p==.5 else int((p>.5)==bool(y))
            # Composite residual, not an assertion that individual rallies are independent.
            residual=y-p
            if q is not None: residual=(1-weight)*residual+weight*(q-prob(diff,point_scale))
            change=k*residual
            changes[a].append(change); changes[b].append(-change)
        for e,ds in changes.items():
            ratings[e]=ratings.get(e,1500)+math.fsum(ds); counts[e]=counts.get(e,0)+len(ds)
    return {t:dict(matches=n,brier=b/n,log_loss=l/n,accuracy=a/n) for t,(n,b,l,a) in metrics.items()}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('csv',type=Path); args=p.parse_args()
    print('Dataset SHA256:',hashlib.sha256(args.csv.read_bytes()).hexdigest())
    matches=load(args.csv); qs=scores(args.csv); groups={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches: groups[m['discipline']][m['date']].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),qs.get(m['id'])))
    for d,group in groups.items():
        days=sorted(group.items()); total=sum(map(len,group.values())); valid=sum(q is not None for rows in group.values() for a,b,y,q in rows)
        base=[]; margin=[]
        for k in (16,32,48,64,96,128):
            for w,s in [(0,800)]+[(w,s) for w in (.25,.5,.75) for s in (600,1000,1600)]:
                v=evaluate(days,k,w,s,end='2024-01-01')['2019-2023']['log_loss']
                (margin if w else base).append((v,k,w,s))
        def result(c):
            _,k,w,s=min(c); return dict(k=k,weight=w,point_scale=s,metrics=evaluate(days,k,w,s))
        print(d,json.dumps(dict(total=total,valid_scores=valid,baseline=result(base),margin=result(margin))))
    print('Exploratory research only; no rankings published.')
if __name__=='__main__': main()
