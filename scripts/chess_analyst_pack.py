#!/usr/bin/env python3
"""Convert Fred's private completed-game review into a bounded USB display pack.
No network calls. Do not upload a personal report or generated personal pack.
The full report remains on the Mac; display values are rounded and sampled.
"""
import argparse
from datetime import datetime, timezone
import json, math, os, re, tempfile
from pathlib import Path

CAP=6800
MODES=('rapid','blitz','bullet')
PHASES=('opening','middlegame','endgame')


def pct(v):
    return 'n/a' if v is None else f'{100*v:.1f}%'


def gap(v):
    return 'n/a' if v is None else f'{100*v:+.1f} pp'


def value(v):
    return 'n/a' if v is None else str(v)


def clean(s,n=48):
    return str(s).encode('ascii','replace').decode().replace('\n',' ').replace('\r',' ')[:n]


def card(mode,title,*rows):
    return {'m':mode,'t':title,'r':[clean(x) for x in rows]}


def sample(items,n):
    if len(items)<=n:return items
    return [items[round(i*(len(items)-1)/(n-1))] for i in range(n)]


def split(label,s):
    if not s or not s.get('n'):return f'{label}: no games'
    return f'{label}: {gap(s.get("adjusted_score_gap"))} (n={s["n"]})'


def cards_for(mode,s,p):
    r=s['rating_samples']; z=s.get('records',{}); f=s.get('form') or {}; b=s.get('performance_offset',{}); ci=s.get('gap_interval_95'); n=s['n']
    cards=[card(mode,'Performance',f'{n} rated games in archive',f'W {s["wins"]}  D {s["draws"]}  L {s["losses"]}',f'Score {pct(s["score"])} / expected {pct(s["expected_score"])}',f'vs Elo expectation: {gap(s["adjusted_score_gap"])}',f'Latest pregame Elo: {r["latest_pregame"]}',f'Peak pregame: {r["peak_pregame"]}; through {s["latest_game_utc"][:10]}'),
      card(mode,'Form & uncertainty',f'14d weighted gap: {gap(f.get("adjusted_score_gap"))}',f'Effective sample: {value(f.get("effective_n"))}',f'95% gap interval: {gap(ci[0])} to {gap(ci[1])}' if ci else '95% gap interval: insufficient history',f'Model offset: {value(b.get("points"))} Elo', 'Offset is descriptive, not a forecast', 'Small sample' if n<30 else 'Archive-relative; not live rating'),
      card(mode,'Colour & opponents',split('White',s.get('colour',{}).get('white')),split('Black',s.get('colour',{}).get('black')),split('Stronger 100+',s.get('opposition',{}).get('stronger_100+')),split('Within 100',s.get('opposition',{}).get('within_100')),split('Weaker 100+',s.get('opposition',{}).get('weaker_100+')),'Gap = actual minus expected score'),
      card(mode,'Playing patterns',split('After win',s.get('after_result_same_session',{}).get('after_win')),split('After loss',s.get('after_result_same_session',{}).get('after_loss')),split('First in session',s.get('session_position',{}).get('first')),split('Game 4+',s.get('session_position',{}).get('4_plus')),'30m completion-gap session proxy','Associations, not causes'),
      card(mode,'Records & recent',f'Longest win streak: {value(z.get("longest_win_streak"))}',f'Longest loss streak: {value(z.get("longest_loss_streak"))}',f'Biggest upset win: {value(z.get("largest_rating_upset_win"))} Elo diff',split('Last 30 active-date days',s.get('recent_30_days')),split('Prior 30 days',s.get('previous_30_days')),'Periods end at last archived game')]
    if p:
        cards.extend([card(mode,'Engine review',f'Moves: {p["moves"]}; screened: {p["screened"]}',f'Audited candidates: {p["audited_candidates"]}',f'Confirmed large losses: {p["confirmed_large_losses"]}',f'Missed mate in one: {p["missed_immediate_mates"]}',f'Mean CP loss: {value(p["screen_mean_cp_loss"])} (n={p["cp_sample"]})','Bounded recent games; not all errors'),
          card(mode,'Phase breakdown',*(f'{k}: {value(p["by_phase"][k]["screen_mean_cp_loss"])} cp (n={p["by_phase"][k]["cp_sample"]})' if k in p['by_phase'] else f'{k}: no sample' for k in PHASES),'Mean CP loss excludes mate scores','Small samples can be misleading'),
          card(mode,'Move tendencies',*(f'{k.replace("_"," ")}: {pct(p["observed_tendencies"][k]["per_move"])}' for k in ('capture','check','pawn_move','queen_move','castle','promotion')))])
    # Prefer actual game analysis before secondary descriptive splits.
    priority={k:i for i,k in enumerate(('Performance','Engine review','Phase breakdown','Form & uncertainty','Colour & opponents','Playing patterns','Move tendencies','Records & recent'))}
    return sorted(cards,key=lambda x:priority[x['t']])


