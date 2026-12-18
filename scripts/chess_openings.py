"""Fred opening-repertoire research and private offline analysis.

An exact position (pieces, side to move, castling, legal en-passant rights)
at a fixed depth defines a group, including same-depth transpositions.
No raw player histories, names or openings are published by the benchmark.
Score = 1 win, 0.5 draw, 0 loss. Elo expected score is not win probability.
Inference uses a fractional Bernoulli working likelihood, not a draw model.
Opening associations are descriptive, not causal estimates.
"""
import argparse
import collections
import dataclasses
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

BASE = tuple(range(-600, 601, 25))
DELTA = tuple(range(-400, 401, 25))
BASE_SD = 200
DELTA_SD = 120
MIN_GROUP = 8
MIN_OTHER = 12
MODES = ("rapid", "blitz", "bullet")
DEPTHS = {"white": (4,8), "black": (5,9)}
VERSION = 1

@dataclasses.dataclass(frozen=True)
class Obs:
    id: str
    player: str
    color: str
    mode: str
    date: str
    gap: int
    score: float
    # tuples: (depth, canonical position, representative SAN, next move SAN)
    positions: tuple
    eco: str = ""
    opening: str = ""

def expected(gap, offset=0):
    return 1/(1+10**(-(gap+offset)/400))

def loglike(rows, offset):
    return sum(y*math.log(p)+(1-y)*math.log1p(-p)
               for gap,y in rows for p in (expected(gap,offset),))

def norm(logs):
    m=max(logs)
    weights=[math.exp(x-m) for x in logs]
    total=sum(weights)
    return [w/total for w in weights]

def quantile(values, weights, q):
    running=0
    for v,w in zip(values,weights):
        running+=w
        if running>=q: return v
    return values[-1]

def prior(s, sd):
    return -.5*(s/sd)**2

def observations(rows):
    return [(r.gap,r.score) for r in rows]

def baseline(rows):
    data=observations(rows)
    return norm([prior(a,BASE_SD)+loglike(data,a) for a in BASE])

def base_prediction(weights,gap):
    return sum(w*expected(gap,a) for a,w in zip(BASE,weights))

class Opening:
    def __init__(self, group, other):
        self.n=len(group)
        self.other_n=len(other)
        self.eligible=self.n>=MIN_GROUP and self.other_n>=MIN_OTHER
        if not self.eligible:
            return
        # The complementary sample informs baseline only; group likelihood is used once.
        # Fit a joint posterior over baseline offset and regularised opening deviation.
        other_data=observations(other)
        group_data=observations(group)
        lbase={a:prior(a,BASE_SD)+loglike(other_data,a) for a in BASE}
        lgroup={a:loglike(group_data,a) for a in range(BASE[0]+DELTA[0],BASE[-1]+DELTA[-1]+1,25)}
        self.cells=[(a,d) for a in BASE for d in DELTA]
        self.weights=norm([lbase[a]+prior(d,DELTA_SD)+lgroup[a+d] for a,d in self.cells])
        self.adjusted=collections.Counter()
        marginal=collections.Counter()
        for (a,d),w in zip(self.cells,self.weights):
            self.adjusted[a+d]+=w
            marginal[d]+=w
        self.delta_mean=sum(d*marginal[d] for d in DELTA)
        self.interval=[quantile(DELTA,[marginal[d] for d in DELTA],q) for q in (.05,.95)]
        self.p_below=sum(marginal[d] for d in DELTA if d<0)
        self.edge_mass=marginal[DELTA[0]]+marginal[DELTA[-1]]
    def predict(self,gap):
        return sum(w*expected(gap,a) for a,w in self.adjusted.items())
    def describe(self):
        if not self.eligible:
            return {"status":"insufficient_comparison", "other_games":self.other_n}
        # Direction is deliberately descriptive; no unadjusted significance hunting.
        return {"status":"estimated","other_games":self.other_n,
                "offset_mean":round(self.delta_mean,1),"working_interval_90":self.interval,
                "probability_offset_negative":round(self.p_below,4),
                "grid_edge_mass":round(self.edge_mass,5)}

def state_key(board):
    return " ".join(board.fen(en_passant="legal").split()[:4])

