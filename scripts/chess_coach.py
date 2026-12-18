"""Fred chess coach: completed public games only; personalised output stays local.
Engine: fixed nodes, one thread, explicit player perspective; no live-game help.
"""
import argparse, datetime as dt, hashlib, io, json, statistics, sys, time
from pathlib import Path
from urllib.request import Request, urlopen
import chess
import chess.engine
import chess.pgn

MODES=('rapid','blitz','bullet')
SCHEMA=1
MAX_OUTPUT=7000

def fetch_month(user, year, month):
    url=f'https://api.chess.com/pub/player/{user}/games/{year:04d}/{month:02d}'
    with urlopen(Request(url,headers={'User-Agent':'Fred chess coach (personal research)','Accept':'application/json'}),timeout=30) as f:
        data=f.read(24_000_001)
    if len(data)>24_000_000: raise ValueError('archive too large')
    rows=json.loads(data)['games']
    if not isinstance(rows,list): raise ValueError('invalid archive')
    return rows

def parse_rows(rows,user):
    accepted={}
    for r in rows:
        if r.get('rules')!='chess' or r.get('time_class') not in MODES or not r.get('end_time'): continue
        if not isinstance(r.get('pgn'),str) or not r.get('url'): continue
        g=chess.pgn.read_game(io.StringIO(r['pgn']))
        if not g or g.errors or g.headers.get('Result') not in ('1-0','0-1','1/2-1/2'): continue
        white=g.headers.get('White','').casefold()==user.casefold(); black=g.headers.get('Black','').casefold()==user.casefold()
        if white==black or g.board().chess960 or g.board().fen()!=chess.STARTING_FEN: continue
        color=chess.WHITE if white else chess.BLACK
        result=g.headers['Result']; outcome=.5 if result=='1/2-1/2' else float((result=='1-0')==white)
        side=r['white' if white else 'black']; opp=r['black' if white else 'white']
        rating=side.get('rating'); other=opp.get('rating')
        ident=hashlib.sha256(r['url'].encode()).hexdigest()[:20]
        date=dt.datetime.fromtimestamp(r['end_time'],dt.timezone.utc).date().isoformat()
        accepted[ident]={'id':ident,'game':g,'color':color,'mode':r['time_class'],'date':date,'end':r['end_time'],'result':outcome,'rating':rating,'opponent':other,'opening':g.headers.get('ECO','Unknown')}
    return sorted(accepted.values(),key=lambda x:(x['end'],x['id']))

def summary(games):
    modes=[]
    for mode in MODES:
        subset=[g for g in games if g['mode']==mode]
        if not subset: continue
        modes.append({'mode':mode,'games':len(subset),'wins':sum(g['result']==1 for g in subset),'draws':sum(g['result']==.5 for g in subset),'losses':sum(g['result']==0 for g in subset)})
    return modes

def phase(board):
    if board.fullmove_number<=10: return 'opening'
    material=sum(len(board.pieces(p,c))*v for c in (chess.WHITE,chess.BLACK) for p,v in ((chess.KNIGHT,3),(chess.BISHOP,3),(chess.ROOK,5),(chess.QUEEN,9)))
    return 'endgame' if material<=20 else 'middlegame'

def analyse_game(engine,g,nodes):
    board=g['game'].board(); rows=[]; color=g['color']
    for move in g['game'].mainline_moves():
        if board.turn!=color: board.push(move); continue
        if len(rows)>=70: break
        if board.is_game_over(): break
        before=engine.analyse(board,chess.engine.Limit(nodes=nodes))
        pv=before.get('pv',[])
        if not pv: board.push(move); continue
        preferred=pv[0]; a=before['score'].pov(color)
        try:
            played=engine.analyse(board,chess.engine.Limit(nodes=nodes),root_moves=[move]) if move!=preferred else before
            b=played['score'].pov(color)
        except chess.engine.EngineError: raise
        acp,bcp=a.score(),b.score()
        loss=max(0,acp-bcp) if acp is not None and bcp is not None else None
        row={'fen':board.fen(),'played':move.uci(),'best':preferred.uci(),'played_san':board.san(move),'best_san':board.san(preferred),'loss':loss,'phase':phase(board),'move':board.fullmove_number}
        # Only make puzzles after a second, deeper check. Multiple near-best moves
        # are accepted; a bounded sample is not a proof all others are bad.
        if loss is not None and loss>=150 and move!=preferred:
            options=engine.analyse(board,chess.engine.Limit(nodes=nodes*3),multipv=min(4,board.legal_moves.count()))
            good=[q for q in options if q.get('pv') and q['score'].pov(color).score() is not None]
            if good:
                top=good[0]['score'].pov(color).score()
                confirmed=engine.analyse(board,chess.engine.Limit(nodes=nodes*3),root_moves=[move])['score'].pov(color).score()
                if confirmed is not None and top-confirmed>=150:
                    allowed=[q['pv'][0].uci() for q in good if top-q['score'].pov(color).score()<=35]
                    if allowed and all(len(x)==4 for x in allowed) and move.uci() not in allowed:
                        row['puzzle']={'fen':board.fen(),'answers':allowed,'best':good[0]['pv'][0].uci(),'san':board.san(good[0]['pv'][0]),'loss':top-confirmed,'phase':row['phase'],'played':row['played_san'],'id':hashlib.sha256((g['id']+board.fen()).encode()).hexdigest()[:12]}
        rows.append(row); board.push(move)
    return rows

