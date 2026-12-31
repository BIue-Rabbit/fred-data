"""Regression for two group naming conventions, using only synthetic tours."""
import unittest
from datetime import datetime, timezone
from pathlib import Path
import sys
base=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(base/'scripts/fred_public'),str(base/'scripts')]
import discovery
class Naming(unittest.TestCase):
    now=datetime(2026,12,30,14,tzinfo=timezone.utc)
    title='FIDE World Rapid & Blitz Championships 2026'
    def setUp(self):
        self.members=[dict(id='aaaa0001',name='Blitz | Stage 2 | Open'),
                      dict(id='bbbb0002',name='Blitz | Stage 1 | Women'),
                      dict(id='cccc0003',name='Blitz | Stage 1 | Open | Boards 1-30')]
        self.group=dict(id='gggg0000',name=self.title,tours=self.members)
        self.sep=' '
        self.other='gggg0000'
        self.calls=[]
    def tour(self,bid):
        self.calls.append(bid)
        first=bid=='aaaa0001'
        title=self.title+(self.sep+'Blitz | Stage 2 | Open' if first else ' | Blitz | Stage 1 | Women')
        t=dict(id=bid,name=title,dates=[int(self.now.timestamp()*1000)],
               info={'format':'Knockout' if first else 'Swiss'})
        return dict(tour=t,group=self.group if first else dict(self.group,id=self.other))
    def discover(self):
        initial=self.tour('aaaa0001')
        self.calls.clear()
        return discovery.collect(self,{'active':[initial]},self.now,False,lambda *a:None)
    def test_space(self):
        out=self.discover()
        self.assertFalse(out['partial'])
        self.assertEqual(self.calls,['aaaa0001','bbbb0002'])
        self.assertFalse(discovery.pro.format_supported(out['active'][0]['tour']))
    def test_bar(self):
        self.sep=' | '
        self.test_space()
    def test_wrong_suffix(self):
        self.members[0]['name']='Blitz | Stage 2 | Women'
        self.assertTrue(self.discover()['partial'])
        self.assertEqual(self.calls,['aaaa0001'])
    def test_wrong_sibling(self):
        self.other='zzzz9999'
        out=self.discover()
        self.assertTrue(out['partial'])
        self.assertIn('bbbb0002',out['blocked'])
    def test_duplicate(self):
        self.members.append(self.members[0])
        self.assertTrue(self.discover()['partial'])
        self.assertEqual(self.calls,['aaaa0001'])
    def test_not_a_prefix_match(self):
        self.sep=' extra '
        self.assertTrue(self.discover()['partial'])
        self.assertEqual(self.calls,['aaaa0001'])
if __name__=='__main__':unittest.main()