def game_pack(g):
    # Most significant verified personal position (not an opponent error).
    highlights=[h for h in g['highlights'] if h['side']==g['player_side'] and (h.get('exact_review') or h.get('review'))]
    hi=None
    if highlights:
        h=highlights[0]; a=h.get('exact_review') or h['review']; alt=a.get('alternative') or a['answers'][0]; hi={'fen':a['fen'],'played':a['played'],'alt':alt,'ply':h['ply'],'type':'mate1' if h.get('exact_review') else h['loss_kind']}
    # Sparse samples retain original ply for correct horizontal alignment.
    tr=sample(g['evaluation_trace'],24)
    t=[[r['ply'],round(1000*(r['white_engine_expectation'] if g['player_side']=='white' else 1-r['white_engine_expectation']))] for r in tr]
    result=g['result']; result='Draw' if result=='1/2-1/2' else 'Win' if (result=='1-0')==(g['player_side']=='white') else 'Loss'
    return {'m':g['time_class'],'d':datetime.fromtimestamp(g['end_time'],timezone.utc).strftime('%Y-%m-%d'),'side':g['player_side'],'result':result,'plies':g['moves'],'screened':g['own']['screened'],'losses':g['own']['confirmed_large_losses'],'deferred':g['deferred_audits'],'trace':t,'h':hi}


def encode(pack):return json.dumps(pack,separators=(',',':'),ensure_ascii=True,allow_nan=False)


def require(ok,message):
    if not ok:raise ValueError(message)


def validate(pack):
    require(pack['schema']==1 and pack['kind']=='analyst','Wrong schema')
    require(type(pack['demo']) is bool and type(pack['omitted_cards']) is int and pack['omitted_cards']>=0,'Bad metadata')
    require(len(pack['cards'])<=24 and len(pack['games'])<=5,'Too many items')
    require(len(('ANALYST '+encode(pack)).encode('ascii'))<=CAP,'USB budget exceeded')
    for c in pack['cards']:
        require(c['m'] in MODES and 0<len(c['t'])<=25 and 1<=len(c['r'])<=6,'Invalid card')
        require(all(isinstance(x,str) and 0<len(x)<=48 and x.isascii() and all(32<=ord(y)<=126 for y in x) for x in c['r']),'Invalid text')
    for g in pack['games']:
        require(g['m'] in MODES and g['side'] in ('white','black') and g['result'] in ('Win','Loss','Draw'),'Invalid game')
        require(0<g['plies']<=2000 and 0<=g['screened']<=g['plies'] and 0<=g['losses']<=g['screened'] and 0<=g['deferred']<=g['plies'],'Invalid counts')
        require(len(g['trace'])<=24 and all(1<=x[0]<=g['plies'] and 0<=x[1]<=1000 for x in g['trace']),'Invalid trace')
        require(all(a[0]<b[0] for a,b in zip(g['trace'],g['trace'][1:])),'Unordered trace')
        if g['h']:
            h=g['h'];require(1<=h['ply']<=g['plies'] and h['type'] in ('mate1','lost_advantage','lost_defence','large_evaluation_loss'),'Invalid highlight')
            import chess
            b=chess.Board(h['fen']); require(b.is_valid(),'Invalid board')
            for k in ('played','alt'):require(chess.Move.from_uci(h[k]) in b.legal_moves,'Illegal review move')
            require(h['played']!=h['alt'] and b.turn==(g['side']=='white'),'Wrong side or move')
            if h['type']=='mate1':b.push_uci(h['alt']);require(b.is_checkmate(),'Not mate')
    return pack


def build(report,demo=False):
    require(report.get('schema')==1 and report.get('private') is True,'Expected completed-game review schema 1')
    modes=report['performance']['formats']; profiles=report['move_profiles']; groups=[cards_for(m,modes[m],profiles.get(m)) for m in MODES if m in modes]
    require(bool(groups),'No accepted archive games; keep existing pack')
    pack={'schema':1,'kind':'analyst','demo':demo,'cards':[],'games':[],'omitted_cards':0,'omitted_games':0}
    ordered=[group[i] for i in range(max(map(len,groups))) for group in groups if i<len(group)]
    # First card for every format, then recent reviews, then the remaining cards in round robin.
    for c in ordered[:len(groups)]:pack['cards'].append(c)
    for g in report['games'][:5]:
        pack['games'].append(game_pack(g));
        if len(encode(pack))+8>CAP-80:pack['games'].pop();break
    pack['omitted_games']=len(report['games'])-len(pack['games'])
    for c in ordered[len(groups):]:
        pack['cards'].append(c)
        if len(encode(pack))+8>CAP-80:pack['cards'].pop();pack['omitted_cards']+=1
    return validate(pack)


