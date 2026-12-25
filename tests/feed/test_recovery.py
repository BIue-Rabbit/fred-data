"""The collector must look after itself: separate sources, quick retries, no flag that needs a person."""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from world import ROOT, NEW_ROBOTS, Clock, client, finals, transport, utc
import badmintok as bm
import run
import season

START=utc('2026-12-25T10:00')
END=utc('2027-02-09T00:00')


class Base(unittest.TestCase):
    def setUp(self):
        p=patch.object(transport,'time',Clock())
        p.start()
        self.addCleanup(p.stop)
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        self.parent=season.parent_copy(self.folder/'parent')

    def check(self,when,role,trouble=lambda *a:None,parent=None):
        site=season.Site(trouble)
        site.now=utc(when)
        self.web=client(site)
        return run.cycle(parent or self.parent,site.now,self.web,role=role)

    def keep(self,data,when,name):
        out=self.folder/name
        run.stage(self.parent,out,data,now=utc(when))
        (out/'manual_events.json').write_bytes((self.parent/'manual_events.json').read_bytes())
        return out


class Separate(Base):
    def test_badminton_trouble_leaves_chess_alone(self):
        before=season.snapshot(self.parent)
        for fault in (503,429,'<html>','User-agent: *\nDisallow: /'):
            d=self.check('2026-12-27T12:00','badminton',lambda now,url:fault if 'badmintok' in url else None)
            health=d['sports_health']
            self.assertTrue({'badminton','rankings'}<=set(health['issues']))
            for key in ('badminton','rankings'):
                self.assertEqual(health['checks'][key]['success'],before['sports_health']['checks'][key]['success'])
            self.assertEqual(health['checks']['chess'],before['sports_health']['checks']['chess'])
            for key in ('chess','badminton_recent','badminton_rankings'):self.assertEqual(d[key],before[key])

    def test_chess_trouble_leaves_badminton_alone(self):
        good=self.keep(self.check('2026-12-27T12:00','badminton'),'2026-12-27T12:00','good')
        d=self.check('2026-12-27T12:30','chess',lambda now,url:500 if 'lichess' in url else None,good)
        self.assertEqual(d['sports_health']['issues'],['chess'])
        self.assertEqual(d['badminton_recent'],season.snapshot(good)['badminton_recent'])
        table=next(t for t in d['chess']['tournaments'] if t.get('broadcast_id'))
        self.assertEqual((table['status'],table['fetched_at']),('stale','2026-12-24T16:24:32+00:00'))

    def test_rankings_and_results_are_separate(self):
        d=self.check('2026-12-27T12:00','badminton',lambda now,url:'<main>odd' if url.endswith('/rankings') else None)
        self.assertIn('rankings',d['sports_health']['issues'])
        self.assertNotIn('badminton',d['sports_health']['issues'])

    def test_strange_amateur_event_or_quiet_day_is_not_a_chess_fault(self):
        d=self.check('2027-01-09T12:00','chess')
        self.assertNotIn('chess',d['sports_health']['issues'])


