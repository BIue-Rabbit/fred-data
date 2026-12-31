"""Fred tactical geometry experiment; original rules, not a chess engine.
Compare to CC0 Lichess puzzle theme annotations (weak/noisy labels). A detected
shape is evidence, not proof that it caused the error or earns material.
"""
import argparse
import csv
import hashlib
import io
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
import chess

MOTIFS=("fork","pin","skewer","discoveredAttack","doubleCheck","hangingPiece","backRankMate","promotion","underPromotion")
VALUE={chess.PAWN:1,chess.KNIGHT:3,chess.BISHOP:3,chess.ROOK:5,chess.QUEEN:9,chess.KING:100}
SLIDERS={chess.BISHOP,chess.ROOK,chess.QUEEN}
ROWS=180_000
PER_TAG=48
SEED=1706

def sq(s): return chess.square_name(s)

def vulnerable(b,target,attacker,color):
    p=b.piece_at(target)
    return bool(p and p.color!=color and (p.piece_type==chess.KING or
        (p.piece_type!=chess.PAWN and (VALUE[p.piece_type]>VALUE[attacker] or not b.attackers(p.color,target)))))

def lines(b,color):
    """Slider rays with exactly two enemy pieces; identify ordered alignment."""
    out=set()
    for origin in b.piece_map():
        p=b.piece_at(origin)
        if p.color!=color or p.piece_type not in SLIDERS: continue
        x,y=chess.square_file(origin),chess.square_rank(origin)
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
            diagonal=bool(dx and dy)
            if diagonal and p.piece_type==chess.ROOK or not diagonal and p.piece_type==chess.BISHOP: continue
            hits=[]
            for n in range(1,8):
                nx,ny=x+dx*n,y+dy*n
                if not(0<=nx<8 and 0<=ny<8):break
                target=chess.square(nx,ny); q=b.piece_at(target)
                if q is None:continue
                if q.color==color:break
                hits.append((target,q.piece_type))
                if len(hits)==2:break
            if len(hits)!=2:continue
            (front,a),(back,c)=hits
            # Absolute pins and higher-value front-piece skewers only.
            if c==chess.KING: out.add(("pin",origin,front,back))
            elif a==chess.KING or (c!=chess.PAWN and VALUE[a]>VALUE[c]): out.add(("skewer",origin,front,back))
    return out

def detect_move(b,m):
    """Use only the before/after board and a legal move, not puzzle tags."""
    assert m in b.legal_moves
    color=b.turn; enemy=not color
    attacker=b.piece_at(m.from_square)
    before=b.copy(stack=False); after=b.copy(stack=False); after.push(m)
    result=defaultdict(list)
    def emit(tag,**e):
        result[tag].append({"move":m.uci(),**e})
    if m.promotion:
        emit("promotion",square=sq(m.to_square),piece=chess.piece_name(m.promotion))
        if m.promotion!=chess.QUEEN:emit("underPromotion",piece=chess.piece_name(m.promotion))
    captured=before.piece_at(m.to_square)
    # Strictly undefended, non-pawn capture; avoid claiming all protected
    # captures are mistakes. Pseudo-attacks can include pinned defenders.
    if captured and captured.color==enemy and captured.piece_type!=chess.PAWN and not before.attackers(enemy,m.to_square):
        emit("hangingPiece",target=sq(m.to_square),piece=chess.piece_name(captured.piece_type))
    moved=after.piece_at(m.to_square)
    if moved:
        targets=[t for t in after.attacks(m.to_square) if vulnerable(after,t,moved.piece_type,color)]
        old_targets={t for t in before.attacks(m.from_square) if vulnerable(before,t,attacker.piece_type,color)}
        if len(targets)>=2 and set(targets)-old_targets:
            emit("fork",attacker=sq(m.to_square),targets=[sq(t) for t in sorted(targets)])
    before_lines=lines(before,color)
    for tag,origin,front,back in sorted(lines(after,color)-before_lines):
        # If alignment already existed but the attacker simply slid down its
        # own ray, avoid counting it again.
        if (tag,m.from_square,front,back) in before_lines:continue
        emit(tag,attacker=sq(origin),front=sq(front),back=sq(back))
    for origin,p in after.piece_map().items():
        if p.color!=color or p.piece_type not in SLIDERS or origin==m.to_square:continue
        if before.piece_at(origin)!=p:continue
        opened=set(after.attacks(origin))-set(before.attacks(origin))
        for t in opened:
            if vulnerable(after,t,p.piece_type,color) and chess.between(origin,t)&chess.BB_SQUARES[m.from_square]:
                emit("discoveredAttack",attacker=sq(origin),target=sq(t),cleared=sq(m.from_square))
    if after.is_check() and len(after.checkers())>=2:
        emit("doubleCheck",attackers=[sq(t) for t in after.checkers()])
    if after.is_checkmate():
        k=after.king(enemy)
        if k is not None and chess.square_rank(k)==(0 if enemy==chess.WHITE else 7):
            for t in after.checkers():
                q=after.piece_at(t)
                if q and q.piece_type in (chess.ROOK,chess.QUEEN) and chess.square_rank(t)==chess.square_rank(k):
                    emit("backRankMate",attacker=sq(t),king=sq(k))
    return dict(result)

