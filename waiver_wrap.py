#!/usr/bin/env python3
"""The week's waiver wrap as a short video on X and Instagram, sent through Buffer: the top winning bids in each
league in config.json (`waiverWrap`), then the players whose rostered % moved most across Fantrax this week.

It reads public pages on Fantrax: no login, and no team or manager is ever named. It goes out once per main waiver run
(Thursday, or whichever day a midweek gameweek moves it to): the one where every league has at least `minClaims`
winning claims. The bids are there at once. The rostered % is not, so it waits until those numbers have moved since
before the run and the players claimed in it are up; if they have not by the last chance, it goes out with the leagues' boards only.
A league's logo is reel/league_<key>.png; without that file its board has a badge with the letters in config.json.

Secret, in GitHub only and never printed: BUFFER_API_KEY.

    python waiver_wrap.py                normal run: sends if it is time and `enabled` in config.json
    python waiver_wrap.py --due          note the rostered % before a run, and say if it is time (go=true for GitHub)
    python waiver_wrap.py --now          send the last run's wrap now, because Totti asked: no waiting, still never twice
    python waiver_wrap.py --draft        save the last run's wrap as drafts in Buffer, whatever the day
    python waiver_wrap.py --preview DIR  make the video and print the texts, send nothing
"""
import json, os, subprocess, sys, tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
import lineups_reel as lr
import lineups_thread as lt
import stories
from common import CFG, HERE, commit_state, discord, fantrax, fpl, load_state, log, now, save_state, telegram

STATE = 'waiver_wrap.json'
OPTS = CFG['waiverWrap']
INTRO, EACH = 2.2, 4.4                                      # seconds, as in reel/wrap.js
NETWORKS = ('x', 'instagram')
PER_PAGE, PAGES = 500, 4


def utc(text):
    """Fantrax's 'Thu Dec 24, 2026, 10:00AM' (New York time) in UTC. US summer time: second Sunday of March to first of November."""
    t = datetime.strptime(text, '%a %b %d, %Y, %I:%M%p').replace(tzinfo=timezone.utc)
    def sunday(month, nth):
        d = datetime(t.year, month, 1, 2, tzinfo=timezone.utc)
        return d + timedelta(days=(6 - d.weekday()) % 7 + 7 * (nth - 1))
    return t + timedelta(hours=4 if sunday(3, 2) <= t < sunday(11, 1) else 5)


def parse(rows):
    """[(time, 'claim' | 'free' | 'drop', (name, club), bid)], newest first. A drop made with a claim has no time of its own."""
    out, at = [], None
    for r in rows:
        x = {c['key']: c.get('content') for c in r['cells']}
        if x.get('date'):
            at = utc(x['date'])
        if not at or r.get('resultCode') != 'EXECUTED' or r.get('deleted'):
            continue
        s, code = r['scorer'], r.get('transactionCode')
        kind = 'drop' if code == 'DROP' else 'claim' if code == 'CLAIM' and r.get('claimType') == 'WW' else 'free' if code == 'CLAIM' else None
        if kind:
            out.append((at, kind, (s['name'], s.get('teamShortName')), round(float(x.get('bid') or 0)) if kind == 'claim' else 0))
    return out


def main_runs(moves):
    """The times of a league's main waiver runs, newest first."""
    n = Counter(at for at, kind, _, _ in moves if kind == 'claim')
    return sorted((at for at, k in n.items() if k >= OPTS['minClaims']), reverse=True)


def history(league):
    """A league's moves, back to its newest main run and past it."""
    moves = []
    for page in range(1, PAGES + 1):
        d = fantrax('getTransactionDetailsHistory', league, ok=lambda d: d.get('table'), maxResultsPerPage=str(PER_PAGE),
                    view='CLAIM_DROP', pageNumber=str(page))
        moves += parse(d['table']['rows'])
        runs = main_runs(moves)
        if runs and moves[-1][0] < runs[0] or page >= d['paginatedResultSet']['totalNumPages']:
            break
    return moves


def bids(leagues):
    """(time of the run, {league: (winning claims, [(player, top bid, his winning claims)])}), or (None, None) while a league's run is missing."""
    runs = {next(iter(main_runs(m)), None) for m in leagues.values()}
    if len(runs) != 1 or None in runs:
        return None, None
    run, out = runs.pop(), {}
    for key, moves in leagues.items():
        won = {}
        for at, kind, who, bid in moves:
            if kind == 'claim' and at == run:
                won.setdefault(who, []).append(bid)
        top = sorted(((who, max(b), len(b)) for who, b in won.items()), key=lambda x: (-x[1], -x[2], x[0]))
        out[key] = (sum(map(len, won.values())), top[:5])
    return run, out


