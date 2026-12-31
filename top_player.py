#!/usr/bin/env python3
"""The gameweek's top Fantrax scorer as a short video on X and Instagram, every Wednesday, sent through Buffer: his match
in order, each stat at its minute, shots on the pitch, and a Scouting Tool ending. Wednesday, because Fantrax's stat
corrections are in by then. It is always the last gameweek that is completely over, and no gameweek goes out twice.

Where it all comes from, with no login:
  Fantrax's player list    who scored most and every stat of his match (Default Scoring, `league` in config.json)
  ledger/                  the minute each stat was logged; a stat without one is shown at full time (FT)
  ledger/espn/             where and when he shot, and the shots he set up (asked from ESPN if the file is missing)
  PitchAPI (optional)      xG for the size of the shots and the glow on the pitch: PITCHAPI_KEY; without it, neither is shown
  XXPts                    from TDS's Scouting Tool, handed over with --xx by the weekly Waiver Wire data pull. Never
                           worked out here. Without them the video says nothing about his XXPts and ends on the tool's card.
The points must add up exactly to Fantrax's, and the goals must match ESPN's, or nothing goes out and Totti hears why.

Secrets, in GitHub only and never printed: BUFFER_API_KEY, PITCHAPI_KEY.

    python top_player.py                     normal run: sends if it is time and `enabled` in config.json
    python top_player.py --due               only say if it is time (go=true for GitHub)
    python top_player.py --top               the last gameweek's top scorers, to know whose XXPts are needed
    python top_player.py --xx NAME "41.25/16.5 4/7.1"   keep his XXPts: points/XXPts per match, newest first
    python top_player.py --draft             save it as drafts in Buffer, whatever the day
    python top_player.py --preview DIR [GW]  make the video and print the texts, send nothing
"""
import glob, json, math, os, re, sys, tempfile, urllib.request
from datetime import datetime, timedelta
import espn
import lineups_reel as lr
import lineups_thread as lt
import stories
from common import CFG, HERE, commit_state, discord, fantrax, fpl, load_state, log, norm, now, save_state, telegram

STATE, XX = 'top_player.json', 'top_player_xx.json'
OPTS = CFG['topPlayer']
NETWORKS = ('x', 'instagram')
MATCH = timedelta(hours=2, minutes=30)
# stat: (points for a goalkeeper or defender, for a midfielder, for a forward), one, many, title when it happens
STATS = {
    'G': (10, 9, 9, 'goal', 'goals', 'Goal'), 'AT': (7, 6, 6, 'assist', 'assists', 'Assist'),
    'CS': (6, 1, 0, 'clean sheet', 'clean sheets', 'Clean sheet'), 'KP': (2, 2, 2, 'key pass', 'key passes', 'Key pass'),
    'SOT': (2, 2, 2, 'shot on target', 'shots on target', 'Shot on target'), 'Sv': (2, 2, 2, 'save', 'saves', 'Save'),
    'TkW': (1, 1, 1, 'tackle won', 'tackles won', 'Tackle won'), 'Int': (1, 1, 1, 'interception', 'interceptions', 'Interception'),
    'CoS': (1, 1, 1, 'dribble won', 'dribbles won', 'Dribble won'), 'AER': (1, .5, .5, 'aerial won', 'aerials won', 'Aerial won'),
    'ACNC': (1, 1, 1, 'accurate cross', 'accurate crosses', 'Accurate cross'), 'BS': (1, 1, 1, 'blocked shot', 'blocked shots', 'Blocked a shot'),
    'CLR': (.25, .25, .25, 'clearance', 'clearances', 'Clearance'), 'HCS': (1, 1, 1, 'high claim', 'high claims', 'High claim'),
    'Sm': (1, 1, 1, 'smother', 'smothers', 'Smother'), 'PKS': (8, 8, 8, 'penalty saved', 'penalties saved', 'Penalty saved'),
    'PKD': (2, 2, 2, 'penalty won', 'penalties won', 'Penalty won'), 'DIS': (-.5, -.5, -.5, 'time dispossessed', 'times dispossessed', 'Dispossessed'),
    'YC': (-2, -2, -2, 'yellow card', 'yellow cards', 'Yellow card'), 'RC': (-7, -7, -7, 'red card', 'red cards', 'Red card'),
    'OG': (-5, -5, -5, 'own goal', 'own goals', 'Own goal'), 'PKM': (-4, -4, -4, 'penalty missed', 'penalties missed', 'Penalty missed'),
    'GA': (-2, 0, 0, 'extra goal against', 'extra goals against', 'Goal against')}
