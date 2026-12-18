"""Experiment 02: fixed-search vs adaptive routing on actual completed games.
Source: Lichess standard rated game exports, CC0 (https://database.lichess.org/).
January 2013 is selection, February 2013 untouched evaluation. Old data is
not representative of all modern players; deliberately balance rating/phase.
Only anonymous aggregate results are saved. No personal data or settings.
"""
import argparse
from collections import defaultdict, Counter
import hashlib
import json
from pathlib import Path
import random
import statistics
import chess
import chess.pgn
import chess.engine
import zstandard
from benchmark_chess_engine import search, difference, classification, mean

BUDGETS=(12_000,48_000,150_000,600_000,1_200_000)
PHASES=("opening","middlegame","endgame")
BANDS=("1000-1499","1500-1899","1900+")
SEED=1220
MAX_GAMES=9000
PER_CELL=4
POLICIES=("fixed12","fixed48","fixed150","adaptive_moderate","adaptive_cautious")

def phase(b):
    material=sum(len(b.pieces(p,c))*v for c in (chess.WHITE,chess.BLACK) for p,v in ((chess.KNIGHT,3),(chess.BISHOP,3),(chess.ROOK,5),(chess.QUEEN,9)))
    return "opening" if b.fullmove_number<=10 else "endgame" if material<=20 else "middlegame"

def band(r):
    return "1900+" if r>=1900 else "1500-1899" if r>=1500 else "1000-1499" if r>=1000 else None