def replay(row):
    b=chess.Board(row["FEN"])
    assert b.is_valid()
    moves=[chess.Move.from_uci(x) for x in row["Moves"].split()]
    assert len(moves)>=2 and moves[0] in b.legal_moves
    b.push(moves[0]); solver=b.turn; evidence=defaultdict(list)
    for ply,m in enumerate(moves[1:]):
        assert m in b.legal_moves
        if b.turn==solver:
            for tag,events in detect_move(b,m).items():
                evidence[tag].extend({**v,"solution_ply":ply+1} for v in events)
        b.push(m)
    return dict(evidence)

def self_test():
    fixtures=[
      ("8/4r3/7k/8/3N4/8/8/K7 w - - 0 1","d4f5",{"fork"}),
      ("4k3/4n3/8/8/8/8/8/R6K w - - 0 1","a1e1",{"pin"}),
      ("4r3/4k3/8/8/8/8/8/R6K w - - 0 1","a1e1",{"skewer"}),
      ("4k3/8/8/8/4N3/8/8/K3R3 w - - 0 1","e4f6",{"doubleCheck","discoveredAttack"}),
      ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1","a1a8",{"backRankMate"}),
      ("7k/n7/8/8/8/8/8/R6K w - - 0 1","a1a7",{"hangingPiece"}),
      ("7k/P7/8/8/8/8/8/7K w - - 0 1","a7a8n",{"promotion","underPromotion"}),
    ]
    for fen,uci,expected in fixtures:
        b=chess.Board(fen);m=chess.Move.from_uci(uci)
        assert b.is_valid() and expected<=set(detect_move(b,m)),(fen,uci,detect_move(b,m))
        mirrored=b.mirror(); mm=chess.Move(chess.square_mirror(m.from_square),chess.square_mirror(m.to_square),promotion=m.promotion)
        assert mirrored.is_valid() and expected<=set(detect_move(mirrored,mm)),(fen,uci)
    b=chess.Board()
    assert not detect_move(b,chess.Move.from_uci("e2e4"))
    # Already-existing absolute pin must not be re-reported by unrelated move.
    b=chess.Board("4k3/4n3/8/8/8/8/8/4R2K w - - 0 1")
    assert "pin" not in detect_move(b,chess.Move.from_uci("h1h2"))
    print("Motif geometry fixtures passed (both colours and negative controls).")

def sample(path):
    import zstandard
    rng=random.Random(SEED); pools=defaultdict(list); seen=Counter()
    scanned=0
    with path.open("rb") as f,zstandard.ZstdDecompressor().stream_reader(f) as stream,io.TextIOWrapper(stream,encoding="utf-8",newline="") as text:
        for i,row in enumerate(csv.DictReader(text)):
            if i>=ROWS:break
            scanned+=1
            if int(row["Popularity"])<75 or int(row["NbPlays"])<30:continue
            tags=set(row["Themes"].split())&set(MOTIFS)
            for tag in sorted(tags) if tags else ("control",):
                seen[tag]+=1;pool=pools[tag]
                if len(pool)<PER_TAG:pool.append(row)
                else:
                    j=rng.randrange(seen[tag])
                    if j<PER_TAG:pool[j]=row
    selected={r["PuzzleId"]:r for pool in pools.values() for r in pool}
    print("Rows scanned",scanned,"sample",len(selected),"reservoir cells",dict(sorted((t,len(v)) for t,v in pools.items())))
    if len(selected)<150:raise RuntimeError("Too few puzzle examples")
    return [selected[k] for k in sorted(selected)]

def score(rows,tag):
    tp=fp=fn=tn=0; mismatches=[]
    for r in rows:
        truth=tag in r["tags"]; pred=tag in r["evidence"]
        if truth and pred:tp+=1
        elif pred:fp+=1
        elif truth:fn+=1
        else:tn+=1
        if truth!=pred and len(mismatches)<5:mismatches.append({"puzzle":r["id"],"published":truth,"evidence":r["evidence"].get(tag,[])})
    return {"n":len(rows),"published":tp+fn,"detected":tp+fp,"tp":tp,"fp":fp,"fn":fn,"tn":tn,
            "tag_agreement_precision":tp/(tp+fp) if tp+fp else None,
            "tag_agreement_recall":tp/(tp+fn) if tp+fn else None,
            "examples":mismatches}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true");p.add_argument("--archive",type=Path);p.add_argument("--output",type=Path)
    a=p.parse_args()
    self_test()
    if a.self_test and not a.archive:return
    if not a.archive or not a.output:p.error("--archive and --output required")
    rows=sample(a.archive); out=[]
    for r in rows:
        out.append({"id":r["PuzzleId"],"rating":int(r["Rating"]),"tags":sorted(set(r["Themes"].split())&set(MOTIFS)),"evidence":replay(r)})
    # Frozen rules, tag agreement over enriched sample. No personal data and
    # no claim that untagged geometry is necessarily wrong.
    results={tag:score(out,tag) for tag in MOTIFS}
    for tag,r in results.items():print(tag,json.dumps({k:v for k,v in r.items() if k!="examples"}))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps({"source":"Lichess CC0 puzzles","seed":SEED,"sample_sha256":hashlib.sha256("\n".join(r["id"] for r in out).encode()).hexdigest(),"metrics":results,"examples":out,"note":"Tag-enriched diagnostic. Labels not exhaustive; shapes not proof of causal chess mistakes."},indent=2)+"\n")
    print("Research only; no player assessment produced.")
if __name__=="__main__":main()
