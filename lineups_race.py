#!/usr/bin/env python3
"""Who has the gameweek's predicted lineups up first: us or the other sites?

Runs every hour after the lineups thread. It opens each site's public predicted lineups page and writes down,
for the next two gameweeks, when all the clubs' lineups were first seen there (`at`) and the last look before
that when they were not all there yet (`before`). The real time is somewhere between the two, so we only count
as first against a site if ours were up before that site's `before`. Anything closer is "too close to call".

What counts as up, for a club: eleven names (or the site's own "Predicted Lineups" button) against the right
opponent. Our page and Fantasy Football Scout show one lineup per club all year, and the opponent can change
before the players do, so theirs count only once `minChangedClubs` clubs differ from the previous gameweek's.
Ours also have to be the same in two looks in a row, so a half-finished edit never counts in our favour.

A second race starts at the final whistle of the previous gameweek's last match (`late`), because a set made
before that can't know about the injuries in it. A set counts there if it was completed after the whistle, or was
already up and changed after it: one new player is enough for another site, for ours it takes `minChangedClubs` clubs.
Sports Gambler's players are not read, so whether it changed a set that was already up can't be told.

Tells Totti in Telegram when another site is up before us, and after each deadline who was first. Posts nothing.
The state holds times and fingerprints of the lineups, never another site's names.

    python lineups_race.py           one look (hourly on GitHub)
    python lineups_race.py --show    look, print what each site has, save and send nothing
"""
import hashlib, html, json, re, sys, time
from datetime import timedelta
import lineups_score as ls
import lineups_thread as lt
import rotowire
from common import CFG, commit_state, esc, fpl, load_state, log, norm, now, save_state, telegram, TZ

STATE = 'lineups_race.json'
SCORES = 'lineups_score.json'
US = 'tds'
NAMES = {US: 'The Draft Society', 'rotowire': 'RotoWire', 'hub': 'Fantasy Football Hub',
         'ffs': 'Fantasy Football Scout', 'gambler': 'Sports Gambler'}
HUB = 'https://www.fantasyfootballhub.co.uk/predicted-lineups'
FFS = 'https://www.fantasyfootballscout.co.uk/team-news'
GAMBLER = 'https://www.sportsgambler.com/lineups/football/england-premier-league/'


# ---------- which club ----------

def plain(name):
    return norm(html.unescape(name).replace('&', 'and'))


ALIAS = {plain(n): c for c, v in lt.CLUBS.items() for n in (c, v[0], v[1], CFG['clubNames'][c])}
ALIAS.update({plain(f): c for f, c in lt.FROM_FPL.items()})
ALIAS.update({'spurs': 'TOT', 'man utd': 'MUN'})


def club(name):
    """Our code for a club, however the site writes it. An unknown one is an error, never a guess."""
    n = plain(name)
    if n in ALIAS:
        return ALIAS[n]
    hits = {c for a, c in ALIAS.items() if len(n) > 3 and a.startswith(n + ' ')}
    if len(hits) != 1:
        raise ValueError('a club I do not know: %s' % name)
    return hits.pop()


def mark(names):
    return hashlib.sha1('|'.join(sorted(map(norm, names))).encode()).hexdigest()[:10]


# ---------- the sites ----------
# 'names' ({(club, gameweek or opponent): eleven names or FPL ids}) is for lineups_score.py, where the site shows them.
# Each also returns {'gw': {gameweek: clubs}} , {'games': [(home, away)]} or {'xi': {club: (opponent or gameweek, fingerprint)}}.
# A page that can't be understood is an error, so a changed layout is never taken for "not up yet".

def read_tds():
    for i in range(3):
        try:
            gw, teams = lt.parse_page(lt.http('%s?t=%d' % (lt.PAGE, time.time())))
            break
        except lt.NotReady:                             # Wix now and then serves the page without its text
            if i == 2:
                raise
            time.sleep(5)
    return {'xi': {c: (gw, mark(xi)) for c, (_, xi) in teams.items()}, 'names': {(c, gw): xi for c, (_, xi) in teams.items()}}


def read_rotowire():
    games = rotowire.lineups()
    if not games:
        raise ValueError('no matches on the page')
    out, names = [], {}
    for g in games:
        if len(g['homeXI']) == len(g['awayXI']) == 11:
            h, a = club(g['home']), club(g['away'])
            out.append((h, a))
            if not g['confirmed']:                      # a confirmed lineup is no prediction
                names.update({(h, a): [p['name'] for p in g['homeXI']], (a, h): [p['name'] for p in g['awayXI']]})
    return {'games': out, 'names': names}


