"""One-off: where every player on the list started, per competition and season, from ESPN line-ups."""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import espn
from common import norm
import slots
T0 = time.time()
want = {norm(r[0]).split()[-1] for r in json.load(open('tmp/roster.json'))} | {w for r in json.load(open('tmp/roster.json')) for w in norm(r[0]).split() if len(w) > 4}
JOBS = [(l, '20250725', '20260601') for l in ('eng.1', 'eng.2', 'esp.1', 'ger.1', 'ita.1', 'fra.1', 'por.1', 'ned.1', 'bel.1', 'uefa.champions', 'uefa.europa')] + \
       [(l, '20260725', '20261222') for l in ('eng.1', 'eng.2', 'eng.league_cup', 'uefa.champions', 'uefa.europa', 'uefa.europa.conf')] + \
       [('fifa.world', '20260610', '20260720')]
def days(a, b):
    d, e = (datetime.strptime(x, '%Y%m%d') for x in (a, b))
    while d <= e:
        yield d.strftime('%Y%m%d'); d += timedelta(1)
def ev(j):
    l, d = j
    try:
        return [(l, d, e['id']) for e in espn.get('%s/scoreboard?dates=%s' % (l, d)).get('events', []) if ((e.get('status') or {}).get('type') or {}).get('completed')]
    except Exception:
        return []
out, bad, seen = {}, {}, set()
def summ(j):
    if time.time() - T0 > 1500: return j, None
    try: return j, espn.get('%s/summary?event=%s' % (j[0], j[2]))
    except Exception: return j, None
with ThreadPoolExecutor(6) as ex:
    evs = sorted({x for r in ex.map(ev, [(l, d) for l, a, b in JOBS for d in days(a, b)]) for x in r})
    print('matches', len(evs), int(time.time() - T0), flush=True)
    fail = 0
    for (l, d, i), s in ex.map(summ, evs):
        if not s: fail += 1; continue
        for r in s.get('rosters') or []:
            team, f, ps = (r.get('team') or {}).get('displayName'), r.get('formation'), r.get('roster') or []
            P = [{'name': (a.get('athlete') or {}).get('displayName') or '', 'id': (a.get('athlete') or {}).get('id'), 'starter': a.get('starter'), 'pos': (a.get('position') or {}).get('abbreviation') or ''} for a in ps]
            key = {p['name']: p for p in P}
            slot = {}
            try: slot = {n: k + 1 for k, n in enumerate(slots.in_order(f, P))}
            except Exception as e: bad[str(e)] = bad.get(str(e), 0) + 1
            for p in P:
                if not p['id'] or not (set(norm(p['name']).split()) & want): continue
                o = out.setdefault(p['id'], {'name': p['name'], 'teams': {}, 'at': {}})
                o['teams'][team] = max(o['teams'].get(team, ''), d)
                if p['starter'] and p['name'] in slot:
                    k = '%s|%s|%s' % ('now' if d >= '20260725' else 'old', f, slot[p['name']])
                    o['at'][k] = o['at'].get(k, 0) + 1
print('failed', fail, 'bad', bad, 'players', len(out), int(time.time() - T0))
json.dump(out, open('tmp/evidence.json', 'w'), ensure_ascii=False, separators=(',', ':'))
