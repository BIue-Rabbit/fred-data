"""The daily check stays quiet about short outages and speaks plainly about long ones."""
import json
import tempfile
import unittest
from pathlib import Path
from world import utc
import season
import check_health as c


class Health(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home=season.parent_copy(Path(folder.name)/'files')

    def change(self,**kw):
        f=self.home/'sports_health.json'
        d=json.loads(f.read_text())
        for key,value in kw.items():
            if key in d['checks']:d['checks'][key].update(value)
            else:d[key]=value
        f.write_text(json.dumps(d))

    def test_the_december_fault_is_reported(self):
        found=c.problems(self.home,utc('2026-12-25T10:00'))
        self.assertEqual(len(found),2)
        self.assertIn('Badminton results: no good update since 21 December at 09:46 UTC',found[0])
        self.assertIn('15 December',found[1])

    def test_quiet_when_healthy(self):
        ok=dict(attempt='2026-12-25T09:00:00+00:00',success='2026-12-25T09:00:00+00:00')
        self.change(badminton=ok,chess=ok,rankings=ok,issues=[])
        self.assertEqual(c.problems(self.home,utc('2026-12-25T10:00')),[])
        self.assertEqual(c.problems(self.home,utc('2026-12-26T20:00')),[])

    def test_stopped_jobs_disputes_and_damage(self):
        self.assertIn('stopped running',c.problems(self.home,utc('2026-12-29T10:00'))[0])
        self.change(issues=['badminton','calendar-conflict','chess','rankings'])
        self.assertIn('Calendar',c.problems(self.home,utc('2026-12-25T10:00'))[-1])
        (self.home/'fred.json').write_text('{}')
        self.assertIn('not valid',c.problems(self.home,utc('2026-12-25T10:00'))[0])


if __name__=='__main__':unittest.main()