SHOTS = {'Shot On Target': 'saved', 'Penalty - Saved': 'saved', 'Shot Blocked': 'blocked', 'Shot Off Target': 'off',
         'Shot Hit Woodwork': 'off', 'Penalty - Missed': 'off'}


class NotReady(Exception):
    """The sources do not agree, or something is missing: do not post."""


def num(x):
    return float(x or 0)


def show(x):
    return ('%.2f' % x).rstrip('0').rstrip('.')


# ---------- who ----------

def finished(boot):
    """The last gameweek that is completely over."""
    return max((e['id'] for e in boot['events'] if e['finished']), default=None)


def played_out(fixtures):
    """The last gameweek with every match played: FPL calls it finished only hours later, and the XXPts may come before that."""
    left = {f['event'] for f in fixtures if not f.get('finished_provisional')}
    return max((f['event'] for f in fixtures if f['event'] and f['event'] not in left), default=None)


def scorers(gw, games):
    """Everyone's match of the gameweek, best first: {id, name, club, pos, pts, st: {stat: count}}."""
    days = sorted(k.strftime('%Y-%m-%d') for _, _, k in games if k)
    out = []
    for group in ('SOCCER_NON_GOALIE', 'POS_704'):
        page = 1
        while True:
            d = fantrax('getPlayerStats', OPTS['league'], ok=lambda d: d.get('statsTable'), statusOrTeamFilter='ALL', positionOrGroup=group,
                        maxResultsPerPage='500', pageNumber=str(page), view='STATS', timeframeTypeCode='BY_DATE',
                        seasonOrProjection='SEASON_%d_BY_DATE' % CFG['leagues'][0]['seasonId'], startDate=days[0], endDate=days[-1])
            head = [c.get('shortName') for c in d['tableHeader']['cells']]
            for r in d['statsTable']:
                x = {h: c.get('content') for h, c in zip(head, r['cells'])}
                if num(x.get('Min')) > 0:
                    out.append({'id': r['scorer']['scorerId'], 'name': r['scorer']['name'], 'club': r['scorer']['teamShortName'],
                                'pos': r['scorer']['posShortNames'][0], 'pts': num(x['FPts']), 'games': num(x.get('GP')),
                                'st': {k: int(num(x.get(k))) for k in STATS if k != 'GA'} | {'GA': max(0, int(num(x.get('GAO') or x.get('GA'))) - 1)}})
            if page >= d['paginatedResultSet']['totalNumPages']:
                break
            page += 1
    return sorted(out, key=lambda p: (-p['pts'], p['name']))


def worth(pos, k):
    return STATS[k][{'M': 1, 'F': 2}.get(pos, 0)]


def full(name):
    """His name as we write it: with its accents, where we know them."""
    return lt.NICK.get(norm(name), name)


def first(best, kept):
    """The one to show, and whether others have as many points. Of those level on points: the one with XXPts, then the higher XXPts."""
    level = [p for p in best if p['pts'] == best[0]['pts']]
    return max(level, key=lambda p: kept[p['id']][-1][2] if p['id'] in kept else -99), len(level) > 1


def rows(p):
    """[[words, count, points, stat]], most points first. They must add up to what Fantrax says."""
    out = [[STATS[k][3 if n == 1 else 4], n, worth(p['pos'], k) * n, k] for k, n in p['st'].items() if n and worth(p['pos'], k)]
    if abs(sum(r[2] for r in out) - p['pts']) > .01:
        raise NotReady('the stats of %s add up to %s, Fantrax says %s' % (p['name'], show(sum(r[2] for r in out)), show(p['pts'])))
    return sorted(out, key=lambda r: -r[2])


# ---------- when and where ----------

def same_club(name, code):
    return norm(name) == norm(CFG['clubNames'].get(code, '')) or espn.same_club(name, code)