def read_hub(page=None):
    page = (page or lt.http(HUB)).replace('\\"', '"')
    out, names, seen = {}, {}, 0
    for m in re.finditer(r'"teamShortName":"(\w+)","gameweek":(\d+),"source":"\w+"(.*?)"players":\[(.*?)\]', page, re.S):
        seen += 1
        if m[4].count('"isStarter":true') == 11:
            out.setdefault(int(m[2]), set()).add(club(m[1]))
            names[club(m[1]), int(m[2])] = [int(i) for i in re.findall(r'"fplId":(\d+),[^{}]*(?:\{[^{}]*\}[^{}]*)*?"isStarter":true', m[4])]
    if not seen:
        raise ValueError('no lineups on the page')
    return {'gw': out, 'names': names}


def read_ffs(page=None):
    page, out, names = page or lt.http(FFS), {}, {}
    for block in re.split(r'<li class="team-news-item"', page)[1:]:
        code = re.match(r' data-team-code="(\w+)"', block)
        opp = re.search(r'Next Match:</strong>\s*([^<(]+?)\s*\([HA]\)', block)
        xi = re.findall(r'<li\s+title="([^"]+)"', block)
        if code and opp and len(xi) == 11:
            out[club(code[1])] = (club(opp[1]), mark(xi))
            names[club(code[1]), club(opp[1])] = [html.unescape(n) for n in xi]
    if not out:
        raise ValueError('no lineups on the page')
    return {'xi': out, 'names': names}


def read_gambler(page=None):
    rows = (page or lt.http(GAMBLER)).split('<div class="lineup-row">')[1:]
    out, seen = [], 0
    for r in rows:
        t = re.search(r'fxs-team home">([^<]+)<.*?<span class="fxs-team">([^<]+)<', r, re.S)
        if t:
            seen += 1
            if 'Predicted Lineups' in r:
                out.append((club(t[1]), club(t[2])))
    if not seen:
        raise ValueError('no matches on the page')
    return {'games': out}


SOURCES = {US: read_tds, 'rotowire': read_rotowire, 'hub': read_hub, 'ffs': read_ffs, 'gambler': read_gambler}


# ---------- what is up ----------

def up(got, gw, games, was):
    """The clubs whose lineup for this gameweek is up. `was`: {club: fingerprint} of the site's lineups before it."""
    need = {}
    for h, a, _ in games:
        need.setdefault(h, set()).add(a)
        need.setdefault(a, set()).add(h)
    if 'gw' in got:
        return got['gw'].get(gw, set()) & set(need)
    if 'games' in got:
        there = set(got['games'])
        return {c for c in need if all((c, o) in there or (o, c) in there for o in need[c])}
    right = {c for c, (o, _) in got['xi'].items() if c in need and (o == gw or o in need[c])}
    changed = [c for c in right if c in was and was[c] != got['xi'][c][1]]
    return right if len(changed) >= lt.OPTS['minChangedClubs'] else set()


def stamp(t):
    return t.isoformat(timespec='seconds')


def look(week, src, got, gw, games, t):
    """Writes down one look at one site for one gameweek."""
    mine = week.setdefault(src, {})
    if mine.get('at'):
        return
    clubs = {c for g in games for c in g[:2]}
    there = up(got, gw, games, mine.get('was', {}))
    if 'xi' in got and not there:                       # still last week's players: what the new ones are compared with
        for c, (o, f) in got['xi'].items():
            if c in clubs and (c not in mine.get('was', {}) or not (o == gw or any({c, o} == set(g[:2]) for g in games))):
                mine.setdefault('was', {})[c] = f
    full = there == clubs
    if full and src == US:
        now_f = mark(f for _, f in got['xi'].values())
        full = mine.get('last') == now_f
        mine['last'] = now_f
        if not full:
            return                                      # there, but maybe half edited: not up yet, and not "not up" either
    if full:
        mine['at'] = stamp(t)
        for k in ('was', 'last', 'clubs'):
            mine.pop(k, None)
    else:
        mine.update(before=stamp(t), clubs=len(there))


