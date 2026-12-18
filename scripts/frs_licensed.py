"""Fred: licensed singles research, not a live forecast feed.
Sun and Zhang (2026), Harvard Dataverse 3.0, DOI 10.7910/DVN/RSAYV5.
Freeze the existing FRS runtime, test pre-match ranking and age on matched
chronological cohorts, never publish individual rows or fitted ratings.
"""
from __future__ import annotations
import argparse, csv, hashlib, io, json, math, re, sys, tempfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DOI='10.7910/DVN/RSAYV5'
VERSION=(3,0)
BASE='https://dataverse.harvard.edu'
FILES={'matches.xlsx':13898740,'players.xlsx':13898737,'tournaments.xlsx':13898739,
       'codebook.tab':13898738,'README.txt':14100339}
AGENT='FredResearch/1.0 (small noncommercial badminton research project)'
FIT_START='2019-01-01'; FIT_END='2022-01-01'; CHECK_END='2024-01-01'; END='2026-01-01'
class SchemaError(ValueError): pass

def fetch(url,cap):
    with urlopen(Request(url,headers={'User-Agent':AGENT,'Accept':'*/*'}),timeout=90) as r:
        body=r.read(cap+1)
    if len(body)>cap: raise ValueError('download exceeds cap')
    return body

def fetch_dataset(directory):
    p=BASE+'/api/datasets/:persistentId/?'+urlencode({'persistentId':'doi:'+DOI})
    j=json.loads(fetch(p,3_000_000))['data']; v=j['latestVersion']
    if (v.get('versionNumber'),v.get('versionMinorNumber'))!=VERSION:
        # Do not silently substitute a new source revision for the audited one.
        vid=j['id']; v=json.loads(fetch(f'{BASE}/api/datasets/{vid}/versions/3.0',3_000_000))['data']
    if (v.get('versionNumber'),v.get('versionMinorNumber'))!=VERSION or v.get('versionState')!='RELEASED':
        raise ValueError('Pinned version 3.0 not released')
    lic=v.get('license') or {}; uri=str(lic.get('uri','')).rstrip('/')
    if uri not in ('https://creativecommons.org/licenses/by/4.0','http://creativecommons.org/licenses/by/4.0'):
        raise ValueError('Expected CC BY 4.0 metadata not present')
    terms=str(v.get('termsOfUse') or '').strip()
    if terms: raise ValueError('Additional terms need review before downloading')
    lookup={f['dataFile']['filename']:f for f in v['files']}
    provenance={'doi':DOI,'version':'3.0','license':lic,'citation':v.get('citation'), 'files':{}}
    for name,file_id in FILES.items():
        f=lookup[name]; meta=f['dataFile']
        if meta['id']!=file_id or f.get('restricted') or f.get('accessRequest'):
            raise ValueError('File ID or access changed: '+name)
        # Dataverse ingests CSV as TSV; its published checksum refers to the
        # saved original. Validate original format and size, not the derived TSV.
        local_name=name; url=f'{BASE}/api/access/datafile/{file_id}'; download_format='stored'
        if name=='codebook.tab':
            if (meta.get('tabularData') is not True or meta.get('originalFileName')!='codebook.csv'
                    or meta.get('originalFileFormat')!='text/comma-separated-values'):
                raise ValueError('Pinned codebook original format changed; review metadata')
            local_name='codebook.csv'; size=int(meta['originalFileSize'])
            url+='?format=original'; download_format='original'
        else:
            if meta.get('tabularData'):raise ValueError('Unexpected ingested file: '+name)
            size=int(meta['filesize'])
        cap=25_000_000 if name.endswith('.xlsx') else 500_000
        if not 0<size<=cap: raise ValueError('Unexpected file size: '+name)
        checksum=meta.get('checksum') or {}; algo=str(checksum.get('type','')).replace('-','').lower()
        if algo not in ('md5','sha1','sha256','sha512') or not checksum.get('value'):
            raise ValueError('Missing supported checksum: '+name)
        data=fetch(url,cap)
        observed=hashlib.new(algo,data).hexdigest()
        if observed.lower()!=str(checksum['value']).lower() or len(data)!=size:
            raise ValueError(f'Download checksum/size mismatch: {local_name} ({download_format}; expected {size} bytes, got {len(data)}; checksum match={observed.lower()==str(checksum["value"]).lower()})')
        (directory/local_name).write_bytes(data)
        provenance['files'][name]={'id':file_id,'local_name':local_name,'download_format':download_format,'bytes':size,'sha256':hashlib.sha256(data).hexdigest(),'verified_checksum':algo}
        print('Verified',local_name,size,'bytes',flush=True)
    return provenance

def norm(s): return re.sub(r'[^a-z0-9]','',str(s).lower())
def field(columns,aliases,required=False):
    """Priority-ordered exact aliases, never fuzzy matching or guessing by values."""
    lookup=defaultdict(list)
    for c in columns:lookup[norm(c)].append(c)
    for alias in aliases:
        matches=lookup[norm(alias)]
        if len(matches)>1:raise SchemaError(f'Ambiguous field {alias}: {matches}')
        if matches:return matches[0]
    if required:raise SchemaError('Missing expected column: '+', '.join(aliases))
    return None

