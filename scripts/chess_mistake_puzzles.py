"""Fred: turn completed-game mistakes into conservative one-move exercises.

Exact mate-in-one is exhaustive. Other answers are bounded Stockfish estimates,
not proofs of uniqueness. All legal roots are checked at two independent budgets.
A third pass rechecks the best, actual move, accepted moves and close rejects.
No public output of personal games. No engine-assisted live play.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

SCREEN=48_000
ROOT_BUDGETS=(150_000,600_000)
AUDIT=1_200_000
CP_MIN=150
WDL_MIN=.10
CP_ACCEPT=35
WDL_ACCEPT=.02
CP_CLEAR=80
WDL_CLEAR=.05
MAX_ANSWERS=4
MAX_ROOTS=50

def classify(top, other):
    if top["mate"] is not None: return "unsupported"
    if other["mate"] is not None:
        return "clear" if other["mate"]<0 else "unsupported"
    cp=top["cp"]-other["cp"]
    wdl=top["expected"]-other["expected"]
    if cp<0 or wdl<-.02: return "inversion"
    if cp<=CP_ACCEPT and wdl<=WDL_ACCEPT:return "accept"
    if cp>=CP_CLEAR or wdl>=WDL_CLEAR:return "clear"
    return "ambiguous"

def error(top,played):
    if top["mate"] is not None or played["mate"] is not None:return None
    return (top["cp"]-played["cp"],top["expected"]-played["expected"])

def significant(loss):
    return loss is not None and loss[0]>=CP_MIN and loss[1]>=WDL_MIN

def stable(a,b):
    return significant(a) and significant(b) and abs(a[0]-b[0])<=80 and abs(a[1]-b[1])<=.06

def verdict(scores):
    if any(s["mate"] is not None and s["mate"]>=0 for s in scores.values()):
        return None,"longer_mate_unhandled"
    ordinary=[s for s in scores.values() if s["mate"] is None]
    if not ordinary:return None,"mate_only"
    top=max(ordinary,key=lambda s:(s["cp"],s["expected"],s["move"]))
    groups={m:classify(top,s) for m,s in scores.items()}
    if any(v in ("ambiguous","inversion","unsupported") for v in groups.values()):
        return None,"unclear_alternative"
    accepted=sorted(m for m,v in groups.items() if v=="accept")
    if not 1<=len(accepted)<=MAX_ANSWERS:return None,"too_many_answers"
    return (top,accepted),"ok"

def root_search(engine,board,nodes,move=None):
    import chess.engine
    engine.configure({"Clear Hash":None})
    kwargs={"game":object()}
    if move is not None:kwargs["root_moves"]=[move]
    info=engine.analyse(board,chess.engine.Limit(nodes=nodes),**kwargs)
    pv=info.get("pv",[])
    if not pv or pv[0] not in board.legal_moves or (move is not None and move!=pv[0]):
        raise ValueError("invalid engine principal variation")
    s=info["score"].pov(board.turn)
    w=info["wdl"].pov(board.turn)
    return {"move":pv[0].uci(),"cp":s.score(),"mate":s.mate(),
            "expected":w.expectation(),"pv":[m.uci() for m in pv[:8]],"nodes":info.get("nodes",0)}

def exact_mates(board):
    out=[]
    for move in list(board.legal_moves):
        board.push(move)
        if board.is_checkmate():out.append(move.uci())
        board.pop()
    return sorted(out)

def position_guard(b):
    return (b.is_valid() and not b.is_game_over(claim_draw=True)
            and not b.chess960 and b.halfmove_clock<70
            and not b.is_repetition(2))

def check_pv(original,pv):
    import chess
    b=original.copy()
    for uci in pv:
        m=chess.Move.from_uci(uci)
        if m not in b.legal_moves:return False
        b.push(m)
        if b.is_repetition(2) or (not b.is_checkmate() and b.can_claim_draw()):
            return False
    return True

def pack_entry(board,played,answers,best,kind,**extra):
    import chess
    standalone=chess.Board(board.fen())
    assert played.uci() not in answers and best in answers
    assert all(chess.Move.from_uci(m) in standalone.legal_moves for m in answers)
    return {"id":hashlib.sha256((board.fen()+"|"+played.uci()).encode()).hexdigest()[:20],
        "fen":board.fen(),"side":"white" if board.turn else "black",
        "played":played.uci(),"played_san":board.san(played),"best":best,
        "answers":answers,"answer_san":[board.san(chess.Move.from_uci(m)) for m in answers],
        "kind":kind,"task":"Find mate in one" if kind=="missed_mate_in_one" else "Find a stronger move",
        "grading":"exact" if kind=="missed_mate_in_one" else "engine_estimate",
        **extra}

def screen(engine,board,played):
    if not position_guard(board) or played not in board.legal_moves:return None,"invalid_or_history_sensitive"
    mates=exact_mates(board)
    if mates:
        if played.uci() in mates:return None,"already_mated"
        if len(mates)>MAX_ANSWERS:return None,"too_many_answers"
        return pack_entry(board,played,mates,mates[0],"missed_mate_in_one",
                          explanation="An immediate checkmate was available. All legal mating moves are accepted.",
                          best_line=[mates[0]]),"exact"
    if board.legal_moves.count()<2 or board.legal_moves.count()>MAX_ROOTS:return None,"root_count"
    # Evaluate from the standalone FEN, which is exactly what Fred will replay.
    import chess
    b=chess.Board(board.fen())
    top=root_search(engine,b,SCREEN)
    actual=root_search(engine,b,SCREEN,played)
    loss=error(top,actual)
    # Screening is deliberately less strict than final verification.
    if loss is None or loss[0]<100 or loss[1]<.06:return None,"not_screened"
    return {"priority":loss[1],"board":board,"played":played},"candidate"

def verify(engine,original,played):
    import chess
    b=chess.Board(original.fen())
    moves=sorted(b.legal_moves,key=lambda m:m.uci())
    if not position_guard(original) or not 2<=len(moves)<=MAX_ROOTS:return None,"guard"
    rounds=[]
    for budget in ROOT_BUDGETS:
        scores={m.uci():root_search(engine,b,budget,m) for m in moves}
        v,reason=verdict(scores)
        if v is None:return None,reason
        top,accepted=v
        loss=error(top,scores[played.uci()])
        if played.uci() in accepted or not significant(loss):return None,"not_significant"
        rounds.append((scores,top,accepted,loss))
    low,high=rounds
    if low[2]!=high[2] or not stable(low[3],high[3]):
        return None,"unstable_two_budgets"
    scores,top,answers,loss=high
    # Compare independent deeper searches of every accepted root, actual move,
    # and close rejects. The other roots have still been evaluated at 600k.
    audit=set(answers)|{top["move"],played.uci()}
    for m,s in scores.items():
        if s["mate"] is None and (top["cp"]-s["cp"]<=150 or top["expected"]-s["expected"]<=.08):
            audit.add(m)
    updated=dict(scores)
    for m in sorted(audit):
        updated[m]=root_search(engine,b,AUDIT,chess.Move.from_uci(m))
    v,reason=verdict(updated)
    if v is None:return None,"audit_"+reason
    final,accepted=v
    final_loss=error(final,updated[played.uci()])
    if accepted!=answers or final["move"] not in audit or not stable(loss,final_loss):
        return None,"audit_unstable"
    # Reject history-sensitive principal variations; illustrative lines are not
    # enforced as unique opponent replies or longer puzzle solutions.
    actual=updated[played.uci()]
    if any(not check_pv(original,updated[m]["pv"]) for m in set(accepted)|{played.uci()}):
        return None,"history_sensitive_line"
    entry=pack_entry(original,played,accepted,final["move"],"evaluation_loss",
        explanation="Independent searches found a materially stronger move by both centipawn evaluation and estimated outcome.",
        loss_cp=final_loss[0],expected_score_loss=round(final_loss[1],4),
        best_line=final["pv"],played_line=actual["pv"],
        root_moves_checked=len(moves),root_budgets=list(ROOT_BUDGETS),
        audit_roots=len(audit),audit_budget=AUDIT,
        alternative_warning="Bounded engine estimates: an unlisted legal move is not necessarily wrong.")
    return entry,"verified"

def generate(engine,positions,limit):
    counts=Counter()
    candidates=[]
    entries=[]
    seen=set()
    for board,played in positions:
        key=board.fen()
        if key in seen:counts["duplicate_position"]+=1;continue
        seen.add(key)
        item,status=screen(engine,board,played)
        counts[status]+=1
        if status=="exact":entries.append(item)
        elif status=="candidate":candidates.append(item)
    candidates.sort(key=lambda i:-i["priority"])
    for item in candidates[:limit]:
        entry,status=verify(engine,item["board"],item["played"])
        counts[status]+=1
        if entry:entries.append(entry)
        print("Deep candidate",sum(counts[s] for s in ("verified",)),"accepted so far; latest:",status,flush=True)
    counts["deferred_candidates"]=max(0,len(candidates)-limit)
    counts["accepted_before_pack_limit"]=len(entries)
    entries=entries[:24]
    counts["exported_exact"]=sum(x["kind"]=="missed_mate_in_one" for x in entries)
    counts["exported_engine"]=sum(x["kind"]=="evaluation_loss" for x in entries)
    return entries,dict(counts)

def private_positions(path,user,max_games):
    from chess_coach import parse_rows
    data=json.loads(path.read_text())
    rows=parse_rows(data["games"] if isinstance(data,dict) else data,user)
    positions=[]
    for g in rows[-max_games:]:
        b=g["game"].board()
        choices=[]
        for m in g["game"].mainline_moves():
            if b.turn==g["color"]:choices.append((b.copy(),m))
            b.push(m)
        # Uniformly cover the game instead of spending all budget on opening.
        if len(choices)>24:
            choices=[choices[round(i*(len(choices)-1)/23)] for i in range(24)]
        positions.extend(choices)
    return positions

def self_test(core_only=False):
    def s(m,cp,wdl,mate=None):return {"move":m,"cp":cp,"expected":wdl,"mate":mate}
    a=s("a",200,.80);b=s("b",175,.79);c=s("c",0,.50)
    assert verdict({"a":a,"b":b,"c":c})[0][1]==["a","b"]
    assert classify(a,s("x",160,.77))=="ambiguous"
    assert classify(a,s("x",190,.83))=="inversion"
    assert classify(a,s("x",None,0,-3))=="clear"
    assert verdict({"a":a,"x":s("x",None,1,3)})[0] is None
    assert stable((200,.20),(190,.18)) and not stable((200,.20),(145,.19))
    if not core_only:
        import chess
        b=chess.Board()
        for san in ("f3","e5","g4"):b.push_san(san)
        played=chess.Move.from_uci("b8c6")
        assert exact_mates(b)==["d8h4"]
        entry,status=screen(None,b,played)
        assert status=="exact" and entry["side"]=="black" and entry["answers"]==["d8h4"]
        assert screen(None,b,chess.Move.from_uci("d8h4"))[1]=="already_mated"
        multiple=chess.Board("7k/5K2/6Q1/8/8/8/8/8 w - - 0 1")
        mates=exact_mates(multiple)
        assert len(mates)>1
        for move in mates:
            assert check_pv(multiple,[move])
        assert not check_pv(b,["e2e4"])
    print("Mistake puzzle fixtures passed"+(" (statistical core only)" if core_only else ""))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true");p.add_argument("--core-only",action="store_true")
    p.add_argument("--archive",type=Path);p.add_argument("--private-json",type=Path);p.add_argument("--user")
    p.add_argument("--output",type=Path);p.add_argument("--stockfish",default="/usr/games/stockfish")
    p.add_argument("--deep-limit",type=int,default=4);p.add_argument("--games",type=int,default=6)
    a=p.parse_args()
    if a.self_test:self_test(a.core_only)
    if not a.archive and not a.private_json:return
    if bool(a.archive)==bool(a.private_json) or not a.output or not 1<=a.deep_limit<=8 or not 1<=a.games<=12:
        p.error("choose one input, output and bounded limits")
    if a.private_json:
        if not a.user:p.error("private mode requires --user")
        positions=private_positions(a.private_json,a.user,a.games)
    else:
        from benchmark_chess_human import sample
        records,_=sample(a.archive,1834)
        positions=[(board,played) for _,board,played in records]
    if not positions:raise SystemExit("No usable completed-game positions")
    import chess.engine
    with chess.engine.SimpleEngine.popen_uci(a.stockfish,timeout=60) as e:
        e.configure({"Threads":1,"Hash":64,"UCI_ShowWDL":True})
        version=e.id.get("name","Stockfish")
        entries,counts=generate(e,positions,a.deep_limit)
    report={"schema":1,"engine":version,"positions":len(positions),"counts":counts,
            "mode":"private" if a.private_json else "aggregate_research",
            "limits":"One-move exercises only; finite search, not proven optimal except mate-in-one."}
    if a.private_json:report["puzzles"]=entries
    else:
        report["accepted_answer_count_histogram"]=dict(Counter(len(x["answers"]) for x in entries))
        report["mean_verified_root_count"]=sum(x["root_moves_checked"] for x in entries if x["kind"]=="evaluation_loss")/counts["exported_engine"] if counts["exported_engine"] else None
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp");tmp.write_text(json.dumps(report,indent=2)+"\n");tmp.replace(a.output)
    if a.private_json:print("Private exercise pack saved locally. Do not publish.")
    else:print(json.dumps(report,indent=2))

if __name__=="__main__":main()
