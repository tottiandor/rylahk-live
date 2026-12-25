"""python test_waiver_wrap.py"""
import json, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_thread as lt
import waiver_wrap as ww

UTC = timezone.utc
RUN, BEFORE = datetime(2026, 12, 24, 15, tzinfo=UTC), datetime(2026, 12, 17, 15, tzinfo=UTC)
NOW = RUN + timedelta(minutes=25)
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


class Wrap(unittest.TestCase):
    def test_counts(self):
        run, w = ww.wrap({'Community': league(bid=5), 'IGL': league(bid=13)})
        self.assertEqual(run, RUN)
        self.assertEqual(w['added'][0], (('Star', 'EVE'), 4))
        self.assertEqual(w['dropped'][0], (('Gone', 'EVE'), 6))                 # not Old (last week) and not Later
        self.assertEqual(w['bids'], [(('Star', 'EVE'), (13, 'IGL'))])
        self.assertNotIn('Free', str(w))

    def test_one_league_is_late(self):
        old = [m for m in league() if m[0] <= BEFORE] + [(BEFORE - timedelta(days=7), 'claim', ('Z', 'EVE'), 0)] * 30
        self.assertEqual(ww.wrap({'Community': league(), 'IGL': old}), (None, None))

    def test_texts_fit(self):
        _, w = ww.wrap({'Community': league('Matias Fernandez-Pardo'), 'IGL': league('Luca Williams-Barnett')})
        x = ww.text('x', 17, w)
        self.assertLessEqual(len(x), 280)
        self.assertIn('Luca Williams-Barnett and Matias Fernandez-Pardo (2 teams)', x)
        self.assertLessEqual(ww.text('instagram', 17, w).count('#'), 5)


class Post(unittest.TestCase):
    def go(self, t=NOW, st=None, args=(), moves=None, answer='b1', pushed=True, enabled=True):
        self.sent, self.said, state = [], [], {} if st is None else st

        def create(network, channel, words, asset, at=None):
            self.sent.append((network, at))
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.multiple(ww, now=lambda: t, fpl=lambda p: BOOT, telegram=self.said.append, commit_state=lambda m: None, history=lambda l: moves or league(),
                                 load_state=lambda n, d: state, video=lambda *a: None,
                                 save_state=lambda n, s: (state.clear(), state.update(json.loads(json.dumps(s))))), \
                mock.patch.multiple(lt, upload=lambda p, o: 'vid', find_channel=lambda n: ('o', 'c'), pushed=lambda: pushed), \
                mock.patch.object(ww, 'create', create), mock.patch.dict(ww.OPTS, enabled=enabled):
            return ww.main(list(args))

    def test_once_on_both(self):
        st = {}
        self.assertEqual(self.go(st=st), 0)
        self.assertEqual(self.sent, [('x', NOW + timedelta(minutes=10)), ('instagram', NOW + timedelta(minutes=10))])
        self.go(st=st, t=NOW + timedelta(hours=1))
        self.assertEqual(self.sent, [])

    def test_not_now(self):
        for kw in ({'enabled': False}, {'t': RUN - timedelta(hours=1)}, {'t': RUN + timedelta(days=1)}, {'t': RUN.replace(hour=22)}, {'moves': league(n=3)}, {'pushed': False}):
            self.go(**kw)
            self.assertEqual(self.sent, [], kw)

    def test_refused_tries_again_timeout_does_not(self):
        for error, again in ((lt.Refused('no'), 2), (RuntimeError('timeout'), 0)):
            st = {}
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
