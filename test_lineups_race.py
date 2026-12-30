"""python test_lineups_race.py"""
import json, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_race as lr

UTC = timezone.utc
T0 = datetime(2026, 12, 27, 9, tzinfo=UTC)
CODES = sorted(lr.lt.CLUBS)
PAIRS = list(zip(CODES[::2], CODES[1::2]))
LAST = list(zip(CODES[::2], CODES[3::2] + CODES[1:2]))       # last week's opponents
BOOT = {'teams': [], 'elements': [], 'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2026-12-29T18:00:00Z'}]}


def xi(gw, week):
    """our page: gameweek shown, and a fingerprint per club that depends on `week`"""
    return {'xi': {c: (gw, week + c) for c in CODES}}


def ffs(pairs, week):
    return {'xi': {c: (o, week + c) for h, a in pairs for c, o in ((h, a), (a, h))}}


class Race(unittest.TestCase):
    def go(self, st, hour, us=None, rotowire=(), **kw):
        got = {'tds': us or xi(17, 'old'), 'rotowire': {'games': list(rotowire)}, 'hub': {'gw': {}}, 'ffs': ffs(LAST, 'old'), 'gambler': {'games': []}, **kw}

        def reader(v):
            def f():
                if isinstance(v, Exception):
                    raise v
                return v
            return f
        said = []
        with mock.patch.multiple(lr, now=lambda: T0 + timedelta(hours=hour), fpl=lambda p: BOOT if p.startswith('boot') else [], telegram=said.append,
                                 commit_state=lambda m: None, load_state=lambda n, d: st if n == lr.STATE else {}, SOURCES={k: reader(v) for k, v in got.items()},
                                 save_state=lambda n, s: json.dumps(s)), \
                mock.patch.object(lr.lt, 'matches', lambda b, f, g: [(h, a, None) for h, a in PAIRS]):
            lr.main([])
        return said

    def test_first(self):
        st = {}
        for h, us in enumerate([None, xi(18, 'old'), xi(18, 'new'), xi(18, 'new')]):     # opponents first, players later
            self.assertEqual(self.go(st, h, us), [])
        self.assertEqual(st['18']['tds']['at'][11:13], '12')                             # the second look at the same lineups
        self.go(st, 5, xi(18, 'new'))
        self.go(st, 6, xi(18, 'new'), PAIRS)
        said = self.go(st, 60, xi(18, 'new'), PAIRS)
        self.assertIn('We were first.', said[0])
        self.assertIn('First in 1 of 1', said[0])
        self.assertEqual(self.go(st, 61), [])                                            # told once

    def test_beaten(self):
        st = {}
        self.go(st, 0)
        self.assertEqual(self.go(st, 1, rotowire=PAIRS[:4]), [])                         # a few matches are not the gameweek
        self.assertIn('RotoWire has all', self.go(st, 2, rotowire=PAIRS)[0])
        self.assertEqual(self.go(st, 3, rotowire=PAIRS), [])
        self.go(st, 4, xi(18, 'new'), PAIRS)
        self.go(st, 5, xi(18, 'new'), PAIRS)
        self.assertIn('not first: RotoWire', self.go(st, 60)[0])

    def test_same_hour_is_not_a_win_or_a_loss(self):
        st = {}
        self.go(st, 0)
        self.go(st, 1, xi(18, 'new'), PAIRS)
        self.go(st, 2, xi(18, 'new'), PAIRS)
        self.assertIn('Too close to call against RotoWire.', self.go(st, 60)[0])

    def test_unread_site_is_never_beaten(self):
        st = {}
        for h, us in enumerate([None, xi(18, 'new'), xi(18, 'new'), xi(18, 'new')]):
            self.go(st, h, us, hub=ValueError('changed') if h else {'gw': {}})
        self.assertIn('Too close to call against Fantasy Football Hub', self.go(st, 60)[0])

    def test_last_weeks_lineups_do_not_count(self):
        st = {}
        self.go(st, 0)
        self.go(st, 1, ffs=ffs(PAIRS, 'old'))
        self.assertNotIn('at', st['18']['ffs'])
        self.go(st, 2, ffs=ffs(PAIRS, 'new'))
        self.assertIn('at', st['18']['ffs'])

    def test_half_edited_does_not_count(self):
        st = {}
        self.go(st, 0)
        for h, w in ((1, 'a'), (2, 'b'), (3, 'c')):
            self.go(st, h, xi(18, w))
            self.assertNotIn('at', st['18']['tds'])

    def test_clubs(self):
        for n, c in (('Nott\u2019m Forest', 'NOT'), ('Leeds', 'LEE'), ('Hull', 'HUL'), ('Brighton &amp; Hove Albion', 'BHA'), ('Brighton and Hove Albion', 'BHA'),
                     ('BRE', 'BRF'), ('nfo', 'NOT'), ('Man Utd', 'MUN'), ('Man United', 'MUN'), ('Spurs', 'TOT'), ('Tottenham Hotspur', 'TOT')):
            self.assertEqual(lr.club(n), c)
        for n in ('Man', 'Manchester', 'Burnley'):
            self.assertRaises(ValueError, lr.club, n)

    def test_changed_page_is_an_error(self):
        for f in (lr.read_hub, lr.read_ffs, lr.read_gambler):
            self.assertRaises(ValueError, f, '<html>new design</html>')

    def late(self, looks, whistle=2):
        """looks: per hour {site: (state of the first race, players per club)}; the match before ends just before look `whistle`"""
        week = {}
        for h, sites in enumerate(looks):
            t = T0 + timedelta(hours=h)
            for s, (there, xis) in sites.items():
                m = week.setdefault(s, {})
                if not m.get('at'):
                    m['at' if there else 'before'] = lr.stamp(t)
                lr.after_whistle(week, s, xis, h >= whistle, t)
        return {s: m['late'].get('at', '')[11:13] for s, m in week.items() if isinstance(m, dict)}, week

    def test_after_the_whistle(self):
        a, one = {c: [c] for c in CODES}, {c: [c] for c in CODES}
        one['ARS'] = ['x']
        up, no = (True, a), (False, {})
        got, week = self.late([{'tds': no, 'rotowire': up, 'hub': up, 'gambler': (True, {})}] * 3
                              + [{'tds': up, 'rotowire': up, 'hub': (True, one), 'gambler': (True, {})}])
        self.assertEqual(got, {'tds': '12', 'rotowire': '', 'hub': '12', 'gambler': ''})      # untouched since: not in this race
        late = {s: week[s]['late'] for s in got}
        self.assertEqual([lr.versus(late['tds'], late[s]) for s in ('rotowire', 'hub', 'gambler')], [1, 0, 0])
        self.assertIn('not changed since', lr.late_line('rotowire', week['rotowire']))
        self.assertIn('not known', lr.late_line('gambler', week['gambler']))

    def test_ours_up_before_the_whistle(self):
        a, one, new = {c: [c] for c in CODES}, {c: [c] for c in CODES}, {c: [c, 2] for c in CODES}
        one['ARS'] = ['x']
        looks = lambda *xs: [{'tds': (True, x)} for x in xs]
        self.assertEqual(self.late(looks(a, a, a, one, one))[0], {'tds': ''})                   # a small fix is not a new set
        self.assertEqual(self.late(looks(a, a, new, new))[0], {'tds': ''})                      # may be from before the whistle
        self.assertEqual(self.late(looks(a, a, a, new))[0], {'tds': ''})                        # maybe half edited
        self.assertEqual(self.late(looks(a, a, a, new, new))[0], {'tds': '13'})
        self.assertEqual(self.late([{'tds': (False, {})}] * 2 + looks(a, a))[0], {'tds': ''})   # the first of its two looks was before

    def test_both_races_are_reported(self):
        st = {}
        real = lr.after_whistle
        with mock.patch.object(lr, 'after_whistle', lambda w, s, x, o, t: real(w, s, x, True, t)):
            self.go(st, 0)
            self.go(st, 1, xi(18, 'new'))
            self.go(st, 2, xi(18, 'new'))
            self.go(st, 3, xi(18, 'new'), PAIRS)
        said = self.go(st, 60)[0]
        self.assertIn('First after the whistle in 1 of 1', said)
        self.assertEqual(st['18']['lateResult'], 'first')


if __name__ == '__main__':
    unittest.main()