def blank(x):
    if x is None:return True
    if isinstance(x,str):return not x.strip() or x.strip().casefold() in ('nan','na','n/a','null','none','-','--')
    try:return bool(math.isnan(x))
    except (TypeError,ValueError):return False

def cell(row,k): return row.get(k) if k else None

def ident(x):
    if blank(x) or isinstance(x,bool):return None
    if isinstance(x,(int,float)):
        if not math.isfinite(float(x)) or float(x)!=int(x):return None
        return str(int(x))
    s=str(x).strip()
    if re.fullmatch(r'\d+\.0+',s):s=s.split('.')[0]
    return s if 0<len(s)<=100 else None

def dayvalue(x):
    if isinstance(x,datetime):return x.date()
    if isinstance(x,date):return x
    if isinstance(x,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]00:00:00)?',x.strip()):
        try:return date.fromisoformat(x.strip()[:10])
        except ValueError:return None
    return None

def number(x):
    if blank(x) or isinstance(x,bool):return None
    try: v=float(x)
    except (ValueError,TypeError):return None
    return int(v) if math.isfinite(v) and v.is_integer() else None

def discipline(x):
    s=norm(x)
    if s in ('ms','m','male','man','men','menssingles','menssingle','mansingles','singlesmen','malesingles'):return 'MS'
    if s in ('ws','w','f','female','woman','women','womenssingles','womenssingle','womensingles','singleswomen','femalesingles','ladiesingles','ladies'):return 'WS'
    return None

def codebook_evidence(col,text):
    """Explicit temporal semantics required: don't use current or post-match rank."""
    if not col:return False
    n=norm(col)
    if any(x in n for x in ('prematch','rankbefore','beforematch')) and 'postmatch' not in n:return True
    for line in text.splitlines():
        # Field token, not arbitrary occurrence of an ID or a rank word.
        tokens=[norm(c) for c in re.split(r'[\t,|;]',line)[:3]]
        if n not in tokens:continue
        low=line.lower()
        if re.search(r'pre[- ]?match|before (the )?(match|tournament)|prior to (the )?(match|tournament)|as of (the )?match date|at the time of (the )?match',low) and not re.search(r'post[- ]?match|after the match|end.of.match',low):return True
    return False

ID_ALIASES=('player_id','playerid','bwf_player_id','bwf_id','id','player_code','player_number','player_no')
SIDES=[(('winner_id','winner_player_id','winner_bwf_id','win_player_id','winnerid','winner'),('loser_id','loser_player_id','loser_bwf_id','lose_player_id','loserid','loser'),'winner_loser'),
       (('player1_id','player_1_id','player_a_id','playera_id','p1_id','side1_id','player_id_1','first_player_id','player1','player_a'),('player2_id','player_2_id','player_b_id','playerb_id','p2_id','side2_id','player_id_2','second_player_id','player2','player_b'),'two_sides'),
       (('player_id','player_bwf_id'),('opponent_id','opponent_bwf_id'),'two_sides')]
RANK_PAIRS={
 'winner_loser':[(('winner_pre_match_rank','winner_rank_pre_match','pre_match_winner_rank','winner_rank_pre','winner_rank_before','winner_bwf_rank','winner_world_rank','winner_ranking','winner_rank','rank_winner','w_rank','win_rank'),('loser_pre_match_rank','loser_rank_pre_match','pre_match_loser_rank','loser_rank_pre','loser_rank_before','loser_bwf_rank','loser_world_rank','loser_ranking','loser_rank','rank_loser','l_rank','lose_rank'))],
 'two_sides':[(('player1_pre_match_rank','player1_rank_pre_match','pre_match_rank1','player1_rank_pre','player1_rank_before','player1_bwf_rank','player1_world_rank','player1_rank','p1_rank','rank1','rank_1','player_a_rank','rank_a','player1_ranking','rank_player1','bwf_rank_1'),('player2_pre_match_rank','player2_rank_pre_match','pre_match_rank2','player2_rank_pre','player2_rank_before','player2_bwf_rank','player2_world_rank','player2_rank','p2_rank','rank2','rank_2','player_b_rank','rank_b','player2_ranking','rank_player2','bwf_rank_2')),
 (('player_pre_match_rank','player_bwf_rank','player_world_rank','player_rank','rank_player','player_ranking'),('opponent_pre_match_rank','opponent_bwf_rank','opponent_world_rank','opponent_rank','rank_opponent','opponent_ranking'))]}