def write(path,pack):
    fd,tmp=tempfile.mkstemp(prefix='.fred-analyst-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:f.write('ANALYST '+encode(pack)+'\n')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def fixture_archive(path):
    # Two completed standard games with the fictional subject on opposite sides.
    games=[]
    for i,side in enumerate(('white','black')):
        w,b=('Example','Other') if side=='white' else ('Other','Example')
        pgn=f'[White "{w}"]\n[Black "{b}"]\n[WhiteElo "1500"]\n[BlackElo "1500"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qe7 3. h3 Qh4# 0-1'
        games.append({'rated':True,'rules':'chess','time_class':'rapid','time_control':'600','end_time':1700000000+i*3600,'uuid':f'demo-{i}','white':{'username':w,'result':'checkmated'},'black':{'username':b,'result':'win'},'pgn':pgn})
    path.write_text(json.dumps({'games':games}))


def self_test():
    assert gap(.01)=='+1.0 pp' and pct(None)=='n/a'
    assert sample(list(range(100)),24)[-1]==99
    g={'player_side':'black','result':'0-1','end_time':1700000000,'moves':4,'time_class':'rapid','own':{'screened':2,'confirmed_large_losses':0},'deferred_audits':0,'highlights':[],'evaluation_trace':[{'ply':1,'white_engine_expectation':.25},{'ply':4,'white_engine_expectation':0}]}
    assert game_pack(g)['trace']==[[1,750],[4,1000]] and game_pack(g)['result']=='Win'
    try:build({'schema':1,'private':True,'performance':{'formats':{}},'move_profiles':{}})
    except ValueError:pass
    else:raise AssertionError('Empty report accepted')
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as d:
        p=Path(d)/'archive.json';fixture_archive(p);assert len(json.loads(p.read_text())['games'])==2
    # Stress the actual report contract using the existing analysis modules.
    from chess_performance import describe, Game
    from chess_game_review import profile
    from copy import deepcopy
    games=[]; profiles={}; reviewed=[]
    for mode in MODES:
        games += [Game(f'{mode}-{i}',1600000000+i*86400,mode,'white' if i%2 else 'black',1500+i,1600-i,[0,.5,1][i%3],'unknown','600') for i in range(90)]
        profiles[mode]=profile([{'phase':phase,'features':['capture'],'screen_loss':.2,'screen_cp_loss':45,'audited':True,'verified_loss':.2,'loss_kind':'lost_advantage'} for phase in PHASES])
    for i in range(5):
        reviewed.append({**g,'moves':100,'end_time':1700000000+i,'own':{'screened':50,'confirmed_large_losses':3},'evaluation_trace':[{'ply':j+1,'white_engine_expectation':j/100} for j in range(100)]})
    pack=build({'schema':1,'private':True,'performance':describe(games),'move_profiles':profiles,'games':reviewed},True)
    assert len(pack['games'])==5 and len(encode(pack))+8<=CAP
    assert all(any(c['t']=='Engine review' and c['m']==m for c in pack['cards']) for m in MODES)
    bad=deepcopy(pack);bad['games'][0]['trace'][0][1]=1001
    try:validate(bad)
    except ValueError:pass
    else:raise AssertionError('Out-of-range trace accepted')
    print('Analyst pack stress:',len(encode(pack))+8,'bytes',len(pack['cards']),'cards',len(pack['games']),'games')
    print('Analyst pack safeguards passed.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--fixture-archive',type=Path);p.add_argument('--report',type=Path);p.add_argument('--output',type=Path);p.add_argument('--demo',action='store_true');a=p.parse_args()
    if a.self_test:self_test()
    if a.fixture_archive:fixture_archive(a.fixture_archive)
    if a.report:
        if not a.output:p.error('--output required')
        pack=build(json.loads(a.report.read_text()),a.demo);write(a.output,pack)
        print('Pack bytes:',a.output.stat().st_size,'cards:',len(pack['cards']),'games:',len(pack['games']),'omitted cards/games:',pack['omitted_cards'],pack['omitted_games'],'demo:',pack['demo'])
    elif not a.self_test and not a.fixture_archive:p.error('choose --self-test, --fixture-archive or --report')
if __name__=='__main__':main()
