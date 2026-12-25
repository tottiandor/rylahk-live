"""python test_week_posts.py"""
import os, unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock
import lineups_thread as lt
import stories
import top_player as tp
import week_posts as wp

UTC = timezone.utc
ST = dict.fromkeys(tp.STATS, 0)


def man(i, pos, kp, club='ARS', **st):
    st = {**ST, 'KP': kp, **st}
    return {'id': str(i), 'name': 'Man N%d' % i, 'club': club, 'pos': pos, 'games': 1, 'st': st,
            'pts': float(sum(tp.worth(pos, k) * n for k, n in st.items()))}


def squad(**best):
    """Six of each position, all on 2 points, and the ones in best (position: how many) on 20."""
    out = [man(100 * j + i, pos, 10 if i < best.get(pos, 0) else 1) for j, pos in enumerate('GDMF') for i in range(6)]
    return sorted(out, key=lambda p: (-p['pts'], p['name']))


def at(*a):
    return datetime(*a, tzinfo=UTC)


class When(unittest.TestCase):
    def day(self, last, deadline):
        d = wp.days([('ARS', 'CHE', last)], deadline)
        return d['team'], d['ghosters']

    def test_sunday_finish(self):
        self.assertEqual(self.day(at(2027, 1, 24, 16, 30), at(2027, 1, 30, 11)), (date(2027, 1, 25), date(2027, 1, 26)))

    def test_monday_night_keeps_wednesday_free(self):
        self.assertEqual(self.day(at(2026, 12, 21, 20), at(2026, 12, 26, 11)), (date(2026, 12, 22), date(2026, 12, 22)))

    def test_deadline_on_tuesday(self):
        self.assertEqual(self.day(at(2026, 12, 27, 19), at(2026, 12, 29, 18)), (date(2026, 12, 28), date(2026, 12, 28)))

    def test_last_gameweek(self):
        self.assertEqual(self.day(at(2027, 5, 30, 15), None), (date(2027, 5, 31), date(2027, 6, 1)))

    def test_slot(self):
        d = date(2026, 12, 28)
        self.assertIsNone(wp.slot('team', d, at(2026, 12, 28, 12, 59)))
        self.assertEqual(wp.slot('team', d, at(2026, 12, 28, 13, 5)), at(2026, 12, 28, 14))
        self.assertEqual(wp.slot('team', d, at(2026, 12, 28, 18)), at(2026, 12, 28, 18, 10))
        self.assertIsNone(wp.slot('team', d, at(2026, 12, 28, 21)))
        self.assertIsNone(wp.slot('team', d, at(2026, 12, 29, 14)))
        self.assertIsNone(wp.slot('ghosters', d, at(2026, 12, 28, 14)))


class Who(unittest.TestCase):
    def shape(self, **best):
        xi = wp.best_xi(squad(**best))
        self.assertEqual(sum(map(len, xi)), 11)
        return tuple(map(len, xi[1:]))

    def test_formations(self):
        self.assertEqual(self.shape(D=5, M=4), (5, 4, 1))
        self.assertEqual(self.shape(M=5, F=2, D=3), (3, 5, 2))
        self.assertEqual(self.shape(F=6, D=4, M=3), (4, 3, 3))      # never four forwards
        self.assertEqual(self.shape(D=6, F=3), (5, 2, 3))

    def test_ghosters(self):
        ps = [man(1, 'M', 9, G=1), man(2, 'M', 9, AT=1), man(3, 'D', 9, CS=1), man(4, 'M', 9, CS=1), man(5, 'G', 9),
              man(6, 'F', 9, CS=1), man(7, 'M', 8), man(8, 'D', 7, GA=1), man(9, 'M', 6), man(10, 'D', 5), man(11, 'F', 4)]
        self.assertEqual([p['id'] for p in wp.ghosters(ps)], ['6', '7', '8', '9', '10'])
        with self.assertRaises(tp.NotReady):
            wp.ghosters(ps[:8])

    def test_every_club_must_be_in(self):
        ps = [man(i, 'M', 1, club) for i, club in enumerate(['ARS'] * 11 + ['CHE'] * 10)]
        with self.assertRaisesRegex(tp.NotReady, 'CHE$'):
            wp.check(ps, [('ARS', 'CHE', None)])
        wp.check(ps + [man(99, 'M', 1, 'CHE')], [('ARS', 'CHE', None)])

    def test_wrong_points_or_club_stop_it(self):
        for wrong in ({'pts': 3.0}, {'club': 'RMA'}):
            with self.assertRaises(tp.NotReady):
                wp.data('ghosters', 17, [[{**man(1, 'M', 2), **wrong}]])

    def test_same_surname(self):
        self.assertEqual(wp.names([{'name': 'Bruno Fernandes'}, {'name': 'Mateus Fernandes'}, {'name': 'Cole Palmer'}]), ['B. Fernandes', 'M. Fernandes', 'Palmer'])


