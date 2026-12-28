#!/usr/bin/env python3
"""The gameweek's predicted lineups as one Instagram Reel, sent through Buffer: all the matches, about
five seconds each, with the TDS logo. It goes out at `hourUK` on the evening before the first match.

It uses the same checks as lineups_thread.py (11 starters, the right opponents, the page and the sheet
agree) and also waits until the editor is ready with the gameweek. If that does not happen by
`lastHourUK`, no Reel goes out and Totti hears why. The video is drawn by reel/render.js (Chrome and ffmpeg).

Secrets, in GitHub only and never printed: BUFFER_API_KEY, LINEUPS_FEED_URL.

    python lineups_reel.py                normal run: sends if it is time and `enabled` in config.json
    python lineups_reel.py --due          only say if it is time (go=true for GitHub), before installing anything
    python lineups_reel.py --draft        save it as a draft in Buffer, whatever the day
    python lineups_reel.py --preview DIR  make the video and print the caption, send nothing
"""
import json, os, shutil, subprocess, sys, tempfile
from datetime import timedelta
import lineups_thread as lt
import stories
from common import CFG, HERE, commit_state, discord, fpl, load_state, log, now, save_state, telegram

STATE = 'lineups_reel.json'
OPTS = CFG['lineupsReel']
INTRO, EACH = 2.4, 4.8                                      # seconds, as in reel/montage.js


def evening(games, t):
    """When the Reel goes out, seen from t: None if this is not the evening before the first match.
    Work starts an hour before hourUK, because the video takes a few minutes."""
    first = min((ko for _, _, ko in games if ko), default=None)
    if not first:
        return None
    k = lt.london(t)
    if k.date() != lt.london(first).date() - timedelta(days=1) or not OPTS['hourUK'] - 1 <= k.hour < OPTS['lastHourUK']:
        return None
    return t + (k.replace(hour=OPTS['hourUK'], minute=0, second=0, microsecond=0) - k)


def seconds(games):
    return INTRO + EACH * len(games)


def data(gw, games, teams):
    """What reel/montage.js draws, as data.js."""
    def side(c):
        formation, xi = teams[c]
        _, name, body, sleeve = lt.CLUBS[c]
        return {'n': name, 'b': body, 's': sleeve, 'f': formation, 'xi': [lt.short(n).replace('&', '&amp;').replace('<', '&lt;') for n in xi]}
    return 'const GW=%d,GAMES=%s;' % (gw, json.dumps([[side(h), side(a)] for h, a, _ in games], ensure_ascii=False))