def detect(cols,pc,docs):
    m={}
    m['date']=field(cols,('match_date','date','played_date','match_day','game_date','match_datetime','matchdate'),True)
    m['disc']=field(cols,('discipline','event','category','gender','sex','match_type','event_type','match_discipline','type'),True)
    m['player_id']=field(pc,ID_ALIASES,True)
    m['dob']=field(pc,('date_of_birth','birth_date','dob','birthdate','birthday','dateofbirth'))
    for a,b,mode in SIDES:
        x,y=field(cols,a),field(cols,b)
        if x and y:m.update(a=x,b=y,orientation=mode);break
    if not m.get('a'):raise SchemaError('Missing explicitly identified match sides')
    m['winner']=None if m['orientation']=='winner_loser' else field(cols,('winner_id','winner_player_id','winner_bwf_id','winning_player_id','winner','winner_index','winner_side','winning_side','win','is_win','result'),True)
    m['r1']=m['r2']=None
    for aa,bb in RANK_PAIRS[m['orientation']]:
        u,v=field(cols,aa),field(cols,bb)
        if u and v:
            m['rank_candidates']=[u,v]
            if codebook_evidence(u,docs) and codebook_evidence(v,docs):m.update(r1=u,r2=v)
            break
    m['rank_date']=field(cols,('ranking_date','rank_date','ranking_week_date','bwf_ranking_date','prematch_ranking_date'))
    m['status']=field(cols,('status','match_status','result_status','match_result_status','match_state','completion_status'))
    # Pinned Dataverse codebook: BWF21 / pt15 / pt11 / walkover / retirement / unknown.
    m['score_format']=field(cols,('score_format',))
    m['flags']=[v for v in (field(cols,('walkover','is_walkover','wo','walkover_flag')),field(cols,('retired','retirement','is_retired','retirement_flag')),field(cols,('is_cancelled','cancelled','is_abandoned','abandoned'))) if v]
    m['match_id']=field(cols,('match_id','matchid','id','match_number','match_code'))
    m['tournament']=field(cols,('tournament_id','tournamentid','tournament_code','tournament'))
    m['round']=field(cols,('round','round_name','stage','match_round'))
    m['score']=field(cols,('score','scores','match_score','match_scores','result_score','set_scores','game_scores','score_text','final_score'))
    m['sets']=[];m['pairs']=[]
    for i in range(1,4):
        c=field(cols,(f'set{i}',f'set_{i}',f'game{i}',f'game_{i}',f'set{i}_score',f'game{i}_score',f'score{i}',f'score_{i}'))
        if c:m['sets'].append(c)
        labels=(('winner','win','w'),('loser','lose','l')) if m['orientation']=='winner_loser' else (('player1','player_1','player_a','p1','side1','a','player'),('player2','player_2','player_b','p2','side2','b','opponent'))
        halves=[]
        for names in labels:
            aliases=[]
            for k in names:
                for g in ('set','game','score','g','s'):
                    aliases.extend([f'{k}_{g}{i}',f'{g}{i}_{k}',f'{k}_{g}_{i}',f'{g}_{i}_{k}',f'{g}{i}_{k}_score',f'{k}_{g}{i}_score'])
                aliases.extend([f'{k}_score_{i}',f'{k}_score{i}',f'{k}_points{i}'])
            halves.append(field(cols,aliases))
        if all(halves):m['pairs'].append(halves)
    if not m['score'] and len(m['sets'])<2 and len(m['pairs'])<2 and not m['status']:
        raise SchemaError('No verified score/status layout; cannot distinguish completed matches from walkovers')
    return m

_BAD_STATUS=re.compile(r'walk.?over|retir|withdraw|abandon|cancel|default|disqualif|\bw/?o\b|\bbye\b',re.I)
_COMPLETE={'completed','complete','finished','played','normal','regular','finalized','finalised'}

def score_format_exclusion(row,m):
    """The documented classification is an additional gate, not score proof."""
    if not m.get('score_format'):return None  # generic fixtures/older schemas
    fmt=norm(cell(row,m['score_format']))
    if fmt=='bwf21':return None
    if fmt in ('walkover','retirement'):return 'retirement_walkover'
    return 'nonstandard_or_unknown_score_format'


def rejected(row,m):
    v=cell(row,m['status'])
    if not blank(v) and _BAD_STATUS.search(str(v)):return True
    for k in m['flags']:
        v=cell(row,k)
        if not blank(v) and number(v)!=0 and norm(v) not in ('0','false','no','n','none'):return True
    return False

def actual_winner(row,m,a,b):
    if m['orientation']=='winner_loser':return 1
    k=m['winner']; v=cell(row,k); token=ident(v); n=norm(k)
    # A declared winner ID must match one of the recorded participant IDs.
    if n.endswith('id') or n in ('winnerplayerid','winningplayerid'):
        return 1 if token==a else 2 if token==b else None
    if n in ('winnerindex','winnerside','winningside'):
        return 1 if token=='1' or norm(v) in ('a','player1','side1') else 2 if token=='2' or norm(v) in ('b','player2','side2') else None
    if n in ('win','iswin') and norm(m['a'])=='playerid':
        return 1 if token=='1' or norm(v) in ('true','win','won','w') else 2 if token=='0' or norm(v) in ('false','loss','lost','l') else None
    # Generic winner is accepted only when it is a participant ID and not an ambiguous 1/2 index.
    if token not in ('1','2'):return 1 if token==a else 2 if token==b else None
    return None

def game_pairs_text(s):
    if blank(s):return None
    text=str(s).strip().replace('–','-').replace('—','-')
    # No trailing retirement/administrative markers accepted.
    if not re.fullmatch(r'\d{1,2}\s*[-:]\s*\d{1,2}(?:\s*[,;/]?\s+\d{1,2}\s*[-:]\s*\d{1,2}|\s*[,;/]\s*\d{1,2}\s*[-:]\s*\d{1,2}){1,2}',text):return None
    return [(int(a),int(b)) for a,b in re.findall(r'(\d+)\s*[-:]\s*(\d+)',text)]

