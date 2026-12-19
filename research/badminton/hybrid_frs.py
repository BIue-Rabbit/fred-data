"""FRS research: daily Elo, margin, Glicko-2 and uncertainty-aware score model.
Hybrid is an experimental diagonal Gaussian / quasi-likelihood approximation,
not standard Glicko-2. No individual ratings or raw data are published.
"""
import argparse, hashlib, json, math
from collections import defaultdict
from datetime import date
from pathlib import Path
from import_history import load
from margin_frs import scores, prob
from glicko_frs import update, predict, DEFAULT, C
from frs import DISCIPLINES

# Explicit daily Glicko-2 variant: bound RD and per-day volatility.
DAILY_MAX_PHI=350/C
DAILY_MAX_SIGMA=.20


def hybrid_update(mu, variance, observations, weight, point_scale):
    """Simultaneous approximate posterior update on the Elo scale.
    observations: (opponent mean, opponent variance, outcome, point share).
    Score evidence is a quasi-likelihood; rallies are not treated as independent.
    """
    grad, info = [], []
    for other, ov, y, q in observations:
        a = math.log(10)/400 / math.sqrt(1+math.pi*(math.log(10)/400)**2*ov/8)
        b = math.log(10)/point_scale / math.sqrt(1+math.pi*(math.log(10)/point_scale)**2*ov/8)
        p = prob(mu-other, math.log(10)/a)
        w = weight if q is not None else 0.
        grad.append((1-w)*a*(y-p))
        info.append((1-w)*a*a*p*(1-p))
        if w:
            pq=prob(mu-other, math.log(10)/b)
            # Effective score evidence, not the literal rally count.
            grad.append(w*8*b*(q-pq))
            info.append(w*8*b*b*pq*(1-pq))
    newvar=1/(1/variance+math.fsum(info))
    return mu+newvar*math.fsum(grad),newvar


def forecast(a,b):
    scale=400*math.sqrt(1+math.pi*(math.log(10)/400)**2*(a[1]+b[1])/8)
    return prob(a[0]-b[0],scale)


def run(days,kind,params,stop=None):
    ratings={}; last={}; counts={}; metrics=defaultdict(lambda:[0,0.,0.,0.]); bins=defaultdict(lambda:[0,0.,0.])
    for day,rows in days:
        if stop and day>=stop: break
        t=date.fromisoformat(day).toordinal(); entities={e for a,b,y,q in rows for e in (a,b)}
        start={}; obs=defaultdict(list); changes=defaultdict(list)
        for e in entities:
            gap=max(0,t-last.get(e,t)-1)
            if kind=='glicko':
                mu,phi,s=ratings.get(e,DEFAULT); s=min(s,DAILY_MAX_SIGMA); start[e]=(mu,min(DAILY_MAX_PHI,math.hypot(phi,s*math.sqrt(gap))),s)
            elif kind=='hybrid':
                mu,v=ratings.get(e,(1500.,350.**2)); start[e]=(mu,min(350.**2,v+params[0]**2*(gap+1)))
            else: start[e]=ratings.get(e,1500.)
        for a,b,y,q in rows:
            if kind=='glicko': p=predict(start[a],start[b]); obs[a].append((start[b],y)); obs[b].append((start[a],1-y))
            elif kind=='hybrid':
                p=forecast(start[a],start[b]); obs[a].append((*start[b],y,q)); obs[b].append((*start[a],1-y,None if q is None else 1-q))
            else:
                k,w,s=params; diff=start[a]-start[b]; p=prob(diff,400); residual=y-p
                if q is not None: residual=(1-w)*residual+w*(q-prob(diff,s))
                changes[a].append(k*residual); changes[b].append(-k*residual)
            period='2024+' if day>='2024-01-01' else '2019-2023' if day>='2019-01-01' else None
            if period and min(counts.get(a,0),counts.get(b,0))>=5:
                m=metrics[period]; m[0]+=1; m[1]+=(p-y)**2; m[2]-=math.log(max(1e-15,p if y else 1-p)); m[3]+=0.5 if p==.5 else int((p>.5)==bool(y))
                if period=='2024+':
                    # Symmetric orientation avoids artefacts of alphabetical side ordering.
                    conf=max(p,1-p); correct=y if p>.5 else 1-y if p<.5 else .5
                    z=bins[min(9,int(conf*10))]; z[0]+=1; z[1]+=conf; z[2]+=correct
        for e in entities:
            if kind=='glicko':
                try:
                    ratings[e]=update(start[e],obs[e],tau=params[0],max_sigma=DAILY_MAX_SIGMA,max_phi=DAILY_MAX_PHI)
                except ArithmeticError as exc:
                    raise ArithmeticError(f'daily Glicko failure on {day}, tau={params[0]}, games={len(obs[e])}: {exc}') from exc
                n=len(obs[e])
            elif kind=='hybrid': ratings[e]=hybrid_update(*start[e],obs[e],params[1],params[2]); n=len(obs[e])
            else: ratings[e]=start[e]+math.fsum(changes[e]); n=len(changes[e])
            last[e]=t; counts[e]=counts.get(e,0)+n
    return {'metrics':{t:dict(matches=n,brier=b/n,log_loss=l/n,accuracy=a/n) for t,(n,b,l,a) in metrics.items()},'calibration':[{ 'bin':i,'matches':n,'confidence':p/n,'observed':y/n} for i,(n,p,y) in sorted(bins.items())]}


def grids():
    return {'elo':[(k,0,1600) for k in (24,32,48,64,96,128)],
            'margin':[(k,w,s) for k in (48,96,128,192) for w in (.25,.5,.75,.9) for s in (1600,2400)],
            'glicko':[(t,) for t in (.3,.5,.8)],
            'hybrid':[(d,w,s) for d in (3,7,14) for w in (0,.25,.5,.75) for s in (1600,2400) if w or s==1600]}


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('csv',type=Path); args=parser.parse_args()
    print('Daily Glicko variant: RD cap 350, volatility cap 0.20')
    print('Dataset SHA256:',hashlib.sha256(args.csv.read_bytes()).hexdigest())
    matches=load(args.csv); qs=scores(args.csv); groups={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches: groups[m['discipline']][m['date']].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),qs.get(m['id'])))
    for d,group in groups.items():
        days=sorted(group.items()); result={}
        print('Evaluating',d,flush=True)
        for kind,grid in grids().items():
            print('Model:',kind,'configurations:',len(grid),flush=True)
            best=min((run(days,kind,p,stop='2024-01-01')['metrics']['2019-2023']['log_loss'],p) for p in grid)[1]
            result[kind]={'parameters':best,**run(days,kind,best)}
        print(d,json.dumps(result),flush=True)
    print('Exploratory research only; no rankings published.')

if __name__=='__main__': main()