def match_file(home, away, ko):
    """ESPN's record of the match: the ledger's, or asked for now."""
    for path in glob.glob(os.path.join(HERE, 'ledger', 'espn', '%s-*.json' % ko.strftime('%Y%m%d'))):
        with open(path, encoding='utf-8') as f:
            m = json.load(f)
        if same_club(m['home'], home) and same_club(m['away'], away):
            return m
    for e in espn.get('eng.1/scoreboard?dates=' + ko.strftime('%Y%m%d')).get('events', []):
        side = {c.get('homeAway'): (c.get('team') or {}).get('displayName') for c in e['competitions'][0]['competitors']}
        if same_club(side.get('home'), home) and same_club(side.get('away'), away):
            s = espn.get('eng.1/summary?event=%s' % e['id'])
            return {'home': side['home'], 'away': side['away'], 'keyEvents': s.get('keyEvents') or [], 'commentary': s.get('commentary') or [],
                    'rosters': [{'team': (r.get('team') or {}).get('displayName'), 'players': [
                        {'id': (a.get('athlete') or {}).get('id'), 'name': (a.get('athlete') or {}).get('displayName')} for a in r.get('roster') or []]} for r in s.get('rosters') or []]}
    raise NotReady('ESPN has no record of %s v %s' % (home, away))


def espn_name(m, p):
    """What ESPN calls him: by the bot's own id list first, then the one name in his club that fits."""
    men = [a for r in m['rosters'] if same_club(r['team'], p['club']) for a in r['players']]
    ids = (load_state('espn.json', {}).get('ids') or {})
    hit = [a['name'] for a in men if ids.get(str(a['id'])) == p['id']]
    want = norm(p['name'])
    for fits in (lambda n: n == want, lambda n: set(want.split()) <= set(n.split()) or set(n.split()) <= set(want.split()), lambda n: n.split()[-1] == want.split()[-1]):
        hit = hit or [a['name'] for a in men if a.get('name') and fits(norm(a['name']))]
    if len(set(hit)) != 1:
        raise NotReady('I could not tell which ESPN player is %s' % p['name'])
    return hit[0]


def clock(play):
    """(minute as printed, minute on the graph) from ESPN's clock."""
    a, _, b = play['displayValue'].replace("'", '').partition('+')
    return ('%s+%s\'' % (a, b) if b else a + "'"), (45.9 if a == '45' and b else min(int(a or 0), 90) + min(3, int(b or 0)))


def spot(play, flip=False):
    """ESPN's percentages as metres from his own goal line and from the left touchline."""
    x, y = play['fieldPositionX'], play['fieldPositionY']
    if flip:
        x, y = 100 - x, 100 - y
    return {'x': round(x * 1.05, 2), 'y': round((100 - y) * .68, 2)}


def plays(m, name, club):
    """His shots, the shots he set up and the ones he saved, in order: [{what, at, c, ...}]"""
    out, him = [], norm(name)
    for c in m['commentary']:
        q, text = c.get('play') or {}, c.get('text') or ''
        kind = (q.get('type') or {}).get('text') or ''
        goal = kind.startswith('Goal') or kind == 'Penalty - Scored'
        if not (goal or kind in SHOTS) or q.get('fieldPositionX') is None:
            continue
        who = next((norm((a.get('athlete') or {}).get('displayName')) for a in q.get('participants') or []), '')
        at, on = clock(c['time'])
        ours = same_club((q.get('team') or {}).get('displayName'), club)
        e = dict(spot(q), at=at, c=on)
        helper = re.search(r'Assisted by (.+?)(?: with | following |\.|$)', text)
        if who == him and ours:
            e.update(what='shot', kind='goal' if goal else SHOTS[kind], note='penalty' if kind.startswith('Penalty') else 'free kick' if 'Free-kick' in kind else '')
            if goal and q.get('fieldPosition2Y') is not None:
                e['cross'] = round((100 - q['fieldPosition2Y']) * .68, 2)
        elif ours and helper and norm(helper[1]) == him:
            e.update(what='pass', goal=goal, cross=None, wide='with a cross' in text and not re.search(r'corner|set piece', text),
                     to=next((a['athlete']['displayName'] for a in q['participants']), ''))
        elif not ours and SHOTS.get(kind) == 'saved' and re.search(r'\bby ' + re.escape(name), text):
            e.update(spot(q, flip=True), what='save', kind='penalty' if kind.startswith('Penalty') else '')
        else:
            continue
        out.append(e)
    return out


