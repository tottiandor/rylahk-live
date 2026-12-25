"""python test_lineups_reel.py"""
import json, os, re, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_reel as lr
import lineups_thread as lt
import stories

UTC = timezone.utc
CODES = sorted(lt.CLUBS)
BOOT = {'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2026-12-29T18:00:00Z'}],
        'teams': [{'id': i, 'short_name': lt.CFG['fplClubAlias'].get(c, c)} for i, c in enumerate(CODES)]}
FIX = [{'event': 17, 'team_h': i, 'team_a': i + 1, 'kickoff_time': '2026-12-26T12:30:00Z' if i == 4 else '2026-12-27T14:00:00Z'} for i in range(0, 20, 2)]
XI = ['A%s Name%s' % (c, c) for c in 'bcdefghijkl']
TEAMS = {c: ('4-4-2', XI) for c in CODES}
FEED = {'updated': '2026-12-24T10:00:00Z', 'clubs': {c: {'opp': CODES[i ^ 1], 'xi': [[n, 'M'] for n in XI]} for i, c in enumerate(CODES)}}
FRI = datetime(2026, 12, 25, 18, 10, tzinfo=UTC)
POSTED = {'17': {'x': {'sending': '2026-12-24T14:50:00+00:00'}}}


class Reel(unittest.TestCase):
    def go(self, t=FRI, st=None, args=(), pushed=True, answer='b1', enabled=True, feed=FEED, thread=POSTED, video=None):
        self.story = []
        self.sent, self.said, state = [], [], {} if st is None else st

        def create(channel, text, asset, at=None):
            self.sent.append((text, asset, at))
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.multiple(lr, now=lambda: t, fpl=lambda p: BOOT if 'boot' in p else FIX, telegram=self.said.append, commit_state=lambda m: None,
                                 load_state=lambda n, d: thread if n == lt.STATE else state, video=video or (lambda *a: None),
                                 save_state=lambda n, s: (state.clear(), state.update(json.loads(json.dumps(s))))), \
                mock.patch.multiple(lt, read=lambda: (17, TEAMS, feed), upload=lambda p, o: 'vid', find_channel=lambda n: ('o', 'c'), pushed=lambda: pushed), \
                mock.patch.object(lr, 'create', create), mock.patch.object(stories, 'frame', lambda *a: None), \
                mock.patch.object(stories, 'create', lambda channel, assets, at=None: self.story.append((channel, len(assets), at))), mock.patch.dict(lr.OPTS, enabled=enabled):
            return lr.main(list(args))

    def test_evening_before(self):
        st = {}
        self.go(st=st)
        text, asset, at = self.sent[0]
        self.assertEqual((asset, at), ('vid', datetime(2026, 12, 25, 19, tzinfo=UTC)))
        self.assertIn('Gameweek 17, all 10 matches in 50 seconds', text)
        self.assertFalse(text.startswith('@'))
        self.assertLessEqual(text.count('#'), 5)
        self.assertEqual(st['17']['id'], 'b1')
        self.assertEqual(self.story, [('c', 1, at)])
        self.assertIn('in the Story', self.said[0])
        self.go(st=st, t=FRI + timedelta(hours=1))          # never twice
        self.assertEqual((self.sent, self.story), ([], []))

    def test_later_that_evening(self):
        self.go(t=FRI + timedelta(hours=2))
        self.assertEqual(self.sent[0][2], FRI + timedelta(hours=2, minutes=10))

    def test_other_times(self):
        for t in (FRI - timedelta(hours=2), FRI + timedelta(hours=4), FRI - timedelta(days=1), datetime(2026, 12, 26, 10, tzinfo=UTC)):
            self.go(t=t)
            self.assertEqual(self.sent, [], t)

    def test_summer_time(self):
        games = [('A', 'B', datetime(2027, 4, 10, 11, 30, tzinfo=UTC))]
        self.assertEqual(lr.evening(games, datetime(2027, 4, 9, 17, 30, tzinfo=UTC)), datetime(2027, 4, 9, 18, tzinfo=UTC))
        self.assertIsNone(lr.evening(games, datetime(2027, 4, 9, 16, 30, tzinfo=UTC)))
        self.assertIsNone(lr.evening([('A', 'B', None)], FRI))

    def test_not_ready(self):
        self.go(thread={})                                  # no lineups post and nothing to compare with
        self.assertEqual((self.sent, self.said), ([], []))
        held = {**FEED, 'held': [CODES[3]]}
        self.go(feed=held)
        self.assertEqual((self.sent, self.said), ([], []))
        self.go(feed=held, t=FRI + timedelta(hours=3))      # the last chance: say why
        self.assertEqual(self.sent, [])
        self.assertIn('not sent', self.said[0])

    def test_off_and_unsaved(self):
        self.go(enabled=False)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.go(pushed=False), 1)
        self.assertEqual(self.sent, [])

    def test_refused_can_try_again(self):
        st = {}
        self.assertEqual(self.go(st=st, answer=lt.Refused('no')), 1)
        self.assertNotIn('sending', st['17'])
        self.go(st=st)
        self.assertEqual(len(self.sent), 1)

    def test_unknown_answer_is_final(self):
        st = {}
        self.go(st=st, answer=RuntimeError('timeout'))
        self.assertIn('look in Buffer', self.said[0])
        self.go(st=st)
        self.assertEqual(self.sent, [])

    def test_bad_video(self):
        def broken(*a):
            raise RuntimeError('the video came out wrong')
        self.assertEqual(self.go(video=broken), 1)
        self.assertEqual(self.sent, [])

    def test_draft_any_day(self):
        self.go(t=FRI - timedelta(days=1), args=['--draft'])
        self.assertIsNone(self.sent[0][2])
        self.assertEqual(self.said, [])

    def test_reel_input(self):
        asked = []
        with mock.patch.object(lt, 'buffer', lambda q, tries: asked.append(q) or {'createPost': {'post': {'id': 'x'}}}):
            lr.create('c', 'hi', 'vid', FRI)
        self.assertIn('type: reel', asked[0])
        self.assertIn('dueAt: "2026-12-25T18:10:00.000Z"', asked[0])

    def test_every_club_has_colours(self):
        with open(os.path.join(lr.HERE, 'reel', 'match.js'), encoding='utf-8') as f:
            js = f.read()
        for c, (_, name, *_) in lt.CLUBS.items():
            self.assertRegex(js, r"""['"]%s['"]:\[""" % re.escape(name), c)


if __name__ == '__main__':
    unittest.main()
