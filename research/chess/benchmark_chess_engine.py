"""Measure how often a deeper search changes the assessment of a move.

No personal games or external datasets. A deterministic synthetic corpus is
used for engineering diagnostics, not human-chess validity. The deepest
search is a reference, not ground truth. The original run used python-chess 1.11.2 and Stockfish 17.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import random
import statistics
import time
from pathlib import Path
import chess
import chess.engine

BUDGETS = (12_000, 48_000, 150_000)
REFERENCE = 600_000
SEED = 173
# Original standard-opening move sequences; sample position first, then extend.
LINES = [
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6",
    "e4 e6 d4 d5 Nc3 Nf6 Bg5 Be7",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7",
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6",
    "c4 e5 Nc3 Nf6 g3 d5 cxd5 Nxd5",
]
ENDINGS = [
    "8/8/4k3/8/4P3/4K3/8/8 w - - 0 42",
    "8/8/4k3/8/4P3/4K3/8/8 b - - 0 42",
    "8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 w - - 0 35",
    "8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 b - - 0 35",
    "8/8/5k2/6p1/4P3/4K3/8/8 w - - 0 45",
    "8/8/5k2/6p1/4P3/4K3/8/8 b - - 0 45",
    "7k/8/5KQ1/8/8/8/8/8 w - - 0 41",
    "8/8/8/8/8/1qk5/8/K7 b - - 0 41",
]

def search(engine, board, nodes, root=None, multipv=None):
    """Cold, independent search; use the position player's perspective."""
    engine.configure({"Clear Hash": None})
    kwargs = {"game": object()}
    if root is not None:
        assert root in board.legal_moves
        kwargs["root_moves"] = [root]
    if multipv is not None:
        kwargs["multipv"] = multipv
    start = time.perf_counter()
    infos = engine.analyse(board, chess.engine.Limit(nodes=nodes), **kwargs)
    elapsed = time.perf_counter() - start
    def compact(info):
        score = info["score"].pov(board.turn)
        wdl = info["wdl"].pov(board.turn)
        pv = info.get("pv", [])
        assert pv and pv[0] in board.legal_moves
        if root is not None:
            assert pv[0] == root
        return {"move": pv[0].uci(), "cp": score.score(),
                "mate": score.mate(), "expected": wdl.expectation(),
                "depth": info.get("depth"), "nodes": info.get("nodes", 0)}
    if multipv is None:
        return compact(infos), elapsed
    return [compact(info) for info in infos], elapsed

def corpus(engine):
    rng = random.Random(SEED)
    cases = []
    for idx, line in enumerate(LINES):
        b = chess.Board()
        for san in line.split():
            b.push_san(san)
        for extension in range(25):
            if b.is_game_over():
                break
            if extension in (0, 9, 18, 24):
                cases.append((f"line{idx+1}-{extension}", "opening" if extension==0 else "middlegame", b.copy()))
            options, _ = search(engine, b, 5_000, multipv=min(3, b.legal_moves.count()))
            # Variation in good engine moves plus one occasional random legal move;
            # not a model of human play.
            if extension % 9 == 7:
                move = rng.choice(sorted(b.legal_moves, key=lambda m: m.uci()))
            else:
                move = chess.Move.from_uci(rng.choice(options[:2])["move"])
            b.push(move)
    for i, fen in enumerate(ENDINGS):
        b = chess.Board(fen)
        assert b.is_valid() and not b.is_game_over(), fen
        cases.append((f"ending{i+1}", "endgame", b))
    return cases

def difference(best, played):
    a, b = best["cp"], played["cp"]
    return {
        "cp_loss": max(0, a-b) if a is not None and b is not None else None,
        "expected_loss": max(0.0, best["expected"]-played["expected"]),
    }

def classification(y, pred):
    tp=sum(a and b for a,b in zip(y,pred))
    fp=sum(not a and b for a,b in zip(y,pred))
    fn=sum(a and not b for a,b in zip(y,pred))
    tn=len(y)-tp-fp-fn
    return {"n":len(y),"tp":tp,"fp":fp,"fn":fn,"tn":tn,
            "precision":tp/(tp+fp) if tp+fp else None,
            "recall":tp/(tp+fn) if tp+fn else None}

def mean(xs):
    return round(statistics.mean(xs),5) if xs else None

