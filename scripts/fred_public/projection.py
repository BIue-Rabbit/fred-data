"""Public projection only. No private input or model loader."""
from feed_checks import day, label, link, require, size, wire, instant
from standings import priority
from datetime import timedelta
from hashlib import sha256
from events import selected
def chess_compact(data,today):
    rows=[]
    for t in data['tournaments']:
        if 'standings' not in t:
            # run.valid_tables validates the exact three-field hold shape.
            rows.append(dict(t))
            continue
        if len(rows)>=3:continue
        label(t['name'],90); label(t['id'],120); link(t['source_url'])
        require(day(t['start'])<=today and day(t['start'])<=day(t['end']) and priority(t['name'])
                and t['standings'] and t['status'] in ('stale','available','final'),'invalid tournament')
        r={k:t[k] for k in ('id','name','start','end','status','fetched_at','source_url','standings_available','priority','round') if k in t}
        # .31 rejects a five-to-six row change at an identical observation time.
        r['standings']=[{k:p[k] for k in ('name','rank','score','played')} for p in t['standings'][:6]]
        rows.append(r)
    return rows


HOLD={'status':'research_validated_runtime_pending_live_data','rankings':[],'predictions':[],
      'source':'FRS research; no live rankings published'}
CREDIT={'source':'Badmintok','url':'https://badmintok.my/about',
        'licence':'https://creativecommons.org/licenses/by/4.0/',
        'changes':'Selected rows, ASCII labels, reordered fields, score columns and original summaries.'}


def bulletins(previous,ranks,recent,today):
    """Brief factual reports from the same observation. No publisher excerpts or speculation."""
    records={}
    def add(key,stamp,title,source,url,detail):
        if not 0<=(today-day(stamp)).days<=30:return
        rid=sha256(wire([key,stamp])).hexdigest()[:20]
        # .25 uses 'published' for its one display date. Never represent
        # our poll as the publication time of an upstream article.
        basis='ranking_issue' if isinstance(key,str) else 'event_date'
        records[rid]=dict(id=rid,title=label(title,190),published=stamp,date_precision='date',
                          date_basis=basis,source_published=None,
                          source=label(('Rank date / ' if basis=='ranking_issue' else 'Final date / ')+source[:32],45),url=link(url),review_candidate=False,
                          excerpt=label(detail,210),kind='results_digest')
    for d in ('MS','WS'):
        group=ranks['lists'][d]
        x=group['rows'][0]
        move='unchanged' if not x['move'] else ('up '+str(x['move']) if x['move']>0 else 'down '+str(-x['move']))
        url=group['sources'][0]
        add('rank-'+d,ranks['date'],d+' world No. 1  '+x['name'],
            'Badmintok' if url.startswith('https://badmintok.my/') else 'Reported BWF ranking',
            url,f"{x['country']}  {x['points']:,} points, {move} from the previous ranking.")
    doubles=('MD','WD','XD')
    sources={ranks['lists'][d]['sources'][0] for d in doubles}
    if len(sources)==1 and sources=={'https://badmintok.my/rankings'}:
        text='   '.join(d+'  '+ranks['lists'][d]['rows'][0]['name'] for d in doubles)
        if len(text.encode())<=210:
            add('rank-pairs',ranks['date'],'Doubles world No. 1 pairs','Badmintok',sources.pop(),text)
    for m in recent['matches']:
        a,b=[list(map(int,m[k].split())) for k in ('s1','s2')]
        if sum(x>y for x,y in zip(a,b))==2:
            winner,other=m['p1'],m['p2']
        else:
            winner,other=m['p2'],m['p1']
            a,b=b,a
        score='  '.join(f'{x}-{y}' for x,y in zip(a,b))
        add([m['tournament'],m['discipline']],m['date'],m['discipline']+' final  '+winner+' won',
            m['source'],m['source_url'],m['tournament']+' / '+score+' vs '+other if
            len((m['tournament']+score+other).encode())<=198 else score+' vs '+other)
    # Keep historical attributed headlines in spare slots. Never copy free text into a new excerpt.
    has_current=bool(records)
    for r in previous['items']:
        if r.get('kind')=='results_digest' and has_current: continue

        row={k:r[k] for k in ('id','title','published','date_precision','source','url','kind','excerpt','review_candidate','date_basis','source_published') if k in r}
        try:
            if has_current and (today-day(row['published'][:10])).days>30:continue
            label(row['id'],120)
            label(row['title'],190);link(row['url']);label(row['source'],45)
            require(day(row['published'][:10])<=today,'future headline')
            if not row.get('excerpt'):row.pop('excerpt',None)
            elif len(row['excerpt'].encode())>210:row.pop('excerpt')
        except (TypeError,AttributeError,KeyError,ValueError):continue
        records.setdefault(row['id'],row)
    items=sorted(records.values(),key=lambda x:(x.get('kind')=='results_digest',x['published'],x['id']),reverse=True)[:8]
    fresh=any(r.get('kind')=='results_digest' and (today-day(r['published'][:10])).days<=10 for r in items)
    return dict(items=items,status='available' if fresh else 'stale' if items else 'unavailable',
                prediction_adjustments_enabled=False)


def tables(data):
    all_rows=data['tournaments']
    current=[r for r in all_rows if r['status']!='stale']
    # Preserve the held cohort off the three visible slots. If an active
    # table failed and only a dated final remains, preserve the warm cache.
    if any(t['status']=='stale' for t in all_rows) and not any(t['status']=='available' for t in current):
        current=all_rows
    return {'version':1,'tournaments':current,'retained':[t for t in all_rows if t not in current]}


def build(previous,cal,chess,ranks,recent,now,schedule):
    today=now.date()
    return size({'schema':1,'calendar_updated':cal['updated'],'calendar_revision':cal['calendar_revision'],
        'events':selected(cal['events'],today,schedule),'chess':chess_compact(chess,today),
        'badminton':{'status':'not_published','matches':[],'source':'See badminton_recent.json'},
        'news':bulletins(previous['news'],ranks,recent,today),'credits':[CREDIT],
        'frs':HOLD,'tournament_predictions':[]},63999)
