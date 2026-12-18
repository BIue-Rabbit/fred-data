"""Small versioned feed for Fred. Existing calendar/chess workflows remain intact.

Public feed includes source-linked calendar, chess, and news. API results are
preview-only unless the repository owner affirmatively confirms reuse rights.
No source credentials, paid data, speculative player ratings or odds in output.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime,timezone,timedelta,date
from pathlib import Path
from urllib.request import Request,urlopen,build_opener,HTTPRedirectHandler

from update_news import Client,collect
from chess_focus import priority,standings_key

ROOT=Path(__file__).resolve().parents[1]
DISC=('MS','WS','MD','WD','XD')
ORDER={d:i for i,d in enumerate(DISC)}

def read(path,default):
    if not path.exists(): return default
    return json.loads(path.read_text(encoding='utf-8'))

def compact_text(value,size=120):
    return ' '.join(value.split())[:size] if isinstance(value,str) else ''

def select_events(events,today):
    selected=[]
    for sport in ('chess','badminton'):
        pool=[]
        for e in events:
            if e.get('sport')!=sport or e.get('priority',3)>2: continue
            if sport=='chess' and not priority(e['name']): continue
            start=date.fromisoformat(e['start']); end=date.fromisoformat(e['end'])
            if end<today: continue
            pool.append((start>today,start,priority(e['name']) if sport=='chess' else e['priority'],e))
        pool.sort(key=lambda r:r[:3])
        for _,_,_,e in pool[:3 if sport=='chess' else 4]:
            selected.append({k:e[k] for k in ('id','sport','name','start','end','priority','location','level','source_url') if k in e})
    return sorted(selected,key=lambda e:(e['start']>today.isoformat(),e['start'],e['priority']))

def chess_compact(data,today):
    rows=[]
    for t in sorted(data.get('tournaments',[]),key=lambda r:standings_key(r,today)):
        if not priority(t['name']): continue
        if date.fromisoformat(t['end'])<today-timedelta(days=14): continue
        r={k:t[k] for k in ('id','name','start','end','status','fetched_at','source_url','standings_available','priority') if k in t}
        r['standings']=[{k:p[k] for k in ('name','title','rank','score','played','rating') if k in p} for p in t.get('standings',[])[:6]]
        rows.append(r)
    return rows[:3]

def time_value(s):
    try:
        d=datetime.fromisoformat(s)
        return d if d.tzinfo else None
    except (ValueError,TypeError): return None

def update_news(old,now,force=False):
    previous=old if isinstance(old,dict) else {}
    fetched=time_value(previous.get('attempted_at'))
    if fetched and now-fetched<timedelta(hours=6) and not force and all('context' in r for r in previous.get('items',[])): return previous
    try:
        fresh=collect(Client(),now)
    except Exception as e:
        print('News collection error:',type(e).__name__)
        fresh={'items':[],'status':[]}
    def retain(r):
        try: return date.fromisoformat(r['published'][:10])>=now.date()-timedelta(days=30)
        except (KeyError,ValueError,TypeError): return False
    rows={r['id']:r for r in previous.get('items',[]) if retain(r)}
    rows.update({r['id']:r for r in fresh['items'] if retain(r)})
    # Prioritise potentially relevant player status and sourced detail.
    items=sorted(rows.values(),key=lambda r:(bool(r.get('review_candidate')),bool(r.get('excerpt')),r['published'],r['id']),reverse=True)[:10]
    updated=now.isoformat() if fresh['items'] else previous.get('updated_at')
    print('News new:',len(fresh['items']),'retained:',len(items))
    return {'attempted_at':now.isoformat(),'updated_at':updated,
            'status':'available' if fresh['items'] else 'stale' if items else 'unavailable',
            'sources':fresh['status'],'items':items,'prediction_adjustments_enabled':False}

def side_name(side):
    if isinstance(side,str): return compact_text(side,90)
    if not isinstance(side,dict): return ''
    p=side.get('players')
    if isinstance(p,list):
        names=[]
        for v in p:
            if isinstance(v,dict):
                player=v.get('player') if isinstance(v.get('player'),dict) else {}
                v=v.get('name') or player.get('name')
            if isinstance(v,str) and v.strip(): names.append(compact_text(v,45))
        if names: return ' / '.join(names)[:90]
    return compact_text(side.get('name'),90)

def parse_matches(payload,day):
    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
        raise ValueError('unexpected API response shape')
    meta=payload.get('meta',{})
    if isinstance(meta,dict) and meta.get('date') and meta['date']!=day:
        raise ValueError('API returned unexpected result date')
    out=[]; seen=set(); missing=0
    for m in payload['data']:
        if not isinstance(m,dict): missing+=1; continue
        discipline=m.get('discipline')
        if discipline not in DISC or m.get('status')!='finished': continue
        a,b=side_name(m.get('side1')),side_name(m.get('side2'))
        tour=m.get('tournament')
        if isinstance(tour,dict): tour=tour.get('name')
        tour=compact_text(tour,100)
        games=m.get('games')
        if not(a and b and tour and isinstance(games,list) and 2<=len(games)<=3):
            missing+=1; continue
        if not all(isinstance(g,list) and len(g)==2 and all(type(v)==int and 0<=v<=100 for v in g) for g in games):
            missing+=1; continue
        mid=m.get('id')
        if not isinstance(mid,str) or not mid: mid=hashlib.sha256(json.dumps([day,discipline,tour,a,b,games]).encode()).hexdigest()[:20]
        if mid in seen: continue
        seen.add(mid)
        out.append({'id':mid[:100],'date':day,'discipline':discipline,'tournament':tour,
                    'p1':a,'p2':b,'s1':'  '.join(str(g[0]) for g in games),
                    's2':'  '.join(str(g[1]) for g in games)})
    out.sort(key=lambda r:(ORDER[r['discipline']],r['tournament'],r['id']))
    # Guarantee some room for every discipline rather than all slots taken by MS.
    limits={'MS':8,'WS':4,'MD':4,'WD':4,'XD':4}
    chosen=[]
    for d in DISC: chosen.extend([r for r in out if r['discipline']==d][:limits[d]])
    return chosen,len(payload['data']),missing

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise ValueError('unexpected API redirect')

def results(old,now,key,enabled):
    if not enabled: return {'status':'not_published','matches':[],'source':'Badminton API'}
    day=(now.date()-timedelta(days=1)).isoformat()
    # Persist successful same-day attempts, avoid hourly repeat API requests.
    if old.get('requested_date')==day and old.get('status') in ('available','no_matches','limited'):
        return old
    if not key:
        return {**old,'status':'missing_key','source':'Badminton API','matches':old.get('matches',[])}
    try:
        req=Request('https://api.badmintonapi.com/v1/results/yesterday',headers={'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':'Fred/2.0'})
        with build_opener(NoRedirect()).open(req,timeout=30) as f:
            raw=f.read(4_000_001)
        if len(raw)>4_000_000: raise ValueError('result exceeds size cap')
        picked,n,missing=parse_matches(json.loads(raw),day)
        if missing and not picked: raise ValueError('unrecognized rows')
        print('Badminton API rows:',n,'compact:',len(picked),'unrecognized:',missing)
        if not picked and n: raise ValueError('no recognized finished matches in nonempty response')
        return {'source':'Badminton API','status':'limited' if missing else 'available' if picked else 'no_matches',
                'requested_date':day,'updated_at':now.isoformat(),'matches':picked,'source_rows':n}
    except Exception as e:
        # Never log secrets, response bodies, or untrusted exception messages.
        print('Badminton API unavailable:',type(e).__name__,getattr(e,'code',''))
        return {**old,'source':'Badminton API','status':'stale' if old.get('matches') else 'unavailable',
                'attempted_date':day,'matches':old.get('matches',[])}

def build(root,now,allow_api,key,force_news=False):
    previous=read(root/'fred.json',{})
    cal=read(root/'calendar.json',{'events':[]})
    chess=read(root/'chess.json',{'tournaments':[]})
    events=select_events(cal['events'],now.date())
    news=update_news(previous.get('news',{}),now,force_news)
    badminton=results(previous.get('badminton',{}),now,key,allow_api)
    return {'schema':1,'calendar_updated':cal.get('updated'),
            'events':events,'chess':chess_compact(chess,now.date()),
            'badminton':badminton,'news':news,
            'frs':{'status':'research_validated_runtime_pending_live_data',
                   'rankings':[],'predictions':[],'source':'FRS research; no live rankings published'},
            'tournament_predictions':[]}

def write(path,data):
    # Compact payload to reduce transferred bytes and JSON memory.
    text=json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n'
    if len(text.encode())>64_000: raise ValueError('Fred feed exceeds 64 kB limit')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp'); tmp.write_text(text,encoding='utf-8'); tmp.replace(path)
    print('Feed bytes:',len(text.encode()),'events:',len(data['events']),
          'news:',len(data['news']['items']),'matches:',len(data['badminton']['matches']))

def self_test():
    sample={'data':[{'id':'m1','discipline':'MD','status':'finished','tournament':{'name':'Open'},
            'side1':{'players':[{'name':'A'},{'name':'B'}]},'side2':{'players':['C','D']},'games':[[21,18],[21,15]]},
            {'id':'m2','discipline':'MS','status':'finished','tournament':'Open','side1':{'name':'E'},'side2':{'name':'F'},'games':[[21,1],[21,2]]}]}
    rows,n,missing=parse_matches(sample,'2026-12-17')
    assert n==2 and missing==0 and rows[0]['discipline']=='MS' and rows[1]['p1']=='A / B'
    assert results({},datetime.now(timezone.utc),'NEVER_EXPOSE',False)['matches']==[]
    day=date(2026,12,18)
    e=[{'sport':'chess','name':'Tata Steel Masters '+str(i),'id':str(i),'priority':1,'start':'2026-12-19','end':'2026-12-20'} for i in range(10)]
    assert len(select_events(e,day))==3
    try: parse_matches({'data':[],'meta':{'date':'2024-01-01'}},'2026-12-17')
    except ValueError: pass
    else: raise AssertionError('wrong API result date accepted')
    print('Fred feed self-tests passed.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--self-test',action='store_true'); p.add_argument('--output',type=Path); p.add_argument('--preview-api',action='store_true'); p.add_argument('--publish',action='store_true'); p.add_argument('--force-news',action='store_true'); a=p.parse_args()
    if a.self_test: self_test()
    else:
        if not a.output: p.error('--output required')
        if a.publish and a.preview_api: p.error('preview-only API data must not be published')
        allowed=(a.preview_api or (a.publish and os.getenv('FRED_ALLOW_API_REPUBLICATION','').lower()=='true'))
        data=build(ROOT,datetime.now(timezone.utc),allowed,os.getenv('BADMINTON_API_KEY',''),a.force_news)
        if a.preview_api and os.getenv('FRED_ALLOW_API_REPUBLICATION','').lower()!='true':
            section=data['badminton']
            section['preview_match_count']=len(section['matches'])
            section['matches']=[]
            section['preview_only']=True
        write(a.output,data)