def verified_score(row,m,winner):
    from scoring_frs import legal_game
    games=None;explicit=False
    if len(m['pairs'])>=2:
        games=[];explicit=True
        for x,y in m['pairs']:
            a,b=cell(row,x),cell(row,y)
            if blank(a) and blank(b):continue
            # Many spreadsheets encode unplayed deciding games as 0-0.
            if number(a)==0 and number(b)==0 and len(games)==2:continue
            a,b=number(a),number(b)
            if a is None or b is None:return None
            games.append((a,b))
    elif len(m['sets'])>=2:
        games=game_pairs_text(' '.join(str(cell(row,k)) for k in m['sets'] if not blank(cell(row,k))))
    elif m['score']:games=game_pairs_text(cell(row,m['score']))
    if not games or len(games) not in (2,3):return None
    wins=[0,0]
    for a,b in games:
        if max(wins)==2 or not legal_game(a,b):return None
        wins[int(b>a)]+=1
    if max(wins)!=2:return None
    q=(sum(a for a,b in games),sum(b for a,b in games))
    if wins[winner-1]!=2:
        if explicit:return None
        # A two-column textual score can be winner-first or side-first. Its
        # completed game winner and the independently recorded winning ID fix orientation.
        q=q[::-1]
    return q

def ranks(row,m,day):
    if not m.get('r1') or not m.get('r2'):return None
    if m.get('rank_date') and not blank(cell(row,m['rank_date'])):
        d=dayvalue(cell(row,m['rank_date']))
        if d is None or d>=day:return None
    a,b=number(cell(row,m['r1'])),number(cell(row,m['r2']))
    if a is None or b is None or not 1<=a<=5000 or not 1<=b<=5000:return None
    return (a,b)

def age_terms(a,b):
    # Antisymmetric age difference plus career curvature; no assumed optimal age.
    return ((a-b)/10,((a-25)**2-(b-25)**2)/100)

def birth_ages(a,b,day,dobs):
    if a not in dobs or b not in dobs:return None
    x,y=((day-dobs[k]).days/365.2425 for k in (a,b))
    if not 12<=x<=60 or not 12<=y<=60:return None
    return age_terms(x,y)

def records(frame,players,m):
    ids=set(); dobs={}; conflicting=set(); audit=Counter()
    for vals in players.itertuples(index=False,name=None):
        row=dict(zip(players.columns,vals)); pid=ident(cell(row,m['player_id'])); dob=dayvalue(cell(row,m['dob']))
        if pid is None:continue
        ids.add(pid)
        if dob:
            if pid in dobs and dobs[pid]!=dob:conflicting.add(pid)
            dobs[pid]=dob
    for p in conflicting:dobs.pop(p,None)
    audit.update({'players_unique':len(ids),'dob_exact':len(dobs),'dob_conflicts':len(conflicting)})
    seen={}; conflicts=set(); known_pairs={}; valid=[]
    for vals in frame.itertuples(index=False,name=None):
        audit['rows']+=1; row=dict(zip(frame.columns,vals)); day=dayvalue(cell(row,m['date'])); d=discipline(cell(row,m['disc']))
        if day is None or day<date(2006,1,1) or day>=date(2026,1,1):audit['invalid_date']+=1;continue
        if not d:audit['invalid_discipline']+=1;continue
        ai,bi=ident(cell(row,m['a'])),ident(cell(row,m['b']))
        if not ai or not bi or ai==bi or ai not in ids or bi not in ids:audit['invalid_or_unjoined_ids']+=1;continue
        w=actual_winner(row,m,ai,bi)
        if not w:audit['invalid_winner']+=1;continue
        format_reason=score_format_exclusion(row,m)
        if format_reason:audit[format_reason]+=1;continue
        if rejected(row,m):audit['retirement_walkover']+=1;continue
        q=verified_score(row,m,w)
        if q is None:
            # Never include malformed/partial score as completed just because an outcome exists.
            status=norm(cell(row,m['status']))
            has_score=not blank(cell(row,m['score'])) or any(not blank(cell(row,k)) for k in m['sets']) or any(not blank(cell(row,k)) for pair in m['pairs'] for k in pair)
            if has_score or status not in _COMPLETE:audit['unverified_completion_or_score']+=1;continue
        rank=ranks(row,m,day)
        if ai>bi:
            ai,bi=bi,ai; w=3-w
            if q:q=q[::-1]
            if rank:rank=rank[::-1]
        age=birth_ages(ai,bi,day,dobs)
        rawid=ident(cell(row,m['match_id']));event=ident(cell(row,m['tournament']));rnd=ident(cell(row,m['round']))
        key=(d,day.isoformat(),rawid) if rawid else (d,day.isoformat(),event,rnd,ai,bi)
        signature=(d,day.isoformat(),event,rnd,ai,bi)
        rec=(day.isoformat(),d,ai,bi,int(w==1),q,rank,age)
        if key in seen:
            if seen[key]!=rec:conflicts.add(key)
            else:audit['duplicate_rows']+=1
            continue
        # Duplicate fixtures with distinct source IDs, when tournament and round are known.
        if event and rnd and signature in known_pairs:
            if known_pairs[signature]!=rec:conflicts.add(signature)
            else:audit['duplicate_fixture']+=1
            continue
        if event and rnd:known_pairs[signature]=rec
        seen[key]=rec
    if conflicts:raise SchemaError(f'Conflicting match IDs: {len(conflicts)}; resolve before modelling')
    valid=sorted(seen.values(),key=lambda x:x[:4]);audit['accepted']=len(valid)
    audit['accepted_with_scores']=sum(x[5] is not None for x in valid);audit['accepted_rank_pairs']=sum(x[6] is not None for x in valid);audit['accepted_age_pairs']=sum(x[7] is not None for x in valid)
    audit['MS']=sum(x[1]=='MS' for x in valid);audit['WS']=sum(x[1]=='WS' for x in valid)
    return valid,dict(audit)


