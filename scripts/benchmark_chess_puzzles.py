"""Fred chess experiment 03: independently verify rated Lichess puzzle starts.
CC0 puzzle database https://database.lichess.org/#puzzles .
No personal data. Tests published solution agreement, not absolute uniqueness.
"""
import argparse
import csv
import io
import json
import random
from collections import defaultdict, Counter
from pathlib import Path
import chess
import chess.engine
import zstandard
from benchmark_chess_engine import search

SEED=1705
ROWS=120_000
PER_CELL=4
BUDGETS=(48_000,150_000,600_000,1_200_000)

def group(row):
    tags=set(row["Themes"].split())
    kind="mate1" if "mateIn1" in tags else "other_mate" if "mate" in tags else "nonmate"
    rating=int(row["Rating"])
    strength="under1500" if rating<1500 else "1500-1999" if rating<2000 else "2000+"
    return kind,strength

def load(path):
    rng=random.Random(SEED); pools=defaultdict(list); seen=Counter()
    scanned=0
    with path.open("rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as stream, io.TextIOWrapper(stream,encoding="utf-8",newline="") as text:
        for i,row in enumerate(csv.DictReader(text)):
            if i>=ROWS: break
            scanned+=1
            if int(row["Popularity"])<75 or int(row["NbPlays"])<50: continue
            cell=group(row)
            seen[cell]+=1
            pool=pools[cell]
            if len(pool)<PER_CELL: pool.append(row)
            else:
                j=rng.randrange(seen[cell])
                if j<PER_CELL: pool[j]=row
    selected=[(k,r) for k,rows in sorted(pools.items()) for r in rows]
    print("Sample",scanned,"rows; cells",json.dumps({"/".join(k):len(rows) for k,rows in sorted(pools.items())}),flush=True)
    if len(selected)<24: raise RuntimeError("Insufficient puzzle coverage")
    return selected

def position(row):
    """First UCI move is setup, *second* is solver's first move."""
    original=chess.Board(row["FEN"])
    assert original.is_valid()
    moves=[chess.Move.from_uci(x) for x in row["Moves"].split()]
    assert len(moves)>=2
    b=original.copy()
    for move in moves:
        assert move in b.legal_moves,(row["PuzzleId"],str(move))
        b.push(move)
    original.push(moves[0])
    assert not original.is_game_over()
    return original,moves[1]

def mates_in_one(b):
    ans=set()
    for m in list(b.legal_moves):
        b.push(m)
        if b.is_checkmate(): ans.add(m.uci())
        b.pop()
    return ans

def close_enough(top,other,metric):
    # For forced mates, retain same-or-faster mate lines only. A mate score is
    # never silently converted to a centipawn evaluation.
    if top["mate"] is not None or other["mate"] is not None:
        return top["mate"] is not None and other["mate"] is not None and top["mate"]>0 and 0<other["mate"]<=top["mate"]
    cp=max(0,top["cp"]-other["cp"])
    wdl=max(0,top["expected"]-other["expected"])
    if metric=="cp": return cp<=35
    if metric=="wdl": return wdl<=.02
    return cp<=35 and wdl<=.02

def verify(engine,b,answer,kind):
    exact_mates=mates_in_one(b)
    if kind=="mate1": assert answer.uci() in exact_mates
    outputs={}
    for budget in BUDGETS:
        results,seconds=search(engine,b,budget,multipv=min(4,b.legal_moves.count()))
        top=results[0]
        ranked={r["move"]:r for r in results}
        published=answer.uci()
        # If omitted from top four, test that move independently but don't
        # assume rank from a root-restricted score; report separately.
        separate=None
        if published not in ranked:
            separate,t=search(engine,b,budget,root=answer);seconds+=t
        accepted={}
        for metric in ("cp","wdl","combined"):
            accepted[metric]=sorted(exact_mates) if exact_mates else [r["move"] for r in results if close_enough(top,r,metric)]
        outputs[str(budget)]={"top":top,"published_in_top4":published in ranked,"published_separate":separate,
            "accepted":accepted,"seconds":seconds,"ranked":results,"exact_mates":sorted(exact_mates)}
    return outputs

def summary(records,budget):
    pairs=[(r["answer"],r["results"][str(budget)]) for r in records]
    n=len(pairs)
    if not n:return {}
    metrics={}
    for metric in ("cp","wdl","combined"):
        accepted=[(ans,out["accepted"][metric]) for ans,out in pairs]
        # More than one accepted move is not necessarily an error — WDL is
        # compressed in winning positions; report ambiguity rather than pretending.
        metrics[metric]={"published_included":sum(ans in al for ans,al in accepted),
            "multiple_accepted":sum(len(al)>1 for ans,al in accepted),
            "unique_and_included":sum(al==[ans] for ans,al in accepted),
            "no_accepted":sum(not al for ans,al in accepted)}
    return {"n":n,"top_agreement":sum(ans==out["top"]["move"] for ans,out in pairs),
        "published_in_top4":sum(out["published_in_top4"] for _,out in pairs),
        "mean_seconds":round(sum(out["seconds"] for _,out in pairs)/n,4),"policies":metrics}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--stockfish",default="/usr/games/stockfish")
    a=p.parse_args()
    rows=load(a.archive)
    records=[]
    with chess.engine.SimpleEngine.popen_uci(a.stockfish,timeout=60) as e:
        e.configure({"Threads":1,"Hash":64,"UCI_ShowWDL":True})
        version=e.id
        for cell,row in rows:
            board,answer=position(row)
            results=verify(e,board,answer,cell[0])
            records.append({"id":row["PuzzleId"],"cell":cell,"rating":int(row["Rating"]),"answer":answer.uci(),"results":results})
            print("Puzzle",len(records),"/",len(rows),"verified",flush=True)
    report={}
    for budget in BUDGETS:
        report[str(budget)]={"overall":summary(records,budget),"by_kind":{kind:summary([r for r in records if r["cell"][0]==kind],budget) for kind in ("mate1","other_mate","nonmate")}}
        print(budget,json.dumps(report[str(budget)]))
    # Compare independently budgeted deeper passes; not a proof of uniqueness.
    changes={kind:sum(set(r["results"]["600000"]["accepted"]["combined"])!=set(r["results"]["1200000"]["accepted"]["combined"]) for r in records if r["cell"][0]==kind) for kind in ("mate1","other_mate","nonmate")}
    print("Deeper combined acceptance list changed:",json.dumps(changes))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps({"engine":version,"source":"Lichess CC0 puzzle database","sample_seed":SEED,"metrics":report,"deeper_changes":changes,"records":records},indent=2)+"\n")
    print("Research only. MultiPV covers at most four candidates; omitted alternatives are not proven bad. No settings published.")
if __name__=="__main__":main()
