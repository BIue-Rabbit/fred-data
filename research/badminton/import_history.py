"""Historical FRS research import. No raw data or ratings committed by this script."""
import argparse
import csv
import hashlib
import json
import unicodedata
from datetime import date
from pathlib import Path
from frs import rate, DISCIPLINES


def name_id(name):
    name = ' '.join(unicodedata.normalize('NFKC', name).casefold().split())
    if not name:
        raise ValueError('empty player name')
    return 'historical-name:' + name


def normalize(row):
    d = row['discipline'].strip().upper()
    if d not in DISCIPLINES:
        raise ValueError('unknown discipline')
    day = date.fromisoformat(row['date'].strip()).isoformat()
    sides = [sorted(name_id(n) for n in row[k].split('/')) for k in ('team1', 'team2')]
    size = 1 if d in ('MS','WS') else 2
    if any(len(s)!=size or len(set(s))!=size for s in sides) or set(sides[0]) & set(sides[1]):
        raise ValueError('invalid sides')
    w = {'1':0,'2':1}[row['winner'].strip()]
    a,b = sorted(sides)
    identity = [day,d,row['tournament'].strip().casefold(),row['round'].strip().casefold(),a,b]
    mid = hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()
    return {'id':mid,'date':day,'discipline':d,'a':a,'b':b,'winner':'a' if sides[w]==a else 'b'}


def load(path):
    rows = {}; rejected=0; duplicates=0
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'date','discipline','tournament','round','team1','team2','winner'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Unexpected CSV columns: '+str(reader.fieldnames))
        for row in reader:
            try:
                m=normalize(row)
            except (ValueError, KeyError, TypeError, AttributeError):
                rejected+=1; continue
            if m['id'] in rows:
                if rows[m['id']] != m:
                    raise ValueError('Conflicting match identity: '+m['id'])
                duplicates+=1
            rows[m['id']]=m
    if not rows or rejected:
        raise ValueError(f'Import requires review: {len(rows)} accepted, {rejected} rejected')
    print('Accepted:',len(rows),'Duplicate rows:',duplicates,'Rejected:',rejected)
    return list(rows.values())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path); args=p.parse_args()
    matches=load(args.csv)
    result=rate(matches)
    print('Date range:',min(m['date'] for m in matches),'to',result['through'])
    for d,entry in result['disciplines'].items():
        print(d, 'matches:',sum(m['discipline']==d for m in matches),'entities:',len(entry['rankings']),'evaluation:',json.dumps(entry['evaluation']))
    print('Research run only; no rankings published.')

if __name__=='__main__': main()