def logit(p):
    p=min(1-1e-12,max(1e-12,p));return math.log(p/(1-p))

def design(rec,p,fields):
    _,_,_,_,_,_,rank,age=rec
    x=[]
    if 'frs' in fields:x.append(logit(p))
    if 'rank' in fields:
        if rank is None:return None
        x.append(math.log(rank[1]/rank[0]))
    if 'age' in fields:
        if age is None:return None
        x.extend(age)
    return x

def probability_metrics(y,p):
    import numpy as np
    p=np.clip(p,1e-12,1-1e-12); y=np.asarray(y)
    loss=-y*np.log(p)-(1-y)*np.log1p(-p)
    bins=np.minimum(9,(p*10).astype(int));ece=sum(float(np.sum(bins==i))/len(y)*abs(float(y[bins==i].mean()-p[bins==i].mean())) for i in range(10) if np.any(bins==i))
    return {'matches':int(len(y)),'log_loss':float(loss.mean()),'brier':float(((y-p)**2).mean()),'accuracy':float(np.where(p==.5,.5,(p>.5)==(y==1)).mean()),'ece10':ece}

def fit_beta(X,y):
    import numpy as np
    from scipy.optimize import minimize
    from scipy.special import expit
    # No intercept: switching sides complements the probability. Fixed ridge.
    def fun(b):
        z=X@b;return float(np.mean(np.logaddexp(0,z)-y*z)+.001*np.dot(b,b)),X.T@(expit(z)-y)/len(y)+.002*b
    r=minimize(fun,np.zeros(X.shape[1]),jac=True,method='BFGS',options={'gtol':1e-8,'maxiter':300})
    if not np.all(np.isfinite(r.x)) or np.linalg.norm(r.jac)>1e-5:raise ArithmeticError('Calibration did not converge')
    return r.x

def block_interval(days,y,base,other):
    # Descriptive paired month-block bootstrap, not a claim of independent evidence.
    import numpy as np
    y=np.asarray(y);base=np.clip(base,1e-12,1-1e-12);other=np.clip(other,1e-12,1-1e-12)
    loss=lambda p:-y*np.log(p)-(1-y)*np.log1p(-p)
    delta=loss(other)-loss(base);months=defaultdict(list)
    for i,d in enumerate(days):months[d[:7]].append(i)
    if len(months)<6:return None
    totals=np.array([(delta[ix].sum(),len(ix)) for ix in months.values()]);rng=np.random.default_rng(20261218)
    draws=rng.integers(0,len(totals),(1000,len(totals)));s=totals[draws].sum(axis=1);v=s[:,0]/s[:,1]
    return {'delta_log_loss':float(delta.mean()),'month_block_ci95':np.quantile(v,[.025,.975]).tolist(),'months':len(months)}

def chronological_splits(days):
    """Earlier history only warms ratings: calibration fit is 2019–2021."""
    return [[i for i,d in enumerate(days) if FIT_START<=d<FIT_END],
            [i for i,d in enumerate(days) if FIT_END<=d<CHECK_END],
            [i for i,d in enumerate(days) if CHECK_END<=d<END]]


