"""python test_lineups_score.py"""
import unittest
import lineups_race as lr
import lineups_score as ls

SQUAD = [(1, 'david raya martin', {'raya'}), (2, 'nico gonzalez iglesias', {'n gonzalez', 'gonzalez'}), (3, 'gabriel dos santos magalhaes', {'gabriel'}),
         (4, 'gabriel jesus', {'jesus'}), (5, 'joe gomez', {'gomez'}), (6, 'josh king', {'king'}), (7, 'jack king', {'king'})]
XI = list(range(1, 12))
GAMES = [('ARS', 'AVL', None)]


class Score(unittest.TestCase):
    def test_names(self):
        for n, i in (('David Raya', 1), ('Raya Martin (David)', 1), ('Nico González', 2), ('Gabriel', 3), ('Gabriel Magalhães', 3), ('Joseph Gomez', 5),
                     ('King', '?king'), ('J. King', '?j king'), ('Nobody', '?nobody')):
            self.assertEqual(ls.find(n, 'ARS', SQUAD), i, n)
        self.assertEqual(ls.ids(['Gabriel', 'Gabriel'], 'ARS', {'ARS': SQUAD}), ['?twice 3'] * 2)

    def test_last_look_counts_and_first_stays(self):
        st, later = {}, XI[:10] + [99]
        ls.record(st, 'tds', {'names': {('ARS', 17): XI, ('AVL', 16): XI}}, 17, GAMES, {}, '')
        self.assertEqual(list(st['17']['tds']['deadline']), ['ARS'])
        ls.record(st, 'tds', {'names': {('ARS', 17): XI}}, 17, GAMES, {}, 'yes')
        ls.record(st, 'tds', {'names': {('ARS', 17): later}}, 17, GAMES, {}, 'yes')
        self.assertEqual((st['17']['tds']['first']['ARS'], st['17']['tds']['deadline']['ARS']), (XI, later))
        ls.record(st, 'rotowire', {'names': {('AVL', 'ARS'): XI, ('CHE', 'LIV'): XI}}, 17, GAMES, {}, '')
        self.assertEqual(list(st['17']['rotowire']['deadline']), ['AVL'])

    def test_only_clubs_both_had(self):
        week = {'tds': {'deadline': {'ARS': XI, 'AVL': XI}}, 'ffs': {'deadline': {'ARS': XI[:9] + [98, 99], 'AVL': XI[:10] + ['?x']}}}
        self.assertEqual(ls.tally(week, {'ARS': XI, 'AVL': XI}, ('tds', 'ffs'), 'deadline'), {'tds': [11], 'ffs': [9]})

    def test_report(self):
        clubs = sorted(lr.lt.CLUBS)
        week = lambda: {'real': {c: XI for c in clubs}, 'tds': {'deadline': {c: XI for c in clubs}}, 'ffs': {'deadline': {c: XI[:10] + [99] for c in clubs}}}
        st = {'17': week()}
        text = ls.report(17, st, lr.NAMES, 'tds')
        self.assertIn('We v Fantasy Football Scout: this week 100.0% v 90.9%, so far 100.0% v 90.9% over 20 lineups (too early to say)', text)
        self.assertNotIn('RotoWire', text)
        st.update({'18': week(), '19': week()})
        self.assertIn('over 60 lineups (we are better)', ls.report(19, st, lr.NAMES, 'tds'))

    def test_luck(self):
        self.assertEqual(ls.compare([10, 9] * 40, [9, 10] * 40), 'no clear difference')
        self.assertEqual(ls.compare([9] * 80, [10, 9] * 40), 'they are better')

    def test_starters(self):
        boot = {'elements': [{'id': i, 'team': 1} for i in range(1, 15)]}
        live = {'elements': [{'id': i, 'stats': {'starts': int(i < 12)}} for i in range(1, 15)]}
        self.assertEqual(ls.real(boot, live, GAMES, {1: 'ARS'}), {'ARS': XI})
        self.assertEqual(ls.real(boot, live, GAMES + [('ARS', 'CHE', None)], {1: 'ARS'}), {})


if __name__ == '__main__':
    unittest.main()
