#!/usr/bin/env python3
"""The start of the week on X and Instagram, one picture each, sent through Buffer:

  Team of the Week       the day after the gameweek's last match (Monday, or Tuesday after a Monday night match): the
                         XI with the most Fantrax points that a Fantrax team could field (1 G, 3-5 D, 2-5 M, 1-3 F)
  Ghosters of the Week   the day after that: the five best scores by outfield players who got no points from a goal, an
                         assist or a clean sheet. If that day is Wednesday (the top player video) or the next gameweek's
                         deadline day, it goes out on the same day as the Team of the Week, later.

Scores come from Fantrax's own player list (Default Scoring, everybody, no login), read the way top_player.py does.
Fantrax still corrects a few for a day or two, so the texts say so. The stats of everyone shown must add up exactly to
his points and every club must have at least 11 players who played, or nothing goes out. Drawn by reel/week.js.

Secret, in GitHub only and never printed: BUFFER_API_KEY.

    python week_posts.py                     normal run: sends what is due and `enabled` in config.json
    python week_posts.py --draft             save both as drafts in Buffer, whatever the day
    python week_posts.py --preview DIR [GW]  draw both and print the texts, send nothing
"""
import json, os, shutil, struct, subprocess, sys, tempfile
from collections import Counter
from datetime import timedelta
import lineups_thread as lt
import stories
import top_player as tp
from common import CFG, HERE, commit_state, discord, fpl, load_state, log, now, save_state, telegram

STATE = 'week_posts.json'
OPTS = CFG['weekPosts']
NETWORKS = ('x', 'instagram')
KINDS = ('team', 'ghosters')
STORY = {'team': 'How many did you have?', 'ghosters': 'Did you have any of them?'}     # under the picture in the Story
LINES = (('G', 'Goalkeeper'), ('D', 'Defenders'), ('M', 'Midfielders'), ('F', 'Forwards'))
SHAPES = [(d, m, 10 - d - m) for d in range(3, 6) for m in range(2, 6) if 1 <= 10 - d - m <= 3]


# ---------- when ----------

def days(games, deadline):
    """{kind: the UK date it goes out}. deadline: the next gameweek's, or None."""
    team = lt.london(max(k for _, _, k in games if k)).date() + timedelta(days=1)
    ghosters = team + timedelta(days=1)
    if ghosters.weekday() == CFG['topPlayer']['weekday'] or deadline and ghosters >= lt.london(deadline).date():
        ghosters = team
    return {'team': team, 'ghosters': ghosters}


def slot(kind, day, t):
    """When it goes out, seen from t: at its hour, or soon if that has passed. None: not now. Work starts an hour early."""
    k, hour = lt.london(t), OPTS['hourUK'][kind]
    if k.date() != day or not hour - 1 <= k.hour < OPTS['lastHourUK']:
        return None
    return t + max(timedelta(minutes=10), k.replace(hour=hour, minute=0, second=0, microsecond=0) - k)


# ---------- who ----------

def check(players, games):
    """Raises NotReady if Fantrax does not have every match yet."""
    n = Counter(p['club'] for p in players)
    short = sorted({c for h, a, _ in games for c in (h, a) if n[c] < 11})
    if short:
        raise tp.NotReady('Fantrax has fewer than 11 players with minutes for %s' % ', '.join(short))


def best_xi(players):
    """[[keeper], defenders, midfielders, forwards], each best first. players: best first."""
    by = {k: [p for p in players if p['pos'] == k] for k, _ in LINES}
    fits = [s for s in SHAPES if all(len(by[k]) >= n for k, n in zip('DMF', s))]
    if not fits or not by['G']:
        raise tp.NotReady('there are not enough players for an XI')
    shape = max(fits, key=lambda s: sum(p['pts'] for k, n in zip('DMF', s) for p in by[k][:n]))
    return [by['G'][:1]] + [by[k][:n] for k, n in zip('DMF', shape)]


def ghosters(players):
    """The five best. A forward's clean sheet is worth nothing on Fantrax, so it does not count as one."""
    out = [p for p in players if p['pos'] != 'G' and not any(p['st'][k] and tp.worth(p['pos'], k) for k in ('G', 'AT', 'CS'))][:5]
    if len(out) < 5:
        raise tp.NotReady('there are not five ghosters')
    return out


def stats(p):
    """His three biggest stats in words. In a double gameweek the free first goal against counts per match, so no adding up."""
    if p['games'] > 1:
        rows = sorted(([tp.STATS[k][3 if n == 1 else 4], n, tp.worth(p['pos'], k) * n] for k, n in p['st'].items() if n), key=lambda r: -r[2])
    else:
        rows = tp.rows(p)
    return ['%d %s' % (r[1], r[0]) for r in rows if r[2] > 0][:3]


