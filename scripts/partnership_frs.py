"""Experimental individual+partnership rally ratings and probability ensembles.
Validation 2019–2023 only; no post-2023 forecasts or individual output.
"""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

from frs import DISCIPLINES
from import_history import load
from margin_frs import scores
from hybrid_frs import forecast, hybrid_update
from scoring_frs import score_totals, score_update, marginal, logistic, SHA
from validate_frs import PARAMS

RALLY = {'MS':(3,1600,.4),'WS':(3,2400,.7),'MD':(3,1600,.7),
         'WD':(3,2400,1.),'XD':(3,2400,.7)}
EXPECTED={'MS':.5729901198831719,'WS':.46811829922434445,
          'MD':.5493965119761229,'WD':.44464064356050936,'XD':.5122731921601322}
CHOICES=[(mult,sd) for mult in (.5,1.,2.) for sd in (0.,100.,200.)]


def components(side,mode,chem):
    if mode!='individual': return {('pair',side):1.}
    if len(side)!=2: raise ValueError('Individual mode requires doubles')
    parts={('player',p):.5 for p in side}
    if chem: parts[('chem',side)]=1.
    return parts


def group(a,b,pairs,players):
    if min(pairs.get(a,0),pairs.get(b,0))>=5: return 'established'
    if len(a)==2 and min(players.get(p,0) for p in a+b)>=5:
        return 'new_pair' if min(pairs.get(a,0),pairs.get(b,0))==0 else 'early_pair'
    return 'cold'


def differential_update(diff,variance,c,ownvar,y,q,scale,power):
    """Approximate conditional score/Fisher info for one latent coordinate.
    Drop covariances; condition on this coordinate, average others approximately.
    """
    other=max(0.,variance-c*c*ownvar)
    if q is None:
        p,dp=marginal(diff,other,scale)
        return c*dp*(y-p)/(p*(1-p)),c*c*dp*dp/(p*(1-p))
    a,b=q
    slope=math.log(10)/scale
    h=slope/math.sqrt(1+math.pi*slope*slope*other/8)
    p=logistic(h*diff)
    return c*power*h*(a-(a+b)*p),c*c*power*h*h*(a+b)*p*(1-p)


def trace(days,mode,params,chem=0.,drift_mult=1.):
    """Rows: day,index,outcome,pre-day forecast,common experience group."""
    if mode not in ('individual','rally','hybrid'): raise ValueError(mode)
    state={}; last={}; pairs={}; players={}; out=[]
    drift,scale,power=params if mode!='hybrid' else (params[0],None,None)
    for day,rows in days:
        if day>='2024-01-01': break
        t=date.fromisoformat(day).toordinal()
        teams={e for a,b,y,q,share in rows for e in (a,b)}
        parts={e:components(e,mode,chem) for e in teams}
        keys={k for terms in parts.values() for k in terms}
        begin={}
        obs=defaultdict(list); grads=defaultdict(list); infos=defaultdict(list)
        for k in keys:
            chemistry=k[0]=='chem'
            cap=chem**2 if chemistry else 350.**2
            mu,v=state.get(k,(0. if chemistry else 1500.,cap))
            gap=max(1,t-last.get(k,t))
            d=drift*drift_mult*(.5 if chemistry else 1.)
            begin[k]=(mu,min(cap,v+d*d*gap))
        def team(e):
            terms=parts[e]
            return (math.fsum(c*begin[k][0] for k,c in terms.items()),
                    math.fsum(c*c*begin[k][1] for k,c in terms.items()))
        for i,(a,b,y,q,share) in enumerate(rows):
            am,av=team(a); bm,bv=team(b)
            if day>='2019-01-01':
                p=forecast((am,av),(bm,bv)) if mode=='hybrid' else marginal(am-bm,av+bv,scale)[0]
                out.append((day,i,y,p,group(a,b,pairs,players)))
            if mode=='individual':
                signed={**parts[a],**{k:-c for k,c in parts[b].items()}}
                if set(parts[a]) & set(parts[b]): raise ValueError('Overlapping teams')
                for k,c in signed.items():
                    g,h=differential_update(am-bm,av+bv,c,begin[k][1],y,q,scale,power)
                    grads[k].append(g); infos[k].append(h)
            else:
                ka,kb=('pair',a),('pair',b)
                value=share if mode=='hybrid' else q
                rev=None if value is None else (1-value if mode=='hybrid' else value[::-1])
                obs[ka].append((bm,bv,y,value)); obs[kb].append((am,av,1-y,rev))
        for k in keys:
            mu,v=begin[k]
            if mode=='individual':
                nv=1/(1/v+math.fsum(infos[k]))
                state[k]=(mu+nv*math.fsum(grads[k]),nv)
            elif mode=='rally':
                state[k]=score_update(mu,v,obs[k],scale,power)
            else:
                state[k]=hybrid_update(mu,v,obs[k],params[1],params[2])
            last[k]=t
        for a,b,y,q,share in rows:
            for e in (a,b):
                pairs[e]=pairs.get(e,0)+1
                for p in e: players[p]=players.get(p,0)+1
    return out


