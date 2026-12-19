#!/usr/bin/env python3
"""Fred: private completed-game performance analytics and aggregate research.
No network calls or automatic uploads. Input: saved Chess.com monthly JSON archives.
Research: public Lichess PGN headers (CC0), no per-player results exported.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json, math, random, re, statistics
from pathlib import Path
from zoneinfo import ZoneInfo

FORMATS = ('bullet','blitz','rapid')
TAG = re.compile(r'^\[(\w+) "((?:[^"\\]|\\.)*)"\]$')
RESULT = {'1-0':1.,'0-1':0.,'1/2-1/2':.5}
LOSS_REASONS = {'checkmated','resigned','timeout','abandoned'}
DRAW_REASONS = {'agreed','repetition','stalemate','insufficient','50move','timevsinsufficient'}

@dataclass(frozen=True)
class Game:
    key: str
    stamp: int
    mode: str
    colour: str
    rating: int
    opponent: int
    score: float
    reason: str = 'unknown'
    control: str = ''
    @property
    def day(self): return self.stamp // 86400
    @property
    def expected(self): return expected(self.rating-self.opponent)
    @property
    def residual(self): return self.score-self.expected

def expected(delta):
    return 1/(1+10**(-max(-4000,min(4000,delta))/400))

def headers(pgn):
    out = {}
    for line in pgn.splitlines():
        match = TAG.fullmatch(line.strip())
        if match: out[match[1]] = match[2]
        elif out and line.strip() and not line.startswith('['): break
    return out

def chesscom_game(raw,user):
    if raw.get('rated') is not True or raw.get('rules')!='chess' or raw.get('time_class') not in FORMATS: return None
    sides = [c for c in ('white','black') if str(raw.get(c,{}).get('username','')).casefold()==user.casefold()]
    if len(sides)!=1: return None
    c=sides[0]; o='black' if c=='white' else 'white'; h=headers(raw.get('pgn',''))
    if h.get('Result') not in RESULT: return None
    score=RESULT[h['Result']] if c=='white' else 1-RESULT[h['Result']]
    player,opponent=raw[c],raw[o]
    reason=str(player.get('result','unknown'))
    # Reject mismatched or administrative results rather than silently counting them.
    if not ((score==1 and reason=='win' and opponent.get('result') in LOSS_REASONS) or (score==0 and reason in LOSS_REASONS and opponent.get('result')=='win') or (score==.5 and reason in DRAW_REASONS and opponent.get('result') in DRAW_REASONS)): return None
    if h.get(c.title(),'').casefold()!=user.casefold() or h.get(o.title(),'').casefold()!=str(opponent.get('username','')).casefold(): return None
    try: r,ro,t=int(h[c.title()+'Elo']),int(h[o.title()+'Elo']),int(raw['end_time'])
    except (KeyError,ValueError,TypeError): return None
    if not (0<r<=4000 and 0<ro<=4000 and 0<t<=int(datetime.now(timezone.utc).timestamp())): return None
    key=raw.get('uuid') or raw.get('url')
    if not key: return None
    return Game(str(key),t,raw['time_class'],c,r,ro,score,reason if score!=1 else 'win:'+str(opponent['result']),str(raw.get('time_control','')))

def load_private(paths,user):
    by_id={}; conflicts=set(); rejected=0; duplicates=0
    for path in paths:
        data=json.loads(Path(path).read_text())
        for raw in data['games']:
            g=chesscom_game(raw,user)
            if g is None: rejected+=1; continue
            if g.key in by_id:
                duplicates+=1
                if by_id[g.key]!=g: conflicts.add(g.key)
            else: by_id[g.key]=g
    return sorted((g for k,g in by_id.items() if k not in conflicts),key=lambda g:(g.stamp,g.key)),{'rejected':rejected,'duplicates':duplicates,'conflicting_ids':len(conflicts)}

def offset_fit(games,prior_sd=200):
    # Penalised fractional Bernoulli score likelihood; not a draw probability model.
    k=math.log(10)/400; x=0.
    for _ in range(25):
        p=[expected(g.rating-g.opponent+x) for g in games]
        grad=k*sum(g.score-v for g,v in zip(games,p))-x/prior_sd**2
        info=k*k*sum(v*(1-v) for v in p)+1/prior_sd**2
        dx=grad/info; x+=max(-200,min(200,dx))
        if abs(dx)<1e-6: break
    return x,1/math.sqrt(info)

def stats(games):
    n=len(games)
    if not n: return {'n':0}
    score=sum(g.score for g in games)/n; exp=sum(g.expected for g in games)/n
    return {'n':n,'wins':sum(g.score==1 for g in games),'draws':sum(g.score==.5 for g in games),'losses':sum(g.score==0 for g in games),'score':round(score,4),'expected_score':round(exp,4),'adjusted_score_gap':round(score-exp,4)}

def block_interval(games,seed=421):
    days=defaultdict(list)
    for g in games: days[g.day].append(g.residual)
    if len(days)<10 or len(games)<30: return None
    # Non-overlapping seven-calendar-day clusters; require 8 distinct clusters.
    blocks=defaultdict(list)
    for day,rs in days.items(): blocks[day//7].extend(rs)
    if len(blocks)<8: return None
    parts=[(sum(x),len(x)) for x in blocks.values()]; rng=random.Random(seed); out=[]
    for _ in range(1000):
        sample=rng.choices(parts,k=len(parts)); out.append(sum(x[0] for x in sample)/sum(x[1] for x in sample))
    out.sort(); return [round(out[25],4),round(out[974],4)]

def split_stats(games,key):
    groups=defaultdict(list)
    for g in games: groups[key(g)].append(g)
    return {str(k):{**stats(v),'gap_interval_95':block_interval(v),'small_sample':len(v)<30} for k,v in sorted(groups.items())}

def ew_form(games,half_life=14):
    if not games: return None
    last=games[-1].day; w=[2**(-(last-g.day)/half_life) for g in games]
    return {'half_life_days':half_life,'adjusted_score_gap':round(sum(a*g.residual for a,g in zip(w,games))/sum(w),4),'effective_n':round(sum(w)**2/sum(a*a for a in w),1)}

def describe(games,tz='UTC'):
    zone=ZoneInfo(tz); result={}
    for mode in FORMATS:
        gs=[g for g in games if g.mode==mode]
        if not gs: continue
        x,se=offset_fit(gs)
        last=gs[-1].day
        # Sessions are approximate clusters by completion time, not measured fatigue.
        previous=[]; session=[]; session_pos=0; prev=None; win=loss=maxw=maxl=0
        for g in gs:
            if prev is None or g.stamp-prev.stamp>1800 or g.stamp==prev.stamp: session_pos=0
            else: session_pos+=1; previous.append(('after_loss' if prev.score==0 else 'after_win' if prev.score==1 else 'after_draw',g))
            session.append(('first' if session_pos==0 else '2_to_3' if session_pos<3 else '4_plus',g))
            win=win+1 if g.score==1 else 0; loss=loss+1 if g.score==0 else 0
            maxw=max(maxw,win); maxl=max(maxl,loss); prev=g
        def group_pairs(pairs):
            d=defaultdict(list)
            for k,g in pairs:d[k].append(g)
            return {k:{**stats(v),'gap_interval_95':block_interval(v),'small_sample':len(v)<30} for k,v in d.items()}
        ups=[g.opponent-g.rating for g in gs if g.score==1]
        ratings=[g.rating for g in gs]
        days=defaultdict(list)
        for g in gs: days[g.day].append(g.rating)
        daily=[(d,statistics.mean(v)) for d,v in sorted(days.items())]
        recent=[g for g in gs if g.day>=last-29]
        prior=[g for g in gs if last-59<=g.day<last-29]
        result[mode]={**stats(gs),'gap_interval_95':block_interval(gs),'first_game_utc':datetime.fromtimestamp(gs[0].stamp,timezone.utc).isoformat(),'latest_game_utc':datetime.fromtimestamp(gs[-1].stamp,timezone.utc).isoformat(), 'rating_samples':{'latest_pregame':ratings[-1],'peak_pregame':max(ratings),'first_pregame':ratings[0],'daily_pregame_mean_last_60':daily[-60:], 'observed_rating_sd':round(statistics.pstdev(ratings),1)},'performance_offset':{'points':round(x,1),'conditional_model_sd':round(se,1),'small_sample':len(gs)<30},'form':ew_form(gs),'recent_30_days':stats(recent),'previous_30_days':stats(prior),'colour':split_stats(gs,lambda g:g.colour),'opposition':split_stats(gs,lambda g:'stronger_100+' if g.opponent-g.rating>=100 else 'weaker_100+' if g.rating-g.opponent>=100 else 'within_100'),'local_completion_hour_6h':split_stats(gs,lambda g:f'{(datetime.fromtimestamp(g.stamp,zone).hour//6)*6:02d}:00'),'time_control':split_stats(gs,lambda g:g.control),'termination':dict(Counter(g.reason for g in gs)),'after_result_same_session':group_pairs(previous),'session_position':group_pairs(session),'records':{'longest_win_streak':maxw,'longest_loss_streak':maxl,'largest_rating_upset_win':max(ups) if ups else None}}
    return {'schema':1,'timezone':tz,'formats':result,'limitations':['Ratings sampled before games, not live ratings.','Session boundaries use completion gaps within a time class; not actual play duration or fatigue.','Adjusted score gaps use Elo expected scores; descriptive associations, not causes.','Intervals are approximate seven-day cluster bootstrap intervals; sparse groups are flagged.','No engine judgments, psychological labels or future rating predictions.']}

def pgn_headers(path,limit):
    import zstandard as zstd, io
    with open(path,'rb') as f, zstd.ZstdDecompressor().stream_reader(f) as reader, io.TextIOWrapper(reader,encoding='utf-8',errors='replace') as stream:
        h={}; emitted=0
        for line in stream:
            match=TAG.fullmatch(line.strip())
            if match:
                k,v=match.groups()
                if k=='Event' and h:
                    yield h; emitted+=1; h={}
                    if emitted>=limit:return
                h[k]=v
        if h and emitted<limit:yield h

def lichess_games(path,limit):
    out=defaultdict(list)
    for h in pgn_headers(path,limit):
        event=h.get('Event','').lower(); mode=next((x for x in FORMATS if f'rated {x} game'==event),None)
        if mode is None or h.get('Result') not in RESULT:continue
        try:
            dt=datetime.strptime(h['UTCDate']+' '+h['UTCTime'],'%Y.%m.%d %H:%M:%S').replace(tzinfo=timezone.utc)
            r,ro=int(h['WhiteElo']),int(h['BlackElo']); w,b=h['White'],h['Black']; key=h['Site']
        except (ValueError,KeyError):continue
        if not (0<r<=4000 and 0<ro<=4000) or w==b:continue
        for user,c,a,z,s in [(w,'white',r,ro,RESULT[h['Result']]),(b,'black',ro,r,1-RESULT[h['Result']])]:
            out[(user.casefold(),mode)].append(Game(key,int(dt.timestamp()),mode,c,a,z,s))
    return out

def benchmark(train,test):
    # Freeze all histories before each test day (PGN provides start time, not finish time).
    # Exclude immediately preceding day as well to reduce long-game boundary leakage.
    totals=defaultdict(lambda:[0,0.,0.]); profiles=0
    for key,gs in test.items():
        history=sorted(train.get(key,[]),key=lambda g:g.stamp)
        if len(history)<10:continue
        groups=defaultdict(list)
        for g in gs:groups[g.day].append(g)
        used=False
        for day,chunk in sorted(groups.items()):
            past=[g for g in history if g.day<day-1]
            if len(past)>=10:
                used=True; x,_=offset_fit(past)
                policies=[('elo',0),('static_offset',x)]+[(f'form_{hl}d',offset_fit([h for h in past if h.day>=day-hl])[0]) for hl in (7,14,30)]
                for g in chunk:
                    for label,delta in policies:
                        p=expected(g.rating-g.opponent+delta); t=totals[label];t[0]+=1;t[1]-=g.score*math.log(p)+(1-g.score)*math.log1p(-p);t[2]+=(g.score-p)**2
            history.extend(chunk)
        profiles+=used
    return {'aggregate_only':True,'profiles':profiles,'metrics':{k:{'n':n,'fractional_log_loss':a/n,'score_mse':b/n} for k,(n,a,b) in totals.items() if n},'limitations':'Historical Lichess, chronological prior-day updates with one-day embargo, correlated player-game observations, no personal forecasts; compare on identical eligible rows. Form windows are exploratory.'}

def self_test():
    raw={'rated':True,'rules':'chess','time_class':'blitz','time_control':'180','end_time':1700000000,'uuid':'a','white':{'username':'Example','result':'win'},'black':{'username':'Other','result':'resigned'},'pgn':'[White "Example"]\n[Black "Other"]\n[WhiteElo "1200"]\n[BlackElo "1500"]\n[Result "1-0"]\n\n1. e4 1-0'}
    g=chesscom_game(raw,'example'); assert g and g.score==1 and g.expected<.2
    b=chesscom_game(raw,'other');assert b and b.score==0 and b.colour=='black' and abs(g.expected+b.expected-1)<1e-12
    assert chesscom_game({**raw,'rated':False},'example') is None
    assert chesscom_game({**raw,'pgn':raw['pgn'].replace('1-0','*')},'example') is None
    assert offset_fit([g]*20)[0]>0 and offset_fit([b]*20)[0]<0
    assert describe([g])['formats']['blitz']['records']['largest_rating_upset_win']==300
    assert block_interval([g]*100) is None
    assert not benchmark({},{} )['metrics']
    from dataclasses import replace
    past=[replace(g,key=str(i),stamp=g.stamp+i*86400) for i in range(12)]
    future=[replace(g,key='future',stamp=g.stamp+20*86400)]
    check=benchmark({('example','blitz'):past},{('example','blitz'):future})
    assert check['profiles']==1 and all(v['n']==1 for v in check['metrics'].values())
    assert check['metrics']['static_offset']['fractional_log_loss']<check['metrics']['elo']['fractional_log_loss']
    print('Performance analytics safeguards passed.')

def main():
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--archive-json',nargs='+');p.add_argument('--username');p.add_argument('--timezone',default='UTC');p.add_argument('--train');p.add_argument('--test');p.add_argument('--limit',type=int,default=20000);p.add_argument('--output');a=p.parse_args()
    if a.self_test:self_test()
    if a.archive_json:
        if not a.username or not a.output:p.error('private mode requires username and output path')
        games,audit=load_private(a.archive_json,a.username);data=describe(games,a.timezone);data['ingestion']=audit
        Path(a.output).write_text(json.dumps(data,indent=2));print('Private report saved locally; no upload.');return
    if a.train and a.test:
        data=benchmark(lichess_games(a.train,a.limit),lichess_games(a.test,a.limit));print(json.dumps(data,indent=2))
        if a.output:Path(a.output).write_text(json.dumps(data,indent=2))
    elif not a.self_test:p.error('choose --self-test, --archive-json, or --train and --test')
if __name__=='__main__':main()
