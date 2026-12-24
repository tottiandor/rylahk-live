#!/usr/bin/env python3
"""The weekly predicted lineups on X (a thread) and Instagram (a carousel), sent through Buffer.

Once a gameweek, the evening before the FPL deadline: reads the public lineups page
(formation and names, in slot order), checks it against the editor's feed and the official
fixtures, draws one picture per match and schedules the posts in Buffer. Nobody looks at it
first, so anything that does not add up stops it: it tells Totti on Telegram and tries again
on the next run, until two hours before the deadline.

Secrets, in GitHub only and never printed: BUFFER_API_KEY, LINEUPS_FEED_URL.

    python lineups_thread.py                normal run: sends when it is due, to the networks enabled in config.json
    python lineups_thread.py --preview DIR  draw the pictures and print the texts, send nothing
    python lineups_thread.py --draft        save everything as drafts in Buffer, whatever the day
    python lineups_thread.py --due          exit 0 if a run is needed now
"""
import base64, html, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from common import CFG, HERE, UA, commit_state, fpl, load_state, log, norm, now, save_state, telegram

PAGE = 'https://www.thedraftsociety.com/predicted-lineups'
BUFFER = 'https://api.buffer.com'
UPLOADS = 'https://uploads.buffer.com/uploads'
STATE = 'lineups_thread.json'
OPTS = CFG['lineupsThread']
SERVICES = {'x': ('twitter', 'x'), 'instagram': ('instagram',)}
LABEL = {'x': 'X thread', 'instagram': 'Instagram carousel'}

# code: name on the lineups page, short name, shirt, sleeves (the same colours as the page)
CLUBS = {
    'ARS': ('Arsenal', 'Arsenal', '#d9141e', '#fff'), 'AVL': ('Aston Villa', 'Aston Villa', '#7a1539', '#8fc3ea'),
    'BHA': ('Brighton', 'Brighton', '#1158b5', '#fff'), 'BOU': ('Bournemouth', 'Bournemouth', '#c4161c', '#111'),
    'BRF': ('Brentford', 'Brentford', '#e02128', '#fff'), 'CHE': ('Chelsea', 'Chelsea', '#1a3fa8', '#1a3fa8'),
    'COV': ('Coventry City', 'Coventry City', '#6db8e8', '#6db8e8'), 'CRY': ('Crystal Palace', 'Crystal Palace', '#1b458f', '#c4122e'),
    'EVE': ('Everton', 'Everton', '#1d4bb5', '#1d4bb5'), 'FUL': ('Fulham', 'Fulham', '#f5f5f5', '#1a1a1a'),
    'HUL': ('Hull City', 'Hull City', '#f2971b', '#1a1a1a'), 'IPS': ('Ipswich Town', 'Ipswich Town', '#2257c5', '#fff'),
    'LEE': ('Leeds United', 'Leeds United', '#f7f7f7', '#f7f7f7'), 'LIV': ('Liverpool', 'Liverpool', '#b80f22', '#b80f22'),
    'MCI': ('Man City', 'Man City', '#7fc0ec', '#7fc0ec'), 'MUN': ('Man United', 'Man United', '#d81e26', '#d81e26'),
    'NEW': ('Newcastle', 'Newcastle', '#111', '#f5f5f5'), 'NOT': ('Nottingham Forest', "Nott'm Forest", '#dd0f22', '#dd0f22'),
    'SUN': ('Sunderland', 'Sunderland', '#e2202c', '#f5f5f5'), 'TOT': ('Tottenham', 'Tottenham', '#f7f7f7', '#152450')}
FROM_FPL = {v: k for k, v in CFG['fplClubAlias'].items()}
NICK = {'gabriel magalhaes': 'Gabriel', 'alisson becker': 'Alisson', 'joao pedro': 'João Pedro', 'abdul fatawu': 'Fatawu'}


class NotReady(Exception):
    """The lineups, the feed and the fixtures do not agree: do not post."""


# ---------- when ----------

def london(t):
    """UTC to UK clock time (BST from the last Sunday of March to the last Sunday of October, 01:00 UTC)."""
    def last_sunday(month):
        d = datetime(t.year, month, 31, 1, tzinfo=timezone.utc)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    return t + timedelta(hours=1) if last_sunday(3) <= t < last_sunday(10) else t


def when(iso):
    return datetime.fromisoformat(iso.replace('Z', '+00:00'))