def logged(p, ko, m):
    """{stat: [(minute as printed, minute on the graph)]} from the ledger that saw most of him. A minute is what Fantrax showed
    when the points came in, so it is only good to a minute or two. Changes made after the match, or after a hole in the log, are left out."""
    end, best = ko + MATCH, {}
    half = next((lt.when(k['wallclock']) for k in m['keyEvents'] if (k.get('type') or {}).get('text') == 'Start 2nd Half' and k.get('wallclock')), ko + timedelta(minutes=62))
    lo, hi = ko.strftime('%Y-%m-%dT%H:%M:%SZ'), end.strftime('%Y-%m-%dT%H:%M:%SZ')
    club = re.compile(r'\b%s\b' % p['club'])
    for path in glob.glob(os.path.join(HERE, 'ledger', '*', '*', 'r*.jsonl')):
        labels, got, minute, sure = {}, {}, 0, True
        with open(path, encoding='utf-8') as f:
            for line in f:
                if line.startswith('{"t":"') and not '"labels"' in line[:60] and not lo <= line[6:26] < hi:
                    continue
                if '"labels"' not in line and '"g"' not in line and p['id'] not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                labels.update(r.get('labels') or {})
                if 'g' in r and lo <= r['t'] < hi and club.search(r['st']):
                    d = re.search(r"\b(\d+)'", r['st'])
                    if d:
                        late = lt.when(r['t']) >= half
                        sure = int(d[1]) - minute <= 6 or (late and minute >= 45 and int(d[1]) <= 52)
                        minute = int(d[1])
                elif r.get('p') == p['id'] and lo <= r['t'] < hi:
                    k = {'GAO': 'GA'}.get(labels.get(r['s']), labels.get(r['s']))
                    if k not in STATS:
                        continue
                    n, seen = round(r['n'][1] - r['n'][0]), got.setdefault(k, [])
                    if n < 0:
                        del seen[n:]
                    elif sure and minute:
                        first = lt.when(r['t']) < half
                        seen += [("~45+%d'" % (minute - 45) if first and minute > 45 else "~%d'" % minute, 45.9 if first and minute > 45 else min(minute, 93))] * n
        if 'GA' in got:
            got['GA'] = got['GA'][1:]                       # the first one costs nothing
        if sum(map(len, got.values())) > sum(map(len, best.values())):
            best = got
    return best


