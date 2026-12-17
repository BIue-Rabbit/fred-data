"""FRS research: experience, stage, temporal form, nonlinear and latent matchups.

All predictors are known before the day of play. Fit 2019–2021, diagnostic
2022–2023. Existing FRS parameters were selected on 2019–2023, so this is not
an independent test. Never evaluate 2024+ or publish player-level data.
"""
import argparse
import csv
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from datetime import date
from itertools import groupby
from pathlib import Path
from statistics import mean

from frs import DISCIPLINES
from import_history import load, normalize
from margin_frs import scores
from scoring_frs import score_totals, parse_score, SHA
from partnership_frs import trace, blend, RALLY, PARAMS, metrics
from context_frs import WEIGHTS, IND, EXPECTED, sigmoid, logit, clip

SPLIT='2022-01-01'
END='2024-01-01'
FEATURES=('base_logit','career_matches','observed_tenure','major_matches',
          'finals_matches','form_30d','form_180d','major_x_logit',
          'late_stage_x_logit','experience_x_logit')


def major(tier):
    # Conservative classification; raw tier counts are printed for review.
    t=' '.join(tier.casefold().replace('-', ' ').split())
    return bool(re.search(r'\b(?:super\s*(?:750|1000)|world championships?|olympic(?: games)?|world tour finals|superseries premier)\b',t))


def stage(round_):
    r=' '.join(round_.casefold().replace('-', ' ').split())
    if r in ('f','final','finals'): return 2
    if r in ('sf','qf','semifinal','semifinals','semi final','semi finals',
             'quarterfinal','quarterfinals','quarter final','quarter finals'): return 1
    return 0


def flags(row):
    score=(row.get('score') or '').strip()
    status=' '.join(str(row.get(k) or '') for k in ('score','status','result','remark','remarks'))
    out=set()
    if re.search(r'\b(?:walk\s*over|w\s*/\s*o|wo|retired|retirement|ret\.?|withdraw(?:n|al)?|abandoned)\b',status,re.I):
        out.add('explicit_status_marker')
    if score.split() in (['21-0','21-0'],['0-21','0-21']):
        out.add('suspected_double_bagel')
    if not score: out.add('blank_score')
    elif parse_score(score,int(row['winner'])) is None: out.add('invalid_or_nonstandard_score')
    else: out.add('valid_21_point_score')
    return out


def metadata(path):
    events={}; conflicts=set(); audit=defaultdict(set); disc={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'tier','round','score'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'Missing columns: {required-set(reader.fieldnames or [])}')
        for r in reader:
            m=normalize(r)
            if m['date']>=END: continue
            mid=m['id']; disc[mid]=m['discipline']
            v=((r['tier'] or '').strip().casefold(),(r['round'] or '').strip().casefold())
            if mid in events and events[mid]!=v: conflicts.add(mid)
            events[mid]=v
            audit[mid].update(flags(r))
    for k in conflicts: events[k]=('','')
    print('Conflicting metadata:',len(conflicts),flush=True)
    print('Observed tier labels:',json.dumps(Counter(v[0] for v in events.values())),flush=True)
    print('Observed round labels:',json.dumps(Counter(v[1] for v in events.values())),flush=True)
    print('Recognized major matches:',sum(major(t) for t,r in events.values()),
          'Recognized quarter/semi/finals:',sum(stage(r)>0 for t,r in events.values()),flush=True)
    for d in DISCIPLINES:
        counts=Counter(f for mid,fs in audit.items() if disc[mid]==d for f in fs)
        print('Score audit',d,json.dumps(counts),flush=True)
    print('Audit flags may overlap; double 21-0 is a suspicion, not proof; no exclusions.',flush=True)
    return events


class Career:
    def __init__(self):
        self.rows={}
    def get(self,k,t):
        # n, first observed day, major n, finals n, last update, EW sums/counts
        return self.rows.get(k,(0,t,0,0,t,0.,0.,0.,0.))
    def individual(self,k,t):
        n,first,h,f,last,s1,w1,s2,w2=self.get(k,t)
        d1=2**(-(t-last)/30); d2=2**(-(t-last)/180)
        return (math.log1p(n),math.log1p((t-first)/365.25),math.log1p(h),
                math.log1p(f),s1*d1/(w1*d1+10),s2*d2/(w2*d2+10))
    def features(self,t,a,b,p,tier,round_):
        av=[self.individual(k,t) for k in a]; bv=[self.individual(k,t) for k in b]
        deltas=[mean(i)-mean(j) for i,j in zip(zip(*av),zip(*bv))]
        z=clip(logit(p),8)
        return (z,*deltas,z*major(tier),z*(stage(round_)>0),
                z*mean(v[0] for v in av+bv)/5)
    def update(self,t,a,b,p,y,tier,round_):
        for side,sign in ((a,1),(b,-1)):
            for k in side:
                n,first,h,f,last,s1,w1,s2,w2=self.get(k,t)
                d1=2**(-(t-last)/30); d2=2**(-(t-last)/180)
                r=sign*(y-p) if p is not None else 0
                w=int(p is not None)
                self.rows[k]=(n+1,first,h+major(tier),f+(stage(round_)==2),t,
                              s1*d1+r,w1*d1+w,s2*d2+r,w2*d2+w)