def sample(path,seed):
    """Reservoir sample independently within each phase/strength cell.
    One move per game. Strip identifiers and engine annotations.
    The input is a bounded prefix, not a random sample of the entire archive.
    """
    rng=random.Random(seed)
    buckets=defaultdict(list); seen=Counter(); parsed=0; eligible=0
    import io
    with path.open("rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as stream, io.TextIOWrapper(stream,encoding="utf-8") as text:
        while parsed<MAX_GAMES:
            g=chess.pgn.read_game(text)
            if g is None: break
            parsed+=1
            if g.errors or g.headers.get("Result") not in ("1-0","0-1","1/2-1/2"): continue
            if g.board().fen()!=chess.STARTING_FEN: continue
            event=g.headers.get("Event","").lower()
            if "rated" not in event or "bullet" in event or "ultrabullet" in event: continue
            try:
                base,inc=map(int,g.headers.get("TimeControl","").split("+"))
                if not 180<=base+40*inc<=3600: continue
                ratings={chess.WHITE:int(g.headers["WhiteElo"]),chess.BLACK:int(g.headers["BlackElo"])}
            except (ValueError,KeyError): continue
            b=g.board(); candidates=defaultdict(list)
            for m in g.mainline_moves():
                strength=band(ratings[b.turn])
                if strength and b.fullmove_number>=4 and b.legal_moves.count()>1:
                    candidates[(phase(b),strength)].append((b.copy(),m))
                b.push(m)
            if not candidates: continue
            eligible+=1
            # Uniform choice of phase available in this game, and then position.
            cell=rng.choice(sorted(candidates)); pos,move=rng.choice(candidates[cell])
            # Preserve move stack for repetition; anonymise metadata.
            record=(cell,pos,move)
            seen[cell]+=1
            pool=buckets[cell]
            if len(pool)<PER_CELL: pool.append(record)
            else:
                j=rng.randrange(seen[cell])
                if j<PER_CELL: pool[j]=record
    records=[r for cell,pool in sorted(buckets.items()) for r in pool]
    print("Sample",path.name,"parsed",parsed,"eligible",eligible,"sample",len(records),"cells",json.dumps({"/".join(c):len(v) for c,v in sorted(buckets.items())}),flush=True)
    if len(records)<24 or any(sum(r[0][0]==p for r in records)<4 for p in PHASES):
        raise RuntimeError("Insufficient sampling coverage")
    return records,{"parsed":parsed,"eligible":eligible,"cell_counts":{"/".join(c):len(v) for c,v in sorted(buckets.items())}}

def compute(engine,records):
    out=[]
    for i,(cell,b,m) in enumerate(records,1):
        results={}
        for budget in BUDGETS:
            top,t1=search(engine,b,budget)
            actual,t2=search(engine,b,budget,root=m)
            results[budget]={"top":top,"actual":actual,**difference(top,actual),"seconds":t1+t2}
        # Reference disagreement diagnostics. Don't silently label uncertain rows
        # as certain; report metrics both where comparable and where stable.
        low,high=results[600_000],results[1_200_000]
        cp=high["cp_loss"]
        lowcp=low["cp_loss"]
        flags={
            "cp_unstable":cp is None or lowcp is None or (cp>=150)!=(lowcp>=150) or abs(cp-lowcp)>60,
            "wdl_unstable":(high["expected_loss"]>=.15)!=(low["expected_loss"]>=.15) or abs(high["expected_loss"]-low["expected_loss"])>.05,
            "reference_inversion":high["top"]["expected"]+.03<high["actual"]["expected"] or (high["top"]["cp"] is not None and high["actual"]["cp"] is not None and high["actual"]["cp"]>high["top"]["cp"]+35),
        }
        out.append({"cell":cell,"results":results,"flags":flags})
        if i%6==0 or i==len(records): print("Evaluated",i,"/",len(records),flush=True)
    return out

def route(row,policy):
    r=row["results"]
    if policy.startswith("fixed"):
        b={"fixed12":12000,"fixed48":48000,"fixed150":150000}[policy]
        return r[b],r[b]["seconds"],b
    a=r[12000]; b=r[48000]
    # Two predeclared policies, not tuned on the held-out archive.
    # No gate observes reference results.
    ca=a["cp_loss"]; cb=b["cp_loss"]
    mate=ca is None or cb is None
    diff=abs(a["expected_loss"]-b["expected_loss"])
    if policy=="adaptive_moderate":
        deeper=mate or (cb is not None and 90<=cb<=210) or .08<=b["expected_loss"]<=.22 or diff>.035
    else:
        deeper=mate or (cb is not None and cb>=70) or b["expected_loss"]>=.06 or diff>.02 or a["top"]["move"]!=b["top"]["move"]
    # Reflect the real cumulative cost of independent searches. 12k is only
    # for measuring disagreement; use 48k as the baseline for both policies.
    if deeper: return r[150000],sum(r[k]["seconds"] for k in (12000,48000,150000)),150000
    return b,a["seconds"]+b["seconds"],48000

def metrics(rows,policy,stable_only=False):
    pairs=[]; cp_pairs=[]; seconds=[]; deep=0
    for row in rows:
        result,cost,budget=route(row,policy)
        ref=row["results"][1200000]; flags=row["flags"]
        seconds.append(cost); deep+=budget==150000
        if not stable_only or not(flags["wdl_unstable"] or flags["reference_inversion"]): pairs.append((result,ref))
        if result["cp_loss"] is not None and ref["cp_loss"] is not None and (not stable_only or not(flags["cp_unstable"] or flags["reference_inversion"])): cp_pairs.append((result,ref))
    return {"positions":len(rows),"wdl_comparable":len(pairs),"cp_comparable":len(cp_pairs),
        "cp_mae":mean([abs(a["cp_loss"]-b["cp_loss"]) for a,b in cp_pairs]),
        "wdl_mae":mean([abs(a["expected_loss"]-b["expected_loss"]) for a,b in pairs]),
        "wdl_015":classification([b["expected_loss"]>=.15 for a,b in pairs],[a["expected_loss"]>=.15 for a,b in pairs]),
        "cp_150":classification([b["cp_loss"]>=150 for a,b in cp_pairs],[a["cp_loss"]>=150 for a,b in cp_pairs]),
        "mean_seconds":mean(seconds),"fraction_150k":deep/len(rows) if rows else None}

def pick(rows):
    # Predeclared rule: minimum cost subject to >=.90 precision and recall on
    # reference-stable WDL labels, plus nonzero positive cases and >=24 rows.
    # If none qualifies, choose no policy rather than move the goalposts.
    options=[]
    for policy in POLICIES:
        m=metrics(rows,policy,True); lab=m["wdl_015"]
        if m["wdl_comparable"]>=24 and lab["tp"]+lab["fn"]>=5 and (lab["precision"] or 0)>=.9 and (lab["recall"] or 0)>=.9:
            options.append((m["mean_seconds"],policy))
    return min(options)[1] if options else None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("selection",type=Path);p.add_argument("test",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--stockfish",default="/usr/games/stockfish")
    a=p.parse_args()
    with chess.engine.SimpleEngine.popen_uci(a.stockfish,timeout=60) as e:
        e.configure({"Threads":1,"Hash":64,"UCI_ShowWDL":True})
        data={"engine":e.id,"source":"Lichess standard rated CC0","source_months":["2013-01","2013-02"],"budgets":BUDGETS,"seed":SEED,"splits":{}}
        selected=None
        for split,path,seed in (("selection",a.selection,SEED),("test",a.test,SEED+1)):
            records,sampling=sample(path,seed); rows=compute(e,records)
            flags={k:sum(r["flags"][k] for r in rows) for k in rows[0]["flags"]}
            all_results={p:metrics(rows,p) for p in POLICIES}
            stable_results={p:metrics(rows,p,True) for p in POLICIES}
            data["splits"][split]={"sample":sampling,"reference_flags":flags,"all":all_results,"stable":stable_results}
            print(split,"reference flags:",json.dumps(flags))
            for policy in POLICIES: print(split,policy,json.dumps(stable_results[policy]))
            if split=="selection":
                selected=pick(rows);data["selected_policy"]=selected;print("Frozen selected policy:",selected)
            else: print("Held-out selected policy result:",json.dumps(stable_results.get(selected)))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(data,indent=2)+"\n")
    print("Exploratory result. Small, historical, phase-balanced sample; no personal data or production settings changed.")
if __name__=="__main__": main()
