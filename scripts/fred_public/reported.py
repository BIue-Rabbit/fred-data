"""Dated reported rankings and finals. No provider fetches, no model input."""
import re
from hashlib import sha256
from feed_checks import require, label, link, day, size, wire

DISC=('MS','WS','MD','WD','XD')

def side(text,d,limit):
    text=label(text,limit)
    names=[s.strip().casefold() for s in text.split(' / ')]
    require(len(names)==(1 if d in DISC[:2] else 2) and all(names) and len(set(names))==len(names)
            and all('/' not in n for n in names),'partnership')
    return tuple(sorted(names))

def rankings(doc,today,prior=None):
    require(doc.keys()=={'schema','kind','date','lists'} and type(doc['schema']) is int and doc['schema']==1 and
            doc['kind']=='reported_bwf_world_ranking' and set(doc['lists'])==set(DISC),'ranking envelope')
    require(day(doc['date'])<=today,'future ranking')
    if prior:
        require(doc['date']>prior['date'] or doc==prior,'older or conflicting rankings')
    for d in DISC:
        group=doc['lists'][d]
        require(group.keys()=={'sources','rows'} and isinstance(group['sources'],list) and
                1<=len(group['sources'])<=3 and len(group['rows'])==(10 if d=='MS' else 5),'incomplete rankings')
        for u in group['sources']: require(link(u).isascii(),'ranking URL')
        last=1000000; seen=set()
        for i,r in enumerate(group['rows'],1):
            require(r.keys()=={'rank','points','move','country','name'} and
                    all(type(r[k]) is int for k in ('rank','points','move')) and
                    r['rank']==i and 0<r['points']<=last and -999<=r['move']<=999 and i+r['move']>=1 and
                    re.fullmatch('[A-Z]{3}',r['country']) and r['name'].isascii(),'rank values')
            pair=side(r['name'],d,90)
            require(pair not in seen,'duplicate partnership')
            seen.add(pair); last=r['points']
    return size(doc,6500)

def final(r,today):
    fields='date discipline tournament p1 p2 s1 s2 round source source_url'.split()
    require(set(fields)<=r.keys()<=set(fields+['status','id','scoring']) and
            r.get('status','finished')=='finished' and r['round']=='Final','completed finals only')
    d=r['discipline']
    require(d in DISC and day(r['date'])<=today,'category or day')
    label(r['source'],50); link(r['source_url']); name=label(r['tournament'],100)
    a,b=(side(r[k],d,100) for k in ('p1','p2'))
    require(not set(a).intersection(b),'overlap')
    # Stable across side order, partner order and score corrections.
    identity=[r['date'],d,' '.join(name.casefold().split()),sorted((a,b))]
    mid='final-'+sha256(wire(identity)).hexdigest()[:20]
    require(r.get('id',mid)==mid,'wrong match ID')
    scoring=r.get('scoring',21)
    require(type(scoring) is int and scoring in (15,21),'unsupported rules')
    cap={15:21,21:30}[scoring]
    cols=[]
    for k in ('s1','s2'):
        require(re.fullmatch(r'[0-9]{1,2}(?: +[0-9]{1,2}){1,2}',label(r[k],20)),'score syntax')
        cols.append(list(map(int,r[k].split())))
    wins=[0,0]
    for x,y in zip(*cols,strict=True):
        hi,lo=max(x,y),min(x,y)
        require(2 not in wins and hi>lo and ((hi==scoring and lo<=scoring-2) or
                (scoring<hi<=cap and hi-lo==2) or (hi==cap and lo==cap-1)),'impossible game')
        wins[int(y>x)]+=1
    require(2 in wins,'unfinished')
    return {**r,'id':mid}

def finals(old,changes,today):
    require(type(old['schema']) is int and old['schema']==1 and old['matches'],'missing fallback')
    groups={d:{} for d in DISC}
    for r in old['matches']:
        row=final(r,today)
        groups[row['discipline']][row['id']]=row
    require(all(groups.values()),'fallback must cover five disciplines')
    issues=[]
    # Corrections and competing same-event finals need manual reconciliation.
    for d in DISC:
        try:
            rows=[final(r,today) for r in changes if r['discipline']==d]
            if not rows:continue
            g=groups[d]; prior=max(r['date'] for r in g.values())
            latest=max(r['date'] for r in rows)
            require(latest>=prior and all(r['date']==latest for r in rows),'older or mixed day')
            if latest>prior:
                require(not any(a['tournament'].casefold()==b['tournament'].casefold()
                    for a in rows for b in g.values() if (day(latest)-day(prior)).days<14),
                    'same final on conflicting days')
            chosen={} if latest>prior else dict(g)
            for r in rows:
                for v in chosen.values():
                    if v['tournament'].strip().casefold()==r['tournament'].strip().casefold():
                        def result(q):
                            return {side(q['p'+j],d,100):q['s'+j].split() for j in ('1','2')}
                        require(result(v)==result(r),'conflicting final')
                chosen.setdefault(r['id'],r)
            require(len(chosen)<=(8 if d=='MS' else 4),'category capacity')
            groups[d]=chosen
        except (ValueError,TypeError,KeyError,AttributeError):
            issues.append(d)
    out=[groups[d][k] for d in DISC for k in sorted(groups[d])]
    require(len(out)<=24,'too many finals')
    return size({'schema':1,'matches':out},7000),issues
