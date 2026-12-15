"""Temporary test on a GitHub runner: espn.run() replayed at Hull v Spurs, 14 Dec 2026,
21:30 UTC (two injury subs: Adarabioyo 45', McBurnie 56'), printing instead of sending.
Two made-up players are added to your team so the injury alerts have someone to fire for."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import datetime, timezone
import common, espn, ledger
T = datetime(2026, 12, 14, 21, 30, tzinfo=timezone.utc)
espn.now = lambda: T
real = espn.roster
def roster(lg, team):
    r = real(lg, team)
    r['players'] = dict(r['players'], test1={'name': 'Oliver McBurnie', 'club': 'HUL'},
                        test2={'name': 'Tosin Adarabioyo', 'club': 'TOT'}, test3={'name': 'Pedro Porro', 'club': 'TOT'})
    return r
espn.roster = roster
read = espn.run(dry=True)
print('read', {k: (m['home'], m['away']) for k, (m, s) in read.items()})
print('ids learnt', len(espn.load_state('espn.json', {})['ids']))
ledger.now = lambda: T
book = ledger.Ledger()
book.matches(read)
for f in os.listdir(os.path.join(ledger.ROOT, 'espn')):
    print('ledger file', f, os.path.getsize(os.path.join(ledger.ROOT, 'espn', f)))
print('second run, nothing new expected:')
espn.run(dry=True)
print('rotowire lineups:', [(g['home'], g['away'], g['confirmed'], len(g['homeXI']), len(g['homeOut'])) for g in espn.rotowire.lineups()][:12])