def rostered(league):
    """{player id: ((name, club), rostered %, change in the week)} across Fantrax, whichever league it is asked for."""
    d = fantrax('getPlayerStats', league, ok=lambda d: len(d.get('statsTable') or []) > 300, statusOrTeamFilter='ALL', maxResultsPerPage='1000', view='STATS')
    head = [c.get('shortName') for c in d['tableHeader']['cells']]
    r, c = head.index('Ros'), head.index('+/-')
    num = lambda x: int(float(str(x.get('content') or 0).replace('%', '').replace('+', '') or 0))
    return {p['scorer']['scorerId']: ((p['scorer']['name'], p['scorer'].get('teamShortName')), num(p['cells'][r]), num(p['cells'][c])) for p in d['statsTable']}


def moved(before, ros):
    """How many players' rostered % is not what it was before the run."""
    return sum(before.get(i, 0) != p[1] for i, p in ros.items()) if before else 0


def settled(before, ros, leagues, run):
    """Whether Fantrax has finished with the rostered % after the run. On Dec 29 2026 it had counted the drops but not the
    adds: the player our leagues claimed most was shown as the most dropped. So the players claimed in the run must be up
    on the whole (weighted by winning claims), and every player on the Most added board by at least `minRise`."""
    if moved(before, ros) < OPTS['minMoved']:
        return False
    won = Counter(who for moves in leagues.values() for at, kind, who, _ in moves if kind == 'claim' and at == run)
    change = sum(won[p[0]] * (p[1] - before.get(i, 0)) for i, p in ros.items() if p[0] in won)
    up = movers(ros)[0]
    return change > 0 and len(up) == 5 and up[-1][2] >= OPTS['minRise']


def movers(ros):
    """(up, down): five each, only players at a Premier League club now."""
    ps = [p for p in ros.values() if p[0][1] in lt.CLUBS]
    return (sorted((p for p in ps if p[2] > 0), key=lambda p: (-p[2], -p[1], p[0]))[:5],
            sorted((p for p in ps if p[2] < 0), key=lambda p: (p[2], p[1], p[0]))[:5])


# ---------- what it looks like and says ----------

def boards(won, ros):
    def row(who, small, v, pre, post=''):
        _, club, body, sleeve = lt.CLUBS.get(who[1], ('', '', '#888', '#888'))    # he may have left the league since
        return {'n': who[0], 's': ' · '.join(filter(None, (club, small))), 'v': v, 'pre': pre, 'post': post, 'b': body, 'sl': sleeve}
    out, added = [], []
    for key, (claims, top) in won.items():
        lg = OPTS['leagues'][key]
        logo = 'league_%s.png' % lg['key']
        out.append({'title': 'Top bids', 'sub': '%s · %d winning claims' % (lg['name'], claims), 'c': lg['colours'], 'badge': lg['badge'],
                    'logo': logo if os.path.exists(os.path.join(HERE, 'reel', logo)) else None,
                    'rows': [row(who, '%d winning claim%s' % (n, 's' * (n > 1)), bid, '$') for who, bid, n in top]})
    if ros:
        up, down = movers(ros)
        sub = 'Weekly change in rostered %, all of Fantrax'
        added.append({'title': 'Most added', 'sub': sub, 'c': ['#1f8f4e', '#156b39', '#22c063'], 'rows': [row(w, 'on %d%% of rosters' % r, c, '+', '%') for w, r, c in up]})
        added.append({'title': 'Most dropped', 'sub': sub, 'c': ['#d81e26', '#8f0d14', '#ff4048'], 'rows': [row(w, 'on %d%% of rosters' % r, -c, '-', '%') for w, r, c in down]})
    return out + added if OPTS['leaguesFirst'] else added + out


def video(gw, lists, path):
    js = 'const GW=%d,WHO=%s,LISTS=%s;' % (gw, json.dumps(OPTS['who']), json.dumps(lists, ensure_ascii=False))
    lr.film('wrap.html', js, INTRO + EACH * len(lists), 1000000, path)


def text(network, gw, won, ros):
    """Instagram searches captions, so every player in the video is named there. X gets the first three of each
    list and the best bid per league, fewer if it would not fit in a post."""
    def bids_of(k, n):
        return ', '.join('%s $%d' % (who[0], bid) for who, bid, _ in won[k][1][:n])

    def lines(n):
        if network == 'x':
            leagues = ['Top bids: ' + ', '.join('%s (%s)' % (bids_of(k, 1), OPTS['leagues'][k]['short']) for k in won)]
        else:
            leagues = ['Top waiver bids, %s: %s' % (OPTS['leagues'][k]['name'], bids_of(k, n)) for k in won]
        if not ros:
            return leagues
        moves = ['%s: %s' % (name, ', '.join('%s %+d%%' % (p[0][0], p[2]) for p in ps[:n])) for name, ps in zip(('Most added', 'Most dropped'), movers(ros))]
        return leagues + moves if OPTS['leaguesFirst'] else moves + leagues
    for n in (3, 2, 1) if network == 'x' else (5,):
        words = OPTS['text'][network].format(gw=gw, lines=('\n' if network == 'x' else '\n\n').join(lines(n)))
        if len(words) <= 280:
            break
    return words


