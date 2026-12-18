"""Fred research: measure mistake-to-exercise yield without relaxing grading.

Uses the existing strict generator unchanged. Tests a separate, ungraded review
category on the same candidates. Research output contains aggregate counts only.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import random
import time

import chess_mistake_puzzles as strict


def phase(board):
    import chess
    # Operational categories, not authoritative chess theory labels.
    if board.fullmove_number <= 10:
        return 'opening'
    nonpawn = sum(len(board.pieces(p, c)) * v
                  for c in (chess.WHITE, chess.BLACK)
                  for p, v in ((chess.KNIGHT, 3), (chess.BISHOP, 3),
                               (chess.ROOK, 5), (chess.QUEEN, 9)))
    return 'endgame' if nonpawn <= 20 else 'middlegame'


def sample_archive(path, seed=1835, per_cell=40, max_games=5000):
    import chess.pgn
    import zstandard as zstd
    rng = random.Random(seed)
    cells = defaultdict(list)
    seen = Counter()
    parsed = eligible = 0
    with path.open('rb') as raw, zstd.ZstdDecompressor().stream_reader(raw) as stream, io.TextIOWrapper(stream, encoding='utf-8', errors='strict') as pgn:
        while parsed < max_games:
            game = chess.pgn.read_game(pgn)
            if game is None:
                break
            parsed += 1
            if game.errors or game.headers.get('Result') not in ('1-0','0-1','1/2-1/2'):
                continue
            if game.headers.get('Variant','Standard') not in ('Standard','From Position') or game.headers.get('SetUp') == '1':
                continue
            try:
                ratings = {True: int(game.headers['WhiteElo']), False: int(game.headers['BlackElo'])}
            except (KeyError, ValueError):
                continue
            board = game.board()
            options = defaultdict(list)
            for move in game.mainline_moves():
                rating = ratings[board.turn]
                if rating >= 1000 and board.ply() >= 4 and strict.position_guard(board) and board.legal_moves.count() >= 2:
                    band = '1000-1499' if rating < 1500 else '1500-1899' if rating < 1900 else '1900+'
                    options[phase(board)+'/'+band].append((board.copy(), move))
                board.push(move)
            if not options:
                continue
            eligible += 1
            # At most one observation per game per stratum, then reservoir sampling.
            for key, positions in options.items():
                candidate = rng.choice(positions)
                seen[key] += 1
                bucket = cells[key]
                if len(bucket) < per_cell:
                    bucket.append(candidate)
                else:
                    index = rng.randrange(seen[key])
                    if index < per_cell:
                        bucket[index] = candidate
    records = [(key,b,m) for key in sorted(cells) for b,m in cells[key]]
    return records, {'parsed_games':parsed,'eligible_games':eligible,'cell_population':dict(seen),
                     'sample_counts':{k:len(v) for k,v in cells.items()}}


def review(engine, original, played):
    """Independent, ungraded review. Never returns an answer key.

    Confirm a material loss at two higher budgets; allow a different preferred
    move if both searches confirm the mistake. Reject history-sensitive PVs.
    Forced mates other than exact mate-in-one are not handled here.
    """
    import chess
    if not strict.position_guard(original):
        return 'review_guard'
    b = chess.Board(original.fen())
    observations = []
    for nodes in (150_000, 600_000):
        top = strict.root_search(engine,b,nodes)
        actual = strict.root_search(engine,b,nodes,played)
        loss = strict.error(top,actual)
        if not strict.significant(loss) or top['move'] == played.uci():
            return 'review_not_significant_or_mate'
        if not all(strict.check_pv(original,s['pv']) for s in (top,actual)):
            return 'review_history_sensitive'
        observations.append(loss)
    # The magnitude need not agree exactly, but the loss must be significant
    # at BOTH budgets. The review will not claim a unique correct answer.
    return 'review_confirmed_ungraded'


def choose_candidates(candidates, limit, seed):
    # Random selection from the screened cohort, balanced by game phase.
    rng = random.Random(seed)
    pools = defaultdict(list)
    for c in candidates:
        pools[c[0].split('/')[0]].append(c)
    for pool in pools.values():
        rng.shuffle(pool)
    selected=[]
    while len(selected)<limit and any(pools.values()):
        for key in sorted(pools):
            if pools[key] and len(selected)<limit:
                selected.append(pools[key].pop())
    return selected


def controls(engine):
    import chess
    results={}
    for name,b,played in [('missed_mate_black',chess.Board(),'b8c6')]:
        for san in ('f3','e5','g4'): b.push_san(san)
        m=chess.Move.from_uci(played)
        item,status=strict.screen(engine,b,m)
        assert status=='exact' and item['answers']==['d8h4']
        assert strict.screen(engine,b,chess.Move.from_uci('d8h4'))[1]=='already_mated'
        results[name]=status
    # Queen checks the king. Capturing the queen with the rook wins material;
    # moving the king instead leaves the rook en prise. Engine confirmation is
    # measured, not assumed, because alternatives can be subtler than expected.
    b=chess.Board('7k/8/8/8/3q4/8/8/K2R4 w - - 0 1')
    m=chess.Move.from_uci('a1b1')
    assert b.is_valid() and m in b.legal_moves and chess.Move.from_uci('d1d4') in b.legal_moves
    _,status=strict.screen(engine,b,m)
    results['ordinary_material_fixture_screen']=status
    if status=='candidate':
        _,reason=strict.verify(engine,b,m)
        results['ordinary_material_fixture_strict']=reason
        results['ordinary_material_fixture_review']=review(engine,b,m)
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path);p.add_argument('--output',type=Path)
    p.add_argument('--stockfish',default='/usr/games/stockfish')
    p.add_argument('--deep-limit',type=int,default=12)
    p.add_argument('--self-test',action='store_true'); a=p.parse_args()
    if a.self_test:
        strict.self_test(core_only=True)
        c=[('opening/x',1),('opening/y',2),('endgame/x',3)]
        assert len(choose_candidates(c,2,1))==2
        assert {x[0].split('/')[0] for x in choose_candidates(c,2,1)}=={'opening','endgame'}
        print('Yield research core fixtures passed')
    if not a.archive:return
    if not a.output or not 1<=a.deep_limit<=18:p.error('output and deep-limit 1–18 required')
    import chess.engine
    records,metadata=sample_archive(a.archive)
    if not records:raise SystemExit('Empty archive sample')
    counts=Counter(); by_phase=defaultdict(Counter); candidates=[]; seen=set(); start=time.monotonic()
    with chess.engine.SimpleEngine.popen_uci(a.stockfish,timeout=60) as engine:
        engine.configure({'Threads':1,'Hash':64,'UCI_ShowWDL':True})
        fixture=controls(engine)
        print('Positive/negative controls:',json.dumps(fixture),flush=True)
        for i,(key,b,m) in enumerate(records):
            ph=key.split('/')[0]
            if b.fen() in seen:
                counts['duplicate_position']+=1; continue
            seen.add(b.fen())
            _,status=strict.screen(engine,b,m)
            counts[status]+=1; by_phase[ph][status]+=1
            if status=='candidate':candidates.append((key,b,m))
            if (i+1)%60==0:print('Screened',i+1,'/',len(records),dict(counts),flush=True)
        selected=choose_candidates(candidates,a.deep_limit,1836)
        comparison=Counter(); detail=defaultdict(Counter)
        for i,(key,b,m) in enumerate(selected):
            _,reason=strict.verify(engine,b,m)
            # Run review on all selected candidates for a paired comparison.
            outcome=review(engine,b,m)
            comparison['strict_'+reason]+=1;comparison[outcome]+=1
            comparison['review_only' if reason!='verified' and outcome=='review_confirmed_ungraded' else 'not_review_only']+=1
            detail[key.split('/')[0]][reason+' / '+outcome]+=1
            print('Deep',i+1,'/',len(selected),reason,outcome,flush=True)
        report={'schema':1,'aggregate_only':True,'engine':engine.id.get('name'),
                'archive_sha256':hashlib.file_digest(a.archive.open('rb'),'sha256').hexdigest(),
                'sample':metadata,'unique_positions':len(seen),'controls':fixture,'screen_counts':dict(counts),
                'screen_by_phase':{k:dict(v) for k,v in by_phase.items()},
                'deep_candidates_tested':len(selected),'deep_candidates_deferred':len(candidates)-len(selected),
                'comparison':dict(comparison),'comparison_by_phase':{k:dict(v) for k,v in detail.items()},
                'seconds':round(time.monotonic()-start,1),
                'limitations':'Stratified historical sample, not a population yield estimate. Finite engine searches; ungraded reviews are not puzzles. No personal data or settings published.'}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
