"""How the badminton site's robots.txt is read and obeyed."""
import gzip
import unittest
from unittest.mock import patch
from ssl import SSLCertVerificationError
from urllib.error import URLError, HTTPError
from world import OLD_ROBOTS, NEW_ROBOTS, Clock, client, transport
from robots import Rules, LIMIT

BASE=transport.BASE
FRED=transport.TOKEN
PAGES=('/rankings','/tournaments/2026','/tournaments/2027/some-open-2027-6001')

def allowed(text,path='/rankings',who=FRED):return Rules(text,who).allows(path)


class Standard(unittest.TestCase):
    def test_present_and_former_rules_let_fred_in(self):
        for text in (OLD_ROBOTS,NEW_ROBOTS):
            for page in PAGES:self.assertTrue(allowed(text,page),page)
            self.assertFalse(allowed(text,'/api/players'))
        for banned in ('GPTBot','ClaudeBot','ccbot'):self.assertFalse(allowed(NEW_ROBOTS,who=banned))

    def test_a_rule_naming_fred_replaces_the_general_one(self):
        for name in ('FredSports','fredsports','FREDSPORTS/1.0'):
            self.assertFalse(allowed(OLD_ROBOTS+'\nUser-agent: '+name+'\nDisallow: /\n'),name)
        self.assertTrue(allowed('User-agent: *\nDisallow: /\n\nUser-agent: FredSports\nAllow: /\n'))
        self.assertTrue(allowed('User-agent: FredSportsNews\nDisallow: /\n'))
        self.assertFalse(allowed('User-agent: GPTBot\nUser-agent: FredSports\nDisallow: /'))

    def test_groups_for_one_name_are_joined(self):
        text='User-agent: *\nDisallow: /a\n\nUser-agent: x\nDisallow: /\n\nUser-agent: *\nDisallow: /b\n'
        self.assertEqual([allowed(text,p) for p in ('/a','/b','/c')],[False,False,True])

    def test_longest_match_then_allow(self):
        text='User-agent: *\nDisallow: /\nAllow: /rankings\nDisallow: /rankings/old\nAllow: /tie\nDisallow: /tie\n'
        self.assertEqual([allowed(text,p) for p in ('/x','/rankings','/rankings/old/1','/tie')],[False,True,False,True])

    def test_wildcards_ends_and_encoding(self):
        text='User-agent: *\nDisallow: /*/draw$\nDisallow: /%7Eme\nDisallow: /caf%c3%a9\nDisallow:\n'
        self.assertEqual([allowed(text,p) for p in ('/a/draw','/a/draws','/~me','/café','/rankings')],
                         [False,True,False,False,True])

    def test_unknown_lines_are_ignored_and_never_end_a_group(self):
        text='User-agent: *\nContent-Signal: ai-train=no\nHost: badmintok.my\nnonsense\nDisallow: /rankings\n'
        self.assertFalse(allowed(text))
        self.assertFalse(allowed('User-agent: *\nSitemap: https://x/\nUser-agent: Other\nDisallow: /\n'))

    def test_rules_before_any_name_belong_to_nobody(self):
        self.assertTrue(allowed('Disallow: /\nUser-agent: Other\nDisallow: /\n'))

    def test_line_endings_and_marks(self):
        for end in ('\r\n','\r','\n'):
            self.assertFalse(allowed('\ufeff'+end.join(('USER-AGENT : *','  disallow:/rankings # why'))))

    def test_requested_pace(self):
        for text,want in (('Crawl-delay: 10',10),('Crawl-delay: 2.5',2.5),('Request-rate: 1/20',20),('Request-rate: 2/1m',30),
                          ('Request-rate: 1/5s 0600-0845',5),('Crawl-delay: soon',0),('Crawl-delay: -4',0),('Request-rate: 0/9',0)):
            self.assertEqual(Rules('User-agent: *\n'+text+'\nAllow: /\n',FRED).delay,want,text)
        self.assertEqual(Rules('User-agent: Other\nCrawl-delay: 99\nDisallow: /',FRED).delay,0)

    def test_huge_file_keeps_the_early_rules_and_no_half_line(self):
        filler='# '+'x'*98+'\n'
        head='User-agent: *\nDisallow: /rankings\n'
        text=head+filler*(LIMIT//100+50)
        self.assertFalse(allowed(text))
        text=('User-agent: *\n'+filler*6000)[:LIMIT-11]+'\nDisallow: /tournaments/old\n'
        self.assertTrue(allowed(text,'/rankings'))


class Fetching(unittest.TestCase):
    def setUp(self):
        self.clock=Clock()
        p=patch.object(transport,'time',self.clock)
        p.start()
        self.addCleanup(p.stop)

    def visit(self,robots,page='fine'):
        c=client({BASE+'/robots.txt':robots,BASE+'/rankings':page,BASE+'/tournaments/2026':'fine'})
        try:c.result=c.table('/rankings')
        except (ValueError,OSError) as e:c.result=e
        c.seen=[u[len(BASE):] for u in c.open.calls]
        return c

    def test_allowed_answers(self):
        for robots in (OLD_ROBOTS,NEW_ROBOTS,404,410,'','just words\nand more',b'\xff\xfejunk\nUser-agent: *\nAllow: /'):
            c=self.visit(robots)
            self.assertEqual((c.result,c.seen),('fine',['/robots.txt','/rankings']),robots)

    def test_stopping_answers(self):
        ban=NEW_ROBOTS+'\nUser-agent: FredSports\nDisallow: /\n'
        for robots in (ban,'User-agent: *\nDisallow: /',401,403,429,500,503,TimeoutError(),URLError(ConnectionResetError()),
                       URLError(SSLCertVerificationError()),ValueError('redirect blocked'),'<!doctype html><title>Oops</title>',
                       ban.encode('utf-16'),gzip.compress(ban.encode())):
            c=self.visit(robots)
            self.assertIsInstance(c.result,Exception,robots)
            self.assertNotIn('/rankings',c.seen)
            with self.assertRaises((ValueError,OSError)):c.table('/tournaments/2026')
            self.assertNotIn('/tournaments/2026',c.open.calls)
            self.assertLessEqual(c.open.calls.count(BASE+'/robots.txt'),2)

    def test_huge_file_is_read_as_far_as_allowed(self):
        big='User-agent: *\nDisallow: /rankings\n'+'# filler line\n'*60000
        self.assertIsInstance(self.visit(big).result,ValueError)
        self.assertEqual(self.visit(big.replace('/rankings','/api/')).result,'fine')

    def test_one_spare_attempt_for_passing_faults_only(self):
        for fault in (TimeoutError(),URLError(ConnectionResetError()),500,502,503,504):
            c=self.visit([fault,NEW_ROBOTS])
            self.assertEqual(c.result,'fine',fault)
            self.assertIn(15,self.clock.slept)
            c=self.visit(NEW_ROBOTS,[fault,'fine'])
            self.assertEqual((c.result,c.budget),('fine',12))
            c=self.visit([fault,NEW_ROBOTS],[fault,'fine'])
            self.assertIsInstance(c.result,Exception)
        for fault in (301,403,404,429,ValueError('x'),URLError(SSLCertVerificationError())):
            c=self.visit(NEW_ROBOTS,[fault,'fine'])
            self.assertIsInstance(c.result,Exception)
            self.assertEqual(c.seen.count('/rankings'),1)

    def test_pace_is_respected(self):
        c=self.visit(NEW_ROBOTS.replace('Allow: /\n','Crawl-delay: 20\nAllow: /\n',1))
        self.assertGreaterEqual(max(self.clock.slept),19.9)
        c=self.visit('User-agent: *\nCrawl-delay: 3600\n')
        self.assertIsInstance(c.result,ValueError)
        self.assertEqual(c.seen,['/robots.txt'])
        self.visit(NEW_ROBOTS)
        self.assertIn(1.25,[round(s,2) for s in self.clock.slept])


if __name__=='__main__':unittest.main()
