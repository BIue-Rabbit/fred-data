import unittest, math
from functools import lru_cache
from scoring_frs import (RULES_21,RULES_15,game_terms,legal_game,parse_score,
                         match_exact,lookup,marginal,score_update,replay,logistic,
                         WEIGHTS,NODES)


class Tests(unittest.TestCase):
    def test_scoring(self):
        for rules in (RULES_21,RULES_15):
            n,c=rules
            self.assertTrue(legal_game(n,n-2,rules))
            self.assertFalse(legal_game(n,n-1,rules))
            self.assertTrue(legal_game(c,c-1,rules))
            self.assertFalse(legal_game(c,c-3,rules))
        self.assertEqual(parse_score('21-10 21-15',1),(42,25))
        self.assertEqual(parse_score('15-12 21-20',1,RULES_15),(36,32))
        self.assertIsNone(parse_score('21-10 21-15 21-12',1))
        self.assertIsNone(parse_score('21-10 21-15',2))
        self.assertIsNone(parse_score('21-20 21-15',1))

    def test_exact_against_dynamic_program(self):
        for rules in (RULES_21,RULES_15):
            n,c=rules
            for p in (.2,.35,.5,.61,.8):
                @lru_cache(None)
                def dp(a,b):
                    if a==c or b==c or (max(a,b)>=n and abs(a-b)>=2):
                        return float(a>b)
                    return p*dp(a+1,b)+(1-p)*dp(a,b+1)
                g=dp(0,0)
                self.assertAlmostEqual(match_exact(p,rules)[0],g*g*(3-2*g),places=12)

    def test_derivative(self):
        for p in (.1,.3,.49,.5,.65,.9):
            x=math.log(p/(1-p)); h=1e-5
            fd=(match_exact(logistic(x+h))[0]-match_exact(logistic(x-h))[0])/(2*h)
            self.assertAlmostEqual(match_exact(p)[1],fd,places=7)

    def test_lookup(self):
        for rules in (RULES_21,RULES_15):
            for i in range(1,1000,7):
                p=i/1000+.000123
                a,b=lookup(p,rules); x,y=match_exact(p,rules)
                self.assertAlmostEqual(a,x,delta=1e-5)
                self.assertAlmostEqual(b,y,delta=1e-4)
                self.assertAlmostEqual(a+lookup(1-p,rules)[0],1.,places=12)

    def test_quadrature(self):
        self.assertAlmostEqual(sum(WEIGHTS),1.,places=12)
        self.assertAlmostEqual(sum(w*z*z for w,z in zip(WEIGHTS,NODES)),1.,places=12)
        self.assertAlmostEqual(marginal(0,10000,2400)[0],.5,places=12)
        self.assertAlmostEqual(marginal(200,10000,2400)[0]+marginal(-200,10000,2400)[0],1.,places=12)
        self.assertGreater(marginal(200,0,2400)[0],marginal(200,100000,2400)[0])

    def test_updates(self):
        s=(1500.,10000.)
        a=score_update(*s,[(1500,10000,1,(42,20))],2400,.075)
        b=score_update(*s,[(1500,10000,1,(42,40))],2400,.075)
        self.assertGreater(a[0],b[0]); self.assertLess(a[1],s[1])
        c=score_update(*s,[(1500,10000,1,None)],2400,.075)
        self.assertGreater(c[0],1500)
        obs=[(1400,8000,1,(42,30)),(1600,9000,0,None)]
        self.assertEqual(score_update(*s,obs,2400,.075),score_update(*s,obs[::-1],2400,.075))

    def test_same_day_no_leakage(self):
        history=[(f'2018-01-{i:02d}',[('a','b',1,(42,25))]) for i in range(1,7)]
        day=[('2024-01-01',[('a','b',1,(42,25)),('a','b',0,(25,42))])]
        # With one pre-day probability p, opposite results have equal aggregate
        # metrics regardless of row ordering.
        p=(7,2400,.075)
        self.assertEqual(replay(history+day,p),
                         replay(history+[(day[0][0],day[0][1][::-1])],p))
        self.assertEqual(replay(history+day,p)['2024+']['matches'],2)
        self.assertEqual(replay(history+day,p,stop='2024-01-01'),{})


if __name__=='__main__': unittest.main()