def post_time(deadline):
    """hourUK o'clock on the day before the deadline's UK date."""
    local = london(deadline) - timedelta(days=1)
    t = local.replace(hour=OPTS['hourUK'], minute=0, second=0, microsecond=0)
    return t - (london(t) - t)


def next_gameweek(boot, t):
    for e in boot['events']:
        if when(e['deadline_time']) > t:
            return e['id'], when(e['deadline_time'])
    return None, None


def is_due(deadline, t):
    """From 90 minutes before the post time (it is then scheduled for the exact time) to two hours before the deadline."""
    return post_time(deadline) - timedelta(minutes=90) <= t <= deadline - timedelta(hours=2)


# ---------- what ----------

def http(url, data=None, headers=None, tries=3):
    """The body as text. Errors never carry the address: the feed's is private."""
    last = ''
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            last = 'answered %s' % e.code
        except Exception as e:
            last = type(e).__name__
        if i + 1 < tries:
            time.sleep(3 * (i + 1))
    raise RuntimeError(last)


def parse_page(text):
    """(gameweek, {code: (formation, [11 names in slot order])}) from the lineups page's text."""
    text = html.unescape(re.sub(r'<br\s*/?>', '\n', text))
    code = {v[0]: k for k, v in CLUBS.items()}
    gws, teams = set(), {}
    for m in re.finditer(r'([^\n<>]{2,40}) predicted lineup, Gameweek (\d+)\n(?:Next match: [^\n<]+\n)?Formation: ([\d-]+)\n'
                         r'Goalkeeper: ([^\n<]+)\nDefence: ([^\n<]+)\nMidfield: ([^\n<]+)\nAttack: ([^\n<]+)', text):
        if m[1] not in code:
            raise NotReady('the lineups page has a club I do not know: %s' % m[1])
        xi = [n.strip() for g in m.groups()[3:] for n in g.split(', ')]
        if len(xi) != 11 or 1 + sum(map(int, m[3].split('-'))) != 11:
            raise NotReady('%s does not have 11 players in a full formation' % m[1])
        gws.add(int(m[2]))
        teams[code[m[1]]] = (m[3], xi)
    if len(gws) != 1:
        raise NotReady('could not read one gameweek from the lineups page')
    return gws.pop(), teams


def matches(boot, fixtures, gw):
    """[(home, away, kickoff or None)] of the gameweek, by kickoff."""
    code = {t['id']: FROM_FPL.get(t['short_name'], t['short_name']) for t in boot['teams']}
    out = [(code[f['team_h']], code[f['team_a']], when(f['kickoff_time']) if f.get('kickoff_time') else None)
           for f in fixtures if f.get('event') == gw]
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(out, key=lambda m: (m[2] or far, m[0]))


def check(gw, page_gw, teams, feed, games):
    """Raises NotReady unless the page, the editor's feed and the fixtures tell the same story.
    Returns {(club, normalised name): Fantrax position}."""
    if page_gw != gw:
        raise NotReady('the lineups page shows Gameweek %d, the next one is %d' % (page_gw, gw))
    if feed.get('error') or not feed.get('clubs'):
        raise NotReady("the lineups sheet could not be read")
    if not games:
        raise NotReady('there are no fixtures for Gameweek %d' % gw)
    if len(games) > 24:
        raise NotReady('%d matches do not fit in one thread' % len(games))
    opps = {}
    for h, a, _ in games:
        opps.setdefault(h, []).append(a)
        opps.setdefault(a, []).append(h)
    held = [c for c in feed.get('held') or [] if c in opps]
    if held:
        raise NotReady('not exactly 11 starters in the sheet for %s' % ', '.join(held))
    pos = {}
    for c, o in opps.items():
        if c not in teams or c not in feed['clubs']:
            raise NotReady('no lineup for %s' % c)
        f = feed['clubs'][c]
        if len(o) == 1 and f.get('opp') != o[0]:
            raise NotReady("the sheet has %s against %s, the fixture is against %s" % (c, f.get('opp') or 'nobody', o[0]))
        if sorted(norm(p[0]) for p in f['xi']) != sorted(norm(n) for n in teams[c][1]):
            raise NotReady('the lineups page is behind the sheet for %s' % c)
        pos.update({(c, norm(p[0])): p[1] for p in f['xi']})
    return pos


