"""Bounded public discovery. Group membership is a pointer, never a result."""
from collections import Counter
from datetime import datetime, timezone, timedelta
from http.client import HTTPException
from zoneinfo import ZoneInfo
import re
from feed_checks import require, label
import standings as pro

FAULT=(TypeError,KeyError,ValueError,OverflowError,AttributeError,OSError,HTTPException,RecursionError)
STOP={'canceled','cancelled','postponed','suspended','withdrawn','revoked'}
KNOWN=STOP|{'scheduled','confirmed','active','finished','rescheduled','ongoing','started','live','completed'}

def groups(doc):
    past=doc.get('past',[])
    if isinstance(past,dict):past=past.get('currentPageResults')
    arrays=[doc['active'],doc.get('upcoming',[]),past]
    require(all(isinstance(x,list) for x in arrays) and 0<sum(map(len,arrays))<=600,'listing bounds')
    return arrays

def civil_dates(t):
    stamps=t['dates']
    require(isinstance(stamps,list) and 1<=len(stamps)<=64 and
            all(type(x) is int and 0<x<4102444800000 for x in stamps),'bad timestamps')
    zone=t.get('info',{}).get('timeZone')
    require(zone is None or isinstance(zone,str) and re.fullmatch(r'[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+){0,2}',zone),
            'time zone')
    tz=ZoneInfo(zone) if zone else timezone.utc
    days=[datetime.fromtimestamp(x/1000,tz).date() for x in stamps]
    require(min(days).year>=2024 and (max(days)-min(days)).days<=400,'event interval')
    return min(days),max(days)

def detail(doc,bid,now):
    t=doc['tour']
    require(t['id']==bid,'detail ID')
    civil_dates(t)
    rounds=doc.get('rounds',[])
    require(isinstance(rounds,list) and len(rounds)<=300,'rounds')
    row={'tour':t}
    # A broadcast preview can point at the NEXT round. Record only a finished
    # round with dated evidence. Do not equate its end with final standings.
    finished=[r for r in rounds if r.get('finished') is True and type(r.get('finishedAt')) is int
              and min(t['dates'])<=r['finishedAt']<=now.timestamp()*1000]
    if finished:
        r=max(finished,key=lambda x:x['finishedAt'])
        if re.fullmatch(r'Round [1-9][0-9]{0,2}',r.get('name','')):
            row['round']={'name':r['name']+' complete'}
    return row

