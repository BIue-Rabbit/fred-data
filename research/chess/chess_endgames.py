"""Fred endgame diagnostics: exact immediate tactics + bounded engine evidence.
Historical completed standard games only. Aggregate research output. Requires
chess_mistake_puzzles.py already installed in research/chess/. No tablebase claims.
"""
import argparse
from collections import Counter, defaultdict
import io
import json
from pathlib import Path
import random
import statistics

BUDGETS = (48_000, 150_000, 600_000)
THRESHOLD = .10
CLASSES = ('pawn_only', 'rook', 'minor', 'queen', 'mixed', 'bare_king')


def material_class(b):
    import chess
    count = lambda p: sum(len(b.pieces(p, c)) for c in (True, False))
    n, bi, r, q, p = (count(x) for x in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.PAWN))
    total = 3*(n+bi)+5*r+9*q
    if total > 20 or b.fullmove_number <= 10:
        return None
    if any(sum(len(b.pieces(x,c)) for x in (chess.PAWN,chess.KNIGHT,chess.BISHOP,chess.ROOK,chess.QUEEN)) == 0 for c in (True,False)):
        return 'bare_king'
    if not (n+bi+r+q): return 'pawn_only'
    if r and not (n+bi+q): return 'rook'
    if (n+bi) and not (r+q): return 'minor'
    if q and not (n+bi+r): return 'queen'
    return 'mixed'


def exact_event(board, move):
    from chess_mistake_puzzles import exact_mates
    mates = exact_mates(board)
    if move.uci() in mates:
        return 'immediate_mate_played'
    after = board.copy()
    after.push(move)
    if mates:
        if after.is_stalemate() or after.is_insufficient_material() or after.is_fivefold_repetition() or after.is_seventyfive_moves():
            return 'immediate_win_to_terminal_draw'
        return 'missed_immediate_mate'
    if after.is_stalemate(): return 'stalemate_played'
    if after.is_insufficient_material(): return 'insufficient_material_draw_played'
    return None


def engine_label(best, actual):
    # WDL expectation is an engine score, not a human win probability.
    a, b = best['expected'], actual['expected']
    loss = a-b
    if loss < -.03: return 'inversion'
    if loss < THRESHOLD: return 'no_large_loss'
    if a >= .80 and b <= .60: return 'conversion_loss'
    if a >= .40 and b <= .20: return 'defensive_loss'
    return 'other_large_loss'


def evaluate(engine, board, move):
    from chess_mistake_puzzles import root_search
    result = {'exact':exact_event(board,move), 'passes':[]}
    for nodes in BUDGETS:
        # Preserve full game history for retrospective analysis.
        best = root_search(engine,board,nodes)
        played = root_search(engine,board,nodes,move)
        result['passes'].append({'label':engine_label(best,played),
            'loss':best['expected']-played['expected'],
            'best':best['expected'], 'played':played['expected']})
    low, medium, high = result['passes']
    positive = ('conversion_loss','defensive_loss','other_large_loss')
    # Audit is independent in search budget, not ground truth. If a label
    # changes or the loss estimate differs materially, do not diagnose it.
    result['verified'] = (high['label'] if medium['label']==high['label']
                          and high['label'] in positive
                          and abs(medium['loss']-high['loss'])<=.06 else None)
    return result


def sample_archive(path, per_class=18, max_games=5000, seed=28172):
    import chess.pgn
    import zstandard as zstd
    from chess_mistake_puzzles import position_guard
    rng = random.Random(seed)
    reservoir = defaultdict(list); seen=Counter(); parsed=0
    with path.open('rb') as raw, zstd.ZstdDecompressor().stream_reader(raw) as stream, io.TextIOWrapper(stream,encoding='utf-8') as pgn:
        while parsed < max_games:
            game=chess.pgn.read_game(pgn)
            if game is None: break
            parsed+=1
            if game.errors or game.headers.get('Result') not in ('1-0','0-1','1/2-1/2'): continue
            if game.headers.get('SetUp')=='1' or game.headers.get('Variant','Standard')!='Standard':continue
            board=game.board(); choices=[]
            for move in game.mainline_moves():
                k=material_class(board)
                if k and board.legal_moves.count()>=2 and position_guard(board):
                    choices.append((k,board.copy(),move))
                board.push(move)
            if not choices: continue
            # One randomly chosen endgame decision per eligible game globally.
            k,b,m=rng.choice(choices); seen[k]+=1
            bucket=reservoir[k]
            if len(bucket)<per_class: bucket.append((b,m))
            else:
                i=rng.randrange(seen[k])
                if i<per_class: bucket[i]=(b,m)
    return reservoir, dict(seen), parsed