def get_positions(game, color):
    import chess
    b=game.board()
    if b.chess960 or b.fen()!=chess.STARTING_FEN: return ()
    wanted=DEPTHS[color]
    moves=list(game.mainline_moves())
    san=[]
    found=[]
    for ply,m in enumerate(moves):
        if ply in wanted:
            found.append((ply,state_key(b)," ".join(san),b.san(m)))
        if ply>=max(wanted): break
        san.append(b.san(m))
        b.push(m)
    return tuple(found)

def valid_gap(a,b):
    if type(a) is not int or type(b) is not int or not (100<=a<=3500 and 100<=b<=3500):
        return None
    return a-b

def get_pos(row,depth):
    return next((p for p in row.positions if p[0]==depth),None)

def game_labels(headers):
    eco=headers.get("ECO","")
    if not re.fullmatch(r"[A-E][0-9]{2}",eco): eco=""
    name=" ".join(headers.get("Opening","").split())[:120]
    return eco,name

def archive_rows(path,user):
    # Existing coach parser handles Chess.com completion, colour, mode and PGN checks.
    from chess_coach import parse_rows
    content=json.loads(path.read_text())
    raw=content["games"] if isinstance(content,dict) else content
    result=[]
    for r in parse_rows(raw,user):
        gap=valid_gap(r["rating"],r["opponent"])
        if gap is None: continue
        color="white" if r["color"] else "black"
        result.append(Obs(r["id"],"local",color,r["mode"],r["date"],gap,r["result"],get_positions(r["game"],color),*game_labels(r["game"].headers)))
    return result

def lichess_rows(path, month, cap):
    import chess.pgn
    import io
    import zstandard
    results=[]
    ids=set()
    # Limit by games scanned, not number accepted.
    with path.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as stream, io.TextIOWrapper(stream,encoding="utf-8") as file:
        for i in range(cap):
            g=chess.pgn.read_game(file)
            if g is None: break
            h=g.headers
            if g.errors or h.get("Result") not in ("1-0","0-1","1/2-1/2"): continue
            if h.get("Variant","Standard")!="Standard" or h.get("SetUp")=="1": continue
            date=h.get("UTCDate","").replace(".","-")
            try: dt.date.fromisoformat(date)
            except ValueError: continue
            if not date.startswith(month+"-"): continue
            event=h.get("Event","").lower()
            mode=next((m for m in MODES if f"rated {m}" in event),None)
            if not mode: continue
            site=h.get("Site","")
            if not site.startswith("https://lichess.org/") or site in ids: continue
            names=[h.get("White",""),h.get("Black","")]
            if names[0] in ("","?") or names[1] in ("","?") or names[0].casefold()==names[1].casefold(): continue
            try: gap=valid_gap(int(h["WhiteElo"]),int(h["BlackElo"]))
            except (ValueError,KeyError): continue
            if gap is None: continue
            ids.add(site)
            y={"1-0":1.,"0-1":0.,"1/2-1/2":.5}[h["Result"]]
            game_id=hashlib.sha256(site.encode()).hexdigest()[:20]
            for color,name,score,diff in zip(("white","black"),names,(y,1-y),(gap,-gap)):
                player=hashlib.sha256(name.casefold().encode()).hexdigest()[:24]
                positions=get_positions(g,color)
                results.append(Obs(game_id,player,color,mode,date,diff,score,positions))
    return results

def group_key(r): return r.player,r.color,r.mode

def partition(rows,depth):
    reached=[r for r in rows if get_pos(r,depth)]
    groups=collections.defaultdict(list)
    for r in reached: groups[get_pos(r,depth)[1]].append(r)
    return reached,groups

