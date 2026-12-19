"""Experimental contextual corrections to the frozen FRS ensemble.
Uses only known pre-day host, home status and earlier match records.
No new 2024+ evaluation, no player-level output, no news scraping.
"""
import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict, deque
from datetime import date
from pathlib import Path
from statistics import mean

from frs import DISCIPLINES
from import_history import load,normalize,name_id
from margin_frs import scores
from scoring_frs import score_totals,SHA
from partnership_frs import trace,blend,RALLY,PARAMS,metrics as base_metrics

WEIGHTS={'MS':(.1,.9),'WS':(.3,.7),'MD':(.2,0.,.8),'WD':(0.,.1,.9),'XD':(.2,0.,.8)}
IND={'MD':(1.,0.),'WD':(.5,100.),'XD':(1.,0.)}
EXPECTED={'MS':.572233,'WS':.465820,'MD':.537713,'WD':.447008,'XD':.502915}
NAMES=('calibration','home','country_residual','country_familiarity',
       'rest','recent_matches','recent_points','host_change','h2h_residual')
BLOCKS={'calibration':(0,), 'geography':(0,1,2,3),
        'schedule':(0,4,5,6,7), 'all':tuple(range(len(NAMES)))}
RIDGE=30.


def boolean(value):
    v=str(value).strip().lower()
    return 1 if v in ('true','1') else 0 if v in ('false','0') else None


def metadata(path):
    out={}; conflicts=set()
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'host_location','team1_at_home','team2_at_home'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'Missing context columns: {required-set(reader.fieldnames or [])}')
        for row in reader:
            m=normalize(row); mid=m['id']
            if m['date']>='2024-01-01': continue
            host=' '.join((row['host_location'] or '').casefold().split())
            homes=(boolean(row['team1_at_home']),boolean(row['team2_at_home']))
            if sorted(name_id(n) for n in row['team1'].split('/'))!=m['a']: homes=homes[::-1]
            v=(host,*homes)
            if mid in out and out[mid]!=v: conflicts.add(mid)
            out[mid]=v
    return {i:v for i,v in out.items() if i not in conflicts},len(conflicts)


def sigmoid(z): return 1/(1+math.exp(-max(-32,min(32,z))))


def logit(p):
    p=max(1e-12,min(1-1e-12,p))
    return math.log(p/(1-p))


def loss(y,p): return -math.log(max(1e-15,p if y else 1-p))


def clip(x,n=4.): return max(-n,min(n,x))


class History:
    def __init__(self):
        # Workload across disciplines; ability residuals separate by discipline.
        self.recent=defaultdict(deque)
        self.last={}
        self.country=defaultdict(lambda:[0,0.])
        self.h2h=defaultdict(lambda:[0,0.])

    def features(self,day,d,a,b,host,ha,hb,p):
        t=date.fromisoformat(day).toordinal()
        def individual(k):
            history=self.recent[k]
            while history and history[0][0]<t-7: history.popleft()
            last=self.last.get(k)
            rest=math.log1p(min(30,t-last[0])) if last else None
            changed=float(last[1]!=host) if last and last[1] and host else None
            n,res=self.country[d,k,host] if host else (0,0.)
            # Only prior forecasts contribute to the residual. Shrink heavily.
            return (res/(n+20),math.log1p(n),rest,len(history),
                    sum(q for _,q in history if q is not None)/100,
                    changed)
        va,vb=[individual(k) for k in a],[individual(k) for k in b]
        def delta(i):
            x=[r[i] for r in va]; y=[r[i] for r in vb]
            if any(v is None for v in x+y): return 0.
            return mean(x)-mean(y)
        # The canonical side ordering is fixed by the importer.
        key=(d,a,b)
        n,res=self.h2h[key]
        return (clip(logit(p)),0. if ha is None or hb is None else ha-hb,
                clip(4*delta(0)),clip(delta(1)/2),clip(delta(2)),
                clip(delta(3)/3),clip(delta(4)),clip(delta(5)),
                clip(4*res/(n+12)))

    def update(self,day,d,a,b,host,p,y,points):
        t=date.fromisoformat(day).toordinal()
        workload=sum(points) if points is not None else None
        for side,sign in ((a,1),(b,-1)):
            for k in side:
                self.recent[k].append((t,workload))
                self.last[k]=(t,host)
                if host and p is not None:
                    v=self.country[d,k,host]; v[0]+=1; v[1]+=sign*(y-p)
        if p is not None:
            v=self.h2h[d,a,b]; v[0]+=1; v[1]+=y-p