def summarise(rows):
    positive=('conversion_loss','defensive_loss','other_large_loss')
    out={'n':len(rows),'exact_events':dict(Counter(r['exact'] for r in rows if r['exact'])),
         'audited_large_loss_labels':dict(Counter(r['verified'] for r in rows if r['verified'])),
         'opportunities_at_audit':{'advantage_like':sum(r['passes'][2]['best']>=.80 for r in rows),
           'defence_like':sum(.40<=r['passes'][2]['best']<.80 for r in rows)},'budgets':{}}
    # Compare all lower-budget estimates against the same finite audit.
    for i,b in enumerate(BUDGETS):
        usable=[r for r in rows if r['passes'][i]['label']!='inversion' and r['passes'][2]['label']!='inversion']
        pairs=[(r['passes'][i],r['passes'][2]) for r in usable]
        tp=sum(a['label'] in positive and z['label'] in positive for a,z in pairs)
        fp=sum(a['label'] in positive and z['label'] not in positive for a,z in pairs)
        fn=sum(a['label'] not in positive and z['label'] in positive for a,z in pairs)
        out['budgets'][str(b)]={'comparable':len(pairs),'inversions':len(rows)-len(pairs),
          'mae':statistics.mean(abs(a['loss']-z['loss']) for a,z in pairs) if pairs else None,
          'label_agreement':statistics.mean(a['label']==z['label'] for a,z in pairs) if pairs else None,
          'tp':tp,'fp':fp,'fn':fn,'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None}
    return out


def self_test(core_only=False):
    s=lambda x:{'expected':x}
    assert engine_label(s(.95),s(.50))=='conversion_loss'
    assert engine_label(s(.50),s(.05))=='defensive_loss'
    assert engine_label(s(.95),s(.93))=='no_large_loss'
    assert engine_label(s(.40),s(.60))=='inversion'
    assert engine_label(s(.72),s(.45))=='other_large_loss'
    assert summarise([])['budgets']['48000']['recall'] is None
    p=lambda a,b:{'best':a,'played':b,'loss':a-b,'label':engine_label(s(a),s(b))}
    rows=[{'exact':None,'verified':'conversion_loss','passes':[p(.9,.85),p(.9,.5),p(.9,.5)]}]
    assert summarise(rows)['budgets']['48000']['fn']==1
    assert summarise(rows)['budgets']['150000']['tp']==1
    if not core_only:
        import chess
        b=chess.Board('7k/8/5KQ1/8/8/8/8/8 w - - 0 30')
        assert b.is_valid() and material_class(b)=='bare_king'
        assert exact_event(b,chess.Move.from_uci('g6g7'))=='immediate_mate_played'
        assert exact_event(b,chess.Move.from_uci('g6f7'))=='immediate_win_to_terminal_draw'
        mirrored=b.mirror()
        assert exact_event(mirrored,chess.Move.from_uci('g3f2'))=='immediate_win_to_terminal_draw'
        for fen,expected in [('7k/6p1/8/8/8/8/P7/K7 w - - 0 30','pawn_only'),
          ('7k/6r1/8/8/8/8/R7/K7 w - - 0 30','rook'),
          ('7k/6n1/8/8/8/8/B7/K7 w - - 0 30','minor'),
          ('7k/6q1/8/8/8/8/Q7/K7 w - - 0 30','queen'),
          ('7k/6r1/8/8/8/8/B7/K7 w - - 0 30','mixed')]:
            b=chess.Board(fen);assert b.is_valid() and material_class(b)==expected,(fen,expected)
        assert material_class(chess.Board()) is None
    print('Endgame safeguards passed'+(' (statistical core only)' if core_only else ''))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true');p.add_argument('--core-only',action='store_true')
    p.add_argument('--archive',type=Path);p.add_argument('--output',type=Path)
    p.add_argument('--engine',default='/usr/games/stockfish');p.add_argument('--per-class',type=int,default=18)
    args=p.parse_args();self_test(args.core_only)
    if args.self_test or args.core_only:return
    if not args.archive or not args.output or not 1<=args.per_class<=40:p.error('archive, output and valid sample size required')
    import chess.engine
    buckets,seen,parsed=sample_archive(args.archive,args.per_class)
    print('Archive parsed:',parsed,'eligible by category:',seen,'sample:',{k:len(v) for k,v in buckets.items()},flush=True)
    if not any(buckets.values()):raise RuntimeError('Empty sample')
    all_rows=[]; by_class={}
    with chess.engine.SimpleEngine.popen_uci(args.engine) as engine:
        engine.configure({'Threads':1,'Hash':64,'UCI_ShowWDL':True})
        engine_name=engine.id.get('name','unknown')
        for k in CLASSES:
            rows=[]
            for b,m in buckets.get(k,[]):rows.append(evaluate(engine,b,m))
            all_rows.extend(rows);by_class[k]=summarise(rows)
            print(k,json.dumps(by_class[k]),flush=True)
    result={'schema':1,'aggregate_only':True,'engine':engine_name,'parsed_games':parsed,'eligible_by_class':seen,
       'sample_by_class':{k:len(v) for k,v in buckets.items()},'by_class':by_class,'overall':summarise(all_rows),
       'limitations':'Stratified sample, not population prevalence. Historical archive previously used; not independent prospective validation. WDL is engine expectation, not human win probability. Material classes are operational. Only immediate mate/terminal outcomes are exact; no tablebase proof or grading of arbitrary moves.'}
    args.output.write_text(json.dumps(result,indent=2)); print(json.dumps(result['overall'],indent=2),flush=True)

if __name__=='__main__':main()
