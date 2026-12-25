"""Says in plain English whether the published sports files are valid and up to date. Read-only, no network.
Exit code 1 means something needs a look, so the daily job turns red and GitHub can email the owner."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts/fred_public'),str(ROOT/'scripts')]
import boundary
import integrity
from feed_checks import instant, day

PATIENCE=timedelta(hours=48)  # Short outages mend themselves, so stay quiet about them.
NAMES={'badminton':'Badminton results','chess':'Chess'}


def when(t):
    return f'{t.day} {t:%B at %H:%M} UTC'

def problems(folder,now):
    try:
        data=boundary.load_stage(folder)
        integrity.verify_set(data,now,parent=True)
    except Exception as e:
        return [f'The published files are not valid ({type(e).__name__}). Fred keeps his last good copy.']
    health=data['sports_health']
    checks,found=health['checks'],[]
    last=max((instant(c['attempt']) for c in checks.values()),default=None)
    if last is None or now-last>PATIENCE:
        found.append('The automatic jobs have stopped running. Look at the Actions page and switch them back on.')
    for key,name in NAMES.items():
        good=checks.get(key,{}).get('success')
        if not good:found.append(f'{name}: never updated.')
        elif now-instant(good)>PATIENCE:found.append(f'{name}: no good update since {when(instant(good))}. The older results are still shown with their date.')
    issue=day(health['ranking_issue'])
    if 'rankings' in health['issues'] and (now.date()-issue).days>=9:  # A weekly list: one late reading is not news.
        found.append(f'Badminton rankings: the newest list is from {issue.day} {issue:%B}. Newer ones are missing or the page cannot be read.')
    if 'calendar-conflict' in health['issues']:
        found.append('Calendar: the badminton site disagrees with a date or cancellation in manual_events.json. Check that event.')
    return found


if __name__=='__main__':
    found=problems(ROOT,datetime.now(timezone.utc))
    for line in found:print('::error::'+line)
    if not found:print('All good. The published files are valid and every source has updated in the last two days.')
    sys.exit(bool(found))