def objective(rows,beta,idx):
    return sum(loss(y,sigmoid(o+sum(beta[j]*x[j] for j in idx)))
               for day,y,o,x,g in rows)+RIDGE/2*sum(beta[j]**2 for j in idx)


def fit(rows,idx):
    """Ridge logistic offset regression, no intercept to preserve side symmetry.
    Coordinate Newton updates with monotonic backtracking.
    """
    if not rows: raise ValueError('Empty training sample')
    beta=[0.]*len(NAMES)
    z=[o for day,y,o,x,g in rows]
    for _ in range(60):
        largest=0.
        for j in idx:
            column=[x[j] for day,y,o,x,g in rows]
            ps=[sigmoid(v) for v in z]
            grad=sum(x*(p-row[1]) for x,p,row in zip(column,ps,rows))+RIDGE*beta[j]
            hess=sum(x*x*p*(1-p) for x,p in zip(column,ps))+RIDGE
            step=-grad/hess
            before=sum(loss(row[1],p) for row,p in zip(rows,ps))+RIDGE/2*beta[j]**2
            for _ in range(20):
                trial=[v+step*x for v,x in zip(z,column)]
                after=sum(loss(row[1],sigmoid(v)) for row,v in zip(rows,trial))+RIDGE/2*(beta[j]+step)**2
                if after<=before+1e-10: break
                step*=.5
            else: continue
            beta[j]+=step; z=trial; largest=max(largest,abs(step))
        if largest<1e-6: break
    if not all(map(math.isfinite,beta)):
        raise ArithmeticError('Nonfinite coefficients')
    return beta


def evaluate(rows,beta):
    if not rows: return {'matches':0}
    p=[sigmoid(o+sum(a*b for a,b in zip(beta,x))) for day,y,o,x,g in rows]
    return {'matches':len(rows),'log_loss':mean(loss(r[1],v) for r,v in zip(rows,p)),
            'brier':mean((v-r[1])**2 for r,v in zip(rows,p)),
            'accuracy':mean(.5 if v==.5 else int((v>.5)==bool(r[1])) for r,v in zip(rows,p))}


