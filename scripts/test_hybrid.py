import unittest, math
from hybrid_frs import hybrid_update, forecast, run

class Tests(unittest.TestCase):
    def test_symmetry(self):
        a=(1600,10000); b=(1400,20000)
        self.assertAlmostEqual(forecast(a,b)+forecast(b,a),1)
    def test_win(self):
        m,v=hybrid_update(1500,10000,[(1500,10000,1,None)],.5,1600)
        self.assertGreater(m,1500); self.assertLess(v,10000)
    def test_margin(self):
        a=hybrid_update(1500,10000,[(1500,10000,1,.7)],.5,1600)
        b=hybrid_update(1500,10000,[(1500,10000,1,.51)],.5,1600)
        self.assertGreater(a[0],b[0])
    def test_missing(self):
        self.assertEqual(hybrid_update(1500,10000,[(1500,10000,1,None)],.5,1600),hybrid_update(1500,10000,[(1500,10000,1,None)],0,1600))
    def test_order(self):
        obs=[(1400,5000,1,.6),(1600,20000,0,.4)]
        self.assertEqual(hybrid_update(1500,10000,obs,.5,1600),hybrid_update(1500,10000,obs[::-1],.5,1600))
    def test_shared_cutoff(self):
        days=[(f'2018-01-{i:02d}',[('a','b',1,.6)]) for i in range(1,7)]+[('2020-01-01',[('a','b',0,.4)]),('2024-01-01',[('a','b',1,.6)])]
        for kind,p in [('elo',(32,0,1600)),('margin',(64,.5,1600)),('glicko',(.5,)),('hybrid',(7,.5,1600))]:
            a=run(days,kind,p); b=run(days,kind,p,stop='2024-01-01')
            self.assertEqual(a['metrics']['2019-2023'],b['metrics']['2019-2023']); self.assertEqual(a['metrics']['2024+']['matches'],1)

if __name__=='__main__': unittest.main()
