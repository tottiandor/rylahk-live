"""python test_top_player.py"""
import json, os, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import lineups_thread as lt
import stories
import top_player as tp

UTC = timezone.utc
WED = datetime(2026, 12, 23, 12, 10, tzinfo=UTC)
KO = datetime(2026, 12, 19, 12, 30, tzinfo=UTC)
ST = dict.fromkeys(tp.STATS, 0)
BARNES = {'id': '04abn', 'name': 'Harvey Barnes', 'club': 'NEW', 'pos': 'M', 'pts': 41.25, 'games': 1,
          'st': {**ST, 'G': 2, 'KP': 4, 'AT': 1, 'SOT': 3, 'Int': 1, 'CoS': 1, 'AER': 2, 'ACNC': 1, 'CLR': 1, 'DIS': 2}}
OTHER = {**BARNES, 'id': 'x', 'name': 'Next Man', 'pts': 30}
BOOT = {'events': [{'id': 16, 'finished': True}, {'id': 17, 'finished': False}], 'teams': [{'id': 1, 'short_name': 'BRE'}, {'id': 2, 'short_name': 'NEW'}]}
FIX = [{'event': 16, 'team_h': 1, 'team_a': 2, 'team_h_score': 1, 'team_a_score': 4, 'kickoff_time': '2026-12-19T12:30:00Z'}]
XX = [[13, 28, 21.2], [14, 12.5, 17.7], [15, 4, 7.1], [16, 41.25, 16.5]]


class Match(unittest.TestCase):
    """On the real record of Brentford v Newcastle, 19 December 2026."""
    def test_every_point_has_its_place(self):
        d = tp.build(16, BARNES, 'BRF', 'NEW', KO, 'Brentford 1-4 Newcastle', None)
        self.assertAlmostEqual(sum(s[1] for e in d['ev'] for s in e['st']), 41.25)
        self.assertEqual([e['at'] for e in d['ev'] if e.get('mark') == 'goal'], ["34'", "51'"])
        self.assertEqual([e['title'] for e in d['ev'] if e.get('mark') == 'assist'], ['Assist for Joelinton'])
        self.assertEqual([e['c'] for e in d['ev']], sorted(e['c'] for e in d['ev']))
        self.assertEqual((d['xx'], d['season'], d['beats']), ('', [], []))

    def test_wrong_points_or_goals_stop_it(self):
        with self.assertRaises(tp.NotReady):
            tp.rows({**BARNES, 'pts': 40})
        with self.assertRaises(tp.NotReady):
            tp.build(16, {**BARNES, 'pts': 32.25, 'st': {**BARNES['st'], 'G': 1}}, 'BRF', 'NEW', KO, '', None)

    def test_player_nobody_logged_is_shown_at_full_time(self):
        with mock.patch.object(tp, 'logged', return_value={}):
            d = tp.build(16, BARNES, 'BRF', 'NEW', KO, '', None)
        self.assertAlmostEqual(sum(s[1] for e in d['ev'] for s in e['st']), 41.25)
        self.assertEqual(d['ev'][-1]['at'], 'FT')

    def test_unknown_player_stops_it(self):
        with self.assertRaises(tp.NotReady):
            tp.build(16, {**BARNES, 'id': 'nobody', 'name': 'Nobody Atall'}, 'BRF', 'NEW', KO, '', None)

    def test_first_goal_against_is_free(self):
        self.assertEqual(tp.rows({'name': 'k', 'pos': 'G', 'pts': 2, 'st': {**ST, 'Sv': 2, 'GA': 1}}), [['saves', 2, 4, 'Sv'], ['extra goal against', 1, -2, 'GA']])

    def test_pitchapi_trouble_only_costs_the_extras(self):
        with mock.patch.dict(os.environ, PITCHAPI_KEY='k'), mock.patch('urllib.request.urlopen', side_effect=OSError('secret k')):
            self.assertIsNone(tp.build(16, BARNES, 'BRF', 'NEW', KO, '', None)['heat'])


