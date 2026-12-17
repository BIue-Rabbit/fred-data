"""FRS research: Glicko-2 weekly periods, symmetric predictive probabilities.
Reference: https://www.glicko.net/glicko/glicko2.pdf
No individual ratings or raw data are published.
"""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from import_history import load
from optimise_frs import prepare, evaluate

C=173.7178
TAU=.5
DEFAULT=(0.,350/C,.06)
K={'MS':128/3,'WS':64,'MD':51.2,'WD':256/3,'XD':64}

def g(phi): return 1/math.sqrt(1+3*phi**2/math.pi**2)
def logistic(x): return 1/(1+math.exp(-max(-35,min(35,x))))
def predict(a,b):
    return logistic(g(math.hypot(a[1],b[1]))*(a[0]-b[0]))

def update(state, games, tau=TAU):
    mu,phi,sigma=state
    if not games: return mu,math.hypot(phi,sigma),sigma
    terms=[(g(o[1]),logistic(g(o[1])*(mu-o[0])),y) for o,y in games]
    v=1/math.fsum(h*h*p*(1-p) for h,p,y in terms)
    grad=math.fsum(h*(y-p) for h,p,y in terms)
    delta=v*grad
    a=math.log(sigma*sigma)
    def f(x):
        ex=math.exp(x); z=phi*phi+v+ex
        return ex*(delta*delta-z)/(2*z*z)-(x-a)/(tau*tau)
    A=a
    if delta*delta>phi*phi+v: B=math.log(delta*delta-phi*phi-v)
    else:
        B=a-tau
        while f(B)<0: B-=tau
    fa,fb=f(A),f(B)
    for _ in range(100):
        if abs(B-A)<=1e-7: break
        mid=(A+B)/2; fm=f(mid)
        if fa*fm<=0: B,fb=mid,fm
        else: A,fa=mid,fm
    else: raise ArithmeticError('volatility solver did not converge')
    s=math.exp((A+B)/4)
    phistar=math.hypot(phi,s)
    newphi=1/math.sqrt(1/phistar**2+1/v)
    return mu+newphi**2*grad,newphi,s

def compare(days,k):
    # Same weekly information cutoff for both models. Monday-based periods.
    weeks=defaultdict(list)
    for day,rows in days:
        d=date.fromisoformat(day); week=(d.toordinal()-1)//7
        weeks[week].extend((day,a,b,y) for a,b,y in rows)
    states={}; last={}; counts={}; elo={}
    metrics=defaultdict(lambda:[0,0.,0.,0.])
    for week,rows in sorted(weeks.items()):
        entities={e for _,a,b,_ in rows for e in (a,b)}
        start={}
        for e in entities:
            mu,phi,s=states.get(e,DEFAULT)
            gap=max(0,week-last.get(e,week)-1)
            start[e]=(mu,math.hypot(phi,s*math.sqrt(gap)),s)
        games=defaultdict(list); changes=defaultdict(list)
        for day,a,b,y in rows:
            pg=predict(start[a],start[b]); pe=1/(1+10**max(-300,min(300,(elo.get(b,1500)-elo.get(a,1500))/400)))
            if day>='2019-01-01' and min(counts.get(a,0),counts.get(b,0))>=5:
                year=day[:4]
                for name,p in [('glicko2',pg),('weekly_elo',pe)]:
                    m=metrics[year,name]; m[0]+=1; m[1]+=(p-y)**2; m[2]-=math.log(max(1e-15,p if y else 1-p)); m[3]+=0.5 if p==.5 else int((p>.5)==bool(y))
            games[a].append((start[b],y)); games[b].append((start[a],1-y))
            changes[a].append(k*(y-pe)); changes[b].append(-k*(y-pe))
        for e in entities:
            states[e]=update(start[e],games[e]); last[e]=week
            elo[e]=elo.get(e,1500)+math.fsum(changes[e]); counts[e]=counts.get(e,0)+len(games[e])
    return {year:{name:dict(matches=n,brier=b/n,log_loss=l/n,accuracy=a/n) for (yr,name),(n,b,l,a) in metrics.items() if yr==year} for year in sorted({yr for yr,name in metrics})}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('csv',type=Path); args=p.parse_args()
    print('Dataset SHA256:',hashlib.sha256(args.csv.read_bytes()).hexdigest())
    for d,days in prepare(load(args.csv)).items():
        print(d,json.dumps(compare(days,K[d])))
    print('Exploratory historical comparison only; no rankings published.')
if __name__=='__main__': main()
