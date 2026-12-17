"""FRS frozen-model retrospective audit; no tuning, rankings or raw match output.

Replays day-batched forecasts using the already selected settings. The 2024+
period was inspected during development: bootstrap intervals are descriptive,
not independent confirmation. Doubles entities are partnerships, not players.
"""
import argparse
import hashlib
import json
import math
import random
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

from frs import DISCIPLINES
from import_history import load
from margin_frs import scores, prob
from glicko_frs import update, predict, DEFAULT
from hybrid_frs import hybrid_update, forecast, run, DAILY_MAX_PHI, DAILY_MAX_SIGMA

SHA = '1bde0fec9329976d693b29ad3ccd888e4e2e4553cd65c5afc50a6442ad84b8ea'
# Fixed on 2019–2023 validation data during the hybrid comparison.
PARAMS = {
    'MS': {'elo': (48,0,1600), 'margin': (128,.75,1600), 'glicko': (.3,), 'hybrid': (7,.75,2400)},
    'WS': {'elo': (64,0,1600), 'margin': (96,.5,2400), 'glicko': (.3,), 'hybrid': (7,.25,2400)},
    'MD': {'elo': (64,0,1600), 'margin': (192,.75,2400), 'glicko': (.3,), 'hybrid': (7,.5,2400)},
    'WD': {'elo': (96,0,1600), 'margin': (192,.75,2400), 'glicko': (.3,), 'hybrid': (7,.25,2400)},
    'XD': {'elo': (64,0,1600), 'margin': (192,.75,2400), 'glicko': (.3,), 'hybrid': (7,.5,2400)},
}
EXPECTED = {
    'MS': (3626,.585249539495954), 'WS': (3091,.4929629775465473),
    'MD': (2302,.5471410151409221), 'WD': (1799,.456275838082337),
    'XD': (2035,.5088531886412115),
}


def replay(days, kind, params):
    """Emit only in-memory forecasts, before any results on that day are used."""
    ratings, last, counts = {}, {}, {}
    forecasts = []
    for day, rows in days:
        t = date.fromisoformat(day).toordinal()
        entities = {e for a,b,y,q in rows for e in (a,b)}
        start, obs, changes = {}, defaultdict(list), defaultdict(list)
        for e in entities:
            gap = max(0,t-last.get(e,t)-1)
            if kind == 'glicko':
                mu,phi,s = ratings.get(e,DEFAULT)
                s = min(s,DAILY_MAX_SIGMA)
                start[e] = (mu,min(DAILY_MAX_PHI,math.hypot(phi,s*math.sqrt(gap))),s)
            elif kind == 'hybrid':
                mu,v = ratings.get(e,(1500.,350.**2))
                start[e] = (mu,min(350.**2,v+params[0]**2*(gap+1)))
            else:
                start[e] = ratings.get(e,1500.)
        for index,(a,b,y,q) in enumerate(rows):
            if kind == 'glicko':
                p = predict(start[a],start[b])
                obs[a].append((start[b],y)); obs[b].append((start[a],1-y))
            elif kind == 'hybrid':
                p = forecast(start[a],start[b])
                obs[a].append((*start[b],y,q))
                obs[b].append((*start[a],1-y,None if q is None else 1-q))
            else:
                k,w,s = params
                diff = start[a]-start[b]
                p = prob(diff,400)
                residual = y-p
                if q is not None:
                    residual = (1-w)*residual+w*(q-prob(diff,s))
                changes[a].append(k*residual); changes[b].append(-k*residual)
            if day >= '2024-01-01' and min(counts.get(a,0),counts.get(b,0)) >= 5:
                forecasts.append((day,index,y,p))
        for e in entities:
            if kind == 'glicko':
                ratings[e] = update(start[e],obs[e],tau=params[0],
                                    max_sigma=DAILY_MAX_SIGMA,max_phi=DAILY_MAX_PHI)
                n = len(obs[e])
            elif kind == 'hybrid':
                ratings[e] = hybrid_update(*start[e],obs[e],params[1],params[2])
                n = len(obs[e])
            else:
                ratings[e] = start[e]+math.fsum(changes[e]); n = len(changes[e])
            last[e] = t
            counts[e] = counts.get(e,0)+n
    return forecasts


def loss(y,p):
    return -math.log(max(1e-15,p if y else 1-p))


def correct(y,p):
    return .5 if p == .5 else int((p > .5) == bool(y))


def metrics(rows):
    if not rows:
        return {'matches': 0}
    return {'matches':len(rows),
            'log_loss':mean(loss(y,p) for _,_,y,p in rows),
            'brier':mean((p-y)**2 for _,_,y,p in rows),
            'accuracy':mean(correct(y,p) for _,_,y,p in rows)}


def calibration(rows):
    bins = defaultdict(list)
    for _,_,y,p in rows:
        bins[min(9,int(max(p,1-p)*10))].append((max(p,1-p),correct(y,p)))
    return [{'bin':k,'matches':len(v),'confidence':mean(c for c,_ in v),
             'observed':mean(a for _,a in v)} for k,v in sorted(bins.items())]


def paired(reference, hybrid):
    if len(reference) != len(hybrid):
        raise ValueError('Different evaluation populations')
    for r,h in zip(reference,hybrid):
        if r[:3] != h[:3]:
            raise ValueError('Forecast alignment error')
    return zip(reference,hybrid)