class Numbers(unittest.TestCase):
    LOG = [(16, 41.25), (15, 4.0), (14, 12.5), (13, 28.0)]

    def test_pairs_newest_first(self):
        self.assertEqual(tp.pair('41.25/16.5, 4/7.1 12.5/17.7 28/21.2', self.LOG, 16), XX)
        self.assertEqual(tp.pair('41.25/16.5', self.LOG, 16), [[16, 41.25, 16.5]])

    def test_shifted_or_old_numbers_are_refused(self):
        for words, gw in (('4/7.1 12.5/17.7', 16), ('41.25/16.5', 17), ('', 16), ('41.25/165', 16), ('41.25/1 4/1 12.5/1 28/1 1/1', 16)):
            with self.assertRaises(tp.NotReady):
                tp.pair(words, self.LOG, gw)

    def test_beats(self):
        b = tp.beats([[9, .5, 8.4], [10, 4.75, 13.2], [11, 15.75, 9.4], [12, 12, 13.3], [13, 28, 21.2]])
        self.assertEqual([x[0] for x in b], [[10], [11, 12, 13]])
        self.assertEqual(tp.beats(XX), [])


    def test_kept_as_soon_as_the_matches_are_played(self):
        f = lambda gw, done: {'event': gw, 'finished_provisional': done}
        self.assertEqual(tp.played_out([f(16, True), f(17, True), f(17, True), f(18, True), f(18, False), f(None, False)]), 17)


class Text(unittest.TestCase):
    def test_words(self):
        d = tp.build(16, BARNES, 'BRF', 'NEW', KO, 'Brentford 1-4 Newcastle', XX)
        x, i = (tp.text(n, d, [OTHER] * 4) for n in tp.NETWORKS)
        self.assertLessEqual(len(x), 280)
        for t in (x, i):
            self.assertTrue(t.startswith('Harvey Barnes'))
            self.assertIn('16.5', t)
            self.assertNotIn('\n\n\n', t)
            self.assertNotIn('XXPts', tp.text('x', {**d, 'xx': ''}, []))
        for w in ('Premier League', 'draft', 'waivers', 'Fantrax'):
            self.assertIn(w, i)


    def test_short_match_and_accents(self):
        d = {'gw': 17, 'top': 'top', 'name': tp.full('Joao Pedro'), 'pts': 34, 'score': '', 'xx': '', 'rows': [['goal', 'goals', 3, 27], ['time dispossessed', 'times dispossessed', 1, -.5]]}
        t = tp.text('instagram', d, [])
        self.assertTrue(t.startswith('João Pedro'))
        self.assertNotIn('smaller', t)


class Tie(unittest.TestCase):
    def test_level_on_points(self):
        a, b, c = ({**BARNES, 'id': i, 'pts': n} for i, n in (('a', 36), ('b', 36), ('c', 35)))
        kept = {'a': [[18, 36, 15]], 'b': [[18, 36, 20]]}
        self.assertEqual(tp.first([a, b, c], kept), (b, True))
        self.assertEqual(tp.first([a, b, c], {'b': [[18, 36, 2]]}), (b, True))
        self.assertEqual(tp.first([a, b, c], {}), (a, True))
        self.assertEqual(tp.first([a, c], kept), (a, False))


