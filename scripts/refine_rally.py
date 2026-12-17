"""Refine FRS-Rally using pre-2024 data only. No test-period metrics or ratings.
All configurations selected solely by mean 2019–2023 log loss.
"""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from frs import DISCIPLINES
from import_history import load
from scoring_frs import score_totals, replay, SHA

# Include the previous winner (3, 1600, .2), extend in all three
# boundary directions and retain some larger values as safeguards.
DRIFTS=(.75,1.5,3,7)
SCALES=(800,1200,1600,2400)
POWERS=(.1,.2,.4,.7,1.)
PREVIOUS=(3,1600,.2)
# Recorded 2019–2023 validation losses from the first rally experiment.
EXPECTED={'MS':.5735545726578579,'WS':.473885444056419,
          'MD':.5562624156745487,'WD':.4567851722418959,
          'XD':.5156826593136513}


def grid():
    return [(d,s,w) for d in DRIFTS for s in SCALES for w in POWERS]


def boundaries(params):
    return [f'{name}:{("min" if p==min(values) else "max")}'
            for name,p,values in zip(('drift','scale','power'),params,(DRIFTS,SCALES,POWERS))
            if p==min(values) or p==max(values)]


def refine(days,discipline,verbose=True):
    # Drop later data before the fitting loop. The original model's
    # prediction/update machinery remains unchanged.
    days=[(d,r) for d,r in days if d<'2024-01-01']
    candidates=[]
    previous=None
    for i,p in enumerate(grid(),1):
        m=replay(days,p,stop='2024-01-01')['2019-2023']
        candidates.append((m['log_loss'],p,m))
        if p==PREVIOUS:
            previous=m
        if verbose and i%20==0: print(discipline,'configurations done',i,flush=True)
    candidates.sort(key=lambda c:(c[0],c[1]))
    loss,params,metrics=candidates[0]
    if previous is None:
        raise AssertionError('Previous configuration missing')
    if not all(m['matches']==previous['matches'] for _,_,m in candidates):
        raise ValueError('Different evaluation populations')
    if abs(previous['log_loss']-EXPECTED[discipline])>1e-10:
        raise ValueError('Does not reproduce the preceding rally run')
    return {'configs':len(candidates),'previous_parameters':PREVIOUS,
            'previous_validation':previous,'selected_parameters':params,
            'selected_validation':metrics,'validation_logloss_reduction':previous['log_loss']-loss,
            'boundaries':boundaries(params),
            'median_validation_logloss':median(l for l,_,_ in candidates),
            'top_candidates':[{'params':p,'log_loss':l} for l,p,_ in candidates[:8]]}


def self_test():
    assert len(grid())==80 and len(set(grid()))==80 and PREVIOUS in grid()
    assert boundaries((1.5,1200,.4))==[]
    assert boundaries((.75,800,1.))==['drift:min','scale:min','power:max']
    days=[(f'2018-01-{i:02d}',[('a','b',1,(42,25))]) for i in range(1,7)]
    days += [('2019-01-01',[('a','b',1,(42,25))]),('2024-01-01',[('a','b',0,(25,42))])]
    a=replay(days,PREVIOUS,stop='2024-01-01')
    b=replay(days[:-1],PREVIOUS,stop='2024-01-01')
    assert a==b and a['2019-2023']['matches']==1 and '2024+' not in a
    print('Parameter grid and temporal cutoff tests passed.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path,nargs='?')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test: self_test()
    if args.csv is None:
        if not args.self_test: parser.error('CSV required')
        return
    digest=hashlib.sha256(args.csv.read_bytes()).hexdigest()
    print('Dataset SHA256:',digest,flush=True)
    if digest!=SHA: raise ValueError('Original research snapshot required')
    rows=load(args.csv); totals=score_totals(args.csv)
    groups={d:defaultdict(list) for d in DISCIPLINES}
    for m in rows:
        day=m['date']
        if day>='2024-01-01': continue
        groups[m['discipline']][day].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),totals.get(m['id'])))
    print('Validation only: 2019–2023; all post-2023 matches excluded from optimisation.',flush=True)
    for d,group in groups.items():
        print(d,json.dumps(refine(sorted(group.items()),d)),flush=True)
    print('Parameter refinement complete. No new test-period evaluation or rankings published.')


if __name__=='__main__': main()