def texts(gw, teams, games):
    """The opener, then one post per match."""
    out = [OPTS['networks']['x']['text'].format(gw=gw, link=PAGE)]
    for h, a, ko in games:
        t = '%s (%s) v %s (%s)' % (CLUBS[h][1], teams[h][0], CLUBS[a][1], teams[a][0])
        if ko:
            k = london(ko)
            t += '\n%s, %s UK' % (k.strftime('%A ') + str(k.day) + k.strftime(' %B'), k.strftime('%H:%M'))
        out.append(t)
    return out


# ---------- the pictures ----------

CSS = """*{box-sizing:border-box;margin:0;min-width:0}
body{width:1600px;height:900px;overflow:hidden;background:#141414;color:#f6f4ee;font:16px/1.5 'Open Sans',Arial,sans-serif;padding:34px 48px}
h1,h2{font-family:Anton,Impact,sans-serif;font-weight:400;line-height:1.1}
.top{display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid #d0a732;padding-bottom:16px;margin-bottom:20px}
h1{font-size:46px}h1 span{color:#d0a732}.top p{font:26px Anton,Impact,sans-serif;color:#b3afa5;letter-spacing:.5px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:32px}
.hd{display:flex;align-items:center;gap:14px;margin-bottom:12px}.hd svg{width:44px;stroke:#8a8a8a}.hd h2{font-size:38px;flex:1}.hd b{font-size:24px;color:#b3afa5}
.pitch{position:relative;height:672px;overflow:hidden;border-radius:14px;background:#3e8f60}.pitch>svg{position:absolute;inset:0;width:100%;height:100%}
.p{position:absolute;transform:translate(-50%,-38px);display:flex;flex-direction:column;align-items:center;text-align:center}
.face{position:relative;width:76px;height:76px;border-radius:50%;border:2px solid #8cc3a3;background:#57a277}
.face svg{width:66%;display:block;position:absolute;left:17%;top:21%;stroke:#000}
.fx{position:absolute;right:-6px;bottom:-3px;width:23px;height:23px;border-radius:50%;background:#d0a732;color:#111;font:700 14px/23px 'Open Sans',Arial,sans-serif}
.p>span{margin-top:4px;max-width:100%;white-space:nowrap;font-size:19px;font-weight:700;line-height:1.35;text-transform:uppercase}
.tall{width:1080px;height:1350px;padding:32px 36px}.tall .top{margin-bottom:16px;padding-bottom:14px}.tall .top p{font-size:24px}.tall h1{font-size:44px}
.tall .two{grid-template-columns:1fr;gap:16px}.tall .hd{margin-bottom:8px}.tall .hd svg{width:38px}.tall .hd h2{font-size:32px}.tall .pitch{height:526px}
.tall .p{transform:translate(-50%,-32px)}.tall .face{width:62px;height:62px}.tall .p>span{margin-top:1px;font-size:18px;line-height:1.3}
.cover{display:flex;flex-direction:column;padding:64px 60px}.cover h1{font-size:128px;line-height:1.05}.cover h1 span{display:block}
.cover ul{list-style:none;padding:0;margin-top:40px;border-top:3px solid #d0a732;padding-top:26px;flex:1;display:flex;flex-direction:column;justify-content:space-around}
.cover li{display:grid;grid-template-columns:1fr 44px 50px 44px 1fr;gap:16px;align-items:center;font-size:32px;font-weight:700}.cover li svg{width:44px;stroke:#8a8a8a}
.cover li span:first-child{text-align:right}.cover li i{font-style:normal;text-align:center;color:#b3afa5;font-weight:400}.cover p{font:32px Anton,Impact,sans-serif;color:#b3afa5;margin-top:26px;text-align:center}"""
MARKS = ('<svg viewBox="0 0 1032 990" preserveAspectRatio="none" fill="none" stroke="#2f774d" stroke-width="11"><path d="M86 990V165H946V990'
         'M228 165V435H804V165M378 165V250H654V165M388 435a150 150 0 0 0 256 0M364 990a158 158 0 0 1 304 0"/></svg>')
# long names shrink to fit instead of being cut
FIT = ("<script>document.fonts.ready.then(()=>document.querySelectorAll('.p>span').forEach(s=>{let z=parseFloat(getComputedStyle(s).fontSize);"
       "while(s.scrollWidth>s.clientWidth&&z>12)s.style.fontSize=(z-=.5)+'px'}))</script>")