def events(p, table, found, times):
    """The match in order: [{at, c, title, st: [[row, points]], ...}]. Every stat Fantrax counts is in exactly one of them."""
    left = {r[3]: r[1] for r in table}
    row = {r[3]: i for i, r in enumerate(table)}
    times = {k: list(v) for k, v in times.items()}
    out = []

    def take(k, c):
        if not left.get(k):
            return []
        left[k] -= 1
        if times.get(k):                                    # this one is told by the match record: its own minute is not needed
            times[k].remove(min(times[k], key=lambda t: abs(t[1] - c)))
        return [[row[k], worth(p['pos'], k)]]

    if sum(e['what'] == 'shot' and e['kind'] == 'goal' for e in found) != p['st']['G']:
        raise NotReady('ESPN and Fantrax do not agree on the goals of %s' % p['name'])
    for e in found:
        if e['what'] == 'shot':
            st = take('G', e['c']) + take('SOT', e['c']) if e['kind'] == 'goal' else take('SOT', e['c']) if e['kind'] == 'saved' else []
            title = {'goal': 'Goal', 'saved': 'Shot saved', 'blocked': 'Shot blocked', 'off': 'Shot off target'}[e['kind']]
            if e['note']:
                title = '%s from a %s' % (title, e['note']) if e['kind'] == 'goal' else '%s (%s)' % (title, e['note'])
            if e['note'] == 'penalty' and e['kind'] != 'goal':
                st += take('PKM', e['c'])
            mark = e['kind']
        elif e['what'] == 'pass':
            st = (take('AT', e['c']) if e['goal'] else []) + take('KP', e['c']) + (take('ACNC', e['c']) if e['wide'] else [])
            title = ('Assist for ' if e['goal'] else 'Key pass to ') + lt.short(e['to'])
            mark = 'assist' if e['goal'] else 'made'
        else:
            st = take('Sv', e['c']) + (take('PKS', e['c']) if e['kind'] == 'penalty' else [])
            title, mark = 'Penalty saved' if e['kind'] == 'penalty' else 'Save', 'save'
        if st or e['what'] == 'shot':
            out.append({'at': e['at'], 'c': e['c'], 'title': title, 'st': st, 'mark': mark, 'x': e['x'], 'y': e['y'], 'cross': e.get('cross'), 'xg': e.get('xg')})
    rest, end = {}, []
    for k, n in left.items():
        ts = sorted(times.get(k, []), key=lambda t: t[1])[:n]
        for t in ts:
            rest.setdefault(t, []).append(k)
        end += [k] * (n - len(ts))
    if end:
        rest[('FT', 93)] = end
    for (at, c), ks in rest.items():
        names = ['%d %s' % (ks.count(k), STATS[k][4]) if ks.count(k) > 1 else STATS[k][5] for k in dict.fromkeys(ks)]
        out.append({'at': at, 'c': c, 'title': ' + '.join(names[:3]) + (' + %d more' % (len(names) - 3) if len(names) > 3 else ''), 'st': [[row[k], worth(p['pos'], k)] for k in ks]})
    out.sort(key=lambda e: (e['c'], e['at'] == 'FT', 'mark' in e))
    if abs(sum(s[1] for e in out for s in e['st']) - p['pts']) > .01:
        raise NotReady('the match does not add up to %s' % show(p['pts']))
    return out


def pitchapi(home, away, ko, found, p, name):
    """xG for the shots in `found`, and his heat map as [[length, width from the left, actions]]. Only extras: any trouble, and the video goes without."""
    if not os.environ.get('PITCHAPI_KEY'):
        return None
    def api(path):
        req = urllib.request.Request('https://api.pitchapi.dev/v1' + path, headers={'User-Agent': 'rylahk-live', 'X-API-KEY': os.environ['PITCHAPI_KEY']})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode('utf-8'))['data']
    try:
        season = ko.year if ko.month > 6 else ko.year - 1
        ms = api('/leagues/%s/matches?season=%d/%d&status=all' % (OPTS['pitchapiLeague'], season, season + 1))['matches']
        mid = next(m['id'] for m in ms if m['date'] == ko.strftime('%Y-%m-%d') and same_club(m['home_team']['name'], home) and same_club(m['away_team']['name'], away))
        him = lambda x: norm(x['name']) in (norm(name), norm(p['name']))
        mine = [s for q in api('/matches/%s/shots' % mid)['periods'] for s in q['shots'] if him(s['player']) and not s.get('is_own_goal')]
        shots = [e for e in found if e['what'] == 'shot']
        if len(mine) != len(shots):
            raise ValueError('%d shots, ESPN has %d' % (len(mine), len(shots)))
        for e, s in zip(shots, sorted(mine, key=lambda s: (s['minute'], s.get('minute_added') or 0))):
            if abs(e['x'] - s['x']) > 6 or abs(e['y'] - (68 - s['y'])) > 6:
                raise ValueError('a shot is somewhere else')
        heat = next(h for h in api('/matches/%s/heatmaps' % mid)['players'] if him(h['player']))
        for e, s in zip(shots, sorted(mine, key=lambda s: (s['minute'], s.get('minute_added') or 0))):
            e['xg'] = s['expected_goals']
        return [[a, 11 - b, n] for a, b, n in heat['cells']]
    except Exception as e:                                  # never with the address or the key
        log('PitchAPI left out: %s' % (e if isinstance(e, ValueError) else type(e).__name__))
        for e in found:
            e.pop('xg', None)
        return None


# ---------- XXPts ----------