def create(network, channel, words, asset, at=None):
    """The post in Buffer. Sent once only, like lt.create."""
    if network == 'instagram':
        return lr.create(channel, words, asset, at)
    inp = {'text': words, 'channelId': channel, 'schedulingType': lt.Enum('automatic'), 'assets': [{'video': {'id': asset}}]}
    if at:
        inp.update(mode=lt.Enum('customScheduled'), dueAt=at.strftime('%Y-%m-%dT%H:%M:%S.000Z'))
    else:
        inp.update(mode=lt.Enum('addToQueue'), saveToDraft=True)
    r = lt.buffer('mutation { createPost(input: %s) { ... on PostActionSuccess { post { id } } ... on MutationError { message } } }' % lt.gql(inp), tries=1)['createPost']
    if not r.get('post'):
        raise lt.Refused(r.get('message') or 'Buffer refused the post')
    return r['post']['id']


def main(args):
    t, draft, preview, due = now(), '--draft' in args, '--preview' in args, '--due' in args
    alone = not (draft or preview)                          # it really posts
    auto = alone and '--now' not in args                    # by itself: only when it is time
    if auto and not OPTS['enabled']:
        log('the waiver wrap is off')
        return 0
    first, last = OPTS['postHoursUK']
    hour = lt.london(t).hour
    if auto and not first <= hour < last:
        log('not the hours for the waiver wrap')
        return 0
    some = next(iter(OPTS['leagues']))
    leagues = {key: history(key) for key in OPTS['leagues']}
    run, won = bids(leagues)
    st = load_state(STATE, {})
    age = (lt.london(t).date() - lt.london(run).date()).days if run else 99
    if auto and age > 1:                                   # nothing to post: remember the numbers as they are before the next run
        ros = {i: p[1] for i, p in rostered(some).items() if p[1]}
        if due and hour < 16 and ros != st.get('before'):
            save_state(STATE, dict(st, before=ros))
            commit_state('rostered % before the waivers')
        log('no main waiver run since yesterday')
        return 0
    if not run:
        log('no main waiver run')
        return 1
    key = run.isoformat()
    mine = st.get(key, {})
    todo = [n for n in NETWORKS if not (alone and mine.get(n, {}).get('sending'))]
    if not todo:
        log('the waiver wrap is already out')
        return 0
    if any(len(top) < 5 for _, top in won.values()):
        log('too few claims for a wrap')
        return 0 if alone else 1
    gw, deadline = lt.next_gameweek(fpl('bootstrap-static/'), run)
    if not gw or alone and t > deadline - timedelta(hours=1):
        log('too late for this waiver wrap')
        return 0
    if auto and t < run + timedelta(hours=1):              # Fantrax works through every league's claims first
        log('the waivers have only just run')
        return 0
    if auto and not st.get('before'):                      # switched on after this run: start with the next one
        log('no rostered % from before this run: waiting for the next one')
        return 0
    ros = rostered(some)
    if auto and not settled(st['before'], ros, leagues, run):
        if t < deadline - timedelta(hours=3) and not (age == 1 and hour >= last - 2):
            log('Fantrax has not finished updating the rostered %% since the run yet (%d players changed)' % moved(st['before'], ros))
            return 0
        ros = None
    if ros and min(map(len, movers(ros))) < 5:
        ros = None
    if due:
        log('time for the waiver wrap of gameweek %d' % gw)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write('go=true\n')
        return 0
    lists = boards(won, ros)
    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        video(gw, lists, os.path.join(folder, 'gw%d-waiver-wrap.mp4' % gw))
        print('\n\n---\n\n'.join(text(n, gw, won, ros) for n in NETWORKS))
        return 0

    def save():
        save_state(STATE, {'before': st.get('before', {}), key: mine})
        commit_state('waiver wrap state')

    def tell(words):
        words = 'Waiver wrap, Gameweek %d: %s' % (gw, words)
        log(words)
        if alone and mine.get('told') != words:
            telegram(words)
            mine['told'] = words
            save()

    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'gw%d-waiver-wrap.mp4' % gw)
        try:
            video(gw, lists, path)
        except Exception as e:
            tell('not sent: %s.' % type(e).__name__)
            return 1
        for n in todo:
            sent = False
            try:
                org, channel = lt.find_channel(n)
                asset = lt.upload(path, org)
                if draft:
                    create(n, channel, text(n, gw, won, ros), asset)
                    if n == 'instagram':
                        stories.video(channel, asset, INTRO + EACH * len(lists))
                    log('draft saved in Buffer: waiver wrap, %s' % n)
                    continue
                at = now() + timedelta(minutes=10)
                mine[n] = {'sending': at.isoformat()}       # written down before sending, so it can never go out twice
                save()
                if not lt.pushed():
                    log('could not save the state: not sending')
                    return 1
                sent = True
                mine[n]['id'] = create(n, channel, text(n, gw, won, ros), asset, at)
                save()
                story = stories.video(channel, asset, INTRO + EACH * len(lists), at) if n == 'instagram' else ''
                tell('scheduled on %s for %s%s%s. To stop it, delete it in Buffer.' % (n, lt.clock(at), story, '' if ros else ', without the rostered % boards'))
                discord('Waiver wrap, Gameweek %d' % gw, n, at)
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