def short(name):
    if norm(name) in NICK:
        return NICK[norm(name)]
    w = name.split()
    i = len(w) - 1
    while i > 1 and re.fullmatch(r'van|de|der|den|da|dos|di|le|el|mac', w[i - 1], re.I):
        i -= 1
    return ' '.join(w[i:])


def shirt(club, keeper=False):
    body, sleeve = ('#d0a732',) * 2 if keeper else CLUBS[club][2:]
    return ('<svg viewBox="0 0 40 36" stroke-width="1" stroke-linejoin="round"><path fill="%s" d="M12 2 5 5 1 15 8 18 11 12ZM28 2 35 5 39 15 32 18 29 12Z"/>'
            '<path fill="%s" d="M12 2Q20 9 28 2L30 7V34H10V7Z"/></svg>' % (sleeve, body))


def side(club, formation, xi, pos):
    """One team: the keeper at the top and the team's left on the right, as on the page."""
    lines, names, spots = [1] + [int(n) for n in formation.split('-')], iter(xi), []
    for r, n in enumerate(lines):
        for k in range(n):
            name = next(names)
            fx = pos.get((club, norm(name)), '')
            spots.append('<div class="p" style="left:%.2f%%;top:%.2f%%;width:%.2f%%"><div class="face">%s%s</div><span>%s</span></div>' % (
                100 * (n - k - .5) / n, 14 + r * 73 / (len(lines) - 1), min(32, 100 / n - .5), shirt(club, r == 0),
                '<i class="fx">%s</i>' % fx if fx in ('G', 'D', 'M', 'F') else '', html.escape(short(name))))
    return '<div><div class="hd">%s<h2>%s</h2><b>%s</b></div><div class="pitch">%s%s</div></div>' % (
        shirt(club), html.escape(CLUBS[club][1]), formation, MARKS, ''.join(spots))


def match_card(gw, home, away, teams, pos):
    return ('<div class="top"><h1>Predicted XIs <span>Gameweek %d</span></h1><p>thedraftsociety.com</p></div><div class="two">%s%s</div>' % (
        gw, side(home, *teams[home], pos), side(away, *teams[away], pos)))


def cover_card(gw, games):
    rows = ''.join('<li><span>%s</span>%s<i>v</i>%s<span>%s</span></li>' % (
        html.escape(CLUBS[h][1]), shirt(h), shirt(a), html.escape(CLUBS[a][1])) for h, a, _ in games)
    return '<h1>Predicted XIs <span style="color:#d0a732">Gameweek %d</span></h1><ul>%s</ul><p>thedraftsociety.com</p>' % (gw, rows)


def draw(card, path, tall=False, cover=False):
    """A picture of the card: 1600x900 for X, 1080x1350 (tall) for Instagram."""
    chrome = os.environ.get('CHROME') or next(filter(None, map(shutil.which, ('google-chrome', 'chromium', 'chrome'))), None)
    if not chrome:
        raise RuntimeError('no Chrome to draw the pictures with')
    doc = ('<!DOCTYPE html><meta charset="utf-8"><link href="https://fonts.googleapis.com/css2?family=Anton&family=Open+Sans:wght@400;700" rel="stylesheet">'
           '<style>%s</style><body class="%s">%s%s' % (CSS, 'tall ' * tall + 'cover' * cover, card, FIT))
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'card.html')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(doc)
        subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--disable-background-networking', '--disable-component-update',
                        '--window-size=' + ('1080,1350' if tall else '1600,900'), '--force-device-scale-factor=1',
                        '--user-data-dir=' + os.path.join(tmp, 'profile'), '--virtual-time-budget=10000', '--screenshot=' + path, 'file://' + src],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    if not os.path.exists(path) or os.path.getsize(path) < 40000:
        raise RuntimeError('the picture %s came out empty' % os.path.basename(path))


# ---------- Buffer ----------

class Refused(Exception):
    """Buffer answered and said no: nothing was created."""


def gql(value):
    """A Python value as a GraphQL literal. Enum values are wrapped in Enum."""
    if isinstance(value, Enum):
        return str(value)
    if isinstance(value, dict):
        return '{%s}' % ', '.join('%s: %s' % (k, gql(v)) for k, v in value.items())
    if isinstance(value, list):
        return '[%s]' % ', '.join(map(gql, value))
    return json.dumps(value, ensure_ascii=False)


