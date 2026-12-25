#!/usr/bin/env python3
"""The week's waiver wrap as a short video on X and Instagram, sent through Buffer: the most claimed players,
the most dropped ones and the biggest winning bids in the leagues in config.json (`waiverWrap`).

It reads the leagues' public claim lists on Fantrax: no login, and no team or manager is ever named. It goes out
once per main waiver run, on the day of the run (Thursday, or whichever day a midweek gameweek moves it to).
The main run is the one where every league has at least `minClaims` winning claims. Claims are that run's; drops are
everything since the run before it, free agent moves too. The video is drawn by reel/render.js (Chrome and ffmpeg).

Secret, in GitHub only and never printed: BUFFER_API_KEY.

    python waiver_wrap.py                normal run: sends if it is time and `enabled` in config.json
    python waiver_wrap.py --due          only say if it is time (go=true for GitHub), before installing anything
    python waiver_wrap.py --draft        save the last run's wrap as drafts in Buffer, whatever the day
    python waiver_wrap.py --preview DIR  make the video and print the texts, send nothing
"""
import json, os, subprocess, sys, tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
import lineups_reel as lr
import lineups_thread as lt
from common import CFG, commit_state, fantrax, fpl, load_state, log, now, save_state, telegram

STATE = 'waiver_wrap.json'
OPTS = CFG['waiverWrap']
INTRO, EACH = 2.2, 4.6                                      # seconds, as in reel/wrap.js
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
    """A league's moves, back to its second newest main run."""
    moves = []
    for page in range(1, PAGES + 1):
        d = fantrax('getTransactionDetailsHistory', league, ok=lambda d: d.get('table'), maxResultsPerPage=str(PER_PAGE),
                    view='CLAIM_DROP', pageNumber=str(page))
        moves += parse(d['table']['rows'])
        if len(main_runs(moves)) > 2 or page >= d['paginatedResultSet']['totalNumPages']:
            break
    return moves


def wrap(leagues):
    """(time of the run, {added, dropped, bids}) from {league: moves}, or (None, None) while a league's run is missing."""
    runs = [main_runs(m) for m in leagues.values()]
    if any(len(r) < 2 for r in runs) or len({r[0] for r in runs}) > 1 or len({r[1] for r in runs}) > 1:
        return None, None
    run, before = runs[0][:2]
    added, dropped, bids = Counter(), Counter(), {}
    for name, moves in leagues.items():
        for at, kind, who, bid in moves:
            if kind == 'claim' and at == run:
                added[who] += 1
                if bid > bids.get(who, (0,))[0]:
                    bids[who] = (bid, name)
            elif kind == 'drop' and before < at <= run:
                dropped[who] += 1
    return run, {'added': sorted(added.items(), key=lambda a: (-a[1], -bids.get(a[0], (0,))[0], a[0]))[:5],
                 'dropped': sorted(dropped.items(), key=lambda a: (-a[1], a[0]))[:5],
                 'bids': sorted(bids.items(), key=lambda b: (-b[1][0], -added[b[0]], b[0]))[:5]}


def data(gw, w):
    """What reel/wrap.js draws, as data.js."""
    def row(who, small, v, pre):
        _, club, body, sleeve = lt.CLUBS.get(who[1], ('', '', '#888', '#888'))    # he may have left the league since
        return {'n': who[0], 's': ' · '.join(filter(None, (club, small))), 'v': v, 'pre': pre, 'post': '', 'b': body, 'sl': sleeve}
    lists = [
        {'title': 'Most claimed', 'sub': 'Teams that won him on waivers', 'c': ['#1f8f4e', '#156b39', '#22c063'],
         'rows': [row(p, '', n, '+') for p, n in w['added']]},
        {'title': 'Most dropped', 'sub': 'Teams that dropped him this week', 'c': ['#d81e26', '#8f0d14', '#ff4048'],
         'rows': [row(p, '', n, '-') for p, n in w['dropped']]},
        {'title': 'Biggest bids', 'sub': 'Top winning FAAB bids', 'c': ['#1f4fc4', '#153a96', '#ffc21a'],
         'rows': [row(p, league, bid, '$') for p, (bid, league) in w['bids']]}]
    return 'const GW=%d,WHO=%s,LISTS=%s;' % (gw, json.dumps(OPTS['who']), json.dumps([x for x in lists if x['rows']], ensure_ascii=False).replace('</', '<\\/'))


def boards(w):
    return sum(bool(w[k]) for k in ('added', 'dropped', 'bids'))


def video(gw, w, path):
    lr.film('wrap.html', data(gw, w), INTRO + EACH * boards(w), 1000000, path)


def text(network, gw, w):
    def top(k):
        first = w[k][0][1]
        names = [who[0] for who, n in w[k] if n == first][:2]
        return '%s (%d teams)' % (' and '.join(names), first)
    who, (bid, _) = w['bids'][0]
    return OPTS['text'][network].format(gw=gw, added=top('added'), dropped=top('dropped'), bid='%s, $%d' % (who[0], bid))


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
    alone = not (draft or preview)
    if alone and not OPTS['enabled']:
        log('the waiver wrap is off')
        return 0
    first, last = OPTS['postHoursUK']
    if alone and not first <= lt.london(t).hour < last:
        log('not the hours for the waiver wrap')
        return 0
    run, w = wrap({name: history(league) for league, name in OPTS['leagues'].items()})
    if not run or alone and lt.london(run).date() != lt.london(t).date():
        log('no main waiver run today')
        return 0 if alone else 1
    key = run.isoformat()
    mine = load_state(STATE, {}).get(key, {})
    todo = [n for n in NETWORKS if not (alone and mine.get(n, {}).get('sending'))]
    if not todo:
        log('the waiver wrap is already out')
        return 0
    if len(w['added']) < 5 or len(w['dropped']) < 5 or not w['bids']:
        log('too few moves for a wrap')
        return 0 if alone else 1
    gw, _ = lt.next_gameweek(fpl('bootstrap-static/'), run)
    if not gw:
        return 0
    if due:
        log('time for the waiver wrap of gameweek %d' % gw)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write('go=true\n')
        return 0
    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        video(gw, w, os.path.join(folder, 'gw%d-waiver-wrap.mp4' % gw))
        print('\n\n---\n\n'.join(text(n, gw, w) for n in NETWORKS))
        return 0

    def save():
        save_state(STATE, {key: mine})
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
            video(gw, w, path)
        except Exception as e:
            tell('not sent: %s.' % type(e).__name__)
            return 1
        for n in todo:
            sent = False
            try:
                org, channel = lt.find_channel(n)
                asset = lt.upload(path, org)
                if draft:
                    create(n, channel, text(n, gw, w), asset)
                    log('draft saved in Buffer: waiver wrap, %s' % n)
                    continue
                at = now() + timedelta(minutes=10)
                mine[n] = {'sending': at.isoformat()}       # written down before sending, so it can never go out twice
                save()
                if not lt.pushed():
                    log('could not save the state: not sending')
                    return 1
                sent = True
                mine[n]['id'] = create(n, channel, text(n, gw, w), asset, at)
                save()
                tell('scheduled on %s for %s. To stop it, delete it in Buffer.' % (n, lt.clock(at)))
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