def run(path):
    matches=load(path); totals=score_totals(path); shares=scores(path)
    meta,conflicts=metadata(path)
    grouped={d:defaultdict(list) for d in DISCIPLINES}
    events={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        day=m['date']; mid=m['id']; d=m['discipline']
        if day>='2024-01-01': continue
        a,b,y=tuple(m['a']),tuple(m['b']),int(m['winner']=='a')
        grouped[d][day].append((a,b,y,totals.get(mid),shares.get(mid)))
        events[d][day].append(meta.get(mid,('',None,None)))
    predictions={}
    for d,days in grouped.items():
        days=sorted(days.items())
        traces=[trace(days,'hybrid',PARAMS[d]['hybrid']),trace(days,'rally',RALLY[d])]
        if d in IND:
            mult,chem=IND[d]; traces.append(trace(days,'individual',RALLY[d],chem,mult))
        out=blend(traces,WEIGHTS[d])
        m=base_metrics([r for r in out if r[4]!='cold'])
        if abs(m['log_loss']-EXPECTED[d])>1e-6:
            raise ValueError(f'{d}: ensemble replay disagrees with prior result: {m}')
        predictions[d]={(day,i):(y,p,g) for day,i,y,p,g in out}
    hist=History(); contextual=defaultdict(list); coverage=defaultdict(lambda:[0,0,0])
    all_days=sorted({day for days in grouped.values() for day in days})
    for day in all_days:
        pending=[]
        for d in DISCIPLINES:
            for i,(a,b,y,q,share) in enumerate(grouped[d].get(day,())):
                host,ha,hb=events[d][day][i]
                r=predictions[d].get((day,i)); p=None
                if r:
                    observed,p,g=r
                    if observed!=y: raise ValueError('Forecast order mismatch')
                    if g!='cold':
                        x=hist.features(day,d,a,b,host,ha,hb,p)
                        contextual[d].append((day,y,logit(p),x,g))
                        c=coverage[d]; c[0]+=1; c[1]+=bool(host); c[2]+=ha is not None and hb is not None
                pending.append((day,d,a,b,host,p,y,q))
        # Apply AFTER forecasts in every discipline, not merely within discipline.
        # If a player played both doubles disciplines same day at a single venue,
        # last location is the same. Ambiguous venues become unknown.
        places=defaultdict(set)
        for args in pending:
            _,_,a,b,host,_,_,_=args
            for k in a+b: places[k].add(host)
            hist.update(*args)
        for k,hosts in places.items():
            if len(hosts)>1: hist.last[k]=(date.fromisoformat(day).toordinal(),'')
    print('Conflicting context metadata excluded:',conflicts,flush=True)
    for d,rows in contextual.items():
        train=[r for r in rows if r[0]<'2022-01-01']
        check=[r for r in rows if r[0]>='2022-01-01']
        baseline=[0.]*len(NAMES)
        models={'baseline':{'fit':evaluate(train,baseline),'check':evaluate(check,baseline)}}
        for name,idx in BLOCKS.items():
            beta=fit(train,idx)
            models[name]={'coefficients':{NAMES[j]:beta[j] for j in idx},
                          'fit':evaluate(train,beta),'check':evaluate(check,beta)}
        print(d,json.dumps({'coverage':dict(zip(('matches','host_known','home_flags_known'),coverage[d])),
                            'models':models}),flush=True)
    print('Exploratory context evaluation complete; no player-level data or 2024+ forecasts.')


def self_test():
    h=History(); a,b=('a',),('b',)
    x=h.features('2020-01-01','MS',a,b,'denmark',1,0,.6)
    rev=h.features('2020-01-01','MS',b,a,'denmark',0,1,.4)
    assert all(abs(v+w)<1e-12 for v,w in zip(x,rev))
    assert x[1]==1 and x[2]==0 and x[5]==0
    h.update('2020-01-01','MS',a,b,'denmark',.6,1,(42,20))
    z=h.features('2020-01-02','MS',a,('c',),'denmark',1,0,.6)
    assert z[2]>0 and z[3]>0 and z[5]>0 and z[6]>0
    f=(0.,1.,0.,0.,0.,0.,0.,0.,0.)
    rows=[('2020-01-01',int(i<80),0.,f,'established') for i in range(100)]
    beta=fit(rows,(1,))
    assert beta[1]>0 and evaluate(rows,beta)['log_loss']<evaluate(rows,[0.]*len(NAMES))['log_loss']
    print('Context orientation, prior-history features and regression tests passed.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path,nargs='?')
    parser.add_argument('--self-test',action='store_true'); args=parser.parse_args()
    if args.self_test: self_test()
    if args.csv is None:
        if not args.self_test: parser.error('CSV required')
        return
    sha=hashlib.sha256(args.csv.read_bytes()).hexdigest()
    print('Dataset SHA256:',sha,flush=True)
    if sha!=SHA: raise ValueError('Original research snapshot required')
    print('Context correction fit 2019–2021; diagnostic 2022–2023; all prior model settings were tuned on 2019–2023.',flush=True)
    run(args.csv)


if __name__=='__main__': main()
