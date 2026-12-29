"""python test_waiver_wrap.py"""
import json, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_thread as lt
import stories
import waiver_wrap as ww

UTC = timezone.utc
RUN, BEFORE = datetime(2026, 12, 24, 15, tzinfo=UTC), datetime(2026, 12, 17, 15, tzinfo=UTC)
NOW = RUN + timedelta(minutes=75)
IGL, COM = ww.OPTS['leagues']
BOOT = {'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2026-12-29T18:00:00Z'}]}


def cells(date=None, bid=''):
    return [{'key': 'bid', 'content': bid}] + ([{'key': 'date', 'content': date}] if date else [])


def line(name, code='CLAIM', kind='WW', date=None, bid='', result='EXECUTED'):
    return {'scorer': {'name': name, 'teamShortName': 'EVE'}, 'transactionCode': code, 'claimType': kind, 'resultCode': result, 'cells': cells(date, bid)}


def league(top='Star', bid=5, n=30, run=RUN):
    p = lambda i: ('P%02d' % i, 'EVE')
    return ([(run + timedelta(hours=1), 'drop', ('Later', 'EVE'), 0), (run, 'claim', (top, 'EVE'), bid), (run, 'claim', (top, 'EVE'), 1)]
            + [(run, 'claim', p(i), 0) for i in range(n)] + [(run, 'drop', p(i), 0) for i in range(6)]
            + [(run - timedelta(days=2), 'drop', ('Gone', 'EVE'), 0)] * 3 + [(run - timedelta(days=2), 'free', ('Free', 'EVE'), 0)] * 9
            + [(BEFORE, 'claim', p(i), 9) for i in range(30)] + [(BEFORE, 'drop', ('Old', 'EVE'), 0)] * 9)


class Read(unittest.TestCase):
    def test_times(self):
        self.assertEqual(ww.utc('Thu Dec 24, 2026, 10:00AM'), RUN)
        self.assertEqual(ww.utc('Thu Oct 29, 2026, 10:00AM'), datetime(2026, 10, 29, 14, tzinfo=UTC))
        self.assertEqual(ww.utc('Thu Nov 5, 2026, 10:00AM'), datetime(2026, 11, 5, 15, tzinfo=UTC))
        self.assertEqual(ww.utc('Thu Mar 18, 2027, 10:00AM'), datetime(2027, 3, 18, 14, tzinfo=UTC))

    def test_parse(self):
        d = 'Thu Dec 24, 2026, 10:00AM'
        got = ww.parse([line('A', date=d, bid='13.00'), line('B', 'DROP', ''), line('C', kind='FA', date=d), line('D', date=d, result='FAILED')])
        self.assertEqual([(g[0], g[1], g[2][0], g[3]) for g in got], [(RUN, 'claim', 'A', 13), (RUN, 'drop', 'B', 0), (RUN, 'free', 'C', 0)])


def ros(shift=0):
    clubs = sorted(lt.CLUBS)
    return {str(i): (('N%02d' % i, clubs[i % 20]), 50 + shift, i - 30) for i in range(60)} | {'gone': (('Sold', 'XXX'), 1, -99)}


class Wrap(unittest.TestCase):
    def test_bids(self):
        run, won = ww.bids({IGL: league(bid=13), COM: league(bid=5)})
        self.assertEqual(run, RUN)
        self.assertEqual((won[IGL][0], won[IGL][1][0]), (32, (('Star', 'EVE'), 13, 2)))
        self.assertNotIn('Free', str(won))
        with mock.patch.dict(ww.OPTS, leaguesFirst=True):
            lists = ww.boards(won, ros())
        self.assertEqual([x['title'] for x in lists], ['Top bids', 'Top bids', 'Most added', 'Most dropped'])
        self.assertEqual(lists[0]['sub'], 'International Genie League · 32 winning claims')
        self.assertEqual(lists[0]['rows'][0]['s'], 'Everton · 2 winning claims')
        self.assertNotIn('Sold', str(lists))
        self.assertEqual([r['v'] for r in lists[2]['rows']], [29, 28, 27, 26, 25])
        self.assertEqual([r['v'] for r in lists[3]['rows']], [30, 29, 28, 27, 26])

    def test_order(self):
        _, won = ww.bids({IGL: league(), COM: league()})
        with mock.patch.dict(ww.OPTS, leaguesFirst=False):
            self.assertEqual([x['title'] for x in ww.boards(won, ros())], ['Most added', 'Most dropped', 'Top bids', 'Top bids'])
            self.assertEqual(len(ww.boards(won, None)), 2)
            self.assertLess(ww.text('x', 17, won, ros()).index('Most added'), ww.text('x', 17, won, ros()).index('Top bids'))

    def test_one_league_is_late(self):
        self.assertEqual(ww.bids({IGL: league(), COM: [m for m in league() if m[0] <= BEFORE]}), (None, None))

    def test_texts_fit(self):
        _, won = ww.bids({IGL: league('Matias Fernandez-Pardo'), COM: league('Luca Williams-Barnett')})
        x, insta = ww.text('x', 17, won, ros()), ww.text('instagram', 17, won, ros())
        self.assertLessEqual(len(x), 280)
        self.assertIn('Most added: N59 +29%, N58 +28%, N57 +27%', x)
        self.assertLessEqual(len(insta), 2200)
        for b in ww.boards(won, ros()):
            for r in b['rows']:
                self.assertIn(r['n'], insta)
        long = {i: ((p[0][0] + ' Averylongsurname', p[0][1]), p[1], p[2]) for i, p in ros().items()}
        self.assertLessEqual(len(ww.text('x', 17, won, long)), 280)
        self.assertNotIn('Most added', ww.text('x', 17, won, None))
        self.assertLessEqual(ww.text('instagram', 17, won, ros()).count('#'), 5)


