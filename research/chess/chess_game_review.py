#!/usr/bin/env python3
"""Fred: private completed-game review and performance integration.
No network calls. Never run on ongoing games. Output may contain private game
positions; do not commit it to the public repository. Engine WDL is not a
human win probability. Descriptive playing tendencies are not personality.
"""
import argparse
from collections import Counter, defaultdict
import io, json, statistics, math, os, tempfile
from pathlib import Path

SCREEN=48_000
AUDIT=(150_000,600_000)
THRESHOLD=.10


def verified_loss(pairs):
    """Two independent root-search budgets must agree on substantial regret."""
    if len(pairs)!=2:return None
    a,b=(x['expected']-y['expected'] for x,y in pairs)
    if min(a,b)<THRESHOLD or abs(a-b)>.06:return None
    return round(b,4)


def category(best,played):
    if best>=.8 and played<=.6:return 'lost_advantage'
    if best>=.4 and played<=.2:return 'lost_defence'
    return 'large_evaluation_loss'


def ratio(n,d):return round(n/d,4) if d else None


def profile(rows):
    n=len(rows);counts=Counter();phase=defaultdict(list)
    for r in rows:
        counts.update(r['features']);phase[r['phase']].append(r)
    def stats(rr):
        analysed=[r for r in rr if r.get('screen_loss') is not None]
        cp=[r['screen_cp_loss'] for r in analysed if r.get('screen_cp_loss') is not None]
        # Never use skipped or mate-valued positions in CP denominator.
        verified=[r for r in rr if r.get('verified_loss') is not None]
        return {'moves':len(rr),'screened':len(analysed),'audited_candidates':sum(r.get('audited',False) for r in rr),
                'confirmed_large_losses':len(verified),'confirmed_loss_kinds':dict(Counter(r['loss_kind'] for r in verified)),
                'missed_immediate_mates':sum(r.get('missed_mate',False) for r in rr),
                'screen_mean_cp_loss':round(statistics.mean(cp),1) if cp else None,'cp_sample':len(cp)}
    return {**stats(rows),'observed_tendencies':{k:{'count':counts[k],'per_move':ratio(counts[k],n)} for k in ('capture','check','pawn_move','castle','promotion','queen_move')},'by_phase':{k:stats(v) for k,v in phase.items()}}


def parse_game(pgn):
    import chess.pgn
    g=chess.pgn.read_game(io.StringIO(pgn))
    if g is None or g.errors or g.headers.get('Result') not in ('1-0','0-1','1/2-1/2') or g.headers.get('SetUp')=='1' or g.headers.get('Variant','Standard')!='Standard':return None
    if not g.end().board().is_valid() or not list(g.mainline_moves()):return None
    return g


def review(engine,g,player,audit_limit=5):
    import chess
    from chess_mistake_puzzles import root_search, exact_mates, position_guard, check_pv
    from chess_endgames import material_class
    board=g.board();rows=[];candidates=[]
    for ply,move in enumerate(g.mainline_moves(),1):
        if move not in board.legal_moves:raise ValueError('illegal main line')
        phase='endgame' if material_class(board) else ('opening' if ply<=20 else 'middlegame')
        piece=board.piece_type_at(move.from_square)
        feats=[k for k,v in [('capture',board.is_capture(move)),('check',board.gives_check(move)),('pawn_move',piece==chess.PAWN),('castle',board.is_castling(move)),('promotion',bool(move.promotion)),('queen_move',piece==chess.QUEEN)] if v]
        r={'ply':ply,'side':'white' if board.turn else 'black','phase':phase,'san':board.san(move),'uci':move.uci(),'features':feats,'screen_loss':None,'screen_cp_loss':None,'missed_mate':False}
        if position_guard(board):
            mates=exact_mates(board)
            if mates and move.uci() not in mates:
                r['missed_mate']=True
                r['exact_review']={'fen':board.fen(),'answers':mates,'played':move.uci(),'type':'missed_mate_in_one'}
            if board.legal_moves.count()>1:
                best=root_search(engine,board,SCREEN);actual=root_search(engine,board,SCREEN,move)
                loss=best['expected']-actual['expected']
                if loss>=-.03:
                    r['screen_loss']=round(max(0,loss),4)
                    r['screen_expected_white']=round(best['expected'] if board.turn else 1-best['expected'],4)
                    if best['cp'] is not None and actual['cp'] is not None and best['cp']>=actual['cp']:
                        r['screen_cp_loss']=best['cp']-actual['cp']
                    if loss>=.08 and best['move']!=move.uci():candidates.append((loss,ply,board.copy(),move,r))
                else:r['screen_inversion']=True
        rows.append(r);board.push(move)
    # Audit each side independently to avoid attributing only the opponent's mistakes.
    for side in ('white','black'):
        pool=sorted((x for x in candidates if x[4]['side']==side),key=lambda x:(-x[0],x[1]))
        for _,_,b,m,r in pool[:audit_limit]:
            r['audited']=True
            pairs=[(root_search(engine,b,n),root_search(engine,b,n,m)) for n in AUDIT]
            loss=verified_loss(pairs)
            if loss is None:continue
            best,actual=pairs[-1]
            if best['move']==m.uci():continue
            r['verified_loss']=loss;r['loss_kind']=category(best['expected'],actual['expected'])
            # Best alternatives may differ: illustrative review, not graded puzzle.
            if check_pv(b,best['pv']):
                r['review']={'fen':b.fen(),'played':m.uci(),'alternative':best['move'],'line':best['pv'],'type':'ungraded','best_expectation':best['expected'],'played_expectation':actual['expected']}
    own=[r for r in rows if r['side']==player];opp=[r for r in rows if r['side']!=player]
    highlights=sorted((r for r in rows if r.get('review') or r.get('exact_review')),key=lambda r:(not r['missed_mate'],-r.get('verified_loss',0),r['ply']))[:8]
    return {'result':g.headers['Result'],'player_side':player,'moves':len(rows),'own':profile(own),'opponent':profile(opp),'own_rows':own,'highlights':highlights,'evaluation_trace':[{'ply':r['ply'],'white_engine_expectation':r['screen_expected_white']} for r in rows if 'screen_expected_white' in r], 'deferred_audits':len(candidates)-sum(r.get('audited',False) for r in rows)}