def loss(y,p): return -math.log(max(1e-15,p if y else 1-p))


def metrics(rows):
    if not rows: return {'matches':0}
    return {'matches':len(rows),'log_loss':mean(loss(y,p) for _,_,y,p,g in rows),
            'brier':mean((p-y)**2 for _,_,y,p,g in rows),
            'accuracy':mean(.5 if p==.5 else int((p>.5)==bool(y)) for _,_,y,p,g in rows)}


def aligned(a,b):
    if len(a)!=len(b): raise ValueError('Different populations')
    for x,y in zip(a,b):
        if x[:3]!=y[:3] or x[4]!=y[4]: raise ValueError('Misaligned traces')


def select(rows,phase='all',subset='warm'):
    return [r for r in rows if (phase=='all' or
          (r[0]<'2022-01-01')==(phase=='fit')) and
          (subset=='all' or (r[4]!='cold' if subset=='warm' else
           r[4] in ('new_pair','early_pair') if subset=='transfer' else r[4]==subset))]


def blend(traces,weights):
    for a in traces[1:]: aligned(traces[0],a)
    if not math.isclose(sum(weights),1) or len(weights)!=len(traces) or min(weights)<0:
        raise ValueError('Invalid ensemble weights')
    return [(rs[0][0],rs[0][1],rs[0][2],math.fsum(w*r[3] for w,r in zip(weights,rs)),rs[0][4])
            for rs in zip(*traces)]


def ensemble_grid(n):
    if n==2: return [(i/10,(10-i)/10) for i in range(11)]
    if n==3: return [(i/10,j/10,(10-i-j)/10) for i in range(11) for j in range(11-i)]
    raise ValueError(n)


def summarise(rows):
    return {phase:{sub:metrics(select(rows,phase,sub))
                   for sub in ('established','transfer','new_pair','early_pair','warm')}
            for phase in ('all','fit','check')}


