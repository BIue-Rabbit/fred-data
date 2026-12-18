"""Executable runtime version of the selected FRS ensemble.
No public player rankings until historical source terms have been established.
A snapshot is trained only on dates strictly before its as_of date.
"""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from frs import DISCIPLINES
from import_history import load
from margin_frs import scores
from scoring_frs import score_totals, SHA
from partnership_frs import (components,group,differential_update,forecast,
                             marginal,score_update,hybrid_update,trace,blend,metrics,RALLY,PARAMS)
from context_frs import WEIGHTS,IND,EXPECTED

def train(days,mode,params,as_of,chem=0.,drift_mult=1.,initial=None):
    """Rows: day,index,outcome,pre-day forecast,common experience group."""
    if mode not in ('individual','rally','hybrid'): raise ValueError(mode)
    state,last,pairs,players=(dict(m) for m in initial) if initial is not None else ({},{},{},{})
    out=[]
    drift,scale,power=params if mode!='hybrid' else (params[0],None,None)
    for day,rows in days:
        if day>=as_of: break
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
    return out, (state,last,pairs,players)


class Runtime:
    def __init__(self,days,d,as_of):
        self.as_of=as_of
        self.t=date.fromisoformat(as_of).toordinal()
        self.specs=[('hybrid',PARAMS[d]['hybrid'],0.,1.),
                    ('rally',RALLY[d],0.,1.)]
        if d in IND:
            mult,chem=IND[d]; self.specs.append(('individual',RALLY[d],chem,mult))
        self.weights=WEIGHTS[d]; self.states=[]; traces=[]
        for mode,params,chem,mult in self.specs:
            forecasts,snapshot=train(days,mode,params,as_of,chem,mult)
            traces.append(forecasts); self.states.append(snapshot)
        self.trace=blend(traces,self.weights)
    def advance_day(self,day,rows):
        """Apply one complete consecutive day using exactly the historical update rules.

        Callers validate dates, rows, identity and duplicate coverage before invoking.
        State is replaced only after every ensemble component succeeds. Trace contains
        only this day's retrospective pre-day diagnostics, never prospective claims.
        """
        if day != self.as_of:
            raise ValueError('Expected next exclusive-as-of day')
        following=(date.fromisoformat(day)+timedelta(days=1)).isoformat()
        traces=[]; snapshots=[]
        for (mode,params,chem,mult),initial in zip(self.specs,self.states):
            trace_rows,snapshot=train([(day,rows)],mode,params,following,chem,mult,initial)
            traces.append(trace_rows); snapshots.append(snapshot)
        combined=blend(traces,self.weights)
        self.states=snapshots; self.trace=combined
        self.as_of=following; self.t=date.fromisoformat(following).toordinal()

    def team(self,side,spec,snapshot):
        mode,params,chem,mult=spec; state,last,_,_=snapshot
        terms=components(tuple(sorted(side)),mode,chem); a=[]; b=[]
        for k,c in terms.items():
            chemistry=k[0]=='chem'
            cap=chem**2 if chemistry else 350.**2
            mu,v=state.get(k,(0. if chemistry else 1500.,cap))
            drift=params[0]*mult*(.5 if chemistry else 1.)
            gap=max(1,self.t-last.get(k,self.t))
            a.append(c*mu); b.append(c*c*min(cap,v+drift*drift*gap))
        return math.fsum(a),math.fsum(b)
    def probability(self,a,b):
        if set(a)&set(b) or len(a)!=len(b) or len(a) not in (1,2): raise ValueError('invalid match sides')
        probs=[]
        for spec,snapshot in zip(self.specs,self.states):
            x=self.team(a,spec,snapshot); y=self.team(b,spec,snapshot)
            mode,params,_,_=spec
            p=forecast(x,y) if mode=='hybrid' else marginal(x[0]-y[0],x[1]+y[1],params[1])[0]
            probs.append(p)
        return math.fsum(w*p for w,p in zip(self.weights,probs))
    def experience(self,a,b):
        _,_,pairs,players=self.states[0]
        return group(tuple(sorted(a)),tuple(sorted(b)),pairs,players)


def verify(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=SHA: raise ValueError('Research dataset changed')
    matches=load(path); q=score_totals(path); s=scores(path)
    grouped={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        mid=m['id']; d=m['discipline']
        grouped[d][m['date']].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),q.get(mid),s.get(mid)))
    # Replay only the diagnostic period to check identical model maths.
    for d,groups in grouped.items():
        days=sorted(groups.items())
        r=Runtime(days,d,'2024-01-01')
        score=metrics([x for x in r.trace if x[4]!='cold'])
        if abs(score['log_loss']-EXPECTED[d])>1e-6: raise ValueError(f'{d}: regression in ensemble')
        print(d,'runtime parity',json.dumps(score),flush=True)
    print('Runtime parity passed; no individual rankings or predictions published.')


def self_test():
    a=('a',); b=('b',); c=('c',)
    days=[('2023-01-01',[(a,b,1,(42,20),42/62)]),
          ('2023-01-02',[(a,c,1,None,None)]),
          ('2023-01-03',[(a,b,0,None,None)])]
    r=Runtime(days,'MS','2023-01-03')
    r2=Runtime(days[:-1],'MS','2023-01-03')
    assert abs(r.probability(a,b)-r2.probability(a,b))<1e-12
    assert abs(r.probability(a,b)+r.probability(b,a)-1)<1e-12
    for spec in r.specs:
        mode,params,chem,mult=spec
        assert train(days,mode,params,'2024-01-01',chem,mult)[0]==trace(days,mode,params,chem,mult)
    from tournament_frs import exact
    mat={x[0]:{y[0]:r.probability(x,y) for y in (a,b,c) if y>x} for x in (a,b,c)}
    assert abs(sum(v['last_1'] for v in exact({'slots':['a','b','c',None],'probabilities':mat}).values())-1)<1e-12
    print('FRS runtime tests passed.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--self-test',action='store_true'); p.add_argument('--verify',type=Path); a=p.parse_args()
    if a.self_test: self_test()
    if a.verify: verify(a.verify)
