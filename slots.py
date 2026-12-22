#!/usr/bin/env python3
"""Where each Premier League starter lines up, for the predicted line-ups page on
thedraftsociety.com. Its editor picks who starts; this says where they stand.

Built from the line-ups ledger.py already saves (ledger/espn), so it makes no calls.
state/slots_history.json holds the season's line-ups from before the ledger began; it was
read once from ESPN with --backfill.
Writes state/slots.json:
  {"clubs": {"ARS": {"formation": "4-2-3-1", "xi": [name, ...]}},     the latest line-up
   "shapes": {"ARS": ["4-2-3-1", "4-3-3"]},                            formations used, newest first
   "seen":  {"ARS": {"declan rice": [["4-2-3-1", 7], ...]}}}           his slots, newest first
A slot is a place in the XI counted from 1 (the keeper), then each line of the formation
from the back, left to right as the team attacks.

    python slots.py              print every club's latest line-up in that order
    python slots.py --backfill   first read the season's earlier line-ups from ESPN (once)
"""
import glob, json, os, sys, time
from common import CFG, HERE, load_state, log, norm, now, save_state

HISTORY = 'slots_history.json'


def depth(pos):
    if pos == 'G':
        return 0
    if pos.startswith('CD') or pos in ('LB', 'RB'):
        return 1
    if pos in ('SW', 'DM'):      # ESPN's name for a lone holding midfielder
        return 2
    if pos in ('LM', 'RM') or pos.startswith('CM'):
        return 3
    if pos.startswith('AM'):
        return 4
    if pos.startswith('CF-') or pos in ('LF', 'RF'):
        return 5
    if pos == 'F':
        return 6
    raise ValueError('unknown position %s' % pos)


def side(pos):
    if pos in ('LB', 'LM', 'LF'):
        return -2
    if pos in ('RB', 'RM', 'RF'):
        return 2
    return -1 if pos.endswith('-L') else 1 if pos.endswith('-R') else 0


def in_order(formation, players):
    """The 11 starters' names in slot order. ValueError if ESPN's line-up does not add up."""
    lines = [int(n) for n in (formation or '').split('-')]
    xi = [p for p in players if p.get('starter')]
    if len(xi) != 11 or sum(lines) != 10:
        raise ValueError('%d starters in %s' % (len(xi), formation))
    xi.sort(key=lambda p: depth(p['pos']))
    if depth(xi[0]['pos']) != 0 or depth(xi[1]['pos']) == 0:
        raise ValueError('not exactly one keeper')
    out, i = [], 0
    for n in [1] + lines:
        out += [p['name'] for p in sorted(xi[i:i + n], key=lambda p: side(p['pos']))]
        i += n
    return out


def lineups(match):
    """[[club code, formation, names in slot order]] of one saved match."""
    codes = {norm(v): k for k, v in CFG['clubNames'].items()}
    out = []
    for r in match.get('rosters') or []:
        club = codes.get(norm(r.get('team')))
        if not club:
            continue
        try:
            out.append([club, r['formation'], in_order(r['formation'], r['players'])])
        except (ValueError, AttributeError, KeyError) as e:
            log('slots: skipped', r.get('team'), match.get('matchId'), e)
    return out


def saved():
    """{match id: [kickoff, lineups]} from the history and the ledger."""
    out = dict(load_state(HISTORY, {}))
    for path in glob.glob(os.path.join(HERE, 'ledger', 'espn', '*.json')):
        with open(path, encoding='utf-8') as f:
            m = json.load(f)
        out[m['matchId']] = [m['kickoff'], lineups(m)]
    return out


def build(matches):
    clubs, shapes, seen = {}, {}, {}
    for _, teams in sorted(matches.values(), key=lambda x: x[0], reverse=True):      # newest first
        for club, formation, xi in teams:
            clubs.setdefault(club, {'formation': formation, 'xi': xi})
            if formation not in shapes.setdefault(club, []):
                shapes[club].append(formation)
            for i, name in enumerate(xi):
                slots = seen.setdefault(club, {}).setdefault(norm(name), [])
                if [formation, i + 1] not in slots:
                    slots.append([formation, i + 1])
    return {'clubs': clubs, 'shapes': shapes, 'seen': seen}


def backfill():
    """The season's finished Premier League matches that are not saved yet, from ESPN."""
    import espn, live
    hist, have = load_state(HISTORY, {}), saved()
    today = now().strftime('%Y%m%d')
    days = sorted({f['kickoff_time'][:10].replace('-', '') for f in live.fixtures()})
    days = [d for d in days if d <= today]
    for day in days:
        for e in espn.get('eng.1/scoreboard?dates=' + day).get('events', []):
            done = ((e.get('status') or {}).get('type') or {}).get('completed')
            if not done or len(have.get(e['id'], [0, []])[1]) == 2:
                continue
            s = espn.get('eng.1/summary?event=' + e['id'])
            rosters = [{'team': (r.get('team') or {}).get('displayName'), 'formation': r.get('formation'),
                        'players': [{'name': (a.get('athlete') or {}).get('displayName'), 'starter': a.get('starter'),
                                     'pos': (a.get('position') or {}).get('abbreviation')}
                                    for a in r.get('roster') or []]} for r in s.get('rosters') or []]
            hist[e['id']] = [e['date'], lineups({'matchId': e['id'], 'rosters': rosters})]
            time.sleep(0.3)
    save_state(HISTORY, hist)
    log('slots: %d earlier matches' % len(hist))


def update():
    """Run by injuries.py. Writes only when a new line-up has changed something."""
    new = build(saved())
    if new['clubs'] and new != load_state('slots.json', {}):
        save_state('slots.json', new)
        log('slots: %d clubs' % len(new['clubs']))
    return new


if __name__ == '__main__':
    if '--backfill' in sys.argv:
        backfill()
    for code, c in sorted(update()['clubs'].items()):
        print(code, c['formation'], ' | '.join(c['xi']))