def after_whistle(week, src, xis, is_over, t):
    """The second race: writes down when the site's set was completed, or changed, after the previous gameweek ended.
    xis: {club: players} as last seen there, empty if the players are not read."""
    mine = week.get(src, {})
    late = mine.setdefault('late', {})
    if not mine or late.get('at'):
        return
    marks = {c: mark(map(str, x)) for c, x in xis.items()}
    if not is_over:
        if mine.get('at') and marks:
            late['base'] = marks                        # what was up before the whistle
        return
    whistle = week.setdefault('over', stamp(t))         # the first look after it
    if not mine.get('at'):
        if mine.get('before', '') >= whistle:
            late['before'] = mine['before']
        return
    # ours were seen twice before they counted, so the first look after the whistle means they were up before it
    if mine['at'] > whistle or (mine['at'] == whistle and src != US):
        late['at'] = mine['at']
        if mine.get('before'):
            late['before'] = mine['before']
    elif marks and (src == US and whistle == stamp(t) or 'base' not in late):
        late.update(base=marks, before=stamp(t))
    elif marks:
        changed = sum(late['base'].get(c) != m for c, m in marks.items())
        if src == US and changed >= lt.OPTS['minChangedClubs'] and late.get('last') != marks:
            late['last'] = marks                        # maybe half edited: the next look has to be the same
            return
        if changed >= (lt.OPTS['minChangedClubs'] if src == US else 1):
            late['at'] = stamp(t)
        else:
            late['before'] = stamp(t)
            late.pop('last', None)
    if late.get('at'):
        late.pop('base', None)
        late.pop('last', None)


def versus(ours, theirs):
    """1: we were first for certain, -1: they were for certain, 0: can't tell."""
    if ours.get('at') and theirs.get('before') and ours['at'] <= theirs['before']:
        return 1
    if theirs.get('at') and ours.get('before') and theirs['at'] <= ours['before']:
        return -1
    return 0


# ---------- telling Totti ----------

def clock(iso):
    k = lt.when(iso).astimezone(TZ)
    return k.strftime('%a ') + k.strftime('%H:%M')


def line(src, m):
    if m.get('at'):
        return '%s: %s' % (NAMES[src], clock(m['at']) + ('' if m.get('before') else ' or earlier'))
    return '%s: %s' % (NAMES[src], '%d of 20 clubs up at %s, my last look' % (m.get('clubs', 0), clock(m['before'])) if m.get('before') else 'could not be read')


def late_line(src, m):
    late = m.get('late', {})
    if late.get('at'):
        return '%s: %s' % (NAMES[src], clock(late['at']))
    if m.get('at'):
        return '%s: up before the whistle, %s' % (NAMES[src], 'not changed since' if late.get('before') else 'later changes not known')
    return line(src, m)


def verdict(week):
    res = {s: versus(week.get(US, {}), week.get(s, {})) for s in SOURCES if s != US}
    if all(v == 1 for v in res.values()):
        return 'first', 'We were first.'
    ahead = [NAMES[s] for s, v in res.items() if v == -1]
    if ahead:
        return 'beaten', 'We were not first: %s had all the lineups up before us.' % ' and '.join(ahead)
    return 'unclear', 'Too close to call against %s.' % ' and '.join(NAMES[s] for s, v in res.items() if v == 0)


def report(gw, st):
    week = st[str(gw)]
    week['result'], text = verdict(week)
    done = [w['result'] for k, w in st.items() if k.isdigit() and w.get('result')]
    order = sorted(SOURCES, key=lambda s: week.get(s, {}).get('at') or '9')
    out = 'Predicted lineups race, Gameweek %d. %s\n\nAll lineups up (checked hourly):\n%s\n\nFirst in %d of %d gameweeks so far.' % (
        gw, text, '\n'.join(line(s, week.get(s, {})) for s in order), done.count('first'), len(done))
    if not week.get('over'):
        return out
    late = {s: week.get(s, {}).get('late', {}) for s in SOURCES}
    week['lateResult'], text = verdict(late)
    done = [w['lateResult'] for k, w in st.items() if k.isdigit() and w.get('lateResult')]
    order = sorted(SOURCES, key=lambda s: late[s].get('at') or '9')
    return out + '\n\nCompleted or updated after Gameweek %d\'s final whistle: %s\n%s\n\nFirst after the whistle in %d of %d gameweeks so far.' % (
        gw - 1, text, '\n'.join(late_line(s, week.get(s, {})) for s in order), done.count('first'), len(done))