def interval(reference, hybrid, repetitions=3000, block=3):
    """95% percentile interval for reference minus hybrid log loss.

    Sample circular blocks of consecutive calendar months, preserving pairing,
    within-month dependence and some serial dependence. Positive favors hybrid.
    This is descriptive: not proof on a fresh holdout or a formal significance test.
    """
    monthly = defaultdict(lambda:[0,0.])
    for r,h in paired(reference,hybrid):
        cell = monthly[r[0][:7]]
        cell[0] += 1
        cell[1] += loss(r[2],r[3])-loss(h[2],h[3])
    if not monthly:
        return {'months':0}
    first,last = min(monthly),max(monthly)
    year,month = map(int,first.split('-'))
    blocks = []
    while f'{year:04d}-{month:02d}' <= last:
        blocks.append(monthly[f'{year:04d}-{month:02d}'])
        month += 1
        if month == 13: year,month = year+1,1
    n = len(blocks)
    estimate = sum(v for _,v in blocks)/sum(k for k,_ in blocks)
    if n < 6:
        return {'months':n,'improvement':estimate,'interval_95':None}
    rng = random.Random(20261218)
    samples = []
    for _ in range(repetitions):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(blocks[(start+i)%n] for i in range(block))
        sample = sample[:n]
        total = sum(k for k,_ in sample)
        if total: samples.append(sum(v for _,v in sample)/total)
    samples.sort()
    return {'months':n,'block_months':block,'resamples':len(samples),
            'improvement':estimate,
            'interval_95':[samples[int(.025*(len(samples)-1))],samples[int(.975*(len(samples)-1))]]}


def report(rows_by_model):
    h = rows_by_model['hybrid']
    if not h:
        raise ValueError('No eligible observations')
    # Define close/strong groups using HYBRID pre-match confidence only,
    # then compare all models on the same selected matches.
    subsets = {'close_50_to_60':set(), 'mid_60_to_80':set(), 'strong_80_plus':set()}
    for day,i,y,p in h:
        c = max(p,1-p)
        group = 'close_50_to_60' if c < .6 else 'mid_60_to_80' if c < .8 else 'strong_80_plus'
        subsets[group].add((day,i))
    years = sorted({r[0][:4] for r in h})
    return {
        'overall':{m:metrics(rows) for m,rows in rows_by_model.items()},
        'yearly':{year:{m:metrics([r for r in rows if r[0][:4]==year])
                        for m,rows in rows_by_model.items()} for year in years},
        'paired_log_loss_intervals':{m:interval(rows,h) for m,rows in rows_by_model.items() if m!='hybrid'},
        'calibration':{m:calibration(rows) for m,rows in rows_by_model.items()},
        'confidence_groups':{g:{m:metrics([r for r in rows if r[:2] in keys])
                                  for m,rows in rows_by_model.items()} for g,keys in subsets.items()}
    }


def verify_replay(days, kind, params, rows):
    reference = run(days,kind,params)['metrics']['2024+']
    actual = metrics(rows)
    for k,v in reference.items():
        if not math.isclose(actual[k],v,rel_tol=1e-11,abs_tol=1e-12):
            raise ValueError(f'{kind}: audit replay does not reproduce original {k}')


def self_test():
    # Build six days of prior history, then two matches on a single test day.
    days = [(f'2023-01-{i:02d}',[('a','b',i%2,.6)]) for i in range(1,7)]
    days += [('2024-01-01',[('a','b',1,.7),('a','b',0,.3)]),
             ('2024-02-01',[('a','b',1,None)])]
    rows = {}
    for kind,params in PARAMS['MS'].items():
        r = replay(days,kind,params)
        assert len(r)==3 and r[0][3]==r[1][3], 'same-day leak'
        verify_replay(days,kind,params,r)
        # Alter the current score/outcome; pre-match forecasts must be unchanged.
        altered = days[:-2]+[('2024-01-01',[('a','b',0,.1),('a','b',1,.9)]),days[-1]]
        assert replay(altered,kind,params)[0][3]==r[0][3]
        rows[kind]=r
    result = report(rows)
    assert sum(v['hybrid']['matches'] for v in result['confidence_groups'].values())==3
    assert interval(rows['hybrid'],rows['hybrid'])['improvement']==0
    mock = [(f'2024-{i:02d}-01',0,1,.6) for i in range(1,13)]
    better = [(d,j,y,.7) for d,j,y,p in mock]
    ci = interval(mock,better,repetitions=200)
    assert 0 < ci['interval_95'][0] <= ci['improvement']+1e-12
    try:
        list(paired(mock,better[::-1]))
    except ValueError:
        pass
    else:
        raise AssertionError('Misalignment not detected')
    print('Audit self-tests passed.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',type=Path,nargs='?')
    parser.add_argument('--self-test',action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    if args.csv is None:
        if not args.self_test: parser.error('CSV required')
        return
    digest = hashlib.sha256(args.csv.read_bytes()).hexdigest()
    print('Dataset SHA256:',digest,flush=True)
    if digest != SHA:
        raise ValueError('Dataset changed; original snapshot required for this audit')
    matches = load(args.csv); qs = scores(args.csv)
    groups = {d:defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        groups[m['discipline']][m['date']].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),qs.get(m['id'])))
    print('Frozen models; retrospective evaluation only. 2026 is partial.',flush=True)
    for d,group in groups.items():
        days = sorted(group.items())
        rows = {}
        for kind,params in PARAMS[d].items():
            rows[kind] = replay(days,kind,params)
            verify_replay(days,kind,params,rows[kind])
        result = report(rows)
        n,ll = EXPECTED[d]
        actual = result['overall']['hybrid']
        if actual['matches'] != n or not math.isclose(actual['log_loss'],ll,abs_tol=1e-11):
            raise ValueError(f'{d}: differs from previous GitHub run')
        print(d,json.dumps(result,separators=(',',':')),flush=True)
    print('Audit complete; no individual rankings or match predictions published.')


if __name__ == '__main__':
    main()