def season(p, boot, fixtures):
    """[(gameweek, points)] of the matches he played, newest first, from his Fantrax game log."""
    d = fantrax('getPlayerProfile', OPTS['league'], ok=lambda d: (d.get('sectionContent') or {}).get('GAME_LOG'), playerId=p['id'], tab='GAME_LOG')
    t = d['sectionContent']['GAME_LOG']['tables'][0]
    keys = [c['shortName'] for c in t['header']['cells']]
    code = {x['id']: lt.FROM_FPL.get(x['short_name'], x['short_name']) for x in boot['teams']}
    when = {}
    for f in fixtures:
        if f.get('event') and f.get('kickoff_time'):
            day = lt.when(f['kickoff_time']) - timedelta(hours=5)       # Fantrax's days are New York's
            for x in ('team_h', 'team_a'):
                when[(code[f[x]], day.strftime('%b ') + str(day.day))] = f['event']
    out = []
    for r in t['rows']:
        x = {k: c.get('content') for k, c in zip(keys, r['cells'])}
        if num(x['Min']) > 0 and (x['Team'], x['Date']) in when:
            out.append((when[(x['Team'], x['Date'])], num(x['FPts'])))
    return sorted(out, reverse=True)


def pair(text, played, gw):
    """'41.25/16.5 4/7.1' against his Fantrax log: [[gameweek, points, XXPts]], oldest first. The points are only there to prove that
    each number belongs to the match it is put next to (the tool can be a stat correction away from Fantrax)."""
    got = [tuple(map(float, x.split('/'))) for x in re.sub(r'[,;]', ' ', text).split()]
    if not got or not played or played[0][0] != gw or len(got) > len(played):
        raise NotReady('%d matches sent, Fantrax has %d up to gameweek %s' % (len(got), len(played), played[0][0] if played else '-'))
    out = []
    for (pts, xx), (g, real) in zip(got, played):
        if abs(pts - real) > 3 or not -15 <= xx <= 60:
            raise NotReady('gameweek %d: %s points sent, Fantrax has %s' % (g, show(pts), show(real)))
        out.append([g, real, xx])
    return out[::-1]


def beats(log_):
    """Two lines for the chart, if his season has them: a quiet week the XXPts did not believe in, and the three better ones after it."""
    best = None
    for i, (g, pts, xx) in enumerate(log_[:-3]):
        after = log_[i + 1:i + 4]
        if xx - pts >= 5 and after[-1][0] - g == 3 and min(a[1] for a in after) > pts and sum(a[1] for a in after) / 3 >= xx and (not best or xx - pts > best[0]):
            best = (xx - pts, [[[g], 'GW%d: %s points, but %s XXPts' % (g, show(pts), show(xx))],
                               [[a[0] for a in after], 'Next three: %s, %s and %s points' % tuple(show(a[1]) for a in after)]])
    return best[1] if best else []


# ---------- what it looks like and says ----------

def build(gw, p, home, away, ko, score, xx, tied=False):
    """What reel/pitch.js draws."""
    table, m = rows(p), match_file(home, away, ko)
    name = espn_name(m, p)
    found = plays(m, name, p['club'])
    heat = pitchapi(home, away, ko, found, p, name)
    d = {'gw': gw, 'top': 'joint top' if tied else 'top', 'name': full(p['name']), 'sur': lt.short(p['name']), 'pts': p['pts'], 'score': score, 'rows': [[STATS[r[3]][3], STATS[r[3]][4], r[1], r[2]] for r in table], 'heat': heat,
         'ev': events(p, table, found, logged(p, ko, m)), 'xx': show(xx[-1][2]) if xx else '', 'season': xx if xx and len(xx) >= 4 else []}
    d['beats'] = beats(d['season'])
    d['step'] = round(min(1.25, 21 / len(d['ev'])), 3)
    return d


def seconds(d):
    """As in reel/pitch.js."""
    match = 1.1 + d['step'] * len(d['ev']) + 2.3
    s = match + (1.35 if d['xx'] else 0) + (2.1 + (1.75 * len(d['beats']) or 2.4) if d['season'] else 0) + 3.7
    return math.ceil(round(s * 30, 3)) / 30                 # whole frames, as reel/render.js films it


def video(d, path):
    lr.film('pitch.html', 'const D=%s;' % json.dumps(d, ensure_ascii=False), seconds(d), 700000, path)