def build_profile(rows):
    cohorts=collections.defaultdict(list)
    for r in rows: cohorts[group_key(r)].append(r)
    report=[]
    for (_,color,mode),cohort in sorted(cohorts.items()):
        for depth in DEPTHS[color]:
            reached,groups=partition(cohort,depth)
            for key,group in sorted(groups.items(),key=lambda x:(-len(x[1]),x[0]))[:12]:
                other=[r for r in reached if get_pos(r,depth)[1]!=key]
                model=Opening(group,other)
                lines=collections.Counter(get_pos(r,depth)[2] for r in group)
                choices=collections.Counter(get_pos(r,depth)[3] for r in group)
                ecos=collections.Counter(r.eco for r in group if r.eco)
                names=collections.Counter(r.opening for r in group if r.opening)
                actual=sum(r.score for r in group)
                ex=sum(expected(r.gap) for r in group)
                report.append({"color":color,"mode":mode,"ply":depth,"position":key,
                    "representative_line":lines.most_common(1)[0][0],
                    "distinct_move_orders":len(lines),
                    "eventual_game_eco":[{"eco":m,"count":n} for m,n in ecos.most_common(3)],
                    "eventual_game_opening_labels":[{"label":m,"count":n} for m,n in names.most_common(3)],
                    "games":len(group),"games_reaching_depth":len(reached),
                    "wins":sum(r.score==1 for r in group),"draws":sum(r.score==.5 for r in group),
                    "losses":sum(r.score==0 for r in group),
                    "actual_score_pct":round(100*actual/len(group),1),
                    "elo_expected_score_pct":round(100*ex/len(group),1),
                    "next_moves":[{"san":m,"count":n} for m,n in choices.most_common(5)],
                    **model.describe()})
    return {"schema":VERSION,"private":True,"games":len(rows),"positions":report,
        "warning":"Descriptive associations, working intervals; nested depths overlap. Next moves are observed, not recommended. ECO/name labels describe eventual games, not canonical names for these earlier positions. Engine-confirmed errors require separate analysis."}

def metric(rows):
    if not rows:return None
    return {"n":len(rows),"score_mse":sum((p-y)**2 for p,y in rows)/len(rows),
        "fractional_log_loss":-sum(y*math.log(p)+(1-y)*math.log1p(-p) for p,y in rows)/len(rows)}

def evaluate(train,test):
    if not train or not test: raise ValueError("empty train or test")
    if max(r.date for r in train)>=min(r.date for r in test):
        raise ValueError("train/test dates overlap")
    if {r.id for r in train}&{r.id for r in test}: raise ValueError("game overlap")
    history=collections.defaultdict(list)
    for r in train: history[group_key(r)].append(r)
    report={}
    for level in (0,1):
        models={}
        stats={k:[] for k in ("elo","global","opening","elo_covered","global_covered","opening_covered")}
        counts=collections.Counter()
        for r in test:
            depth=DEPTHS[r.color][level]
            pos=get_pos(r,depth)
            if not pos: continue
            counts["reached_test"]+=1
            key=group_key(r)
            if len(history.get(key,[]))<MIN_GROUP+MIN_OTHER: continue
            if key not in models:
                cohort,groups=partition(history[key],depth)
                models[key]=(cohort,groups,baseline(cohort) if len(cohort)>=MIN_GROUP+MIN_OTHER else None,{})
            cohort,groups,b,cache=models[key]
            if len(cohort)<MIN_GROUP+MIN_OTHER: continue
            counts["eligible_global"]+=1
            elo=expected(r.gap)
            base=base_prediction(b,r.gap)
            p=base
            if pos[1] in groups:
                if pos[1] not in cache:
                    others=[x for x in cohort if get_pos(x,depth)[1]!=pos[1]]
                    cache[pos[1]]=Opening(groups[pos[1]],others)
                m=cache[pos[1]]
                if m.eligible:
                    p=m.predict(r.gap)
                    counts["opening_covered"]+=1
                    for k,v in (("elo_covered",elo),("global_covered",base),("opening_covered",p)):
                        stats[k].append((v,r.score))
            for k,v in (("elo",elo),("global",base),("opening",p)):
                stats[k].append((v,r.score))
        report[str(level+1)]={"depth_by_colour":{c:d[level] for c,d in DEPTHS.items()},
                              "counts":dict(counts),"metrics":{k:metric(v) for k,v in stats.items()}}
    return report

