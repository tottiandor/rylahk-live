"""python test_prep_carousel.py"""
import json, os, unittest
from datetime import datetime, timezone
from unittest import mock
import prep_carousel as pc
import stories

UTC = timezone.utc
BOOT = {'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2027-01-02T11:00:00Z'}]}
FRI, SAT = datetime(2027, 1, 1, 21, tzinfo=UTC), datetime(2027, 1, 2, 9, 5, tzinfo=UTC)


def item(title, category='Gameweek Prep', image='a.png'):
    return ('<item><title><![CDATA[%s]]></title><link>https://www.thedraftsociety.com/post/x</link><category><![CDATA[%s]]></category>'
            '<enclosure url="https://static.wixstatic.com/media/%s/v1/fit/file.png" length="0"/></item>' % (title, category, image))


WEEK = [item('Gameweek 18 Sleepers XI: Draft EPL'), item('Tuesday Tactical Takeaway Gameweek 17'),
        item('Fantrax EPL: Gameweek 18 Ghost Point Hunters'), item('Gameweek 18 Waiver Wire: Draft EPL')]
OLD = [item('Gameweek 17 Sleepers XI: Draft EPL'), item('Tuesday Tactical Takeaway Gameweek 16'), item('Gameweek 18 party', 'Special Features')]