def names(players):
    """Surnames as on the lineups; two of the same get an initial."""
    n = Counter(lt.short(p['name']) for p in players)
    return [s if n[s] == 1 else '%s. %s' % (p['name'][0], s) for p in players for s in [lt.short(p['name'])]]


def data(kind, gw, lines):
    """What reel/week.js draws, as data.js."""
    everyone = [p for line in lines for p in line]
    gone = [p['name'] for p in everyone if p['club'] not in lt.CLUBS]
    if gone:
        raise tp.NotReady('Fantrax no longer has %s at a Premier League club' % ', '.join(gone))
    short = dict(zip((p['id'] for p in everyone), names(everyone)))
    def one(p):
        _, club, body, sleeve = lt.CLUBS[p['club']]
        return {'n': short[p['id']], 'c': club, 'b': body, 's': sleeve, 'pts': p['pts'], 'st': stats(p)}
    return {'kind': kind, 'gw': gw, 'shape': '-'.join(str(len(line)) for line in lines[1:]), 'sum': sum(p['pts'] for p in everyone), 'lines': [[one(p) for p in line] for line in lines]}


# ---------- what it looks like and says ----------

def draw(d, path, scale):
    """The picture, 1080x1350 times scale. A broken one must not go out."""
    chrome = os.environ.get('CHROME') or next(filter(None, map(shutil.which, ('google-chrome', 'chromium', 'chrome'))), None)
    if not chrome:
        raise RuntimeError('no Chrome to draw the picture with')
    path = os.path.abspath(path)
    with tempfile.TemporaryDirectory() as tmp:
        folder = shutil.copytree(os.path.join(HERE, 'reel'), os.path.join(tmp, 'reel'), ignore=shutil.ignore_patterns('*.m4a'))
        with open(os.path.join(folder, 'data.js'), 'w', encoding='utf-8') as f:
            f.write('const D=%s;' % json.dumps(d, ensure_ascii=False))
        subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files', '--disable-background-networking',
                        '--disable-component-update', '--window-size=1080,1350', '--force-device-scale-factor=%d' % scale, '--user-data-dir=' + os.path.join(tmp, 'profile'),
                        '--virtual-time-budget=10000', '--screenshot=' + path, 'file://' + os.path.join(folder, 'week.html')],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    with open(path, 'rb') as f:
        head = f.read(24)
    if struct.unpack('>II', head[16:24]) != (1080 * scale, 1350 * scale) or os.path.getsize(path) < 150000:
        raise RuntimeError('the picture came out wrong')


def text(network, kind, gw, lines):
    """Instagram searches captions, so everyone in the picture is named there. X gets the best few, fewer if it would not fit."""
    everyone = sorted((p for line in lines for p in line), key=lambda p: (-p['pts'], p['name']))
    club = lambda p: lt.CLUBS[p['club']][1]
    if network == 'instagram':
        if kind == 'team':
            who = '\n'.join('%s: %s' % (label, ', '.join('%s (%s) %s' % (p['name'], club(p), tp.show(p['pts'])) for p in line)) for (_, label), line in zip(LINES, lines))
        else:
            who = '\n'.join('%d. %s (%s) %s: %s' % (i, p['name'], club(p), tp.show(p['pts']), ', '.join(stats(p))) for i, p in enumerate(everyone, 1))
        tries = [who]
    else:
        tries = ['\n'.join('%s %s' % (p['name'], tp.show(p['pts'])) for p in everyone[:n]) for n in (5, 4, 3)]
    for who in tries:
        words = OPTS['text'][kind][network].format(gw=gw, points=tp.show(sum(p['pts'] for p in everyone)), shape='-'.join(str(len(x)) for x in lines[1:]), players=who)
        if len(words) <= 275:
            break
    return words


def alt(kind, gw, lines):
    title = {'team': 'Fantrax Team of the Week', 'ghosters': 'Fantrax Ghosters of the Week, no goal, assist or clean sheet'}[kind]
    return '%s, Gameweek %d: %s' % (title, gw, ', '.join('%s %s' % (p['name'], tp.show(p['pts'])) for line in lines for p in line))


# ---------- sending ----------