def load_archives(paths,user):
    from chess_performance import chesscom_game
    found={};conflicts=set();rejected=0
    for path in paths:
        for raw in json.loads(path.read_text())['games']:
            meta=chesscom_game(raw,user)
            if meta is None:rejected+=1;continue
            pgn=raw['pgn']
            if meta.key in found and (found[meta.key][0]!=meta or found[meta.key][1]!=pgn):conflicts.add(meta.key)
            else:found[meta.key]=(meta,pgn)
    return sorted((v for k,v in found.items() if k not in conflicts),key=lambda v:(v[0].stamp,v[0].key)),{'rejected':rejected,'conflicts':len(conflicts)}


def self_test(core_only=False):
    s=lambda x:{'expected':x}
    assert verified_loss([(s(.9),s(.5)),(s(.9),s(.52))])==.38
    assert verified_loss([(s(.9),s(.5)),(s(.9),s(.85))]) is None
    assert verified_loss([(s(.5),s(.8)),(s(.9),s(.5))]) is None
    assert category(.95,.5)=='lost_advantage' and category(.5,.05)=='lost_defence'
    assert profile([])['screen_mean_cp_loss'] is None
    r={'phase':'opening','features':['capture'],'screen_loss':.2,'screen_cp_loss':None,'audited':True,'verified_loss':.2,'loss_kind':'lost_advantage'}
    assert profile([r])['confirmed_large_losses']==1 and profile([r])['cp_sample']==0
    if not core_only:
        import chess
        assert parse_game('[Result "*"]\n\n1. e4 *') is None
        g=parse_game('[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1')
        assert g and g.end().board().is_checkmate()
    print('Game review safeguards passed'+(' (core only)' if core_only else ''))


def atomic_private(path,data):
    # New file mode 0600; atomic replacement, no output in public CI.
    fd,tmp=tempfile.mkstemp(prefix='.fred-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(data,f,indent=2,allow_nan=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--core-only',action='store_true');p.add_argument('--integration-test',action='store_true');p.add_argument('--engine',default='/usr/games/stockfish');p.add_argument('--archives',nargs='+',type=Path);p.add_argument('--user');p.add_argument('--output',type=Path);p.add_argument('--max-games',type=int,default=5);p.add_argument('--timezone',default='Europe/London');a=p.parse_args()
    self_test(a.core_only)
    if a.self_test or a.core_only:return
    if not a.integration_test and (not a.archives or not a.user or not a.output or not 1<=a.max_games<=30):p.error('private archives, user, output and max-games 1..30 required')
    import chess.engine
    with chess.engine.SimpleEngine.popen_uci(a.engine) as eng:
        eng.configure({'Threads':1,'Hash':64,'UCI_ShowWDL':True})
        if a.integration_test:
            g=parse_game('[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1')
            w=review(eng,g,'white',2);b=review(eng,g,'black',2)
            assert w['moves']==4 and w['own']['moves']==2 and b['own']['moves']==2
            assert w['own']==b['opponent'] and w['opponent']==b['own']
            assert len(w['evaluation_trace'])>0
            assert all(0<=v['white_engine_expectation']<=1 for v in w['evaluation_trace'])
            print('Completed-game integration test passed for both colours; no personal data.');return
        from chess_performance import describe
        found,ingest=load_archives(a.archives,a.user);reports=[];grouped=defaultdict(list);invalid=0
        for meta,pgn in reversed(found[-a.max_games:]):
            g=parse_game(pgn)
            if not g:invalid+=1;continue
            r=review(eng,g,meta.colour);grouped[meta.mode].extend(r.pop('own_rows'));reports.append({'game_id':meta.key,'time_class':meta.mode,'end_time':meta.stamp,**r})
        data={'schema':1,'private':True,'engine':eng.id.get('name'),'ingest':ingest,'invalid_pgn':invalid,'performance':describe([x[0] for x in found],a.timezone),'analysed_games':len(reports),'move_profiles':{k:profile(v) for k,v in grouped.items()},'games':reports,'limitations':['Recent bounded sample only; not causal reasons for wins/losses.','48k screen; two deeper budgets for significant candidate moves, capped per side. Unscreened and deferred moves may contain missed errors.','WDL is engine expectation, not human odds; CP averages omit mate and inversion positions.','Move frequencies are descriptive, not aggression or personality scores.','Alternatives are illustrative, ungraded and only for completed games.']}
        atomic_private(a.output,data);print('Private report saved; games analysed:',len(reports))

if __name__=='__main__':main()
