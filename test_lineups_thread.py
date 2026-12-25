"""python -m unittest test_lineups_thread   (no network, nothing is sent)"""
import copy, json, os, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_thread as lt
import stories

UTC = timezone.utc
CODES = list(lt.CLUBS)
PAIRS = list(zip(CODES[::2], CODES[1::2]))
FPL_CODE = lt.CFG['fplClubAlias']


def xi(c):
    return ['Man%s %s' % (chr(97 + i), c.title()) for i in range(11)]


def page(gw=18, skip=None):
    return 'Intro.\n\n' + '\n\n'.join(
        '%s predicted lineup, Gameweek %d\nNext match: X (H)\nFormation: 4-2-3-1\nGoalkeeper: %s\nDefence: %s\nMidfield: %s\nAttack: %s' % (
            lt.CLUBS[c][0], gw, xi(c)[0], ', '.join(xi(c)[1:5]), ', '.join(xi(c)[5:10]), xi(c)[10]) for c in CODES if c != skip) + '</p>'


BOOT = {'teams': [{'id': i, 'short_name': FPL_CODE.get(c, c)} for i, c in enumerate(CODES)],
        'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2027-01-02T11:00:00Z'}]}
FIX = [{'event': 18, 'team_h': CODES.index(h), 'team_a': CODES.index(a), 'kickoff_time': '2027-01-02T%02d:30:00Z' % (22 - i)} for i, (h, a) in enumerate(PAIRS)]
OPP = {**dict(PAIRS), **{a: h for h, a in PAIRS}}
FEED = {'held': [], 'updated': '2026-12-30T09:00:00Z', 'clubs': {c: {'opp': OPP[c], 'xi': [[n, 'M', ''] for n in reversed(xi(c))]} for c in CODES}}
def item(title, slug):
    return '<item><title><![CDATA[%s]]></title><link>https://www.thedraftsociety.com/post/%s</link></item>' % (title, slug)


BLOG = item('Gameweek 18 Waiver Wire: Draft EPL', 'ww18') + item('Fantrax EPL: Gameweek 17 Ghost Point Hunters', 'gph17') + item('Tuesday Tactical Takeaway Gameweek 18', 'ttt')
DUE = datetime(2027, 1, 1, 18, 0, tzinfo=UTC)
LAST = {c: xi(c)[:10] + ['Old %s' % c] for c in CODES}            # last week's lineups


def week(**kw):
    return {'seen': {'17': LAST}, **kw}


class Rules(unittest.TestCase):
    def check(self, gw=18, p=None, feed=FEED):
        return lt.check(gw, *lt.parse_page(p or page()), feed, lt.matches(BOOT, FIX, 18))

    def test_good_week(self):
        self.assertEqual(len(self.check()), 220)

    def test_stops_when_something_is_off(self):
        def feed(f):
            d = copy.deepcopy(FEED)
            f(d)
            return d
        for kw in (dict(p=page(17)), dict(p=page(skip='ARS')), dict(feed=feed(lambda d: d['held'].append('ARS'))),
                   dict(feed=feed(lambda d: d['clubs']['ARS'].update(opp='TOT'))), dict(feed={'error': 'x'}),
                   dict(feed=feed(lambda d: d['clubs']['ARS']['xi'][0].__setitem__(0, 'Someone Else')))):
            with self.assertRaises(lt.NotReady):
                self.check(**kw)

    def test_posts(self):
        games = lt.matches(BOOT, FIX, 18)
        self.assertEqual(games[0][:2], PAIRS[-1])               # by kickoff
        t = lt.texts('x', 18, lt.parse_page(page())[1], games)
        self.assertEqual(len(t), 13)
        insta = lt.texts('instagram', 18, lt.parse_page(page())[1], games)[0]
        self.assertTrue(all(v[1] in insta for v in lt.CLUBS.values()))
        self.assertTrue(len(insta) <= 2200 and insta.count('#') <= 5)
        self.assertNotIn('http', ''.join(t[:11]))               # the links come last
        self.assertIn('@Fantrax', t[0])                         # tagged, but never first: X takes that for a reply
        self.assertFalse(any(x.startswith('@') for x in t))
        self.assertIn('lineups on one page: ' + lt.PAGE, t[11])
        self.assertTrue(all(len(x) <= 280 for x in t))

    def test_posting_hours(self):
        d = datetime(2027, 1, 1, tzinfo=UTC)
        at = lambda h, m=0: lt.slot(d.replace(hour=h, minute=m))
        self.assertEqual(at(14, 20), d.replace(hour=15))
        self.assertEqual(at(16, 5), d.replace(hour=16, minute=5))
        self.assertEqual((at(13, 59), at(20), at(3)), (None, None, None))
        self.assertEqual(lt.slot(datetime(2026, 9, 1, 14, tzinfo=UTC)), datetime(2026, 9, 1, 14, tzinfo=UTC))   # 15:00 in summer time
        self.assertEqual(lt.day_before(lt.when('2026-08-22T10:00:00Z'), 19), datetime(2026, 8, 21, 18, tzinfo=UTC))