def text(network, d, others):
    o = OPTS['text'][network]
    good = [r for r in d['rows'] if r[3] > 0]
    best = good[:4]
    return o['text'].format(gw=d['gw'], top=d['top'], name=d['name'], points=show(d['pts']), score=d['score'], stats=', '.join('%d %s' % (r[2], r[r[2] != 1]) for r in best),
                            more=' and the smaller stats' if len(good) > 4 else '',
                            xx='\n' + o['xx'].format(xx=d['xx']) if d['xx'] else '', others=', '.join('%s (%s)' % (full(q['name']), show(q['pts'])) for q in others))


def create(network, channel, words, asset, at=None):
    """The post in Buffer. Sent once only, like lt.create. The Reel's cover is the finished pitch."""
    video_ = {'id': asset}
    inp = {'text': words, 'channelId': channel, 'schedulingType': lt.Enum('automatic')}
    if network == 'instagram':
        video_['metadata'] = {'thumbnailOffset': create.cover}
        inp['metadata'] = {'instagram': {'type': lt.Enum('reel'), 'shouldShareToFeed': True}}
    inp['assets'] = [{'video': video_}]
    if at:
        inp.update(mode=lt.Enum('customScheduled'), dueAt=at.strftime('%Y-%m-%dT%H:%M:%S.000Z'))
    else:
        inp.update(mode=lt.Enum('addToQueue'), saveToDraft=True)
    r = lt.buffer('mutation { createPost(input: %s) { ... on PostActionSuccess { post { id } } ... on MutationError { message } } }' % lt.gql(inp), tries=1)['createPost']
    if not r.get('post'):
        raise lt.Refused(r.get('message') or 'Buffer refused the post')
    return r['post']['id']


create.cover = 1600


def slot(t):
    """When it goes out, seen from t: at hourUK on Wednesday or an alsoOn date, or soon if that has passed. None: not the time. Work starts an hour early."""
    k = lt.london(t)
    if (k.weekday() != OPTS['weekday'] and k.strftime('%Y-%m-%d') not in OPTS['alsoOn']) or not OPTS['hourUK'] - 1 <= k.hour < OPTS['lastHourUK']:
        return None
    return t + max(timedelta(minutes=10), k.replace(hour=OPTS['hourUK'], minute=0, second=0, microsecond=0) - k)