def benchmark(engine, cases):
    rng=random.Random(SEED+1)
    records=[]
    for ident, phase, board in cases:
        # Choose a deliberately varied comparison move, not actual human errors.
        baseline, _=search(engine, board, BUDGETS[0], multipv=min(3,board.legal_moves.count()))
        legal=sorted(board.legal_moves,key=lambda m:m.uci())
        alternatives=[m for m in legal if m.uci()!=baseline[0]["move"]]
        if not alternatives:
            continue
        choices=[chess.Move.from_uci(r["move"]) for r in baseline[1:]]
        played=rng.choice(choices if choices and len(records)%2==0 else alternatives)
        evaluations={}
        for budget in (*BUDGETS,REFERENCE):
            best,t1=search(engine,board,budget)
            actual,t2=search(engine,board,budget,root=played)
            evaluations[str(budget)]={"best":best,"played":actual,"seconds":round(t1+t2,5),
                                       **difference(best,actual)}
        ref=evaluations[str(REFERENCE)]["best"]
        # Re-evaluate each distinct shallow candidate at reference depth budget.
        # This is more useful than just exact top-move agreement, because several
        # moves may be practically indistinguishable.
        rooted={evaluations[str(REFERENCE)]["played"]["move"]:evaluations[str(REFERENCE)]["played"],ref["move"]:ref}
        for budget in BUDGETS:
            row=evaluations[str(budget)]
            candidate=row["best"]["move"]
            if candidate not in rooted:
                rooted[candidate],_=search(engine,board,REFERENCE,root=chess.Move.from_uci(candidate))
            row["candidate_regret"]=difference(ref,rooted[candidate])
        records.append({"id":ident,"phase":phase,"fen":board.fen(),"move":played.uci(),
                        "evaluations":evaluations})
        print("Position",len(records),ident,"complete",flush=True)
    return records

def report(records):
    output={}
    for budget in BUDGETS:
        pairs=[(r["evaluations"][str(budget)],r["evaluations"][str(REFERENCE)]) for r in records]
        cp=[(a,b) for a,b in pairs if a["cp_loss"] is not None and b["cp_loss"] is not None]
        regret=[a["candidate_regret"]["expected_loss"] for a,_ in pairs]
        # CP and WDL definitions are compared separately against their own deep
        # reference; this is convergence, not a claim one metric fits humans.
        output[str(budget)]={
            "n":len(pairs),
            "cp_comparable":len(cp),
            "reference_played_cp_exceeds_best":sum(b["played"]["cp"] is not None and b["best"]["cp"] is not None and b["played"]["cp"]>b["best"]["cp"] for _,b in pairs),
            "mean_abs_cp_loss_error":mean([abs(a["cp_loss"]-b["cp_loss"]) for a,b in cp]),
            "mean_abs_expected_loss_error":mean([abs(a["expected_loss"]-b["expected_loss"]) for a,b in pairs]),
            "top_move_agreement":mean([a["best"]["move"]==b["best"]["move"] for a,b in pairs]),
            "mean_candidate_expected_regret":mean(regret),
            "fraction_candidates_within_0.03":mean([r<=.03 for r in regret]),
            "cp_150_label":classification([b["cp_loss"]>=150 for a,b in cp],[a["cp_loss"]>=150 for a,b in cp]),
            "wdl_0.10_label":classification([b["expected_loss"]>=.10 for a,b in pairs],[a["expected_loss"]>=.10 for a,b in pairs]),
            "wdl_0.15_label":classification([b["expected_loss"]>=.15 for a,b in pairs],[a["expected_loss"]>=.15 for a,b in pairs]),
            "mean_seconds_per_position":mean([a["seconds"] for a,b in pairs]),
        }
    return output

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stockfish",default="/usr/games/stockfish")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    with chess.engine.SimpleEngine.popen_uci(args.stockfish,timeout=60) as engine:
        engine.configure({"Threads":1,"Hash":64,"UCI_ShowWDL":True})
        # Both colours: prove there is a mate in one by legal move enumeration,
        # then check the engine's perspective and recommendation.
        for fen in ENDINGS[-2:]:
            b=chess.Board(fen)
            mates=[]
            for move in b.legal_moves:
                b.push(move)
                if b.is_checkmate(): mates.append(move.uci())
                b.pop()
            assert mates, fen
            result,_=search(engine,b,12_000)
            assert result["move"] in mates and result["mate"]==1, result
        print("Both-colour mate and perspective checks passed",flush=True)
        cases=corpus(engine)
        # Repeated cold searches are a diagnostic, not strict equality across
        # different engines/CPUs. Compare numerical values only, not wall time.
        a,_=search(engine,cases[0][2],48_000)
        b,_=search(engine,cases[0][2],48_000)
        repeat={k:[a[k],b[k]] for k in ("move","cp","mate","expected")}
        records=benchmark(engine,cases)
        distributions={k:sum(r["phase"]==k for r in records) for k in ("opening","middlegame","endgame")}
        result={"engine":engine.id,"threads":1,"hash_mb":64,"seed":SEED,"reference_nodes":REFERENCE,
                "corpus_sha256":hashlib.sha256("\n".join(r["fen"] for r in records).encode()).hexdigest(),
                "phase_counts":distributions,"repeat":repeat,"metrics":report(records),"positions":records,
                "note":"Synthetic diagnostics; deepest search is approximate, WDL is engine self-play, not human win probability."}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+"\n")
    print("Phases:",json.dumps(distributions))
    print("Cold repeat:",json.dumps(repeat))
    for k,v in result["metrics"].items(): print(k,json.dumps(v))
    print("Research only; no personal analysis or settings changed.")

if __name__=="__main__":
    main()
