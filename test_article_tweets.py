"""python test_article_tweets.py"""
import json, unittest
from datetime import datetime, timezone
from unittest import mock
import article_tweets as at

UTC = timezone.utc
BOOT = {'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2027-01-02T11:00:00Z'}]}
TUE, SAT = datetime(2026, 12, 29, 13, tzinfo=UTC), datetime(2027, 1, 2, 9, tzinfo=UTC)

def item(title, image='a.png', by='Tottiandor'):
    return ('<item><title><![CDATA[%s]]></title><link>https://www.thedraftsociety.com/post/%s</link><dc:creator>%s</dc:creator><category><![CDATA[Gameweek Prep]]></category>'
            '<enclosure url="https://static.wixstatic.com/media/%s/v1/fit/file.png" length="0"/></item>' % (title, title.replace(' ', '-'), by, image))


FEED = [item('Gameweek 18 Sleepers XI: Draft EPL', by='<![CDATA[Bantah Boyz]]>'), item('Fantrax EPL: Gameweek 18 Ghost Point Hunters'), item('Gameweek 18: Fantrax EPL Trade Advice', by='Draft Genie'),
        item('Tuesday Tactical Takeaway Gameweek 17'), item('Gameweek 18 Waiver Wire: Draft EPL'), item('Gameweek 17 Waiver Wire: Draft EPL')]


class Tweets(unittest.TestCase):
    def go(self, t=TUE, st=None, feed=FEED, args=(), answer='b1', pushed=True, lineups=None, data=b'\x89PNG', there=(), **opts):
        self.sent, self.said, self.drawn, state = [], [], [], {} if st is None else st

        def create(network, channel, posts, ids, at=None):
            self.sent.append((network, posts, ids, at))
            if isinstance(answer, Exception):
                raise answer
            return answer

        with mock.patch.multiple(at, now=lambda: t, fpl=lambda p: BOOT, telegram=self.said.append, commit_state=lambda m: None,
                                 load_state=lambda n, d: (lineups or {}) if n == at.lt.STATE else state,
                                 save_state=lambda n, s: (state.clear(), state.update(json.loads(json.dumps(s))))), \
                mock.patch.object(at.pc, 'fetch', lambda u: data), mock.patch.dict(at.OPTS, opts), \
                mock.patch.multiple(at.lt, http=lambda u: ''.join(feed), draw=lambda card, *a, **k: self.drawn.append(card), upload=lambda p, o: 'pic',
                                    find_channel=lambda n: ('o', 'c'), buffer=lambda q: {'posts': {'edges': [{'node': n} for n in there]}}, pushed=lambda: pushed), \
                mock.patch.object(at.lt, "create", create):
            return at.main(list(args))

    def test_one_per_run_oldest_first_never_twice(self):
        st, out = {}, []
        for hour in range(13, 19):
            self.go(TUE.replace(hour=hour), st)
            out += [s[1][1].split('/post/')[1] for s in self.sent]
        self.assertEqual(out, ['Gameweek-18-Waiver-Wire:-Draft-EPL', 'Gameweek-18:-Fantrax-EPL-Trade-Advice', 'Fantrax-EPL:-Gameweek-18-Ghost-Point-Hunters',
                               'Gameweek-18-Sleepers-XI:-Draft-EPL'])

    def test_what_it_says(self):
        self.go(args=['--draft'])
        self.assertEqual(len(self.sent), 4)
        for network, (first, reply), ids, when in self.sent:
            self.assertEqual((network, len(ids), when), ('x', 1, None))
            self.assertNotIn('http', first)
            self.assertIn('@Fantrax', first)
            self.assertFalse(first.startswith('@'))
            self.assertNotRegex(first, r'[{}]|own(ed|er)|—')
        wire, trade, _, xi = [s[1][0] for s in self.sent]
        self.assertTrue(wire.startswith('🔮Gameweek 18 Waiver Wire🔮\n\n@tottiandor is here with your #DraftPL Waiver Wire targets for #GW18\n'))
        self.assertIn('\n@BantahB is here', xi)
        self.assertIn('\nDraft Genie is here', trade)                           # no account known: his name, never a guess

    def test_every_text_fits(self):
        for o in at.OPTS['articles'].values():                                  # an emoji counts as two on X
            first, _ = at.texts(38, {'link': 'x', 'writer': 'W' * 30}, o)
            self.assertLessEqual(sum(2 if ord(c) > 0x2000 else 1 for c in first), 280)
        self.assertIn('Our team is here', at.texts(38, {'link': 'x', 'writer': ''}, at.OPTS['articles']['Waiver Wire'])[0])

    def test_when(self):
        for kw in (dict(t=TUE.replace(hour=11)), dict(t=TUE.replace(hour=23)), dict(t=SAT.replace(hour=7)), dict(t=SAT.replace(hour=10)),
                   dict(enabled=False), dict(fromGameweek=19), dict(pushed=False), dict(feed=FEED[3:4] + FEED[5:]),
                   dict(lineups={'18': {'x': {'sending': '2026-12-29T13:05:00+00:00'}}})):
            self.go(**kw)
            self.assertEqual((self.sent, self.said), ([], []), kw)
        self.go(t=SAT)
        self.assertEqual(len(self.sent), 1)

    def test_no_and_maybe(self):
        st = {}
        self.go(st=st, answer=at.lt.Refused('limit'))
        self.go(st=st, answer=at.lt.Refused('limit'))
        self.assertEqual((len(self.sent), self.said), (1, []))                  # tried again, told once
        self.go(st=st, answer=RuntimeError('TimeoutError'))
        self.assertIn('look in Buffer', self.said[0])
        self.go(TUE.replace(hour=15), st)
        self.assertIn('Trade', self.sent[0][1][1])                              # the unsure one is not repeated

    def test_already_posted(self):
        link = 'https://www.thedraftsociety.com/post/Gameweek-18-Waiver-Wire:-Draft-EPL'
        reply = {'text': 'New one', 'metadata': {'thread': [{'text': 'New one'}, {'text': 'Read: ' + link}]}}
        for n in ({'text': 'Out now: ' + link, 'metadata': None}, reply, {'text': 'GW18 Waiver Wire is out', 'metadata': {}}):
            st = {}
            self.go(st=st, there=[n])
            self.assertEqual(self.sent, [])
            self.assertIn('already posted', self.said[0])
            self.go(TUE.replace(hour=15), st, there=[n])
            self.assertIn('Trade', self.sent[0][1][1])
        for text in (link + '-2', 'Gameweek 18 waiver wrap', 'Gameweek 17 Waiver Wire', 'Gameweek 1 Waiver Wire', None):
            self.go(there=[{'text': text, 'metadata': {}}])
            self.assertEqual(len(self.sent), 1, text)

    def test_pictures(self):
        self.go()
        self.assertEqual(self.drawn, [])
        for data in (b'\xff\xd8\xff\xe1..Exif\0\0NIKON', b'\x89PNG' + b'0' * at.MAX_PICTURE, b'GIF8'):
            self.go(data=data)
            self.assertIn('Waiver Wire', self.drawn[0])


if __name__ == '__main__':
    unittest.main()
