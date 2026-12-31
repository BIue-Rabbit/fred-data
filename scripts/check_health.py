"""Check the published feed offline. Report persistent gaps and invalid snapshots."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/fred_public'), str(ROOT / 'scripts')]

import boundary
import integrity
from feed_checks import day, instant

PATIENCE = timedelta(hours=48)
NAMES = {'badminton': 'Badminton results', 'chess': 'Chess'}


def when(t):
    return f'{t.day} {t:%B at %H:%M} UTC'


def problems(folder, now):
    try:
        data = boundary.load_stage(folder)
        integrity.verify_set(data, now, parent=True)
    except Exception as error:
        return [f'The published files are not valid ({type(error).__name__}). Fred keeps his last good copy.']

    health = data['sports_health']
    checks = health['checks']
    found = []
    last_attempt = max((instant(c['attempt']) for c in checks.values()), default=None)
    if last_attempt is None or now - last_attempt > PATIENCE:
        found.append('The automatic jobs have stopped running or have not published a recent check. See Actions for the last run.')

    for key, name in NAMES.items():
        success = checks.get(key, {}).get('success')
        if not success:
            found.append(f'{name}: never updated.')
        elif now - instant(success) > PATIENCE:
            found.append(f'{name}: no good update since {when(instant(success))}. The older results are still shown with their date.')

    # Rankings are weekly. Allow two days for a late issue.
    issue = day(health['ranking_issue'])
    if 'rankings' in health['issues'] and (now.date() - issue).days >= 9:
        found.append(f'Badminton rankings: the newest list is from {issue.day} {issue:%B}. Newer ones are missing or the page cannot be read.')
    if 'calendar-conflict' in health['issues']:
        found.append('Calendar: the badminton site disagrees with a date or cancellation in manual_events.json. Check that event.')
    return found


if __name__ == '__main__':
    found = problems(ROOT, datetime.now(timezone.utc))
    for line in found:
        print('::error::' + line)
    if not found:
        print('The published files passed the integrity and freshness checks.')
    sys.exit(bool(found))