def film(page, js, length, least, path):
    """Draws reel/<page> with js as its data.js, and measures the video: a broken one must not go out."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = shutil.copytree(os.path.join(HERE, 'reel'), os.path.join(tmp, 'reel'))
        with open(os.path.join(folder, 'data.js'), 'w', encoding='utf-8') as f:
            f.write(js)
        subprocess.run(['node', os.path.join(folder, 'render.js'), os.path.abspath(path), '', page], check=True, timeout=1500)
    r = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration,size:stream=codec_type,width,height,nb_frames', '-of', 'json', path],
                                  check=True, capture_output=True, text=True).stdout)
    v = [s for s in r['streams'] if s['codec_type'] == 'video']
    size, real, frames = int(r['format']['size']), float(r['format']['duration']), round(length * 30)
    if (len(v) != 1 or (v[0]['width'], v[0]['height']) != (1080, 1920) or int(v[0]['nb_frames']) != frames
            or not any(s['codec_type'] == 'audio' for s in r['streams']) or abs(real - length) > .2):
        raise RuntimeError('the video came out wrong')
    if not least < size < 95000000:                         # Buffer takes up to 100 MB in one request
        raise RuntimeError('the video is %.1f MB' % (size / 1e6))
    log('video: %.1f s, %.1f MB' % (real, size / 1e6))


def video(gw, games, teams, path):
    film('reel.html', data(gw, games, teams), seconds(games), 200000 * len(games), path)


def caption(gw, games):
    return OPTS['text'].format(gw=gw, n=len(games), matches=lt.fixtures(games), s=round(seconds(games)), link=lt.PAGE.split('www.')[1]) + '\n\n' + lt.OPTS['networks']['instagram']['hashtags']


def create(channel, text, asset, at=None):
    """The Reel in Buffer: scheduled for `at`, or a draft without it. Sent once only, like lt.create."""
    inp = {'text': text, 'channelId': channel, 'schedulingType': lt.Enum('automatic'),
           'assets': [{'video': {'id': asset, 'metadata': {'thumbnailOffset': 1600}}}],     # the cover: the logo and the title
           'metadata': {'instagram': {'type': lt.Enum('reel'), 'shouldShareToFeed': True}}}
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
        log('the Reel is off')
        return 0
    boot = fpl('bootstrap-static/')
    gw, _ = lt.next_gameweek(boot, t)
    if not gw:
        return 0
    mine = load_state(STATE, {}).get(str(gw), {})
    if alone and mine.get('sending'):
        log('the Reel of gameweek %d is already out' % gw)
        return 0
    games = lt.matches(boot, fpl('fixtures/?event=%d' % gw), gw)
    at = evening(games, t)
    if alone and not at:
        log('not the evening before gameweek %d' % gw)
        return 0
    if due:
        log('time for the Reel of gameweek %d' % gw)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                f.write('go=true\n')
        return 0

    def save():
        save_state(STATE, {str(gw): mine})
        commit_state('lineups reel state')

    def tell(text):
        text = 'Lineup Reel, Gameweek %d: %s' % (gw, text)
        log(text)
        if alone and mine.get('told') != text:
            telegram(text)
            mine['told'] = text
            save()

    try:
        page_gw, teams, feed = lt.read()
        lt.check(gw, page_gw, teams, feed, games)
        # a lineups post this gameweek means the editor is ready; without one the same rules decide as there
        st = load_state(lt.STATE, {})
        said = any(isinstance(w, dict) and w.get('sending') for w in st.get(str(gw), {}).values())
        why = lt.ready(st.get('seen', {}), gw, teams, feed, t) if alone and not said else None
        if why:
            raise lt.NotReady(why)
    except lt.NotReady as e:
        log('not ready:', e)
        if alone and lt.london(t).hour >= OPTS['lastHourUK'] - 1:
            tell('not sent: %s.' % e)
        return 0 if alone else 1

    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        video(gw, games, teams, os.path.join(folder, 'gw%d-reel.mp4' % gw))
        print(caption(gw, games))
        return 0
    old, sent = dict(mine), False
    try:
        org, channel = lt.find_channel('instagram')
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'gw%d-lineups.mp4' % gw)
            video(gw, games, teams, path)
            asset = lt.upload(path, org)
        if draft:
            create(channel, caption(gw, games), asset)
            stories.video(channel, asset, seconds(games))
            log('draft saved in Buffer: lineup Reel')
            return 0
        at = max(at, now() + timedelta(minutes=10))
        mine['sending'] = at.isoformat()                    # written down before sending, so it can never go out twice
        save()
        if not lt.pushed():
            log('could not save the state: not sending')
            return 1
        sent = True
        mine['id'] = create(channel, caption(gw, games), asset, at)
        save()
        tell('scheduled for %s%s. To stop it, delete it in Buffer.' % (lt.clock(at), stories.video(channel, asset, seconds(games), at)))
        discord('Lineup Reel, Gameweek %d' % gw, 'instagram', at)
        return 0
    except lt.Refused as e:
        mine.clear()
        mine.update(old)                                    # Buffer said no: nothing was created
        why = str(e)
        if sent:
            save()
    except Exception as e:
        why = type(e).__name__ + ('' if isinstance(e, subprocess.SubprocessError) else ': %s' % e)
        if sent:
            why += '. It may have been scheduled anyway: look in Buffer. I will not try again by myself'
    tell('not sent: %s.' % why)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