def model_experiment(valid):
    import numpy as np
    from scipy.special import expit
    from frs_runtime import Runtime
    result={}
    for d in ('MS','WS'):
        perday=defaultdict(list)
        for r in valid:
            if r[1]==d:perday[r[0]].append(r)
        if not perday:continue
        days=[]
        for day,rows in sorted(perday.items()):
            entries=[]
            for _,_,a,b,y,q,*_ in rows:entries.append(((a,),(b,),y,q,q[0]/sum(q) if q else None))
            days.append((day,entries))
        print(d,'replaying frozen FRS on licensed data',len(perday),'days',flush=True)
        run=Runtime(days,d,END)
        allrows=[]
        for day,i,y,p,g in run.trace:
            rec=perday[day][i]
            assert rec[4]==y
            if g!='cold':allrows.append((rec,p))
        result[d]={'warm_forecasts':len(allrows),'all_forecasts':len(run.trace),'cohorts':{}}
        for cohort,filterfields,candidates in [
          ('all',(),{'calibrated_frs':('frs',)}),
          ('rank',('rank',),{'calibrated_frs':('frs',),'rank_only':('rank',),'frs_rank':('frs','rank')}),
          ('age',('age',),{'calibrated_frs':('frs',),'frs_age':('frs','age')}),
          ('rank_age',('rank','age'),{'calibrated_frs':('frs',),'frs_rank':('frs','rank'),'frs_age':('frs','age'),'frs_rank_age':('frs','rank','age')})]:
            pop=[(r,p) for r,p in allrows if design(r,p,filterfields) is not None]
            dates=[r[0] for r,p in pop];splits=chronological_splits(dates)
            label=['2019-2021','2022-2023','2024-2025']; total={x:len(v) for x,v in zip(label,splits)}
            if min(total.values())<100:
                result[d]['cohorts'][cohort]={'status':'insufficient_matched_coverage','sample_counts':total,'matched':len(pop)};continue
            y=np.array([r[4] for r,p in pop]); pr=np.array([p for r,p in pop])
            scores={};predictions={}
            predictions['frozen_frs']=pr
            for name,fields in candidates.items():
                X=np.array([design(r,p,fields) for r,p in pop]);beta=fit_beta(X[splits[0]],y[splits[0]])
                predictions[name]=expit(X@beta);scores[name]={'coefficients':beta.tolist()}
            for name,p in predictions.items():
                scores.setdefault(name,{})['metrics']={x:probability_metrics(y[idx],p[idx]) for x,idx in zip(label,splits)}
            # Pick the lowest validation loss only; test is retrospective and never used to fit.
            selected=min(predictions,key=lambda n:scores[n]['metrics'][label[1]]['log_loss'])
            test=splits[2]; interval=block_interval([dates[i] for i in test],y[test],predictions['calibrated_frs'][test],predictions[selected][test])
            result[d]['cohorts'][cohort]={'status':'evaluated','sample_counts':total,'matched':len(pop),'coverage':len(pop)/max(1,len(allrows)),'models':scores,'validation_selected':selected,'selected_vs_calibrated_frs_test':interval}
        print(d,json.dumps(result[d],separators=(',',':')),flush=True)
    return result

def inspect_books(directory):
    import pandas as pd
    books={}
    for name in ('matches.xlsx','players.xlsx','tournaments.xlsx'):
        with pd.ExcelFile(directory/name,engine='openpyxl') as xf:
            sheets={sheet:list(pd.read_excel(xf,sheet_name=sheet,nrows=0).columns.astype(str)) for sheet in xf.sheet_names}
            print('Workbook',name,'sheets/headers:',json.dumps(sheets,ensure_ascii=False),flush=True)
            if len(sheets)!=1:raise SchemaError(f'{name} has multiple sheets; review selection')
            df=pd.read_excel(xf,sheet_name=xf.sheet_names[0],dtype=object);df.columns=df.columns.astype(str);books[name]=df
            print(name,'rows:',len(df),flush=True)
    return books