CLAIMED = [(RUN, 'claim', p[0], 0) for p in list(ros().values())[50:60]]


class Post(unittest.TestCase):
    def go(self, t=NOW, st=None, args=(), moves=None, answer='b1', pushed=True, enabled=True, fresh=True):
        self.story = []
        self.sent, self.said, state = [], [], {'before': {i: p[1] for i, p in ros().items()}} if st is None else st

        self.boards = []

        def create(network, channel, words, asset, at=None):
            self.sent.append((network, at))
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.multiple(ww, now=lambda: t, fpl=lambda p: BOOT, telegram=self.said.append, commit_state=lambda m: None, history=lambda l: moves or league() + CLAIMED,
                                 load_state=lambda n, d: state, video=lambda gw, lists, path: self.boards.append(len(lists)), rostered=lambda l: ros(3 if fresh else 0),
                                 save_state=lambda n, s: (state.clear(), state.update(json.loads(json.dumps(s))))), \
                mock.patch.multiple(lt, upload=lambda p, o: 'vid', find_channel=lambda n: ('o', 'c'), pushed=lambda: pushed), \
                mock.patch.object(ww, 'create', create), mock.patch.object(stories, 'frame', lambda *a: None), \
                mock.patch.object(stories, 'create', lambda channel, assets, at=None: self.story.append((channel, len(assets), at))), mock.patch.dict(ww.OPTS, enabled=enabled):
            return ww.main(list(args))

    def test_once_on_both(self):
        st = {'before': {i: p[1] for i, p in ros().items()}}
        self.assertEqual(self.go(st=st), 0)
        self.assertEqual(self.sent, [('x', NOW + timedelta(minutes=10)), ('instagram', NOW + timedelta(minutes=10))])
        self.assertEqual(self.story, [('c', 1, NOW + timedelta(minutes=10))])
        self.go(st=st, t=NOW + timedelta(hours=1))
        self.assertEqual((self.sent, self.story), ([], []))

    def test_not_now(self):
        for kw in ({'enabled': False}, {'t': RUN + timedelta(minutes=10)}, {'t': RUN + timedelta(hours=16)}, {'t': RUN + timedelta(days=2)}, {'t': RUN.replace(hour=22)}, {'fresh': False}, {'t': RUN + timedelta(hours=18), 'fresh': False}, {'st': {}}, {'st': {}, 't': RUN + timedelta(hours=29), 'fresh': False}, {'moves': league(n=3)}, {'pushed': False}):
            self.go(**kw)
            self.assertEqual(self.sent, [], kw)

    def test_waits_for_the_percentages(self):
        self.go(t=RUN + timedelta(hours=18))                                    # updated overnight
        self.assertEqual((len(self.sent), self.boards), (2, [4]))
        self.go(t=RUN + timedelta(hours=29), fresh=False)                       # never updated: the leagues only
        self.assertEqual((len(self.sent), self.boards), (2, [2]))

    def test_percentages_that_make_no_sense(self):
        """Dec 29 2026: 241 players changed, but the most claimed ones were down and nobody was up by more than 3%."""
        old = {i: p[1] for i, p in ros().items()}
        claims = {IGL: CLAIMED, COM: CLAIMED}
        self.assertTrue(ww.settled(old, ros(3), claims, RUN))
        self.assertFalse(ww.settled(old, ros(-3), claims, RUN))
        self.assertFalse(ww.settled(old, ros(3), {IGL: league()}, RUN))         # nobody claimed has changed
        flat = {i: (p[0], p[1], min(p[2], 1)) for i, p in ros(3).items()}
        self.assertFalse(ww.settled(old, flat, claims, RUN))
        with mock.patch.object(ww, 'settled', lambda *a: False):
            self.go(t=RUN + timedelta(hours=18))
            self.assertEqual(self.sent, [])
            self.go(t=RUN + timedelta(hours=29))
            self.assertEqual((len(self.sent), self.boards), (2, [2]))

    def test_remembers_the_numbers_before_a_run(self):
        st = {}
        self.go(st=st, t=BEFORE + timedelta(days=5, hours=-4), moves=[m for m in league() if m[0] <= BEFORE], args=['--due'])
        self.assertEqual((self.sent, st['before']['5']), ([], 53))

    def test_now(self):
        st, t = {}, RUN + timedelta(days=1)
        self.go(st=st, t=t, args=['--now'], fresh=False)
        self.assertEqual((self.sent, self.boards), ([('x', t + timedelta(minutes=10)), ('instagram', t + timedelta(minutes=10))], [4]))
        self.go(st=st, t=t, args=['--now'])
        self.assertEqual(self.sent, [])
        self.go(st=st, t=t, fresh=False)
        self.assertEqual(self.sent, [])

    def test_refused_tries_again_timeout_does_not(self):
        for error, again in ((lt.Refused('no'), 2), (RuntimeError('timeout'), 0)):
            st = {'before': {i: p[1] for i, p in ros().items()}}
            self.assertEqual(self.go(st=st, answer=error), 1)
            self.go(st=st, t=NOW + timedelta(hours=1))
            self.assertEqual(len(self.sent), again)

    def test_draft_and_due(self):
        self.go(args=['--due'])
        self.assertEqual(self.sent, [])
        self.go(args=['--draft'], enabled=False, t=RUN + timedelta(days=1))
        self.assertEqual(self.sent, [('x', None), ('instagram', None)])


if __name__ == '__main__':
    unittest.main()