class Words(unittest.TestCase):
    def test_x_is_short_and_instagram_names_everyone(self):
        ps = squad(D=4, M=4)
        for p in ps:
            p['name'] = 'Bartholomew Longsurname-Hyphen%s' % p['id']
        for kind, lines in (('team', wp.best_xi(ps)), ('ghosters', [wp.ghosters(ps)])):
            self.assertLessEqual(len(wp.text('x', kind, 17, lines)), 280)
            words = wp.text('instagram', kind, 17, lines)
            self.assertTrue(all(p['name'] in words for line in lines for p in line))
            self.assertLess(len(words), 2200)


class Run(unittest.TestCase):
    """Monday 28 December, one match in the gameweek, Buffer pretending."""
    BOOT = {'teams': [{'id': 1, 'short_name': 'ARS'}, {'id': 2, 'short_name': 'CHE'}], 'events': [{'id': 17, 'deadline_time': '2026-12-26T11:00:00Z'}, {'id': 18, 'deadline_time': '2027-01-02T11:00:00Z'}]}
    FIX = [{'event': 17, 'team_h': 1, 'team_a': 2, 'kickoff_time': '2026-12-27T19:00:00Z', 'finished_provisional': True}]

    def go(self, t, st, create=None, pushed=True, players=None):
        self.story = []
        told, made = [], mock.Mock(side_effect=create or (lambda *a: 'id'))
        players = players if players is not None else squad() + [man(900 + i, 'M', 0, 'CHE') for i in range(11)]
        with mock.patch.object(wp, 'now', lambda: t), mock.patch.object(wp, 'fpl', lambda p: self.BOOT if 'boot' in p else self.FIX), \
                mock.patch.object(tp, 'scorers', lambda *a: players), mock.patch.object(wp, 'draw'), mock.patch.object(wp, 'create', made), \
                mock.patch.object(lt, 'find_channel', lambda n: ('o', n)), mock.patch.object(lt, 'upload', lambda *a: 'asset'), mock.patch.object(lt, 'pushed', lambda: pushed), \
                mock.patch.object(wp, 'load_state', lambda *a: st), mock.patch.object(wp, 'save_state', lambda n, o: st.update(o)), \
                mock.patch.object(stories, 'slides', lambda org, channel, files, words, at: self.story.append((channel, len(files), at)) or ''), \
                mock.patch.object(wp, 'commit_state'), mock.patch.object(wp, 'telegram', told.append):
            return wp.main([]), made.call_args_list, told

    def test_each_goes_out_once(self):
        st = {}
        code, made, told = self.go(at(2026, 12, 28, 13, 40), st)
        self.assertEqual((code, [c.args[0] for c in made], len(told)), (0, ['x', 'instagram'], 2))
        self.assertEqual(made[0].args[5], at(2026, 12, 28, 14))
        self.assertIn('Team of the Week', made[0].args[2])
        self.assertEqual(self.story, [('instagram', 1, at(2026, 12, 28, 14))])
        self.assertEqual(self.go(at(2026, 12, 28, 14, 40), st)[1:], ([], []))
        self.assertEqual(self.go(at(2026, 12, 29, 14), st)[1], [])
        self.assertIn('Ghosters', self.go(at(2026, 12, 29, 16, 30), st)[1][0].args[2])
        self.assertEqual(self.go(at(2026, 12, 29, 17, 30), st)[1], [])

    def test_timeout_is_never_retried_but_a_refusal_is(self):
        st = {}
        self.go(at(2026, 12, 28, 14), st, TimeoutError())
        self.assertEqual(self.story, [])
        self.assertEqual(self.go(at(2026, 12, 28, 15), st)[1], [])
        st = {}
        self.go(at(2026, 12, 28, 14), st, lt.Refused('no'))
        self.assertEqual(len(self.go(at(2026, 12, 28, 15), st)[1]), 2)

    def test_state_not_saved_means_not_sent(self):
        self.assertEqual(self.go(at(2026, 12, 28, 14), {}, pushed=False)[1], [])

    def test_missing_scores_wait_and_are_told_at_the_end(self):
        code, made, told = self.go(at(2026, 12, 28, 15), {}, players=squad())
        self.assertEqual((code, made, told), (1, [], []))
        self.assertEqual(len(self.go(at(2026, 12, 28, 20, 30), {}, players=squad())[2]), 1)


if __name__ == '__main__':
    unittest.main()
