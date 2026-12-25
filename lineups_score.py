"""How many of the predicted starters really started: our lineups against the other sites'.

Called by lineups_race.py, which reads the pages every hour. Everyone is judged on the same two moments:
  deadline  the lineups as they stood at the last look before the gameweek's deadline
  first     the lineups as they stood when that site had all the clubs up (see lineups_race.py)
Only clubs that every compared site had in full are counted, so nobody gains from a missing lineup.
The real starters come from the official FPL game once all the gameweek's matches are finished.

state/lineups_score.json keeps FPL player ids, never another site's text. A name that can't be matched to one
player of that club is kept as '?name', and that club is left out until it is added to HAND.
"""
import math, re
from common import norm

HAND = {('BRF', 'ehor yarmolyuk'): 102}     # (club, normalised name): FPL id, for names the rules below can't place
MIN_LINEUPS = 60                             # three gameweeks: before that, no verdict


def players(boot, code):
    """{club: [(FPL id, the ways the name can be written)]}. code: FPL team id to our club code."""
    out = {}
    for p in boot['elements']:
        full = norm('%s %s' % (p['first_name'], p['second_name']))
        ways = {full, norm(p['web_name']), norm(p.get('known_name') or ''), norm(re.sub(r'^\w+\.', '', p['web_name']))} - {''}
        out.setdefault(code[p['team']], []).append((p['id'], full, ways))
    return out


def find(name, club, squad):
    """The FPL id of a name in this club's squad. '?name' unless exactly one player fits."""
    m = re.fullmatch(r'(.+?) \((.+)\)', name)                     # "Raya Martin (David)"
    n = norm('%s %s' % (m[2], m[1]) if m else name)
    if (club, n) in HAND:
        return HAND[club, n]
    w = n.split()
    rules = (lambda full, ways: n in ways,
             lambda full, ways: any(set(w) <= set(x.split()) or (len(x.split()) > 1 and set(x.split()) <= set(w)) for x in ways | {full}),
             lambda full, ways: w[-1] in full.split() and full[0] == w[0][0],
             lambda full, ways: any(x.split()[-1] == w[-1] for x in ways),
             lambda full, ways: full.split()[0] == w[0])
    for rule in rules:
        hit = [i for i, full, ways in squad if rule(full, ways)]
        if len(hit) == 1:
            return hit[0]
        if hit:
            break                                                # two men fit: never guess
    return '?' + n


def ids(xi, club, squads):
    out = [x if isinstance(x, int) else find(x, club, squads.get(club, [])) for x in xi]
    twice = {x for x in out if out.count(x) > 1}
    return ['?twice %s' % x if x in twice else x for x in out]


def good(xi):
    return bool(xi) and len(xi) == 11 and all(isinstance(x, int) for x in xi)


def tally(week, starters, sites, when):
    """{site: [right per club]} over the clubs that every one of `sites` had in full."""
    got = {s: week.get(s, {}).get(when, {}) for s in sites}
    clubs = [c for c in sorted(starters) if all(good(got[s].get(c)) for s in sites)]
    return {s: [len(set(got[s][c]) & set(starters[c])) for c in clubs] for s in sites}


def real(boot, live, games, code):
    """{club: ids of the eleven who started}, only for clubs with one match and exactly 11 starters."""
    team, out = {p['id']: code[p['team']] for p in boot['elements']}, {}
    for e in live['elements']:
        if e['stats'].get('starts') == 1 and e['id'] in team:
            out.setdefault(team[e['id']], []).append(e['id'])
    once = [c for g in games for c in g[:2]]
    return {c: x for c, x in out.items() if len(x) == 11 and once.count(c) == 1}


def pct(right):
    return 100 * sum(right) / (11 * len(right))


def compare(ours, theirs):
    """In words, whether the gap could be luck: the average difference per lineup against twice its standard error."""
    d = [a - b for a, b in zip(ours, theirs)]
    if len(d) < MIN_LINEUPS:
        return 'too early to say'
    mean = sum(d) / len(d)
    err = math.sqrt(sum((x - mean) ** 2 for x in d) / (len(d) - 1) / len(d))
    if abs(mean) <= 2 * err:
        return 'no clear difference'
    return 'we are better' if mean > 0 else 'they are better'


# ---------- the run ----------

def record(st, src, got, gw, games, squads, complete):
    """Keeps this look's lineups as the site's latest for the gameweek, and as its first if it has just got `complete`."""
    clubs, week = {}, st.setdefault(str(gw), {})
    for (c, key), xi in got.get('names', {}).items():
        if key == gw or any({c, key} == set(g[:2]) for g in games):
            clubs[c] = ids(xi, c, squads)
    if not clubs:
        return
    mine = week.setdefault(src, {})
    mine.setdefault('deadline', {}).update(clubs)
    if complete and 'first' not in mine:
        mine['first'] = dict(mine['deadline'])


def unplaced(week):
    return sorted({'%s %s' % (c, x[1:]) for s, m in week.items() if s != 'real' for c, xi in m.get('deadline', {}).items() for x in xi if isinstance(x, str)})


def report(gw, st, names, us):
    """The gameweek and the running total, us against each site on the clubs both had."""
    weeks = {k: w for k, w in st.items() if k.isdigit() and w.get('real')}
    out = ['Predicted lineups, Gameweek %d: how many of the starters were right.' % gw]
    for when, title in (('deadline', 'At the deadline'), ('first', 'When each site first had them all up')):
        rows = []
        for s in names:
            if s == us:
                continue
            def sums(ks):
                both = [tally(weeks[k], weeks[k]['real'], (us, s), when) for k in ks]
                return [x for b in both for x in b[us]], [x for b in both for x in b[s]]
            (a, b), (ta, tb) = sums([str(gw)]), sums(weeks)
            if ta:
                week = 'this week %.1f%% v %.1f%%, ' % (pct(a), pct(b)) if a else ''
                rows.append('We v %s: %sso far %.1f%% v %.1f%% over %d lineups (%s)' % (names[s], week, pct(ta), pct(tb), len(ta), compare(ta, tb)))
        if rows:
            out.append(title + ':\n' + '\n'.join(rows))
    odd = unplaced(weeks[str(gw)])
    if odd:
        out.append('Left out, because I could not place a name: %s' % ', '.join(odd))
    return '\n\n'.join(out)
