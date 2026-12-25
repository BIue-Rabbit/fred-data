"""Checks the invented demo pack made by the analyst-pack experiment. usage: check_analyst_demo.py FILE"""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'research/chess'))
from chess_analyst_pack import validate

line=Path(sys.argv[1]).read_text()
assert line.startswith('ANALYST ') and line.endswith('\n')
pack=validate(json.loads(line[8:]))
assert pack['demo'] and len(pack['games'])==2
assert {g['side'] for g in pack['games']}=={'black','white'}
assert {g['result'] for g in pack['games']}=={'Win','Loss'}
assert all(g['trace'] for g in pack['games'])
black=next(g for g in pack['games'] if g['side']=='black')
assert black['h']['type']=='mate1',black['h']
assert black['h']['alt']=='d8h4' and black['h']['played']=='d8e7'
assert any(c['t']=='Performance' and c['m']=='rapid' for c in pack['cards'])
assert any(c['t']=='Engine review' for c in pack['cards'])
print('Demo pack is right for both colours. Invented games only.')