def prepare(days,meta,pred):
    hist=Career(); out=[]
    for day,rows in days:
        t=date.fromisoformat(day).toordinal(); pending=[]
        for i,(a,b,y,q,s) in enumerate(rows):
            tier,round_=meta[day][i]
            forecast=pred.get((day,i))
            p=None
            if forecast:
                observed,p,g=forecast
                if observed!=y: raise ValueError('Forecast order mismatch')
                x=hist.features(t,a,b,p,tier,round_)
                out.append((day,i,y,p,g,a,b,x))
            pending.append((t,a,b,p,y,tier,round_))
        for args in pending: hist.update(*args)
    return out


def symmetric_prediction(model,X):
    import numpy as np
    # Probability of A winning must complement the prediction after swapping.
    return (model.predict_proba(X)[:,1]+1-model.predict_proba(-X)[:,1])/2


def supervised(rows,kind,columns):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.ensemble import HistGradientBoostingClassifier
    fit=[r for r in rows if r[0]<SPLIT and r[4]!='cold']
    X=np.array([r[7] for r in fit])[:,columns]
    y=np.array([r[2] for r in fit])
    x=np.concatenate((X,-X)); labels=np.concatenate((y,1-y))
    if kind=='linear':
        model=make_pipeline(StandardScaler(with_mean=False),
                            LogisticRegression(C=.1,max_iter=500,fit_intercept=False))
    elif kind=='boost':
        model=HistGradientBoostingClassifier(max_iter=120, max_depth=3,
                learning_rate=.05,min_samples_leaf=40,l2_regularization=10,
                early_stopping=False,random_state=2026)
    else: raise ValueError(kind)
    model.fit(x,labels)
    all_x=np.array([r[7] for r in rows])[:,columns]
    ps=symmetric_prediction(model,all_x)
    return [(*r[:3],float(p),r[4]) for r,p in zip(rows,ps)]


class Latent:
    """Online antisymmetric low-rank matchup correction, learned from residuals.

    A and B have vector pairs u,v. Score = u_A.v_B - u_B.v_A.
    Doubles use the average of each player's vectors. No random adjustment
    for new players, and each day's gradient uses frozen pre-day vectors.
    """
    def __init__(self,rank,rate):
        self.rank=rank; self.rate=rate; self.state={}; self.n=Counter()
    def get(self,k):
        if k not in self.state:
            seed=int.from_bytes(hashlib.sha256(k.encode()).digest()[:8],'big')
            rng=random.Random(seed)
            self.state[k]=[rng.uniform(-.25,.25) for _ in range(2*self.rank)]
        return self.state[k]
    def side(self,side):
        return [mean(v) for v in zip(*(self.get(k) for k in side))]
    def terms(self,a,b):
        aa,bb=self.side(a),self.side(b); r=self.rank
        shrink=min(self.n[k]/(self.n[k]+5) for k in a+b)
        z=sum(aa[i]*bb[i+r]-bb[i]*aa[i+r] for i in range(r))
        return aa,bb,shrink,z
    def predict(self,a,b,p):
        aa,bb,w,z=self.terms(a,b)
        return sigmoid(logit(p)+w*z)
    def day(self,rows):
        grads=defaultdict(lambda:[0.]*(2*self.rank)); counts=Counter(); out=[]
        r=self.rank
        for day,i,y,p,g,a,b,x in rows:
            aa,bb,w,z=self.terms(a,b); p2=sigmoid(logit(p)+w*z)
            out.append((day,i,y,p2,g)); err=y-p2
            # Initial vectors create a learnable direction even for new players.
            # Forecast shrinkage is also used in the loss gradient.
            for keys,other,sign in ((a,bb,1),(b,aa,-1)):
                for k in keys:
                    counts[k]+=1
                    for j in range(r):
                        grads[k][j]+=sign*err*w*other[j+r]/len(keys)
                        grads[k][j+r]-=sign*err*w*other[j]/len(keys)
        for k,grad in grads.items():
            state=self.get(k)
            self.state[k]=[clip(v+self.rate*(g-.01*v*counts[k]),2.)
                           for v,g in zip(state,grad)]
        self.n.update(counts)
        return out


def latent_trace(rows,rank,rate):
    model=Latent(rank,rate); out=[]
    for _,dayrows in groupby(rows,key=lambda r:r[0]): out.extend(model.day(dayrows))
    return out