class Run(unittest.TestCase):
    def go(self, args=(), t=WED, state=None, xx=None, best=None, **over):
        store, create = {tp.STATE: state or {}, tp.XX: xx or {}}, mock.Mock(**{'return_value': 'id', 'side_effect': None, **over})
        with mock.patch.multiple(tp, now=lambda: t, fpl=lambda p: BOOT if 'boot' in p else FIX, scorers=lambda *a: best or [BARNES, OTHER], commit_state=mock.Mock(),
                                 load_state=lambda n, d: store.get(n, d), save_state=lambda n, v: store.__setitem__(n, json.loads(json.dumps(v))), log=mock.Mock(),
                                 telegram=mock.DEFAULT, video=mock.DEFAULT) as m, mock.patch.object(tp, 'create', create), \
                mock.patch.multiple(lt, find_channel=lambda n: ('o', n), upload=lambda *a: 'asset', pushed=lambda: True):
            self.story = []
            with mock.patch.object(stories, 'create', lambda *a: self.story.append(a)):
                r = tp.main(list(args))
            return r, create, m['telegram'], store

    def test_wednesday_at_one(self):
        r, create, tg, store = self.go()
        self.assertEqual((r, [c.args[0] for c in create.call_args_list]), (0, ['x', 'instagram']))
        self.assertEqual({c.args[4] for c in create.call_args_list}, {datetime(2026, 12, 23, 13, tzinfo=UTC)})
        self.assertIn('without XXPts', tg.call_args.args[0])
        self.assertIn('in the Story', tg.call_args.args[0])
        self.assertEqual(self.story, [('instagram', [{'video': {'id': 'asset'}}], datetime(2026, 12, 23, 13, tzinfo=UTC))])
        self.assertEqual(self.go(state=store[tp.STATE])[1].call_count, 0)

    def test_extra_day(self):
        friday = WED + timedelta(days=2)
        self.assertEqual(self.go(t=friday)[1].call_count, 0)
        with mock.patch.dict(tp.OPTS, alsoOn=['2026-12-25']):
            self.assertEqual(self.go(t=friday)[1].call_args.args[4], datetime(2026, 12, 25, 13, tzinfo=UTC))
            self.assertEqual(self.go(t=friday + timedelta(days=1))[1].call_count, 0)

    def test_other_times(self):
        for t in (WED - timedelta(days=1), WED - timedelta(hours=2), WED + timedelta(hours=9), WED + timedelta(days=14)):
            self.assertEqual(self.go(t=t)[1].call_count, 0)
        self.assertEqual(self.go(t=WED + timedelta(hours=4))[1].call_args.args[4], WED + timedelta(hours=4, minutes=10))

    def test_xxpts_of_this_player_and_gameweek_only(self):
        for kept, there in (({'gw': 16, 'players': {'04abn': XX}}, True), ({'gw': 15, 'players': {'04abn': XX}}, False), ({'gw': 16, 'players': {'x': XX}}, False)):
            self.assertEqual('XXPts' in self.go(xx=kept)[1].call_args_list[0].args[2], there)

    def test_lost_answer_is_never_sent_again(self):
        r, create, tg, store = self.go(side_effect=RuntimeError('timeout'))
        self.assertEqual((r, create.call_count), (1, 2))
        self.assertEqual(self.go(state=store[tp.STATE])[1].call_count, 0)

    def test_refused_is_tried_again(self):
        store = self.go(side_effect=lt.Refused('no'))[3]
        self.assertEqual(self.go(state=store[tp.STATE])[1].call_count, 2)

    def test_joint_top_scorer_is_called_that(self):
        words = [c.args[2] for c in self.go(best=[BARNES, {**OTHER, 'pts': 41.25}])[1].call_args_list]
        self.assertTrue(all('joint top' in w for w in words))
        self.assertIn('Next Man (41.25)', words[1])
        self.assertNotIn('joint', self.go()[1].call_args.args[2])

    def test_two_matches_stop_it(self):
        r, create, tg, _ = self.go(best=[{**BARNES, 'games': 2}])
        self.assertEqual((r, create.call_count, tg.call_count), (1, 0, 1))

    def test_draft_keeps_no_state(self):
        r, create, tg, store = self.go(['--draft'], t=WED - timedelta(days=1))
        self.assertEqual((create.call_count, store[tp.STATE], tg.call_count), (2, {}, 0))


if __name__ == '__main__':
    unittest.main()