class Enum(str):
    pass


def buffer(query, tries=3):
    r = json.loads(http(BUFFER, json.dumps({'query': query}).encode(),
                        {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + os.environ['BUFFER_API_KEY']}, tries))
    if r.get('errors'):
        raise Refused('; '.join(str(e.get('message')) for e in r['errors']))
    return r['data']


def find_channel(network):
    """(organisation id, channel id) of the account in config.json. Never any other account."""
    account = OPTS['networks'][network]['account']
    want = account.lower()
    for org in buffer('{ account { organizations { id } } }')['account']['organizations']:
        for c in buffer('{ channels(input: %s) { id name service } }' % gql({'organizationId': org['id']}))['channels']:
            if c['service'].lower() in SERVICES[network] and (c['name'] or '').lower().lstrip('@') == want:
                return org['id'], c['id']
    raise Refused('the account @%s is not connected in Buffer' % account)


def upload(path, org):
    meta = ','.join('%s %s' % (k, base64.b64encode(v.encode()).decode())
                    for k, v in (('filename', os.path.basename(path)), ('organizationId', org)))
    with open(path, 'rb') as f:
        data = f.read()
    r = json.loads(http(UPLOADS, data, {'Authorization': 'Bearer ' + os.environ['BUFFER_API_KEY'], 'Tus-Resumable': '1.0.0',
                                        'Content-Type': 'application/offset+octet-stream', 'Upload-Length': str(len(data)), 'Upload-Metadata': meta}))
    if not r.get('id') or r.get('status') == 'failed':
        raise Refused('Buffer did not take a picture')
    return r['id']


def create(network, channel, posts, ids, at=None):
    """The whole thread or carousel in one call: scheduled for `at`, or saved as a draft without it. Returns Buffer's id.
    posts: the texts; ids: [(asset id, description)]. On X the opener has no picture, on Instagram there is one text.
    Sent once only: after a timeout nobody knows if it went through, and a retry could post it twice."""
    assets = [{'image': {'id': i, 'metadata': {'altText': alt}}} for i, alt in ids]
    inp = {'text': posts[0], 'channelId': channel, 'schedulingType': Enum('automatic')}
    if network == 'x':
        inp['metadata'] = {'twitter': {'thread': [{'text': posts[0]}] + [{'text': t, 'assets': [p]} for t, p in zip(posts[1:], assets)]}}
    else:
        inp['metadata'] = {'instagram': {'type': Enum('post'), 'shouldShareToFeed': True}}
        inp['assets'] = assets
    if at:
        inp.update(mode=Enum('customScheduled'), dueAt=at.strftime('%Y-%m-%dT%H:%M:%S.000Z'))
    else:
        inp.update(mode=Enum('addToQueue'), saveToDraft=True)
    r = buffer('mutation { createPost(input: %s) { ... on PostActionSuccess { post { id } } ... on MutationError { message } } }' % gql(inp), tries=1)['createPost']
    if not r.get('post'):
        raise Refused(r.get('message') or 'Buffer refused the post')
    return r['post']['id']


# ---------- the run ----------