def create(network, channel, words, asset, description, at=None):
    """The post in Buffer: scheduled for `at`, or a draft without it. Sent once only, like lt.create."""
    inp = {'text': words, 'channelId': channel, 'schedulingType': lt.Enum('automatic'), 'assets': [{'image': {'id': asset, 'metadata': {'altText': description}}}]}
    if network == 'instagram':
        inp['metadata'] = {'instagram': {'type': lt.Enum('post'), 'shouldShareToFeed': True}}
    if at:
        inp.update(mode=lt.Enum('customScheduled'), dueAt=at.strftime('%Y-%m-%dT%H:%M:%S.000Z'))
    else:
        inp.update(mode=lt.Enum('addToQueue'), saveToDraft=True)
    r = lt.buffer('mutation { createPost(input: %s) { ... on PostActionSuccess { post { id } } ... on MutationError { message } } }' % lt.gql(inp), tries=1)['createPost']
    if not r.get('post'):
        raise lt.Refused(r.get('message') or 'Buffer refused the post')
    return r['post']['id']


def send(kind, gw, lines, day, st, draft):
    """One picture to every network that does not have it yet. Returns 1 if something went wrong."""
    mine = st.setdefault(str(gw), {}).setdefault(kind, {})
    title = {'team': 'Team of the Week', 'ghosters': 'Ghosters of the Week'}[kind]

    def save():
        save_state(STATE, {str(gw): st[str(gw)]})
        commit_state('week posts state')

    def tell(words):
        words = '%s, Gameweek %d: %s' % (title, gw, words)
        log(words)
        if not draft and mine.get('told') != words:
            telegram(words)
            mine['told'] = words
            save()

    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for n in NETWORKS:
            if not draft and mine.get(n, {}).get('sending'):
                continue
            sent = False
            try:
                path = os.path.join(tmp, 'gw%d-%s-%s.png' % (gw, kind, n))
                draw(data(kind, gw, lines), path, 2 if n == 'x' else 1)
                org, channel = lt.find_channel(n)
                asset, words, description = lt.upload(path, org), text(n, kind, gw, lines), alt(kind, gw, lines)
                if draft:
                    create(n, channel, words, asset, description)
                    if n == 'instagram':
                        stories.slides(org, channel, [(path, description)], STORY[kind])
                    log('draft saved in Buffer: %s, %s' % (title, n))
                    continue
                at = slot(kind, day, now())
                if not at:
                    log('too late for %s on %s' % (title, n))
                    continue
                mine[n] = {'sending': at.isoformat()}       # written down before sending, so it can never go out twice
                save()
                if not lt.pushed():
                    log('could not save the state: not sending')
                    return 1
                sent = True
                mine[n]['id'] = create(n, channel, words, asset, description, at)
                save()
                story = stories.slides(org, channel, [(path, description)], STORY[kind], at) if n == 'instagram' else ''
                tell('scheduled on %s for %s%s. To stop it, delete it in Buffer.' % (n, lt.clock(at), story))
                discord('%s, Gameweek %d' % (title, gw), n, at)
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


def main(args):
    t, draft, preview = now(), '--draft' in args, '--preview' in args
    alone = not (draft or preview)
    if alone and not OPTS['enabled']:
        log('the week posts are off')
        return 0
    boot, fixtures = fpl('bootstrap-static/'), fpl('fixtures/')
    gw = int(args[-1]) if preview and args[-1].isdigit() else tp.played_out(fixtures)
    if not gw:
        return 0
    games = lt.matches(boot, fixtures, gw)
    st = load_state(STATE, {})
    deadline = next((lt.when(e['deadline_time']) for e in boot['events'] if e['id'] == gw + 1), None)
    day = days(games, deadline)
    todo = [k for k in KINDS if not alone or slot(k, day[k], t) and any(not st.get(str(gw), {}).get(k, {}).get(n, {}).get('sending') for n in NETWORKS)]
    if not todo:
        log('nothing to post for gameweek %d now (Team of the Week %s, Ghosters %s)' % (gw, day['team'], day['ghosters']))
        return 0
    try:
        players = tp.scorers(gw, games)
        check(players, games)
        lines = {'team': best_xi(players), 'ghosters': [ghosters(players)]}
        for k in todo:
            data(k, gw, lines[k])                           # the points must add up before anything is drawn
    except (tp.NotReady, RuntimeError) as e:
        log('not ready: %s' % e)
        if alone and lt.london(t).hour >= OPTS['lastHourUK'] - 1:
            telegram('Week posts, Gameweek %d: not sent today: %s.' % (gw, e))
        return 1
    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        for k in todo:
            draw(data(k, gw, lines[k]), os.path.join(folder, 'gw%d-%s.png' % (gw, k)), 2)
            print('\n\n---\n\n'.join(text(n, k, gw, lines[k]) for n in NETWORKS) + '\n\n===\n')
        print('would go out:', {k: str(v) for k, v in day.items()})
        return 0
    return max(send(k, gw, lines[k], day[k], st, draft) for k in todo)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
