"""Free data source inventory and age correction experiment.
Never publishes individual birth dates, rankings or player-level predictions.
"""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import defaultdict, Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from frs import DISCIPLINES
from import_history import load,name_id
from margin_frs import scores
from scoring_frs import score_totals,SHA
from partnership_frs import trace,blend,RALLY,PARAMS,metrics
from context_frs import WEIGHTS,IND,EXPECTED,logit,sigmoid

QUERY="""PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX psv: <http://www.wikidata.org/prop/statement/value/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT ?person ?name ?birth WHERE {
 ?person wdt:P106 wd:Q13141064; rdfs:label ?name; p:P569 ?statement.
 ?statement ps:P569 ?birth; psv:P569 ?value.
 ?value wikibase:timePrecision 11.
 FILTER(LANG(?name)="en")
 FILTER(?birth >= "1940-01-01T00:00:00Z"^^xsd:dateTime)
}"""
AGENT='FredResearch/1.0 (small academic badminton data experiment)'


def fetch(url,cap=8_000_000,accept='application/json, text/csv, text/plain, */*'):
    with urlopen(Request(url,headers={'User-Agent':AGENT,'Accept':accept}),timeout=55) as r:
        data=r.read(cap+1)
        if len(data)>cap: raise ValueError('response exceeds limit')
        return data


def birthdays(data):
    # Unique exact English-name matches only. No fuzzy join or inferred age.
    candidates=defaultdict(set)
    for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig'))):
        try: d=date.fromisoformat(row['birth'][:10]); k=name_id(row['name'])
        except (ValueError,KeyError): continue
        candidates[k].add((row['person'],d))
    return {k:next(iter(v))[1] for k,v in candidates.items() if len(v)==1}


def age_features(a,b,day,dobs):
    t=date.fromisoformat(day)
    if any(k not in dobs for k in a+b): return None
    ages=[[(t-dobs[k]).days/365.2425 for k in side] for side in (a,b)]
    if any(not 12<=v<=65 for side in ages for v in side): return None
    def terms(v): return ((v-25)/10,max(0,22-v)/10,max(0,v-30)/10)
    return [sum(terms(v)[i] for v in ages[0])/len(a)-sum(terms(v)[i] for v in ages[1])/len(b) for i in range(3)]


def age_experiment(path,dobs):
    import numpy as np
    from scipy.optimize import minimize
    if hashlib.sha256(path.read_bytes()).hexdigest()!=SHA: raise ValueError('historical snapshot changed')
    matches=load(path); totals=score_totals(path); shares=scores(path)
    grouped={d:defaultdict(list) for d in DISCIPLINES}
    for m in matches:
        if m['date']>='2024-01-01': continue
        d=m['discipline']; mid=m['id']
        grouped[d][m['date']].append((tuple(m['a']),tuple(m['b']),int(m['winner']=='a'),totals.get(mid),shares.get(mid)))
    for d,groups in grouped.items():
        days=sorted(groups.items())
        traces=[trace(days,'hybrid',PARAMS[d]['hybrid']),trace(days,'rally',RALLY[d])]
        if d in IND:
            mult,chem=IND[d]; traces.append(trace(days,'individual',RALLY[d],chem,mult))
        base=blend(traces,WEIGHTS[d]); warm=[r for r in base if r[4]!='cold']
        if abs(metrics(warm)['log_loss']-EXPECTED[d])>1e-6: raise ValueError('baseline mismatch')
        rows=[]
        for day,i,y,p,g in warm:
            a,b,*_=groups[day][i]; x=age_features(a,b,day,dobs)
            if x is not None: rows.append((day,i,y,p,g,x))
        train=[r for r in rows if r[0]<'2022-01-01']; check=[r for r in rows if r[0]>='2022-01-01']
        print(d,'age coverage',len(rows),'/',len(warm),flush=True)
        if min(len(train),len(check))<100: print('insufficient matched sample'); continue
        X=np.array([r[5] for r in train]); y=np.array([r[2] for r in train]); o=np.array([logit(r[3]) for r in train])
        def objective(beta):
            z=o+X@beta
            return float(np.sum(np.logaddexp(0,z)-y*z)+15*np.dot(beta,beta))
        result=minimize(objective,np.zeros(3),method='BFGS')
        if not result.success and np.linalg.norm(result.jac)>1e-3: raise ArithmeticError(result.message)
        beta=result.x
        corrected=[(*r[:3],sigmoid(logit(r[3])+float(np.dot(beta,r[5]))),r[4]) for r in check]
        print(d,json.dumps({'diagnostic_baseline':metrics([r[:5] for r in check]),'age_corrected':metrics(corrected),'coefficients':beta.tolist()}),flush=True)