def pushed():
    """On GitHub: is the state really saved there? Without that a second run could post again."""
    if os.environ.get('COMMIT_STATE') != '1':
        return True
    r = subprocess.run(['git', 'rev-list', '--count', '@{u}..HEAD'], cwd=HERE, capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == '0'


def gather(gw, boot):
    """Everything the thread needs, checked: (matches, teams, Fantrax positions)."""
    if not os.environ.get('LINEUPS_FEED_URL'):
        raise NotReady('the LINEUPS_FEED_URL secret is missing')
    games = matches(boot, fpl('fixtures/?event=%d' % gw), gw)
    try:
        feed = json.loads(http(os.environ['LINEUPS_FEED_URL']))
    except (RuntimeError, ValueError) as e:
        raise NotReady("the lineups sheet could not be read (%s)" % (e if isinstance(e, RuntimeError) else 'not an answer'))
    try:
        page_gw, teams = parse_page(http('%s?t=%d' % (PAGE, time.time())))
    except RuntimeError as e:
        raise NotReady('the lineups page could not be read (%s)' % e)
    return games, teams, check(gw, page_gw, teams, feed, games)


def pictures(network, gw, games, teams, pos, folder):
    """[(file, description)], one per match by kickoff; on Instagram a cover comes first."""
    tall, out = network == 'instagram', []
    name = os.path.join(os.path.abspath(folder), 'gw%d-%s-' % (gw, network))
    if tall:
        out.append((name + '00-cover.png', 'Premier League Gameweek %d fixtures' % gw))
        draw(cover_card(gw, games), out[0][0], tall=True, cover=True)
    for i, (h, a, _) in enumerate(games, 1):
        out.append(('%s%02d-%s-%s.png' % (name, i, h, a), 'Predicted lineups. ' + ' '.join(
            '%s (%s): %s.' % (CLUBS[c][1], teams[c][0], ', '.join(teams[c][1])) for c in (h, a))))
        draw(match_card(gw, h, a, teams, pos), out[-1][0], tall)
    log('drawn: %d pictures for %s' % (len(out), network))
    return out


def words(network, gw, teams, games):
    return texts(gw, teams, games) if network == 'x' else [OPTS['networks']['instagram']['text'].format(gw=gw, link=PAGE.split('www.')[1], n=len(games))]


def send(network, gw, deadline, st, boot, draft):
    """One network's post, start to finish. True if it went to Buffer."""
    label, mine = LABEL[network], st.setdefault(str(gw), {}).setdefault(network, {})

    def save():
        save_state(STATE, st)
        commit_state('lineups thread state')

    def tell(text):
        """One Telegram message per problem per gameweek."""
        log(text)
        if mine.get('told') != text:
            telegram(text)
            mine['told'] = text
            save()

    sent = False
    try:
        games, teams, pos = gather(gw, boot)
        posts = words(network, gw, teams, games)
        org, channel = find_channel(network)
        with tempfile.TemporaryDirectory() as tmp:
            ids = [(upload(p, org), alt) for p, alt in pictures(network, gw, games, teams, pos, tmp)]
        if draft:
            create(network, channel, posts, ids)
            log('draft saved in Buffer: %s' % label)
            return True
        at = max(post_time(deadline), now() + timedelta(minutes=10))
        mine['sending'] = at.isoformat()                # written down before sending, so it can never go out twice
        save()
        if not pushed():
            log('could not save the state: not sending')
            return False
        sent = True
        mine['id'] = create(network, channel, posts, ids, at)
        save()
        tell('Predicted lineups for Gameweek %d: the %s is scheduled for %s UK. To stop it, delete it in Buffer.' % (gw, label, london(at).strftime('%H:%M')))
        return True
    except Refused as e:
        mine.pop('sending', None)                       # Buffer said no, so the next run may try again
        why = str(e)
    except NotReady as e:
        why = str(e)
    except Exception as e:
        why = type(e).__name__ + ('' if isinstance(e, subprocess.SubprocessError) else ': %s' % e)
        if sent:
            why += '. It may have been scheduled anyway: look in Buffer. I will not try again this week'
    if draft:
        log('no draft of the %s: %s' % (label, why))
    else:
        tell('Predicted lineups for Gameweek %d: the %s was not sent: %s.' % (gw, label, why))
    return False


def main(args):
    t = now()
    boot = fpl('bootstrap-static/')
    gw, deadline = next_gameweek(boot, t)
    if not gw:
        log('the season is over')
        return 1
    if '--preview' in args:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        games, teams, pos = gather(gw, boot)
        for n in OPTS['networks']:
            pictures(n, gw, games, teams, pos, folder)
            print('\n===== %s =====\n' % LABEL[n] + '\n\n---\n\n'.join(words(n, gw, teams, games)))
        print('\nWould go out at %s UK' % london(post_time(deadline)).strftime('%a %d %b %H:%M'))
        return 0

    st = load_state(STATE, {})
    draft = '--draft' in args
    todo = [n for n, o in OPTS['networks'].items() if draft or
            (o['enabled'] and is_due(deadline, t) and not st.get(str(gw), {}).get(n, {}).get('sending'))]
    if '--due' in args:
        return 0 if todo else 1
    if not todo:
        log('nothing to do: gameweek %d, post time %s UTC, state %s' % (gw, post_time(deadline).strftime('%a %d %b %H:%M'), st.get(str(gw))))
        return 0
    return 0 if all([send(n, gw, deadline, st, boot, draft) for n in todo]) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