def evaluate(rows):
    return {period:metrics([r for r in rows if r[4]!='cold' and
            (r[0]<SPLIT)==(period=='fit')]) for period in ('fit','check')}


def run(path):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    print('Dataset SHA256:',digest,flush=True)
    if digest!=SHA: raise ValueError('Dataset changed; review before comparison')
    matches=load(path); totals=score_totals(path); shares=scores(path)
    events=metadata(path)
    grouped={d:defaultdict(list) for d in DISCIPLINES}
    meta={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        day=m['date']; mid=m['id']; d=m['discipline']
        if day>=END: continue
        grouped[d][day].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),
                                totals.get(mid),shares.get(mid)))
        meta[d][day].append(events.get(mid,('','')))
    print('Fit 2019–2021; diagnostic 2022–2023; pre-2019 career history.',flush=True)
    for d in DISCIPLINES:
        days=sorted(grouped[d].items())
        traces=[trace(days,'hybrid',PARAMS[d]['hybrid']),trace(days,'rally',RALLY[d])]
        if d in IND:
            mult,chem=IND[d]; traces.append(trace(days,'individual',RALLY[d],chem,mult))
        base=blend(traces,WEIGHTS[d])
        if abs(metrics([r for r in base if r[4]!='cold'])['log_loss']-EXPECTED[d])>1e-6:
            raise ValueError(f'{d}: ensemble replay disagrees with prior result')
        rows=prepare(days,meta[d],{(day,i):(y,p,g) for day,i,y,p,g in base})
        report={'ensemble':evaluate(base)}
        for name,kind,cols in (('calibration','linear',[0]),
                ('career_form_stage','linear',list(range(len(FEATURES)))),
                ('nonlinear','boost',list(range(len(FEATURES))))):
            report[name]=evaluate(supervised(rows,kind,cols))
        candidates=[]
        fit_rows=[r for r in rows if r[0]<SPLIT]
        for rank in (2,4,8):
            for rate in (.05,.2):
                score=evaluate(latent_trace(fit_rows,rank,rate))['fit']['log_loss']
                candidates.append((score,rank,rate))
        _,rank,rate=min(candidates)
        report['latent_matchup']={'rank':rank,'learning_rate':rate,
            'fit_candidates':sorted(candidates),'metrics':evaluate(latent_trace(rows,rank,rate))}
        print(d,json.dumps(report),flush=True)
    print('Exploratory research only; no 2024+ evaluation or rankings published.',flush=True)


def self_test():
    assert major('BWF World Tour Super 1000') and not major('Super 300')
    assert stage('Semi-finals')==1 and stage('Final')==2
    assert 'suspected_double_bagel' in flags({'score':'21-0 21-0','winner':'1'})
    assert 'explicit_status_marker' in flags({'score':'W/O','winner':'1'})
    h=Career(); a=('a',); b=('b',)
    h.update(100,a,b,.6,1,'Super 1000','Final')
    x=h.features(110,a,b,.65,'Super 1000','Final')
    xx=h.features(110,b,a,.35,'Super 1000','Final')
    assert all(abs(v+w)<1e-10 for v,w in zip(x,xx))
    assert h.features(110,a,b,.65,'Super 1000','Final')==x
    # All same-day features are frozen irrespective of earlier rows' outcomes.
    day='2019-01-01'; raw=[(a,b,1,None,None),(a,b,0,None,None)]
    prepared=prepare([(day,raw)],{day:[('',''),('','')]},
                     {(day,0):(1,.6,'cold'),(day,1):(0,.6,'cold')})
    assert prepared[0][7]==prepared[1][7]
    lm=Latent(4,.2); lm.n.update({'a':10,'b':15})
    assert abs(lm.predict(a,b,.65)+lm.predict(b,a,.35)-1)<1e-12
    before=lm.predict(a,b,.65)
    dayrows=[(day,0,1,.65,'established',a,b,x),(day,1,0,.65,'established',a,b,x)]
    assert all(abs(v[3]-before)<1e-12 for v in lm.day(dayrows))
    assert latent_trace(dayrows,4,.2)==latent_trace(dayrows,4,.2)
    # Symmetric probability wrapper, independently of model orientation.
    import numpy as np
    class Dummy:
        def predict_proba(self,X):
            p=np.clip(.6+.1*X[:,0],0,1)
            return np.column_stack((1-p,p))
    X=np.array([[1.],[-1.]])
    p=symmetric_prediction(Dummy(),X)
    assert abs(sum(p)-1)<1e-12
    print('Advanced FRS self-tests passed.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path,nargs='?')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test: self_test()
    elif args.csv: run(args.csv)
    else: parser.error('specify CSV or --self-test')
