#!/usr/bin/env python3
"""Real positions of Premier League players, for the predicted line-ups page on
thedraftsociety.com. Its editor picks who starts; this says what each man plays and which
formations his club uses. Fantrax positions play no part in it.

positions.json is the locked book: {club: {normalised name: {name, roles, side, from}}}.
  roles  what he has really played, most often first, with its share: [["DM", 0.8], ["CM", 0.2]]
         (GK LB CB RB LWB RWB DM CM AM LW RW ST; this season's starts count three times)
  side   -1 left to 1 right, for the central roles
The bot never changes an entry. Edit it by hand to correct one.

After every match update() writes state/slots.json from the line-ups ledger.py has saved
(no calls): the book, plus anyone new who has started a game ("added"), each club's formations
this season, newest first ("shapes"), each man's last three spots ("last"), and men whose last starts disagree with the book
("moved"), for a person to look at.

    python slots.py              print what is new
    python slots.py --backfill   first read the season's earlier line-ups from ESPN (once,
                                 into state/slots_history.json)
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
    if pos in ('LM', 'RM') or pos.startswith('CM') or pos in ('LCM', 'RCM'):
        return 3
    if pos.startswith('AM'):
        return 4
    if pos.startswith('CF-') or pos in ('LF', 'RF', 'LCF', 'RCF'):
        return 5
    if pos == 'F':
        return 6
    raise ValueError('unknown position %s' % pos)


def side(pos):
    if pos in ('LB', 'LM', 'LF'):
        return -2
    if pos in ('RB', 'RM', 'RF'):
        return 2
    return -1 if pos.endswith('-L') or pos[:2] == 'LC' else 1 if pos.endswith('-R') or pos[:2] == 'RC' else 0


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


def role(formation, slot):
    """(role, side) of a slot, counted from 1. The page's rolesAt() is the same rule."""
    lines = [1] + [int(n) for n in formation.split('-')]
    r, k = 0, slot - 1
    while k >= lines[r]:
        k -= lines[r]
        r += 1
    n, last, back = lines[r], len(lines) - 1, lines[1]
    end = 'L' if k == 0 else 'R' if k == n - 1 else ''
    at = round(k / (n - 1) * 2 - 1, 2) if n > 1 else 0
    if r == 0:
        return 'GK', 0
    if r == 1:
        return ('CB' if n == 3 or not end else end + ('WB' if n == 5 else 'B')), at
    if r == last:
        return (end + 'W' if n == 3 and end else 'ST'), at
    if n == 1:
        return ('DM' if r == 2 else 'AM'), at
    if n == 2:
        return ('DM' if r == 2 else 'AM' if r == last - 1 else 'CM'), at
    if n == 3:
        return (('DM' if k == 1 else 'CM') if r == 2 else end + 'W' if end else 'AM'), at
    if end:
        return end + ('WB' if back == 3 else 'W'), at
    return ('DM' if n == 5 and k == 2 else 'CM'), at


def entry(name, slots, source):
    """A book entry from [(formation, slot, weight)]."""
    roles, side, total = {}, 0, 0
    for formation, slot, w in slots:
        r, at = role(formation, slot)
        roles[r] = roles.get(r, 0) + w
        if r in ('CB', 'DM', 'CM', 'AM', 'ST'):
            side, total = side + at * w, total + w
    all_ = sum(roles.values())
    top = sorted(roles.items(), key=lambda x: -x[1])
    keep = [[r, round(w / all_, 2)] for r, w in top if w >= 0.08 * top[0][1]][:4]
    return {'name': name, 'roles': keep, 'side': round(side / total, 2) if total else 0, 'from': source}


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


def build(matches, book):
    players = {c: dict(m) for c, m in book.items()}
    spelt = {c: {v.get('espn', k): k for k, v in m.items()} for c, m in book.items()}    # ESPN's spelling -> ours
    shapes, recent, names = {}, {}, {}
    for _, teams in sorted(matches.values(), key=lambda x: x[0], reverse=True):      # newest first
        for club, formation, xi in teams:
            if formation not in shapes.setdefault(club, []):
                shapes[club].append(formation)
            for i, name in enumerate(xi):
                k = (club, spelt.get(club, {}).get(norm(name), norm(name)))
                names[k] = name
                recent.setdefault(k, []).append((formation, i + 1, 1))
    added, moved = [], []
    for (club, k), slots in sorted(recent.items()):
        men = players.setdefault(club, {})
        known = men.get(k) or next((m[k] for m in book.values() if k in m), None)
        if not known or not known.get('roles'):
            men[k] = entry(names[club, k], slots, 'new, %d starts' % len(slots))
            added.append([club, names[club, k], men[k]['roles'][0][0]])
        elif len(slots) >= 4:
            now_ = entry(names[club, k], slots[:4], '')['roles']
            if now_[0][1] >= 0.75 and now_[0][0] not in [r for r, _ in known['roles'][:2]]:
                moved.append([club, names[club, k], known['roles'][0][0], now_[0][0]])
    # his last three spots: they only settle ties, such as which of two centre-backs is on the left
    last = {}
    for (club, k), slots in recent.items():
        last.setdefault(club, {})[k] = [[f, i] for f, i, _ in slots[:3]]
    return {'last': last, 'players': players, 'shapes': shapes, 'added': added, 'moved': moved}


def update():
    """Run by injuries.py. Writes only when a new line-up has changed something."""
    with open(os.path.join(HERE, 'positions.json'), encoding='utf-8') as f:
        book = json.load(f)
    new = build(saved(), book)
    if new['shapes'] and new != load_state('slots.json', {}):
        save_state('slots.json', new)
        log('slots: %d added, %d moved' % (len(new['added']), len(new['moved'])))
    return new


if __name__ == '__main__':
    if '--backfill' in sys.argv:
        backfill()
    got = update()
    for club, name, r in got['added']:
        print('new  ', club, name, r)
    for club, name, was, is_ in got['moved']:
        print('moved', club, name, was, '->', is_)