def analyze(days,d):
    hybrid=trace(days,'hybrid',PARAMS[d]['hybrid'])
    rally=trace(days,'rally',RALLY[d])
    aligned(hybrid,rally)
    m=metrics(select(rally,subset='established'))
    if not math.isclose(m['log_loss'],EXPECTED[d],abs_tol=1e-10):
        raise ValueError(f'{d}: cannot reproduce refined rally validation')
    # Model structure and blend weights selected in 2019–2021.
    # Prior per-model tuning used 2019–2023, so 2022–2023 is a diagnostic,
    # not an independent holdout. Do not run any 2024+ forecasts here.
    models={'hybrid':hybrid,'rally':rally}
    selected=None
    if d in ('MD','WD','XD'):
        candidates=[]
        for mult,chem in CHOICES:
            rows=trace(days,'individual',RALLY[d],chem,mult)
            aligned(rally,rows)
            fit=metrics(select(rows,'fit','warm'))
            candidates.append((fit['log_loss'],mult,chem,rows))
        _,mult,chem,rows=min(candidates,key=lambda x:x[:3])
        selected={'drift_multiplier':mult,'chemistry_prior_sd':chem}
        models['individual']=rows
    names=list(models)
    fit=[select(rows,'fit','warm') for rows in models.values()]
    weights=min((metrics(blend(fit,w))['log_loss'],w)
                for w in ensemble_grid(len(names)))[1]
    result={'individual_parameters':selected,'ensemble_weights':dict(zip(names,weights)),
            'models':{k:summarise(v) for k,v in models.items()},
            'ensemble':summarise(blend(list(models.values()),weights))}
    return result


def self_test():
    assert components(('a','b'),'individual',100)=={('player','a'):.5,('player','b'):.5,('chem',('a','b')):1.}
    assert group(('a','b'),('c','d'),{},dict.fromkeys('abcd',5))=='new_pair'
    a,b=('a','b'),('c','d')
    history=[(f'2018-01-{i:02d}',[(a,b,1,(42,22),42/64)]) for i in range(1,7)]
    rows=[(a,b,1,(42,20),42/62),(a,b,0,(20,42),20/62)]
    days=history+[('2019-01-01',rows)]
    for mode,params in [('rally',RALLY['MD']),('hybrid',PARAMS['MD']['hybrid']),('individual',RALLY['MD'])]:
        r=trace(days,mode,params,100.)
        assert r[0][3]==r[1][3] and r[0][4]=='established'
        reverse=trace(history+[('2019-01-01',[(b,a,0,(20,42),20/62)])],mode,params,100.)
        assert math.isclose(reverse[0][3],1-r[0][3],abs_tol=1e-12)
        assert trace(days+[('2024-01-01',rows)],mode,params,100.)==r
    # A and B have strong histories; C and D have weak histories.
    fresh=[(f'2018-02-{i:02d}',[(('a','x'),('c','y'),1,(42,16),42/58),
                               (('b','z'),('d','w'),1,(42,16),42/58)]) for i in range(1,7)]
    fresh += [('2019-01-01',[(a,b,1,(42,20),42/62)])]
    indiv=trace(fresh,'individual',RALLY['MD'],100.)
    pair=trace(fresh,'rally',RALLY['MD'])
    assert indiv[0][4]=='new_pair' and indiv[0][3]>.5 and pair[0][3]==.5
    assert blend([pair,indiv],(1.,0.))==pair
    assert len(ensemble_grid(3))==66
    print('Partnership transfer, symmetry, cutoff, ensemble and same-day tests passed.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path,nargs='?')
    parser.add_argument('--self-test',action='store_true'); args=parser.parse_args()
    if args.self_test: self_test()
    if args.csv is None:
        if not args.self_test: parser.error('CSV required')
        return
    digest=hashlib.sha256(args.csv.read_bytes()).hexdigest()
    print('Dataset SHA256:',digest,flush=True)
    if digest!=SHA: raise ValueError('Original research snapshot required')
    rows=load(args.csv); totals=score_totals(args.csv); shares=scores(args.csv)
    groups={d:defaultdict(list) for d in DISCIPLINES}
    for m in rows:
        day=m['date']; mid=m['id']
        if day>='2024-01-01': continue
        groups[m['discipline']][day].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),totals.get(mid),shares.get(mid)))
    print('Validation only: fit 2019–2021, diagnostic 2022–2023; all prior model settings were tuned on 2019–2023.',flush=True)
    for d,grouped in groups.items():
        print(d,json.dumps(analyze(sorted(grouped.items()),d)),flush=True)
    print('Model architecture comparison complete. No player-level outputs.')


if __name__=='__main__': main()
