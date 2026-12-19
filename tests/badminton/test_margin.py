import unittest
from margin_frs import share,prob,evaluate
class Tests(unittest.TestCase):
    def test_complete(self): self.assertAlmostEqual(share('21-7 21-9',1),42/58)
    def test_reverse(self): self.assertAlmostEqual(share('7-21 9-21',2),16/58)
    def test_incomplete(self): self.assertIsNone(share('21-7 4-2',1))
    def test_wrong_winner(self): self.assertIsNone(share('21-7 21-9',2))
    def test_deuce(self): self.assertIsNotNone(share('22-20 19-21 30-29',1))
    def test_invalid(self): self.assertIsNone(share('21-20 21-9',1))
    def test_probability(self): self.assertAlmostEqual(prob(200,800)+prob(-200,800),1)
    def test_no_leak(self):
        a,b=('a',),('b',); days=[('2018-01-01',[(a,b,1,.6)]*5),('2019-01-01',[(a,b,1,.6)]),('2024-01-01',[(a,b,0,.4)])]
        self.assertEqual(evaluate(days,32,.5,800,end='2024-01-01')['2019-2023'],evaluate(days[:-1],32,.5,800)['2019-2023'])
if __name__=='__main__': unittest.main()