class Run(unittest.TestCase):
    """The whole run against a pretend Buffer."""
    def go(self, state, answer=None, account='tds', args=(), is_pushed=True, p=None, on=('x',), t=DUE, blog=BLOG):
        self.sent, self.said, self.story = [], [], []

        def http(url, data=None, headers=None, tries=3):
            if url == 'feed':
                return json.dumps(FEED)
            if url.startswith(lt.PAGE):
                return p or page()
            if url == lt.BLOG:
                if blog is None:
                    raise RuntimeError('answered 500')
                return blog
            if '/post/' in url:
                self.assertIn('ww18', url)
                return '<a href="https://www.thedraftsociety.com/blog/tags/gameweek-18-1">'
            if url == lt.UPLOADS:
                return json.dumps({'id': 'pic', 'status': 'ready'})
            q = json.loads(data)['query']
            if 'createPost' in q:
                self.assertEqual(tries, 1)
                self.sent.append(q)
                if isinstance(answer, Exception):
                    raise answer
                return json.dumps({'data': {'createPost': answer or {'post': {'id': 'b1'}}}})
            if 'channels' in q:
                return json.dumps({'data': {'channels': [{'id': 'c-' + s, 'name': account, 'service': s} for s in ('twitter', 'instagram')]}})
            return json.dumps({'data': {'account': {'organizations': [{'id': 'o1'}]}}})

        def draw(card, path, tall=False, cover=False):  # noqa
            with open(path, 'wb') as f:
                f.write(b'x')
        with mock.patch.multiple(lt, http=http, draw=draw, now=lambda: t, pushed=lambda: is_pushed, telegram=self.said.append,
                                 fpl=lambda path: BOOT if 'boot' in path else FIX, commit_state=lambda m: None,
                                 load_state=lambda n, d: state, save_state=lambda n, s: None), \
                mock.patch.object(stories, 'frame', lambda *a: draw(None, a[2])), \
                mock.patch.object(stories, 'create', lambda channel, assets, at=None: self.story.append((channel, len(assets), at))), \
                mock.patch.dict(lt.OPTS, networks={n: {**o, 'account': 'tds', 'enabled': n in on} for n, o in lt.OPTS['networks'].items()}), mock.patch.dict(os.environ, LINEUPS_FEED_URL='feed', BUFFER_API_KEY='k'):
            return lt.main(list(args))

    def test_sends_once(self):
        st = week()
        self.assertEqual(self.go(st), 0)
        q = self.sent[0]
        self.assertIn('dueAt: "2027-01-01T18:10:00.000Z"', q)
        self.assertIn('mode: customScheduled', q)
        self.assertEqual(q.count('assets'), 11)
        self.assertIn('c-twitter', q)
        self.assertEqual(len(self.said), 1)
        self.go(st)
        self.assertEqual(self.sent, [])

    def test_timeout_is_never_retried(self):
        st = week()
        self.go(st, answer=RuntimeError('TimeoutError'))
        self.assertIn('look in Buffer', self.said[0])
        self.go(st)
        self.assertEqual(self.sent, [])

    def test_refusal_is_retried_and_told_once(self):
        st = week()
        self.go(st, answer={'message': 'limit'})
        self.assertEqual(len(self.said), 1)
        self.go(st, answer={'message': 'limit'})
        self.assertEqual((len(self.sent), len(self.said)), (1, 0))

    def test_never_sends(self):
        for kw in (dict(account='Someone'), dict(is_pushed=False), dict(p=page(17)), dict(on=())):
            self.go(week(), **kw)
            self.assertEqual(self.sent, [], kw)

    def test_a_person_can_post_one_network_that_is_off(self):
        self.go({}, args=['--update', '--only', 'instagram'], on=())
        self.assertEqual(len(self.sent), 1)
        self.assertIn('c-instagram', self.sent[0])
        self.go({}, args=['--update'], on=())
        self.assertEqual(self.sent, [])

    def test_draft(self):
        st = {}
        self.assertEqual(self.go(st, args=['--draft'], on=()), 0)
        self.assertIn('saveToDraft: true', self.sent[0])
        self.assertNotIn('dueAt', self.sent[0])
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn('sending', str(st))
        self.assertEqual(self.said, [])

    def test_instagram(self):
        st = week()
        self.go(st, on=('x', 'instagram'))
        self.assertEqual(len(self.sent), 2)
        q = self.sent[1]
        self.assertIn('c-instagram', q)
        self.assertEqual(q.count('altText'), 11)                # the cover and ten matches
        self.assertNotIn('thread', q)
        self.assertEqual([s[:2] for s in self.story], [('c-instagram', 1)])     # the cover, once, and nothing for X
        self.assertIn('in the Story', self.said[1])
        self.assertNotIn('Story', self.said[0])

    def test_one_network_failing_leaves_the_other(self):
        st = week(**{'18': {'x': {'sending': 'x'}}})
        self.go(st, on=('x', 'instagram'))
        self.assertEqual(len(self.sent), 1)
        self.assertIn('c-instagram', self.sent[0])

    WED = datetime(2026, 12, 30, 16, tzinfo=UTC)

    def test_only_when_the_editor_is_ready(self):
        self.go(week(), t=self.WED)
        self.assertIn('dueAt: "2026-12-30T16:10:00.000Z"', self.sent[0])
        self.go(week(), t=self.WED.replace(hour=14))
        self.assertIn('dueAt: "2026-12-30T15:00:00.000Z"', self.sent[0])
        for st, t in ((week(), self.WED.replace(hour=10)),                      # Europe only
                      (week(), self.WED.replace(hour=21)),
                      ({'seen': {'17': {c: xi(c) for c in CODES}}}, self.WED),  # still last week's players
                      ({}, self.WED)):
            self.go(st, t=t)
            self.assertEqual((self.sent, self.said), ([], []))
        with mock.patch.dict(FEED, updated='2026-12-30T15:00:00Z'):             # still typing
            self.go(week(), t=self.WED)
            self.assertEqual(self.sent, [])
        wrong = copy.deepcopy(FEED['clubs'])
        wrong['ARS']['opp'] = 'TOT'
        with mock.patch.dict(FEED, clubs=wrong):                                # one wrong opponent stops it all
            self.go(week(), t=self.WED)
            self.assertEqual(self.sent, [])

    def test_never_ready_is_told_the_day_before(self):
        st = {'seen': {'17': {c: xi(c) for c in CODES}}}
        self.go(st, t=datetime(2027, 1, 1, 19, 5, tzinfo=UTC))
        self.assertEqual(self.sent, [])
        self.assertIn('do not look updated', self.said[0])
        self.go(st, t=datetime(2027, 1, 1, 20, 5, tzinfo=UTC))
        self.assertEqual(self.said, [])

    def test_remembers_each_weeks_lineups(self):
        st = {}
        self.go(st, p=page(17), t=self.WED)
        self.assertEqual(st['seen']['17']['ARS'], sorted(xi('ARS')))
        self.go(st, t=self.WED)
        self.assertEqual(sorted(st['seen']), ['17', '18'])
        self.assertEqual((self.sent, self.said), ([], []))                      # same players as last week

    def test_instagram_follows_the_button(self):
        st = {}
        self.go(st, t=self.WED, args=['--update', '--only', 'x'], on=('x', 'instagram'))
        self.assertEqual(len(self.sent), 1)
        self.assertIn('Predicted lineups for Gameweek 18', self.sent[0])        # the first one is not an update
        self.go(st, t=self.WED.replace(hour=21), on=('x', 'instagram'))         # not at night
        self.assertEqual(self.sent, [])
        self.go(st, t=self.WED, on=('x', 'instagram'))
        self.assertEqual(len(self.sent), 1)
        self.assertIn('c-instagram', self.sent[0])
        self.go(st, t=self.WED, on=('x', 'instagram'))
        self.assertEqual(self.sent, [])

    def test_remembers_lineups_posted_by_hand(self):
        st = {'18': {'x': {'sending': '2026-12-30T10:00:00+00:00'}}}
        self.go(st, t=self.WED)
        self.assertEqual((sorted(st['seen']), self.sent, self.said), (['18'], [], []))

    def test_update(self):
        st = {}
        self.go(st, args=['--update'], t=self.WED)                              # nothing out yet: the first post
        self.assertNotIn('Updated', self.sent[0])
        later = self.WED + timedelta(hours=5)
        self.go(st, args=['--update'], t=later)                                 # nothing changed
        self.assertEqual(self.sent, [])
        self.assertIn('no player has changed', self.said[0])
        st['18']['x']['xi']['ARS'][0] = 'Old Boy'
        before = copy.deepcopy(st)
        self.go(st, args=['--update'], t=self.WED + timedelta(minutes=20))      # too soon
        self.assertEqual(self.sent, [])
        self.go(st, args=['--update'], t=later, answer={'message': 'limit'})    # refused: as if it had not happened
        self.assertEqual(st['18']['x']['sending'], before['18']['x']['sending'])
        self.go(st, args=['--update'], t=later)
        self.assertIn('Arsenal: Ars in, Boy out', self.sent[0])
        self.assertIn('1 change since', self.sent[0])
        self.assertIn('on one page, updated ', self.sent[0])                    # X refuses the same text twice
        self.assertEqual(self.sent[0].count('No changes'), 9)
        self.go(st, t=later + timedelta(hours=3))                               # the timer never posts a second time
        self.assertEqual(self.sent, [])

    def test_links_the_gameweeks_page(self):
        st = week()
        self.go(st)
        self.assertIn('/blog/tags/gameweek-18-1"', self.sent[0])
        st['18']['x']['xi']['ARS'][0] = 'Old Boy'
        self.go(st, args=['--update'], t=DUE + timedelta(hours=4))              # same link: not posted twice
        self.assertNotIn('/blog/', self.sent[0])
        for blog in (None, item('Gameweek 17 Waiver Wire', 'ww17')):            # no feed, or no article yet
            self.go(week(), blog=blog)
            self.assertIn(lt.PREP + '"', self.sent[0])

    def test_a_long_page_is_read_quickly(self):
        import time
        t = time.time()
        lt.parse_page('x' * 900000 + page())
        self.assertLess(time.time() - t, 5)


if __name__ == '__main__':
    unittest.main()