def collect(source,listing,now,extra_page,report):
    active,up,past=groups(listing)
    stats=Counter()
    blocked=set()
    rows={}
    serious=[]
    def note(kind,entry):
        # About eighty public broadcasts are listed. Only trouble with a followed
        # event that is on now, or could be, means the chess check has failed.
        stats[kind]+=1
        t=entry.get('tour') if isinstance(entry,dict) else None
        name=t.get('name') if isinstance(t,dict) else None
        if not isinstance(name,str) or not pro.priority(pro.display_name(name)):return
        try:
            start,end=civil_dates(t)
            if start>now.date() or end<now.date()-timedelta(days=1):return
        except FAULT:pass
        serious.append(kind)
    def admit(entry,group):
        bid=None
        try:
            t=entry['tour']
            require(isinstance(t['id'],str) and pro.BID.fullmatch(t['id']),'ID')
            bid=t['id']
            raw=label(t['name'],180)
            require(t['name']==raw and isinstance(t.get('info',{}),dict) and
                    type(t.get('teamTable',False)) is bool,'bad tour')
            state=str(t.get('status','scheduled')).casefold().strip()
            require(state in KNOWN,'unknown state')
            start,end=civil_dates(t)
            old=rows.get(bid)
            if old:
                v=old[1]['tour']
                require((raw,t['dates'],state,t.get('teamTable'),t.get('info',{}))==
                        (v['name'],v['dates'],str(v.get('status','scheduled')).casefold().strip(),
                         v.get('teamTable'),v.get('info',{})),'duplicate identity')
                return
            rows[bid]=(group,{'tour':t})
        except FAULT:
            if bid:blocked.add(bid)
            note('invalid_or_conflicting',entry)
    for group,entries in zip(('active','upcoming','past'),(active,up,past)):
        for entry in entries:admit(entry,group)
    meta=listing.get('past')
    page2=False
    if (extra_page and isinstance(meta,dict) and meta.get('nextPage')==2 and
            hasattr(source,'second_page')):
        try:
            second=source.second_page()['past']
            more=second['currentPageResults']
            require(second['currentPage']==2 and isinstance(more,list) and 0<len(more)<=100,'past page')
            for entry in more:admit(entry,'past')
            stats['past_page_2']=len(more)
            page2=True
        except FAULT:
            stats['page_unavailable']+=1
            serious.append('page_unavailable')
    require(set(rows)-blocked,'no valid tours')
    # One representative per group, at most five detail requests. Give split
    # groups first choice so an unsplit sibling cannot disappear behind them.
    def key(bid):
        t=rows[bid][1]['tour']
        return (not pro.board_subset(t['name']),pro.priority(pro.display_name(t['name'])),bid)
    wanted=[]
    for bid,(group,row) in rows.items():
        t=row['tour']
        if bid in blocked or group=='past' or t.get('teamTable'):continue
        if civil_dates(t)[0]>now.date()+timedelta(days=14):continue
        raw=t['name']
        if (pro.priority(pro.display_name(raw)) and
                str(t.get('status','')).casefold() not in STOP and
                (pro.board_subset(raw) or '|' in raw or pro.eligible(raw,pro.display_name(raw)))):
            wanted.append(bid)
    known=set()
    left=5 if hasattr(source,'tour') else 0
    for bid in sorted(wanted,key=key):
        if not left:break
        if bid in known:continue
        left-=1
        try:
            doc=source.tour(bid)
            first=detail(doc,bid,now)
            prev=rows[bid][1]['tour']
            if (any(prev[k]!=first['tour'][k] for k in ('name','dates')) or
                    any(prev.get(k)!=first['tour'].get(k) for k in ('status','teamTable')) or
                    any(prev.get('info',{}).get(k)!=first['tour'].get('info',{}).get(k)
                        for k in ('format','location','timeZone'))):
                blocked.add(bid)
                note('invalid_or_conflicting',rows[bid][1])
                continue
            rows[bid]=(rows[bid][0],first)
            g=doc.get('group')
            if not g:continue
            children=g['tours']
            require(isinstance(children,list) and 1<=len(children)<=80 and
                    pro.BID.fullmatch(g['id']) and label(g['name'],180)==g['name'],'group')
            ids={r['id'] for r in children}
            require(bid in ids and len(ids)==len(children) and
                    all(pro.BID.fullmatch(k) for k in ids),'members')
            # Some knockout broadcasts use a space instead of the first bar.
            # Accept only an exact group + THIS member's full, verified title.
            # The parent is still only a pointer. Check every sibling separately.
            if not prev['name'].startswith(g['name']+' | '):
                member=next(r for r in children if r['id']==bid)
                require(prev['name']==g['name']+' '+label(member['name'],110),'group')
            known.update(ids)
            for child in children:
                k=child['id']
                if k in rows or k in blocked:continue
                raw=g['name']+' | '+label(child['name'],110)
                if pro.board_subset(raw):
                    stats['split_sibling']+=1
                    continue
                if not pro.eligible(raw,pro.display_name(raw)):continue
                if not left:
                    note('section_limit',rows[bid][1])
                    continue
                left-=1
                try:
                    other=source.tour(k)
                    e=detail(other,k,now)
                    require(other['group']['id']==g['id'] and e['tour']['name']==raw,'wrong section')
                    admit(e,'active')
                    if k in rows:
                        rows[k]=('active',e)
                        stats['verified_sibling']+=1
                except FAULT:
                    blocked.add(k)
                    note('section_unavailable',rows[bid][1])
        except FAULT:
            note('detail_unavailable',rows[bid][1])
    out={'active':[],'upcoming':[],'past':[]}
    for bid,(group,row) in rows.items():
        if bid in blocked:continue
        t=row['tour']
        raw=t['name']
        name=pro.display_name(raw)
        out[group].append(row)
        if not pro.priority(name):why='outside_selection'
        elif pro.board_subset(raw):why='board_subset'
        elif not pro.eligible(raw,name) or not pro.format_supported(t):why='unsupported'
        elif str(t.get('status','')).casefold() in STOP:why='withdrawn'
        elif min(t['dates'])>now.timestamp()*1000:why='future'
        elif civil_dates(t)[1]<now.date()-timedelta(days=21):why='old'
        else:why='in_window'
        stats[why]+=1
    require(any(out.values()),'no unambiguous broadcasts')
    report('Chess discovery counts',dict(sorted(stats.items())))
    out['blocked']=blocked
    out['partial']=bool(serious)
    out['page_one_only']=isinstance(meta,dict) and bool(meta.get('nextPage')) and not page2
    return out