def build(games,engine,nodes,limit):
    groups={p:[] for p in ('opening','middlegame','endgame')}; puzzles=[]; count=0
    for g in games[-limit:]:
        rows=analyse_game(engine,g,nodes); count+=1
        for r in rows:
            if r['loss'] is not None: groups[r['phase']].append(r['loss'])
            if 'puzzle' in r: puzzles.append(r['puzzle'])
    puzzles.sort(key=lambda p:(-p['loss'],p['id']))
    phases=[{'name':p,'moves':len(nums),'acpl':round(statistics.mean(nums))} for p,nums in groups.items() if nums]
    result={'schema':SCHEMA,'date':dt.datetime.now(dt.timezone.utc).date().isoformat(),'games':len(games),'analysed':count,'nodes':nodes,'engine':engine.id.get('name','Stockfish'),'modes':summary(games),'phases':phases,'puzzles':puzzles[:12]}
    while len(json.dumps(result,separators=(',',':'),ensure_ascii=True).encode())>MAX_OUTPUT and result['puzzles']: result['puzzles'].pop()
    return result

def fixture():
    # Synthetic completed game, white makes an obvious material error after a normal opening.
    pgn='[White "FredTest"]\n[Black "Opponent"]\n[Result "0-1"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ Kxf7 0-1'
    return {'rules':'chess','time_class':'rapid','end_time':1700000000,'url':'https://example.invalid/game/1','pgn':pgn,'white':{'rating':1400},'black':{'rating':1500}}

def main():
    a=argparse.ArgumentParser(description=__doc__); a.add_argument('--user'); a.add_argument('--months',type=int,default=2); a.add_argument('--games',type=int,default=8); a.add_argument('--nodes',type=int,default=12000); a.add_argument('--stockfish',default='/usr/games/stockfish'); a.add_argument('--output',type=Path,required=True); a.add_argument('--self-test',action='store_true'); args=a.parse_args()
    import re
    if not (1<=args.months<=6 and 1<=args.games<=24 and 1000<=args.nodes<=100000): a.error('invalid resource limits')
    if args.self_test:
        rows=[fixture(),fixture(),dict(fixture(),end_time=0)]; games=parse_rows(rows,'FredTest'); assert len(games)==1 and games[0]['result']==0 and summary(games)[0]['losses']==1
        assert parse_rows(rows,'Nobody')==[]
    else:
        if not args.user or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}',args.user): a.error('valid --user required')
        today=dt.date.today(); rows=[]
        for i in range(args.months):
            y,m=divmod(today.year*12+today.month-1-i,12); rows.extend(fetch_month(args.user,y,m+1)); time.sleep(1)
        games=parse_rows(rows,args.user)
        if not games: raise SystemExit('No supported completed games; existing output left untouched')
    with chess.engine.SimpleEngine.popen_uci(args.stockfish,timeout=30) as engine:
        engine.configure({'Threads':1,'Hash':32}); data=build(games,engine,args.nodes,args.games)
    if args.self_test:
        assert data['analysed']==1 and data['phases']
        # A deterministic synthetic exercise makes the UI test possible even
        # if the sampled game produces no robust centipawn-based candidate.
        if not data['puzzles']:
            b=chess.Board('7k/8/5KQ1/8/8/8/8/8 w - - 0 1')
            mates=[]
            for move in b.legal_moves:
                b.push(move); mate=b.is_checkmate(); b.pop()
                if mate: mates.append(move)
            assert mates and len(mates)<=4
            data['puzzles']=[{'fen':b.fen(),'answers':[m.uci() for m in mates],'best':mates[0].uci(),'san':b.san(mates[0]),'loss':0,'phase':'endgame','played':'synthetic','id':'demo-mate'}]
        for p in data['puzzles']:
            b=chess.Board(p['fen']); assert all(chess.Move.from_uci(x) in b.legal_moves for x in p['answers']) and p['best'] in p['answers']
        print('Coach fixture and Stockfish check passed')
    encoded=json.dumps(data,ensure_ascii=True,separators=(',',':'))
    assert len(encoded.encode())<=MAX_OUTPUT
    args.output.parent.mkdir(parents=True,exist_ok=True); tmp=args.output.with_suffix('.tmp'); tmp.write_text('COACH '+encoded+'\n'); tmp.replace(args.output)
    print('Analysis complete. Games:',data['games'],'analysed:',data['analysed'],'training positions:',len(data['puzzles']))
if __name__=='__main__': main()
