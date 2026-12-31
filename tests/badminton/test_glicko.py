import unittest
from glicko_frs import C, DEFAULT, compare, predict, update


class Tests(unittest.TestCase):
    def test_reference(self):
        a=(0,200/C,.06)
        opponents=[((-100/C,30/C,.06),1),((50/C,100/C,.06),0),((200/C,300/C,.06),0)]
        r,rd,s=update(a,opponents)
        self.assertAlmostEqual(1500+C*r,1464.06,delta=.03)
        self.assertAlmostEqual(C*rd,151.52,delta=.03)
        self.assertAlmostEqual(s,.05999,delta=.00002)
    def test_symmetry(self):
        a=(1,.4,.06); b=(-1,1,.06)
        self.assertAlmostEqual(predict(a,b)+predict(b,a),1)
    def test_inactive(self):
        r,rd,s=update(DEFAULT,[]); self.assertEqual(r,0); self.assertGreater(rd,DEFAULT[1])
    def test_win(self): self.assertGreater(update(DEFAULT,[(DEFAULT,1)])[0],0)
    def test_order(self):
        games=[(DEFAULT,1),((1,.5,.06),0)]
        self.assertEqual(update(DEFAULT,games),update(DEFAULT,list(reversed(games))))
    def test_comparison(self):
        a=('a',); b=('b',)
        days=[('2018-12-01',[(a,b,1)]*5),('2019-01-01',[(a,b,0),(a,b,1)])]
        m=compare(days,32)['2019']; self.assertEqual(m['glicko2']['matches'],2); self.assertEqual(m['weekly_elo']['matches'],2)
        # Both outcomes in same rating period must use identical forecasts.
        self.assertGreaterEqual(m['glicko2']['brier'],.25)
if __name__=='__main__': unittest.main()