def run(directory,output):
    output.mkdir(parents=True,exist_ok=True)
    report={'research_only':True,'source_DOI':DOI,'source_version':'3.0','attribution':'Sun, Mingchao; Zhang, Fengkai (2026). A relational dataset of international badminton singles matches with ranking and Elo measures, 2006–2025. DOI 10.7910/DVN/RSAYV5; Scientific Data DOI 10.1038/s41597-026-08408-4. CC BY 4.0. Fred analysis is a separate derivative evaluation.', 'limitations':'Singles only; historical through 2025, no current 2026 rankings. Existing FRS parameter selection used overlapping earlier history, so all metrics including 2024–2025 are retrospective rather than independent prospective validation. Excludes uncertain match completion and unsupported score rules; missing covariates are never imputed. No player names, DOBs, match rows or predictions output.'}
    try:
        report['provenance']=fetch_dataset(directory)
        docs='\n'.join((directory/n).read_text(encoding='utf-8-sig',errors='replace') for n in ('README.txt','codebook.csv'))
        print('Source documentation (review terms and exact variables):\n'+docs[:24000],flush=True)
        books=inspect_books(directory);matches=books['matches.xlsx'];players=books['players.xlsx']
        report['schema']={k:{'columns':list(v.columns),'rows':len(v)} for k,v in books.items()}
        m=detect(matches.columns,players.columns,docs);report['mapping']=m;print('Mapping:',json.dumps(m),flush=True)
        if not m['score_format']:raise SchemaError('Pinned score_format column missing; review schema')
        valid,audit=records(matches,players,m);report['audit']=audit;print('Audit:',json.dumps(audit),flush=True)
        if not valid or min(audit['MS'],audit['WS'])<1000 or len(valid)/len(matches)<.75:
            raise SchemaError('Too little safely interpreted data; review audit rather than fit a misleading sample')
        report['evaluation']=model_experiment(valid);report['status']='evaluated';print('Licensed singles retrospective evaluation complete.',flush=True)
    except SchemaError as e:
        report['status']='schema_review_required';report['reason']=str(e);print('SCHEMA REVIEW:',e,flush=True)
    except Exception as e:
        report['status']='failed';report['reason']=f'{type(e).__name__}: {e}';raise
    finally:
        (output/'frs-licensed-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    return report


def test_download_integrity():
    """Regression: original CSV checksum/size, raw files, and fail-closed paths."""
    from contextlib import redirect_stdout
    from unittest.mock import patch
    original=b'variable,description\r\nwinner_rank,Pre-match BWF world ranking\r\n'
    transformed=b'variable\tdescription\nwinner_rank\tPre-match BWF world ranking\n'
    payloads={name:(original if name=='codebook.tab' else (name+' fixture').encode()) for name in FILES}
    files=[]
    for name,file_id in FILES.items():
        raw=payloads[name]
        meta={'id':file_id,'filename':name,'filesize':len(raw),'tabularData':False,
              'checksum':{'type':'MD5','value':hashlib.md5(raw).hexdigest()}}
        if name=='codebook.tab':
            meta.update(tabularData=True,filesize=len(transformed),originalFileName='codebook.csv',
                        originalFileFormat='text/comma-separated-values',originalFileSize=len(original))
        files.append({'restricted':False,'dataFile':meta})
    version={'versionNumber':3,'versionMinorNumber':0,'versionState':'RELEASED',
             'license':{'uri':'https://creativecommons.org/licenses/by/4.0'},'files':files}
    codebook=next(f['dataFile'] for f in files if f['dataFile']['filename']=='codebook.tab')
    calls=[]
    def fake_fetch(url,cap):
        calls.append(url)
        if '/api/datasets/' in url:return json.dumps({'data':{'id':1,'latestVersion':version}}).encode()
        for name,file_id in FILES.items():
            base=f'{BASE}/api/access/datafile/{file_id}'
            if url==base:
                return transformed if name=='codebook.tab' else payloads[name]
            if name=='codebook.tab' and url==base+'?format=original':return payloads[name]
        raise AssertionError('Unexpected download URL')
    def test_run(expect_failure=False):
        with tempfile.TemporaryDirectory() as td, patch.object(sys.modules[__name__],'fetch',side_effect=fake_fetch), redirect_stdout(io.StringIO()):
            directory=Path(td)
            if expect_failure:
                try:fetch_dataset(directory)
                except ValueError:
                    assert not (directory/'codebook.csv').exists()
                    return
                raise AssertionError('Unverified codebook accepted')
            result=fetch_dataset(directory)
            assert (directory/'codebook.csv').read_bytes()==original and not (directory/'codebook.tab').exists()
            assert all((directory/n).read_bytes()==payloads[n] for n in FILES if n!='codebook.tab')
            assert result['files']['codebook.tab']['bytes']==len(original)
            assert result['files']['codebook.tab']['download_format']=='original'
            assert result['files']['codebook.tab']['sha256']==hashlib.sha256(original).hexdigest()
            assert codebook_evidence('winner_rank',original.decode())
    test_run()
    assert f'{BASE}/api/access/datafile/{FILES["codebook.tab"]}?format=original' in calls
    assert f'{BASE}/api/access/datafile/{FILES["codebook.tab"]}' not in calls
    payloads['codebook.tab']=b'x'+original[1:];test_run(True)  # same size, wrong checksum
    payloads['codebook.tab']=original[:-1];test_run(True)  # short body
    payloads['codebook.tab']=transformed;test_run(True)  # wrong representation
    payloads['codebook.tab']=original
    codebook['originalFileFormat']='text/plain';test_run(True)  # metadata drift
    codebook['originalFileFormat']='text/comma-separated-values'
    codebook['originalFileSize']=500_001;test_run(True)  # bounded resource usage
    print('Dataverse original-codebook integrity regression passed.')


def test_observed_schema():
    """Schema regression grounded in the checksum-verified V3.0 runner log."""
    columns=['match_date','tournament_id','type','round','winner_id','score','loser_id','duration',
             'winner_rank','loser_rank','winner_elo','loser_elo','winner_next_elo','loser_next_elo','score_format']
    player_columns=['player_id','name','gender','association','birthday','bwf_id','height','weight','handed']
    docs=('table,variable,key_type,data_type,definition,unit_format,notes\n'
          'matches,winner_rank,,numeric,Pre-match BWF world ranking of winner,,\n'
          'matches,loser_rank,,numeric,Pre-match BWF world ranking of loser,,\n')
    m=detect(columns,player_columns,docs)
    assert (m['disc'],m['score_format'],m['orientation'],m['dob'],m['r1'],m['r2'])==('type','score_format','winner_loser','birthday','winner_rank','loser_rank')
    assert score_format_exclusion({'score_format':'BWF21'},m) is None
    for fmt in ('pt15','pt11','unknown',None,''):
        assert score_format_exclusion({'score_format':fmt},m)=='nonstandard_or_unknown_score_format'
    for fmt in ('walkover','retirement'):
        assert score_format_exclusion({'score_format':fmt},m)=='retirement_walkover'
    assert chronological_splits(['2018-12-31','2019-01-01','2021-12-31','2022-01-01','2023-12-31','2024-01-01','2025-12-31','2026-01-01'])==[[1,2],[3,4],[5,6]]
    # The source provides post-match Elo columns as well; they must never enter
    # the rank/age design or be used as evidence for pre-match ranks.
    guarded=detect(columns,player_columns,docs.replace('Pre-match','Post-match'))
    assert guarded['r1'] is None and guarded['r2'] is None
    print('Observed Dataverse schema, score-format and chronological split regressions passed.')
    return columns,player_columns,m


def self_test():
    test_download_integrity()
    columns,player_columns,actual_mapping=test_observed_schema()
    import pandas as pd, numpy as np
    from frs_runtime import Runtime
    from scipy.special import expit
    fixture_players=pd.DataFrame([{'player_id':1,'birthday':date(2000,1,1)}, {'player_id':2,'birthday':date(2002,1,1)}],columns=player_columns)
    fixture_rows=[]
    for i,fmt in enumerate(('BWF21','pt15','pt11','walkover','retirement','unknown','BWF21')):
        fixture_rows.append(dict(match_date=date(2023,1,i+1),tournament_id=1,type='MS',round='R16',winner_id=1,loser_id=2,score='21-18 21-16' if i<6 else '21-18 9-5',winner_rank=3,loser_rank=5,score_format=fmt))
    fixture_records,fixture_audit=records(pd.DataFrame(fixture_rows,columns=columns),fixture_players,actual_mapping)
    assert len(fixture_records)==1 and fixture_records[0][5]==(42,34) and fixture_records[0][6]==(3,5)
    assert fixture_audit['retirement_walkover']==2 and fixture_audit['nonstandard_or_unknown_score_format']==3 and fixture_audit['unverified_completion_or_score']==1
    players=pd.DataFrame({'player_id':[10,20,30],'date_of_birth':[date(2000,1,1),date(1998,1,1),date(2002,1,1)]})
    rows=[dict(match_id='one',match_date=date(2023,1,1),discipline='MS',winner_id=20,loser_id=10,score='21-18 17-21 21-16',winner_rank=3,loser_rank=5),dict(match_id='two',match_date=date(2023,1,2),discipline='MS',winner_id=10,loser_id=30,score='21-10 21-8',winner_rank=5,loser_rank=100),dict(match_id='three',match_date=date(2023,1,3),discipline='MS',winner_id=10,loser_id=20,score='21-2 RET',winner_rank=5,loser_rank=3)]
    matches=pd.DataFrame(rows+[rows[0]])
    docs='winner_rank\tPre-match BWF world ranking\nloser_rank\tBWF ranking before match'
    m=detect(matches.columns,players.columns,docs);assert m['orientation']=='winner_loser' and m['r1']=='winner_rank'
    good,audit=records(matches,players,m);assert len(good)==2 and audit['duplicate_rows']==1 and audit['unverified_completion_or_score']==1
    assert good[0][:7]==('2023-01-01','MS','10','20',0,(55,59),(5,3))
    assert good[0][7]==tuple(-x for x in birth_ages('20','10',date(2023,1,1),{'10':date(2000,1,1),'20':date(1998,1,1)}))
    assert not detect(matches.columns,players.columns,'winner_rank\tPost-match rank')['r1']
    assert game_pairs_text('21-19,21-17')==[(21,19),(21,17)]
    assert game_pairs_text('21-19 21-17 walkover') is None
    assert rank_unsafe_test(m)
    assert not rejected({'flag':0.0},{'status':None,'flags':['flag']})
    assert rejected({'flag':1.0},{'status':None,'flags':['flag']})
    assert actual_winner({'winner_index':2.0},{'orientation':'sides','winner':'winner_index'},'10','20')==2
    r=Runtime([('2023-01-01',[(('10',),('20',),1,(42,15),42/57)]),('2023-01-02',[(('10',),('20',),0,(10,42),10/52)])],'MS','2023-01-02')
    r2=Runtime([('2023-01-01',[(('10',),('20',),1,(42,15),42/57)])],'MS','2023-01-02')
    assert abs(r.probability(('10',),('20',))-r2.probability(('10',),('20',)))<1e-12
    X=np.array([[1.,2.],[-1.,-2.],[.5,1.],[-.5,-1.]]);y=np.array([1.,0.,1.,0.]);b=fit_beta(X,y)
    assert np.allclose(expit(X@b)+expit(-X@b),1.)
    assert probability_metrics(y,expit(X@b))['accuracy']==1
    from datetime import timedelta
    synthetic=[]
    rng=np.random.default_rng(42)
    for year in (2019,2022,2024):
        for i in range(130):
            dy=(date(year,1,1)+timedelta(days=i)).isoformat()
            for d in ('MS','WS'):
                y=int(rng.random()<.65);q=(42,29) if y else (29,42)
                synthetic.append((dy,d,'a','b',y,q,(10,20),(.1,.05)))
    # Silence individual synthetic metric details; check the complete experiment contract.
    from contextlib import redirect_stdout
    with redirect_stdout(io.StringIO()): report=model_experiment(sorted(synthetic))
    for d in ('MS','WS'):
        assert report[d]['cohorts']['rank_age']['status']=='evaluated'
        assert report[d]['cohorts']['rank_age']['models']['frs_rank_age']['metrics']['2024-2025']['matches']==130
    print('Licensed FRS safeguards passed (synthetic identities, orientation, chronology, rank metadata, completed scores, duplicates, symmetry, fitting and full chronological experiment).')

def rank_unsafe_test(m):
    r={'winner_rank':10,'loser_rank':30,'rankdate':date(2023,1,2)}; v={**m,'rank_date':'rankdate'}
    return ranks(r,v,date(2023,1,1)) is None and ranks(r,v,date(2023,1,3))==(10,30)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--self-test',action='store_true');ap.add_argument('--output',type=Path);args=ap.parse_args()
    if args.self_test:self_test()
    if args.output:
        with tempfile.TemporaryDirectory(prefix='fred-licensed-') as td:run(Path(td),args.output)
    if not args.self_test and not args.output:ap.error('specify --self-test or --output')
