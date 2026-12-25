"""Experimental FRS rally model. Compare with frozen FRS 1.0; no publication.

Latent rally skill -> legal game scoring -> best-of-three match forecast.
Complete score likelihood is tempered to avoid treating every rally as fully
independent evidence. Historical test uses the nominal 21-point rules.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from frs import DISCIPLINES
from import_history import load, normalize, name_id
from margin_frs import scores as old_scores
from hybrid_frs import run as legacy_run
from validate_frs import PARAMS, SHA

RULES_21 = (21,30)
RULES_15 = (15,21)
# Nine-point Gaussian quadrature for a standard normal, symmetric.
NODES = (0., 1.0232556637891326, -1.0232556637891326,
         2.076847978677830, -2.076847978677830,
         3.205429002856470, -3.205429002856470,
         4.512745863399783, -4.512745863399783)
WEIGHTS = (.4063492063492064, .2440975028949394, .2440975028949394,
           .0499164067652179, .0499164067652179,
           .0027891413212318, .0027891413212318,
           .0000223458440077, .0000223458440077)
EPS = 1e-12
GRID = 2000


def logistic(x):
    return 1/(1+math.exp(-max(-32,min(32,x))))


def legal_game(a,b,rules=RULES_21):
    target,cap=rules
    hi,lo=max(a,b),min(a,b)
    return 0<=lo<hi and (hi==target and lo<=target-2 or
                          target<hi<cap and hi-lo==2 or
                          hi==cap and lo in (cap-2,cap-1))


def rules_for(games,when):
    """The system one whole match was played under. 15 points counts from 4 January 2027."""
    allowed=(RULES_15,RULES_21) if when.isoformat()>='2027-01-04' else (RULES_21,)
    return next((r for r in allowed if all(legal_game(a,b,r) for a,b in games)),None)


def parse_score(score,winner,rules=RULES_21):
    """Raw winner index is 1 or 2. Return exact rally totals, or None."""
    if winner not in (1,2) or not re.fullmatch(r'\s*\d+-\d+(?:\s+\d+-\d+){1,2}\s*',score or ''):
        return None
    games=[tuple(map(int,x.split('-'))) for x in score.split()]
    wins=[0,0]
    for a,b in games:
        if max(wins)==2 or not legal_game(a,b,rules):
            return None
        wins[int(b>a)]+=1
    if wins[winner-1]!=2:
        return None
    return sum(a for a,b in games),sum(b for a,b in games)


def score_totals(path):
    out={}; conflicts=set()
    with path.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            m=normalize(row); mid=m['id']
            q=parse_score(row.get('score'),int(row['winner']))
            if q is None: continue
            if sorted(name_id(n) for n in row['team1'].split('/'))!=m['a']:
                q=q[::-1]
            if mid in out and out[mid]!=q:
                conflicts.add(mid)
            out[mid]=q
    return {i:q for i,q in out.items() if i not in conflicts}


def game_terms(rules=RULES_21):
    """(path count, A rallies, B rallies) for every terminal A-win score."""
    target,cap=rules
    if not 2<=target<cap: raise ValueError('invalid rules')
    terms=[(math.comb(target-1+j,j),target,j) for j in range(target-1)]
    # At (target-1,target-1), every two rallies either end the game
    # or return to deuce. Two possible orders for each split pair.
    ways=math.comb(2*(target-1),target-1)
    for k in range(cap-target):
        terms.append((ways*2**k,target+1+k,target-1+k))
    # At cap-1 all, one more rally decides.
    terms.append((ways*2**(cap-target),cap,cap-1))
    return terms


def match_exact(p,rules=RULES_21):
    """Return match-win probability and derivative dP/d(logit p)."""
    if p<=0: return 0.,0.
    if p>=1: return 1.,0.
    g=grad=0.
    for c,a,b in game_terms(rules):
        t=c*p**a*(1-p)**b
        g+=t
        grad+=t*(a-(a+b)*p)
    g=max(0.,min(1.,g))
    return g*g*(3-2*g),6*g*(1-g)*grad


# Lookup for probability and analytical derivative; use exact function for
# p < .05 or p > .95 so interpolation does not distort extreme tails.
TABLES={}


def lookup(p,rules=RULES_21):
    # Compute only the smaller tail and use symmetry in the upper half.
    if p>.5:
        v,d=lookup(1-p,rules)
        return 1-v,d
    if p<.05:
        return match_exact(p,rules)
    if rules not in TABLES:
        TABLES[rules]=[match_exact(i/GRID,rules) for i in range(GRID//2+1)]
    x=p*GRID; i=int(x); f=x-i
    t=TABLES[rules]
    if i==GRID//2: return .5,t[i][1]
    a,b=t[i]; c,d=t[i+1]
    return a+(c-a)*f,b+(d-b)*f


def marginal(diff,variance,scale,rules=RULES_21):
    """Approximate integration over normal skill difference.
    Return win probability and derivative with respect to mean difference.
    """
    if diff<0:
        p,d=marginal(-diff,variance,scale,rules)
        return 1-p,d
    s=math.log(10)/scale
    sd=math.sqrt(max(0.,variance))
    p=d=0.
    for z,w in zip(NODES,WEIGHTS):
        v,j=lookup(logistic(s*(diff+sd*z)),rules)
        p+=w*v; d+=w*j*s
    return (.5 if diff==0 else min(1-EPS,max(EPS,p))),max(0.,d)


def score_update(mu,var,observations,scale,power,rules=RULES_21):
    """Single diagonal Gaussian Fisher-scoring step, with opponent uncertainty.
    Complete scores use power-tempered rally likelihood; winner is then redundant.
    Without scores, use marginal match-outcome likelihood and its Fisher info.
    """
    G=[]; H=[]
    s=math.log(10)/scale
    for other,ov,y,totals in observations:
        diff=mu-other
        if totals is not None:
            a,b=totals; n=a+b
            # Logistic-normal approximation on the rally scale.
            h=s/math.sqrt(1+math.pi*s*s*ov/8)
            p=logistic(h*diff)
            G.append(power*h*(a-n*p))
            H.append(power*h*h*n*p*(1-p))
        else:
            p,dp=marginal(diff,ov,scale,rules)
            info=dp*dp/(p*(1-p))
            G.append(dp*(y-p)/(p*(1-p)))
            H.append(info)
    v=1/(1/var+math.fsum(H))
    return mu+v*math.fsum(G),v


def replay(days,params,stop=None):
    drift,scale,power=params
    state={}; last={}; count={}; metrics=defaultdict(lambda:[0,0.,0.,0.])
    for day,rows in days:
        if stop and day>=stop: break
        t=date.fromisoformat(day).toordinal()
        entities={e for a,b,y,q in rows for e in (a,b)}
        start={}
        for e in entities:
            mu,v=state.get(e,(1500.,350.**2))
            gap=max(1,t-last.get(e,t))
            start[e]=(mu,min(350.**2,v+drift**2*gap))
        obs=defaultdict(list)
        for a,b,y,q in rows:
            am,av=start[a]; bm,bv=start[b]
            period='2024+' if day>='2024-01-01' else '2019-2023' if day>='2019-01-01' else None
            if period and min(count.get(a,0),count.get(b,0))>=5:
                p,_=marginal(am-bm,av+bv,scale)
                r=metrics[period]; r[0]+=1; r[1]+=(p-y)**2
                r[2]-=math.log(max(1e-15,p if y else 1-p))
                r[3]+=.5 if p==.5 else int((p>.5)==bool(y))
            obs[a].append((bm,bv,y,q))
            obs[b].append((am,av,1-y,None if q is None else q[::-1]))
        for e in entities:
            state[e]=score_update(*start[e],obs[e],scale,power)
            last[e]=t; count[e]=count.get(e,0)+len(obs[e])
    return {period:dict(matches=n,brier=b/n,log_loss=l/n,accuracy=a/n)
            for period,(n,b,l,a) in metrics.items()}


def parameters():
    # 36 configurations; selected ONLY on 2019–2023. No tuning on 2024+.
    return [(d,s,w) for d in (3,7,14) for s in (1600,2400,3200,4800)
            for w in (.025,.075,.2)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path); args=parser.parse_args()
    digest=hashlib.sha256(args.csv.read_bytes()).hexdigest()
    print('Dataset SHA256:',digest,flush=True)
    if digest!=SHA: raise ValueError('Original research snapshot required')
    rows=load(args.csv); totals=score_totals(args.csv); shares=old_scores(args.csv)
    old={d:defaultdict(list) for d in DISCIPLINES}; new={d:defaultdict(list) for d in DISCIPLINES}
    for m in rows:
        a,b,y=tuple(m['a']),tuple(m['b']),int(m['winner']=='a')
        d,day,mid=m['discipline'],m['date'],m['id']
        old[d][day].append((a,b,y,shares.get(mid)))
        new[d][day].append((a,b,y,totals.get(mid)))
    for d in DISCIPLINES:
        days=sorted(new[d].items())
        base=legacy_run(sorted(old[d].items()),'hybrid',PARAMS[d]['hybrid'])['metrics']
        candidates=[]
        for i,p in enumerate(parameters(),1):
            v=replay(days,p,stop='2024-01-01')['2019-2023']
            candidates.append((v['log_loss'],p))
            if i%12==0: print(d,'configurations done',i,flush=True)
        loss,p=min(candidates)
        selected=replay(days,p)
        for period in base:
            if selected[period]['matches']!=base[period]['matches']:
                raise ValueError(f'{d}: eligibility mismatch')
        result={'parameters':p,'selection_log_loss':loss,
                'valid_scores':sum(q is not None for rs in new[d].values() for a,b,y,q in rs),
                'frs_1_0':base,'rally_model':selected,
                'top_validation_candidates':sorted(candidates)[:5]}
        print(d,json.dumps(result),flush=True)
    print('Exploratory retrospective comparison; no player-level data published.')


if __name__=='__main__': main()
