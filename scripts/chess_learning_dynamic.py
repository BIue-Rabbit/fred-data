"""Fred dynamic Bayesian ability research. Synthetic fresh unaided attempts only.
Grid filter: skill evolves via a bounded Gaussian random walk; the likelihood
allows symmetric response noise. Forecast first, update second. No device changes.
"""
import argparse, json
from pathlib import Path
import numpy as np

G = np.arange(400., 3201., 25.)
D = np.arange(1000., 2701., 100.)
N = 9
PRIOR = np.exp(-.5*((G-1800)/500)**2)
PRIOR /= PRIOR.sum()
BASE = 1/(1+10**((D[:,None]-G[None,:])/400))
SCENARIOS = ('stable','gradual','abrupt','noisy_drift')
CONFIGS = [(q,e) for q in (0,15,30,60,90) for e in (0.,.03,.07)]


def propagate(w,q,days):
    if days<0: raise ValueError('time reversal')
    if not days or not q: return w.copy()
    sd=q*np.sqrt(days)/25
    r=min(len(G)-1,max(1,int(np.ceil(5*sd))))
    k=np.exp(-.5*(np.arange(-r,r+1)/sd)**2); k/=k.sum()
    def conv(v): return np.convolve(v,k,'full')[r:r+len(G)]
    # Normalise each source distribution separately at grid boundaries.
    v=conv(w/conv(np.ones_like(w)))
    return v/v.sum()


class Filter:
    def __init__(self,q=0,e=0):
        if q<0 or not 0<=e<.5: raise ValueError('invalid parameters')
        self.q=q; self.like=e+(1-2*e)*BASE
        self.w=np.tile(PRIOR,(N,1)); self.last=np.zeros(N,dtype=int)
    def forecast(self,t,d,day):
        w=propagate(self.w[t],self.q,day-self.last[t])
        return float(w@self.like[d]),w
    def observe(self,t,d,day,y,w):
        w=w*(self.like[d] if y else 1-self.like[d])
        self.w[t]=w/w.sum();self.last[t]=day


def simulate(seed,n,train=180,test=90):
    rng=np.random.default_rng(seed); data={s:[] for s in SCENARIOS}
    for s in SCENARIOS:
        for _ in range(n):
            ability=rng.uniform(1200,2450,N); trend=rng.uniform(-2,14,N)
            shock=rng.choice([-250.,250.],N); day=0; rows=[]
            for i in range(train+test):
                if i and i%8==0: day+=int(rng.choice([1,1,1,2,5]))
                t=int(rng.choice(N,p=np.arange(1,10)/45));d=int(rng.integers(len(D)))
                truth=ability[t]
                if s=='gradual': truth+=trend[t]*day
                if s=='abrupt' and i>=train: truth+=shock[t]
                if s=='noisy_drift': truth+=.6*trend[t]*day+(.5*shock[t] if i>=train else 0)
                truth=float(np.clip(truth,500,3100)); p=1/(1+10**((D[d]-truth)/400))
                if s=='noisy_drift': p=.07+.86*p
                rows.append((t,d,day,int(rng.random()<p),truth))
            data[s].append(rows)
    return data


def evaluate(data,q,e,train=180,frozen=False):
    result={}
    for s,learners in data.items():
        rowscores=[]; groups=[]
        for rows in learners:
            f=Filter(q,e);group=[]
            for i,(t,d,day,y,truth) in enumerate(rows):
                p,w=f.forecast(t,d,day)
                if i>=train:
                    p=min(1-1e-12,max(1e-12,p));loss=-np.log(p if y else 1-p)
                    lo,mid,hi=G[np.minimum(len(G)-1,np.searchsorted(np.cumsum(w),[.05,.5,.95]))]
                    rowscores.append([loss,(p-y)**2,abs(mid-truth),lo<=truth<=hi,hi-lo]);group.append(loss)
                if i<train or not frozen: f.observe(t,d,day,y,w)
            groups.append(float(np.mean(group)))
        result[s]=dict(zip(('log_loss','brier','ability_mae','coverage_90','interval_width'),np.mean(rowscores,axis=0).tolist()))
        result[s].update(n=len(rowscores),learner_losses=groups)
    return result


def avg(r): return float(np.mean([x['log_loss'] for x in r.values()]))


def self_test():
    assert np.allclose(propagate(PRIOR,0,9),PRIOR)
    assert np.allclose(propagate(PRIOR,30,0),PRIOR)
    for i in (0,56,112):
        w=np.zeros(len(G));w[i]=1;v=propagate(w,90,30)
        assert np.isclose(v.sum(),1) and np.all(v>=0) and np.count_nonzero(v)>1
    f=Filter(30,.03);p,w=f.forecast(0,8,1);f.observe(0,8,1,1,w)
    assert f.forecast(0,8,1)[0]>p and np.allclose(f.w[1],PRIOR)
    try: f.forecast(0,8,0)
    except ValueError: pass
    else: raise AssertionError('time reversal accepted')
    w=np.zeros(len(G));w[56]=1
    assert np.sum((G-1800)**2*propagate(w,30,10))>np.sum((G-1800)**2*propagate(w,30,1))
    assert np.allclose(Filter().like,BASE)
    print('Dynamic learning safeguards passed.')


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--self-test',action='store_true');ap.add_argument('--output',type=Path);ap.add_argument('--quick',action='store_true');a=ap.parse_args()
    self_test()
    if not a.output:return
    selection=simulate(42601,4 if a.quick else 18);test=simulate(95317,6 if a.quick else 36)
    candidates=[]
    for q,e in CONFIGS:
        candidates.append({'q':q,'noise':e,'mean_log_loss':avg(evaluate(selection,q,e))})
    candidates.sort(key=lambda c:(c['mean_log_loss'],c['q'],c['noise']))
    static=next(c for c in candidates if c['q']==0);dynamic=next(c for c in candidates if c['q']>0)
    def run(c):return evaluate(test,c['q'],c['noise'])
    res={'frozen_original':evaluate(test,0,0,frozen=True),'online_original':evaluate(test,0,0),'selected_static':run(static),'selected_dynamic':run(dynamic)}
    # Paired learner-cluster bootstrap (within each simulated scenario).
    diffs=np.array([np.array(res['selected_static'][s]['learner_losses'])-np.array(res['selected_dynamic'][s]['learner_losses']) for s in SCENARIOS])
    idx=np.random.default_rng(713).integers(diffs.shape[1],size=(2000,len(SCENARIOS),diffs.shape[1]))
    boot=np.take_along_axis(np.broadcast_to(diffs,idx.shape),idx,axis=2).mean(axis=(1,2))
    interval={'improvement':float(diffs.mean()),'interval_95':np.quantile(boot,[.025,.975]).tolist()}
    for r in res.values():
        for s in r.values():s.pop('learner_losses')
    report={'synthetic_only':True,'quick':a.quick,'selection_seed':42601,'test_seed':95317,'selection_learners_per_scenario':len(selection['stable']),'test_learners_per_scenario':len(test['stable']),'candidates':candidates,'selected_overall':candidates[0],'selected_static':static,'selected_dynamic':dynamic,'test':res,'paired_static_minus_dynamic':interval,'limitations':'Forecast before updating, synthetic fresh attempts only. Equal scenario weights chosen for research. No evidence of actual learning gains; symmetric noise and bounded grid are assumptions.'}
    a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))

if __name__=='__main__':main()