class Carousel(unittest.TestCase):
    def go(self, items, t=FRI, st=None, args=(), pushed=True, answer='b1', enabled=True):
        self.story = []
        self.sent, self.said, state = [], [], {} if st is None else st

        def create(network, channel, posts, ids, at=None):
            self.sent.append((network, posts[0], len(ids), at))
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch.multiple(pc, now=lambda: t, fpl=lambda p: BOOT, telegram=self.said.append, commit_state=lambda m: None, load_state=lambda n, d: state,
                                 save_state=lambda n, s: (state.clear(), state.update(json.loads(json.dumps(s)))), fetch=lambda u: b'\x89PNG'), \
                mock.patch.multiple(pc.lt, http=lambda u: ''.join(items), draw=lambda *a, **k: None, upload=lambda p, o: 'pic', find_channel=lambda n: ('o', 'c'),
                                    pushed=lambda: pushed), mock.patch.object(pc.lt, 'create', create), mock.patch.object(stories, 'frame', lambda *a: None), \
                mock.patch.object(stories, 'create', lambda channel, assets, at=None: self.story.append((channel, len(assets), at))), mock.patch.dict(pc.OPTS, enabled=enabled):
            return pc.main(list(args))

    def test_all_out(self):
        st = {}
        self.go(WEEK + OLD, st=st)
        network, text, n, at = self.sent[0]
        self.assertEqual((network, n, at.hour, at.minute), ('instagram', 4, 21, 10))
        self.assertRegex(text, 'Sleepers XI: .+\n\nWaiver Wire: .+\n\nGhost Point Hunters: .+\n\nTuesday Tactical Takeaway: ')
        self.assertEqual(self.story, [('c', 4, at)])
        self.go(WEEK + OLD, st=st)
        self.assertEqual((self.sent, self.story), ([], []))

    def test_names(self):
        wire = lambda n, wall: ('<script>{"x":"Hidden Man (Ros 5%)"}</script>' + ''.join('<h3><span>Free %s</span> (Ros\xa0%d%%)</h3><p>He (Ros up) is good.</p>' % (c, i) for i, c in enumerate('ABCDEF'[:n]))
                                + '<div>Want to read more?</div>' * wall + '<h3>Paid Man (Ros 4%)</h3>')
        self.assertEqual(pc.players(wire(3, True), 'free'), ['Free A', 'Free B', 'Free C'])
        self.assertEqual(pc.players(wire(6, False), 'free'), ['Free A', 'Free B', 'Free C'])
        self.assertEqual(pc.players(wire(2, True), 'free'), [])                 # never a paywalled one to make three
        xi = lambda n: '<h3>Keeper One (G, Hull)</h3>' + ''.join("<h3>Player O'%s (D, Man Utd)</h3><p>Text (a, b).</p>" % c for c in 'ABCDEFGHIJKL'[:n])
        self.assertEqual(len(pc.players(xi(10), 'xi')), 11)
        self.assertEqual((pc.players(xi(9), 'xi'), pc.players(xi(11), 'xi')), ([], []))
        arts = pc.articles(''.join(WEEK), 18)
        with mock.patch.object(pc.lt, 'http', lambda u: xi(10) + wire(3, True)):
            pc.add_players(arts)
        text = pc.caption(18, arts)
        self.assertIn('this week.\nFree A, Free B, Free C\n', text)
        self.assertIn("picks.\nKeeper One, Player O'A, ", text)
        self.assertNotIn('Paid', text)

    def test_waits(self):
        for kw in (dict(items=WEEK[1:] + OLD), dict(items=WEEK, t=FRI.replace(hour=23)), dict(items=WEEK, t=FRI.replace(hour=10)),
                   dict(items=WEEK, t=SAT.replace(hour=8)), dict(items=WEEK, t=SAT.replace(hour=10)), dict(items=OLD, t=SAT),
                   dict(items=WEEK, pushed=False), dict(items=WEEK, enabled=False)):
            self.go(**kw)
            self.assertEqual((self.sent, self.said), ([], []), kw)

    def test_last_chance_without_a_skipped_series(self):
        self.go(WEEK[:2] + WEEK[3:] + OLD, t=SAT)
        self.assertEqual(self.sent[0][2], 3)
        self.assertIn('not out: Ghost Point Hunters', self.said[0])

    def test_evening_deadline_waits_for_the_last_check(self):
        boot = {'events': [{'id': 18, 'deadline_time': '2027-01-01T18:30:00Z'}]}
        at = lambda h: datetime(2027, 1, 1, h, 7, tzinfo=UTC)
        late = WEEK[:2] + WEEK[3:] + OLD
        with mock.patch.dict(BOOT, boot):
            for h in range(9, 17):
                self.go(late, t=at(h))
                self.assertEqual((self.sent, self.said), ([], []), h)
            self.go(late, t=at(17))
            self.assertEqual(self.sent[0][2], 3)
            self.go(late, t=at(18))                             # too close to the deadline
            self.assertEqual(self.sent, [])
            self.go(WEEK + OLD, t=at(9))                        # complete: no need to wait
            self.assertEqual(self.sent[0][2], 4)

    def test_waits_for_the_lineups(self):
        with mock.patch.dict(pc.OPTS, afterLineups=[18]):
            for t in (FRI, SAT):
                self.go(WEEK, t=t)
                self.assertEqual((self.sent, self.said), ([], []))
            self.go(WEEK, st={'18': {'x': {'sending': '2027-01-01T18:00:00+00:00'}}})
            self.assertEqual(len(self.sent), 1)

    def test_trade_advice(self):
        self.go(WEEK + [item('Gameweek 18: Fantrax EPL Trade Advice')])
        self.assertEqual(self.sent[0][2], 5)
        self.assertRegex(self.sent[0][1], 'Waiver Wire: .+\n\nTrade Advice: .+\n\nGhost Point Hunters: ')
        self.go(WEEK + [item('Gameweek 17: Fantrax EPL Trade Advice')])         # last week's
        self.assertEqual(self.sent[0][2], 4)
        self.assertNotIn('Trade Advice', self.sent[0][1])
        self.go(WEEK[1:] + [item('Gameweek 18: Fantrax EPL Trade Advice')])     # does not stand in for a missing one
        self.assertEqual(self.sent, [])

    def test_extra_article(self):
        self.go(WEEK + [item('Gameweek 18: Fantrax EPL Mailbag')])
        self.assertIn('last round of games.\n\nMailbag', self.sent[0][1])

    def test_no_and_maybe(self):
        st = {}
        self.go(WEEK, st=st, answer=pc.lt.Refused('limit'))
        self.assertNotIn('sending', st['18'])
        self.go(WEEK, st=st, answer=RuntimeError('TimeoutError'))
        self.assertIn('look in Buffer', self.said[0])
        self.go(WEEK, st=st)
        self.assertEqual(self.sent, [])

    def test_draft(self):
        st = {}
        self.go(WEEK[:2], t=FRI.replace(hour=5), st=st, args=['--draft'], enabled=False)
        self.assertIsNone(self.sent[0][3])
        self.assertEqual((st, self.said), ({}, []))

    def test_press_photos(self):
        self.assertTrue(pc.is_photo(b'\xff\xd8\xff\xe1..Exif\0\0NIKON'))
        self.assertFalse(pc.is_photo(b'\xff\xd8\xff\xe0..JFIF'))
        self.assertFalse(pc.is_photo(b'\x89PNG..Exif\0\0'))


if __name__ == '__main__':
    unittest.main()