class Retries(Base):
    def test_a_failure_is_tried_again_within_the_hour(self):
        bad=self.keep(self.check('2026-12-27T12:00','badminton'),'2026-12-27T12:00','a')
        self.parent=bad
        bad=self.keep(self.check('2026-12-27T22:30','badminton',lambda now,url:503,bad),'2026-12-27T22:30','b')
        self.check('2026-12-27T23:00','badminton',parent=bad)
        self.assertFalse([u for u in self.web.open.calls if '/tournaments' in u])
        d=self.check('2026-12-27T23:30','badminton',parent=bad)
        self.assertNotIn('badminton',d['sports_health']['issues'])

    def test_a_long_outage_is_asked_less_often(self):
        self.check('2027-01-09T12:00','badminton',lambda now,url:503)
        out=self.keep(self.check('2027-01-09T12:00','badminton',lambda now,url:503),'2027-01-09T12:00','long')
        for minutes,asked in ((120,False),(180,True)):
            when=(utc('2027-01-09T12:00')+timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M')
            self.check(when,'badminton',parent=out)
            self.assertEqual(bool(self.web.open.calls),asked,minutes)


class Waiting(Base):
    def test_new_year_without_a_season_page(self):
        for when in ('2027-01-01T09:00','2027-01-11T09:00'):
            d=self.check(when,'badminton')
            self.assertNotIn('badminton',d['sports_health']['issues'],when)
        d=self.check('2027-01-20T09:00','badminton',lambda now,url:404 if url.endswith('/2027') else None)
        self.assertNotIn('badminton',d['sports_health']['issues'])
        d=self.check('2027-02-06T09:00','badminton',lambda now,url:404 if url.endswith('/2027') else None)
        self.assertIn('badminton',d['sports_health']['issues'])

    def test_finals_day_and_a_retirement(self):
        d=self.check('2027-01-31T09:00','badminton')
        self.assertNotIn('badminton',d['sports_health']['issues'])
        d=self.check('2027-01-31T19:00','badminton')
        self.assertNotIn('badminton',d['sports_health']['issues'])
        rows={m['discipline']:m for m in d['badminton_recent']['matches']}
        self.assertEqual((rows['WS']['date'],rows['WS']['scoring']),('2027-01-31',15))
        self.assertEqual(rows['MS']['date'],'2026-12-13')

    def test_one_bad_final_is_a_fault_for_a_few_days_only(self):
        def odd(now,url):
            if url.endswith('6001'):return finals('PETRONAS Malaysia Open 2027',date(2027,1,31),odd='revoked')
        for when,fault in (('2027-02-02T09:00',True),('2027-02-05T09:00',False)):
            self.assertEqual('badminton' in self.check(when,'badminton',odd)['sports_health']['issues'],fault,when)

    def test_a_skipped_ranking_week_is_not_a_fault_but_two_are(self):
        seed=season.snapshot(self.parent)['badminton_rankings']
        old=lambda now,url:season.rankings(date(2026,12,15),doc=seed) if url.endswith('/rankings') else None
        for when,fault in (('2026-12-30T09:00',False),('2027-01-02T09:00',True)):
            d=self.check(when,'badminton',old)
            self.assertEqual(d['badminton_rankings'],seed)
            self.assertEqual('rankings' in d['sports_health']['issues'],fault,when)


class Calendar(Base):
    def test_small_differences_keep_our_dates_without_a_flag(self):
        d=self.check('2027-01-13T09:00','badminton')
        self.assertNotIn('calendar-conflict',d['sports_health']['issues'])
        kept=[e for e in d['calendar']['events'] if 'Malaysia Open' in e['name'] and e['start'][:4]=='2027']
        self.assertEqual([(e['id'],e['start']) for e in kept],[('malaysia-open-2027','2027-01-21')])

    def test_a_real_dispute_is_flagged_and_then_clears_itself(self):
        far=lambda now,url:('<main>'+season.tile('/tournaments/2027/malaysia-open-2027-6001','Malaysia Open 2027',
            date(2027,3,20),date(2027,3,28),'Super 1000')+'</main>') if url.endswith('/2027') else None
        bad=self.keep(self.check('2027-01-13T09:00','badminton',far),'2027-01-13T09:00','far')
        self.assertIn('calendar-conflict',season.snapshot(bad)['sports_health']['issues'])
        self.assertNotIn('calendar-conflict',self.check('2027-01-13T20:00','badminton',parent=bad)['sports_health']['issues'])

    def test_chess_event_that_gains_a_day_is_followed(self):
        a=self.keep(self.check('2026-12-26T20:00','chess'),'2026-12-26T20:00','a')
        d=self.check('2026-12-27T20:00','chess',parent=a)
        self.assertEqual(d['sports_health']['issues'].count('calendar-conflict')+d['sports_health']['issues'].count('chess'),0)
        row=next(e for e in d['calendar']['events'] if e.get('broadcast_id')=='ZgU5O7qM')
        self.assertEqual((row['end'],row['status']),('2026-12-29','rescheduled'))
        self.assertEqual(next(t for t in d['chess']['tournaments'] if t.get('broadcast_id')=='ZgU5O7qM')['status'],'available')

    def test_different_sections_are_never_joined(self):
        same=run.pro.same_section
        self.assertTrue(same('Tata Steel Masters 2027','Tata Steel Chess Masters 2027'))
        for other in ('World Rapid Women 2027','World Blitz 2027','World Rapid 2026','World Rapid 2027 | Stage 2','Norway Chess 2027'):
            self.assertFalse(same('World Rapid 2027',other),other)


class Scoring(unittest.TestCase):
    def final(self,score,end):
        event=dict(name='Some Open',start=(end-timedelta(days=5)).isoformat(),end=end.isoformat(),source_url=bm.BASE+'/tournaments/2027/some-open-1234')
        return bm.event_results(finals('Some Open',end,score,only=['MS']),event,end)[0]

    def test_both_systems(self):
        before,after=date(2026,12,13),date(2027,1,10)
        self.assertNotIn('scoring',self.final('21-19 21-19',before))
        self.assertNotIn('scoring',self.final('30-29 19-21 22-20',before))
        for score in ('15-13 15-0','15-8 13-15 16-14','21-20 21-19','21-19 21-19','20-18 9-15 15-13'):
            self.assertEqual(self.final(score,after)['scoring'],15,score)
        self.assertNotIn('scoring',self.final('22-20 21-12',after))
        for score in ('15-14 15-9','22-21 15-9','21-18 15-9','15-9 11-3','14-12 15-9'):
            with self.assertRaises(ValueError,msg=score):self.final(score,after)


class SixWeeks(Base):
    def test_six_weeks_of_trouble(self):
        rows=season.play(self.folder,START,END)
        flagged=lambda r,key:key in r['data']['sports_health']['issues']
        for r in rows:
            self.assertLessEqual(len(r['calls']),15)
            self.assertFalse(flagged(r,'calendar-conflict'))
            if r['when'].date()==date(2027,1,10):  # Fred was banned by name that day.
                self.assertTrue(all(u.endswith('/robots.txt') for u in r['calls'] if 'badmintok' in u))
        # Every long outage ends by itself once the site is back, allowing for sparse GitHub runs.
        for key,back in (('badminton','2026-12-29T14:00'),('badminton','2027-01-07T14:00'),('badminton','2027-01-11T14:00'),
                         ('badminton','2027-01-16T14:00'),('chess','2026-12-28T14:00'),('chess','2027-01-09T14:00'),('chess','2027-01-20T14:00')):
            when=utc(back)
            if key=='chess' and when.day==28:when+=timedelta(hours=6)
            before=[r for r in rows if r['when']<=when][-1]
            self.assertFalse(flagged(before,key),(key,back))
        last=rows[-1]['data']
        self.assertEqual(set(last['sports_health']['final_dates'].values()),{'2027-02-07'})
        self.assertEqual(last['sports_health']['ranking_issue'],'2027-02-02')
        self.assertTrue(all(m['scoring']==15 for m in last['badminton_recent']['matches']))


if __name__=='__main__':unittest.main()
