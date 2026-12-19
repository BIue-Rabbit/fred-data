import unittest
from frs import rate

def match(mid='1', day='2026-01-01', discipline='MS', a=None,b=None,winner='a'):
    return dict(id=mid,date=day,discipline=discipline,a=a or ['A'],b=b or ['B'],winner=winner)
class Tests(unittest.TestCase):
    def test_equal(self):
        r=rate([match()])['disciplines']['MS']['rankings']; self.assertEqual([x['rating'] for x in r],[1516,1484])
    def test_duplicate(self): self.assertEqual(rate([match()]),rate([match(),match()]))
    def test_conflict(self):
        with self.assertRaises(ValueError): rate([match(),match(winner='b')])
    def test_order(self):
        a=match(); b=match('2',a=['A'],b=['C']); self.assertEqual(rate([a,b]),rate([b,a]))
    def test_doubles(self):
        a=match(discipline='XD',a=['A','B'],b=['C','D']); b=match(discipline='XD',a=['B','A'],b=['D','C']); self.assertEqual(rate([a]),rate([a,b]))
    def test_no_future_leak(self):
        rows=[match(str(i),f'2026-01-{i+1:02d}') for i in range(6)]; e=rate(rows)['disciplines']['MS']['evaluation']; self.assertEqual(e['matches'],1); self.assertLess(e['brier'],.25)
    def test_invalid(self):
        with self.assertRaises(ValueError): rate([match(a=['A'],b=['A'])])
    def test_swapped_sides(self): self.assertEqual(rate([match()]),rate([match(a=['B'],b=['A'],winner='b')]))
if __name__=='__main__': unittest.main()