def synthetic():
    # A has poor raw score because opposition is stronger, yet performs above expectation.
    # B wins more often against soft opposition but underperforms expectation.
    def rows(label,gap,n,wins,draws,day):
        return [Obs(f"{day}-{label}-{i}","test","white","rapid",day,gap,
            1. if i<wins else .5 if i<wins+draws else 0.,
            ((4,label,"synthetic "+label,"Nf3"),)) for i in range(n)]
    train=rows("A",-300,80,24,16,"2020-01-01")+rows("B",300,80,48,16,"2020-01-01")
    test=rows("A",-300,30,9,6,"2020-02-01")+rows("B",300,30,18,6,"2020-02-01")
    # Keep reporting aggregate results; private examples are synthetic.
    return train,test

def self_test(core_only=False):
    tr,te=synthetic()
    a,b=tr[:80],tr[80:]
    assert sum(r.score for r in a)<sum(r.score for r in b)
    model=Opening(a,b)
    assert model.eligible and model.delta_mean>0 and Opening(b,a).delta_mean<0
    assert not Opening(a[:2],b).eligible
    assert expected(300)>expected(-300)
    assert game_labels({"ECO":"C20","Opening":"King Pawn Game"})==("C20","King Pawn Game")
    assert game_labels({"ECO":"bogus"})==("","")
    assert abs(sum(baseline(a))-1)<1e-10
    assert 0<model.predict(0)<1
    assert model.interval[0]<=model.delta_mean<=model.interval[1]
    result=evaluate(tr,te)
    assert result["1"]["counts"]["opening_covered"]==60
    assert result["1"]["metrics"]["opening_covered"]["n"]==60
    try: evaluate(tr,tr)
    except ValueError: pass
    else: raise AssertionError("leakage allowed")
    if not core_only:
        import chess
        import chess.pgn
        import io
        def game(moves): return chess.pgn.read_game(io.StringIO(moves))
        x=game("1. Nf3 Nf6 2. g3 g6 3. Bg2 Bg7 4. O-O O-O 5. d3 d6 *")
        y=game("1. g3 g6 2. Nf3 Nf6 3. Bg2 Bg7 4. O-O O-O 5. d3 d6 *")
        for color in ("white","black"):
            a,b=get_positions(x,color),get_positions(y,color)
            assert len(a)==len(b)==2 and a[0][1]==b[0][1] and a[0][2]!=b[0][2]
            assert a[1][1]==b[1][1]
            assert a[0][3] and a[1][3]
        assert state_key(chess.Board())!=state_key(chess.Board(chess.STARTING_FEN.replace("KQkq","-")))
        # Identical placements with or without a legally capturable en-passant square differ.
        ep=chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
        assert ep.has_legal_en_passant() and state_key(ep)!=state_key(chess.Board(ep.fen().replace("d6","-")))
    print("Opening research fixtures passed"+(" (statistical core only)" if core_only else ""))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--core-only",action="store_true")
    p.add_argument("--train",type=Path);p.add_argument("--test",type=Path)
    p.add_argument("--archive-json",type=Path);p.add_argument("--user")
    p.add_argument("--max-scan",type=int,default=80000)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if a.self_test:self_test(a.core_only)
    if a.archive_json:
        if not a.user or not a.output or a.train or a.test:p.error("private archive needs --user and --output, not benchmark files")
        rows=archive_rows(a.archive_json,a.user)
        if not rows:raise SystemExit("No usable completed rated games")
        report=build_profile(rows)
    elif a.train or a.test:
        if not a.train or not a.test or not a.output:p.error("benchmark requires both archives and output")
        if not 100<=a.max_scan<=200000:p.error("invalid scan cap")
        train=lichess_rows(a.train,"2013-01",a.max_scan)
        test=lichess_rows(a.test,"2013-02",a.max_scan)
        report={"schema":VERSION,"aggregate_only":True,"train_player_game_observations":len(train),
                "test_player_game_observations":len(test),"results":evaluate(train,test),
                "warning":"Each game can contribute two correlated player observations; metrics descriptive, no significance test. Chronological split with fixed hyperparameters; only positions with an observed continuation are eligible. Early historical games not representative of all players."}
    elif a.output:
        tr,te=synthetic()
        report={"synthetic_only":True,"results":evaluate(tr,te),"profile":build_profile(tr)}
    else:return
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    tmp.replace(a.output)
    if not a.archive_json: print(json.dumps({k:v for k,v in report.items() if k!="profile"},indent=2))
    else: print("Private profile written locally; do not upload personal results.")

if __name__=="__main__":main()