def main(args):
    t, draft, preview, due = now(), '--draft' in args, '--preview' in args, '--due' in args
    keep, top = '--xx' in args, '--top' in args
    alone = not (draft or preview or keep or top)
    if alone and not OPTS['enabled']:
        log('the top player video is off')
        return 0
    if alone and not slot(t):
        log('not the time for the top player video')
        return 0
    boot, fixtures = fpl('bootstrap-static/'), fpl('fixtures/')
    gw = played_out(fixtures) if keep or top else finished(boot)
    if preview and args[-1].isdigit():
        gw = int(args[-1])
    if not gw:
        return 0
    st = load_state(STATE, {})
    mine = st.get(str(gw), {})
    todo = [n for n in NETWORKS if not (alone and mine.get(n, {}).get('sending'))]
    if not todo:
        log('the top player of gameweek %d is already out' % gw)
        return 0
    games = lt.matches(boot, fixtures, gw)
    if alone and t - max(k for _, _, k in games if k) > timedelta(days=OPTS['maxDays']):
        log('gameweek %d is too long ago' % gw)
        return 0
    if due:
        log('time for the top player of gameweek %d' % gw)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write('go=true\n')
        return 0
    best = scorers(gw, games)[:8]
    kept = load_state(XX, {})
    if top:
        for p in best[:3]:
            print('gameweek %d: %s (%s) %s points; log, newest first: %s' % (gw, p['name'], p['club'], show(p['pts']),
                  ' '.join('GW%d %s' % (g, show(x)) for g, x in season(p, boot, fixtures))))
        return 0
    if keep:
        i = args.index('--xx')
        hit = [p for p in best if norm(args[i + 1]) in (norm(p['name']), p['id'])]
        if len(hit) != 1:
            print('not kept: %s is not one of the top scorers of gameweek %d: %s' % (args[i + 1], gw, ', '.join(p['name'] for p in best)))
            return 1
        try:
            got = pair(args[i + 2], season(hit[0], boot, fixtures), gw)
        except (NotReady, ValueError) as e:
            print('not kept: %s' % e)
            return 1
        save_state(XX, {'gw': gw, 'players': {**(kept.get('players') or {} if kept.get('gw') == gw else {}), hit[0]['id']: got}})
        commit_state('XXPts for the top player video')
        print('kept for %s, gameweek %d: %s' % (hit[0]['name'], gw, ', '.join('GW%d %s' % (g, show(x)) for g, _, x in got)))
        return 0 if lt.pushed() else 1

    def save():
        save_state(STATE, {str(gw): mine})
        commit_state('top player state')

    def tell(words):
        words = 'Top player video, Gameweek %d: %s' % (gw, words)
        log(words)
        if alone and mine.get('told') != words:
            telegram(words)
            mine['told'] = words
            save()

    try:
        p, tied = first(best, kept.get('players') or {} if kept.get('gw') == gw else {})
        best.remove(p)
        best.insert(0, p)                                    # best[1:5] are the others in the caption
        played = [(h, a, k) for h, a, k in games if p['club'] in (h, a)]
        if len(played) != 1 or p['games'] > 1:
            raise NotReady('%s played %d matches, the video can only show one' % (p['name'], max(len(played), int(p['games']))))
        home, away, ko = played[0]
        code = {x['id']: lt.FROM_FPL.get(x['short_name'], x['short_name']) for x in boot['teams']}
        f = next(f for f in fixtures if f['event'] == gw and code[f['team_h']] == home and code[f['team_a']] == away)
        score = '%s %d-%d %s' % (lt.CLUBS[home][1], f['team_h_score'], f['team_a_score'], lt.CLUBS[away][1])
        xx = (kept.get('players') or {}).get(p['id']) if kept.get('gw') == gw else None
        if xx:
            xx[-1][1] = p['pts']                             # corrected since they were kept
        d = build(gw, p, home, away, ko, score, xx, tied)
    except (NotReady, RuntimeError) as e:
        tell('not sent: %s.' % e)
        return 1
    create.cover = round((1.1 + d['step'] * len(d['ev']) + 2.1) * 1000)
    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        for e in d['ev']:
            print(e['at'], e['title'], show(sum(s[1] for s in e['st'])))
        print('\n\n---\n\n'.join(text(n, d, best[1:5]) for n in NETWORKS))
        video(d, os.path.join(folder, 'gw%d-top-player.mp4' % gw))
        return 0
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'gw%d-top-player.mp4' % gw)
        try:
            video(d, path)
        except Exception as e:
            tell('not sent: %s.' % type(e).__name__)
            return 1
        for n in todo:
            sent = False
            try:
                org, channel = lt.find_channel(n)
                asset = lt.upload(path, org)
                if draft:
                    create(n, channel, text(n, d, best[1:5]), asset)
                    if n == 'instagram':
                        stories.video(channel, asset, seconds(d))
                    log('draft saved in Buffer: top player, %s' % n)
                    continue
                at = slot(now()) or now() + timedelta(minutes=10)
                mine[n] = {'sending': at.isoformat()}       # written down before sending, so it can never go out twice
                save()
                if not lt.pushed():
                    log('could not save the state: not sending')
                    return 1
                sent = True
                mine[n]['id'] = create(n, channel, text(n, d, best[1:5]), asset, at)
                save()
                story = stories.video(channel, asset, seconds(d), at) if n == 'instagram' else ''
                tell('%s, scheduled on %s for %s%s%s. To stop it, delete it in Buffer.' % (p['name'], n, lt.clock(at), story, '' if d['xx'] else ', without XXPts, because none came from the Waiver Wire data'))
                discord('Top player video, Gameweek %d' % gw, n, at)
                continue
            except lt.Refused as e:
                mine.pop(n, None)                           # Buffer said no: nothing was created
                why = str(e)
                if sent:
                    save()
            except Exception as e:
                why = '%s: %s' % (type(e).__name__, e)
                if sent:
                    why += '. It may have been scheduled anyway: look in Buffer. I will not try again by myself'
            bad = 1
            tell('not sent on %s: %s.' % (n, why))
    return bad


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