# ---------- the run ----------

def score(scores, boot, code, events, t):
    """Reports on the gameweeks whose matches are all finished and not yet scored."""
    out = []
    done = {e['id'] for e in boot['events'] if e.get('finished') and e.get('data_checked')}
    for k in sorted((k for k in scores if int(k) in done and not scores[k].get('real')), key=int):
        games = lt.matches(boot, fpl('fixtures/?event=%s' % k), int(k))
        starters = ls.real(boot, fpl('event/%s/live/' % k), games, code)
        if starters:
            scores[k]['real'] = starters
            out.append(ls.report(int(k), scores, NAMES, US))
    return out


def main(args):
    t, show = now(), '--show' in args
    boot = fpl('bootstrap-static/')
    st = load_state(STATE, {})
    events = {e['id']: lt.when(e['deadline_time']) for e in boot['events']}
    first = st.setdefault('since', min((g for g, d in events.items() if d > t + timedelta(days=2)), default=None))
    if not first:
        log('the season is over')
        return 0
    out = []
    for k in sorted((k for k in st if k.isdigit()), key=int):       # deadlines that have passed since the last look
        if events[int(k)] <= t and not st[k].get('result'):
            out.append(report(int(k), st))
    code = {x['id']: lt.FROM_FPL.get(x['short_name'], x['short_name']) for x in boot['teams']}
    scores = load_state(SCORES, {})
    try:
        out += score(scores, boot, code, events, t)
    except Exception as e:                                          # the scoring must not stop the race
        log('no scores: %s: %s' % (type(e).__name__, e))
    squads = ls.players(boot, code)
    coming = [g for g in sorted(events) if events[g] > t][:2]
    fixtures = {g: fpl('fixtures/?event=%d' % g) for g in sorted({n for g in coming for n in (g - 1, g)}) if g in events}
    over = {g: bool(fixtures.get(g - 1)) and all(f.get('finished_provisional') for f in fixtures[g - 1]) for g in coming}
    weeks = [(g, lt.matches(boot, fixtures[g], g)) for g in coming]
    weeks = [(g, m) for g, m in weeks if m]
    trouble = st.setdefault('trouble', {})
    for src, read in SOURCES.items():
        try:
            got = read()
        except Exception as e:                                      # one site down must not stop the others
            why = '%s: %s' % (type(e).__name__, e)
            log('could not read %s (%s)' % (src, why))
            trouble[src] = trouble.get(src, 0) + 1
            if trouble[src] == 12:
                out.append('Predicted lineups race: I have not been able to read %s for 12 looks in a row (%s).' % (NAMES[src], esc(why[:150])))
            continue
        trouble.pop(src, None)
        for gw, games in weeks:
            if gw >= first:
                look(st.setdefault(str(gw), {}), src, got, gw, games, t)
            ls.record(scores, src, got, gw, games, squads, st.get(str(gw), {}).get(src, {}).get('at'))
            if gw >= first:
                after_whistle(st[str(gw)], src, scores.get(str(gw), {}).get(src, {}).get('deadline', {}), over[gw], t)
        if show:
            print(NAMES[src], {k: sorted(v) if k == 'games' else {g: len(c) for g, c in v.items()} if k == 'gw' else len(v) for k, v in got.items()})
    for gw, _ in weeks:
        week = st.get(str(gw), {})
        ahead = [s for s in SOURCES if s != US and week.get(s, {}).get('at')]
        if ahead and not week.get('told') and not week.get(US, {}).get('at') and US not in trouble:
            week['told'] = True
            out.append('%s has all the Gameweek %d predicted lineups up. Ours are not finished yet.' % (' and '.join(NAMES[s] for s in ahead), gw))
    if show:
        print(json.dumps({k: v for k, v in st.items() if k.isdigit()}, indent=1), *out, sep='\n')
        for k, w in scores.items():
            print('Gameweek', k, {s: sum(map(ls.good, m.get('deadline', {}).values())) for s, m in w.items() if s != 'real'}, 'not placed:', ls.unplaced(w))
        return 0
    save_state(SCORES, scores)
    save_state(STATE, st)                                           # saved first: a message is never sent twice
    commit_state('lineups race state')
    for text in out:
        telegram(text)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