def inventory(repo,branch):
    url=f'https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1'
    j=json.loads(fetch(url)); paths=[r['path'] for r in j.get('tree',[]) if r.get('type')=='blob']
    print(repo,'files',len(paths),'truncated',j.get('truncated'),flush=True)
    return paths


def sources():
    for repo,branch in [('raywan/bwf-data','master'),('wywyWang/CoachAI-Projects','main')]:
        try:
            paths=inventory(repo,branch)
            if repo.startswith('raywan'):
                years=Counter()
                for p in paths:
                    m=re.search(r'(20\d\d)w\d+',p)
                    if m: years[m[1]]+=1
                print('Ranking archive file counts by year:',json.dumps(years),flush=True)
                print('Ranking examples:',[p for p in paths if p.endswith('.csv')][:8],flush=True)
            else:
                print('ShuttleSet CSV examples:',[p for p in paths if 'ShuttleSet/' in p and p.endswith('.csv')][:15],flush=True)
                print('ShuttleSet CSV count:',sum('ShuttleSet/' in p and p.endswith('.csv') for p in paths),flush=True)
            print('Licence paths:',[p for p in paths if 'license' in p.lower()][:12],flush=True)
        except Exception as e: print('Source unavailable:',repo,type(e).__name__,str(e)[:150],flush=True)
    # Search repository metadata, not articles or paywalled data.
    try:
        q=urlencode({'query':'titles.title:"A relational dataset of international badminton singles matches"','page[size]':5})
        j=json.loads(fetch('https://api.datacite.org/dois?'+q))
        print('DataCite candidate records:',json.dumps([{'doi':r['id'],'url':r['attributes'].get('url')} for r in j.get('data',[])]),flush=True)
    except Exception as e: print('DataCite lookup unavailable:',type(e).__name__,flush=True)


def self_test():
    b=b'person,name,birth\nQ1,A,1995-01-01\nQ2,B,2000-01-01\nQ3,B,2001-01-01\n'
    d=birthdays(b); assert name_id('A') in d and name_id('B') not in d
    assert age_features((name_id('A'),),(name_id('B'),),'2020-01-01',d) is None
    d[name_id('B')]=date(2000,1,1)
    x=age_features((name_id('A'),),(name_id('B'),),'2020-01-01',d)
    y=age_features((name_id('B'),),(name_id('A'),),'2020-01-01',d)
    assert x==[-v for v in y]
    print('Research batch safeguards passed.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--self-test',action='store_true'); ap.add_argument('--sources',action='store_true'); ap.add_argument('--age',type=Path); a=ap.parse_args()
    if a.self_test: self_test()
    if a.sources: sources()
    if a.age:
        url='https://query.wikidata.org/sparql?'+urlencode({'query':QUERY,'format':'csv'})
        # Explicit CSV Accept is needed by WDQS; format parameter also specifies CSV.
        try:
            dobs=birthdays(fetch(url,accept='text/csv')); print('Unambiguous birth-date names:',len(dobs),flush=True)
        except Exception as e: print('Age source unavailable:',type(e).__name__,str(e)[:180],flush=True); raise SystemExit(0)
        if len(dobs)<100: print('Insufficient age source data; no fit attempted.')
        else: age_experiment(a.age,dobs)
