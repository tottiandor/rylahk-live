#!/usr/bin/env python3
"""The weekly predicted lineups on X (a thread) and Instagram (a carousel), sent through Buffer.

Reads the public lineups page (formation and names, in slot order), checks it against the
editor's feed and the official fixtures, draws one picture per match and schedules the posts
in Buffer. Nobody looks at it first, so anything that does not add up stops it.

The first post of a gameweek goes out by itself once the editor is ready with all the teams:
  - every club has 11 starters and the right opponent for the gameweek,
  - at least `minChangedClubs` clubs differ from last week's lineups (the opponents can roll
    over before the players do),
  - and the sheet has been left alone for `settleHours`.
It goes out between `postHoursUK`, when both Europe and America are awake. If the editor is
never ready it does not go out, and Totti hears why the day before the deadline.
After that the editor's button (google-script "TDS lineups button") starts --update: a new
post that says who came in and who went out. Never more than one every 30 minutes. If he presses it
before anything went out, it is the week's first post on X, and Instagram follows on the next normal run.

Secrets, in GitHub only and never printed: BUFFER_API_KEY, LINEUPS_FEED_URL.

    python lineups_thread.py                normal run: sends if it is time, to the networks enabled in config.json
    python lineups_thread.py --update       post again with what changed, now
    python lineups_thread.py --draft        save everything as drafts in Buffer, whatever the day
    ... --only x | instagram                just that network (with --update also when it is not enabled:
                                            a person asked for it)
    python lineups_thread.py --preview DIR  draw the pictures and print the texts, send nothing
"""
import base64, html, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from common import CFG, HERE, UA, commit_state, discord, fpl, load_state, log, norm, now, save_state, telegram

PAGE = 'https://www.thedraftsociety.com/predicted-lineups'
SITE = 'https://www.thedraftsociety.com'
BLOG = 'https://www.thedraftsociety.com/blog-feed.xml'
PREP = 'https://www.thedraftsociety.com/blog/categories/gameweek-prep'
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


def day_before(deadline, hour):
    """hour o'clock, UK time, on the day before the deadline."""
    local = london(deadline) - timedelta(days=1)
    t = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    return t - (london(t) - t)


def slot(t):
    """When to post if it is ready now: soon, inside postHoursUK. None: this is not the time, look again later.
    In the hour before the window opens it is scheduled for the opening."""
    first, last = OPTS['postHoursUK']
    k = london(t)
    if k.hour == first - 1:
        return t + timedelta(minutes=60 - k.minute, seconds=-k.second, microseconds=-k.microsecond)
    return t if first <= k.hour < last else None


def next_gameweek(boot, t):
    for e in boot['events']:
        if when(e['deadline_time']) > t:
            return e['id'], when(e['deadline_time'])
    return None, None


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
    if len(games) > 22:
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


def prep(gw):
    """The page that collects this gameweek's articles, also those published after the thread. Its address is
    read from an article, because it is not always gameweek-N (Gameweek 17 is gameweek-17-1).
    Before the first article is out, or if the site can't be read: the Gameweek Prep page."""
    try:
        for item in re.findall(r'<item>(.*?)</item>', http(BLOG), re.S):
            title, link = re.search(r'<title>(.*?)</title>', item, re.S), re.search(r'<link>(https://www\.thedraftsociety\.com/post/[^<\s]+)</link>', item)
            if title and link and re.search(r'\bGameweek %d\b' % gw, title[1]):
                tag = re.search(r'/blog/tags/gameweek-%d(?:-\d)?(?=["?#])' % gw, http(link[1]))
                if tag:
                    return SITE + tag[0]
    except RuntimeError as e:
        log('no page for the gameweek:', e)
    return PREP


def last_post(gw, link):
    return 'All our Gameweek %d prep in one place, with new articles added as they come out: %s' % (gw, link)


def names(teams):
    return {c: sorted(xi) for c, (_, xi) in teams.items()}


def changes(old, teams):
    """{club: (in, out)} against the lineups of the last post, or of last week."""
    out = {}
    for c, (_, xi) in teams.items():
        was = {norm(n) for n in old.get(c, [])}
        came, went = [n for n in xi if norm(n) not in was], [n for n in old.get(c, []) if norm(n) not in {norm(x) for x in xi}]
        if came or went:
            out[c] = (came, went)
    return out


def swaps(club, diff):
    came, went = diff[club]
    return '%s: %s in, %s out' % (CLUBS[club][1], ', '.join(map(short, came)) or 'nobody', ', '.join(map(short, went)) or 'nobody')


def clock(t):
    k = london(t)
    return k.strftime('%A ') + k.strftime('%H:%M') + ' UK'


def fixtures(games):
    """One match per line, for the captions: people search for their club."""
    return '\n'.join('%s v %s' % (CLUBS[h][1], CLUBS[a][1]) for h, a, _ in games)


def texts(network, gw, teams, games, diff=None, t=None, more=PREP, old=None):
    """What the post says. X: the opener without a link (X shows posts with one to fewer people), one per
    match, the link to the lineups page, then the link to the gameweek's articles (in an update only if it
    is not the one in `old`). Instagram: one caption.
    diff and t: an update. The time is in every text, because X refuses a post it has seen before."""
    o, n = OPTS['networks'][network], sum(len(i) for i, _ in (diff or {}).values())
    link = PAGE if network == 'x' else PAGE.split('www.')[1]
    first = o['text' if diff is None else 'update'].format(gw=gw, link=link, n=len(games), matches=fixtures(games), time=t and clock(t), changes='%d change%s' % (n, '' if n == 1 else 's'))
    if network == 'instagram':
        if diff:
            swapped = '\n\n' + '\n'.join(swaps(c, diff) for c in sorted(diff, key=lambda c: CLUBS[c][1]))
            first += swapped if len(first + swapped) <= 1700 else ''
        first += '\n\n' + o['hashtags']
        return [first]
    out = [first]
    for h, a, ko in games:
        p = '%s v %s predicted lineups, Gameweek %d' % (CLUBS[h][1], CLUBS[a][1], gw)
        if ko:
            k = london(ko)
            p += '\n%s, %s UK' % (k.strftime('%A ') + str(k.day) + k.strftime(' %B'), k.strftime('%H:%M'))
        if diff is not None:
            mine = [c for c in (h, a) if c in diff]
            p += '\n\nUpdated ' + clock(t)
            swapped = ''.join('\n' + swaps(c, diff) for c in mine) or '\nNo changes'
            p += swapped if len(p + swapped) <= 280 else '\n%d changes' % sum(len(diff[c][0]) for c in mine)
        out.append(p)
    out.append(o['last'].format(gw=gw, link=link, when='' if diff is None else ', updated ' + clock(t)))
    if last_post(gw, more) != old:
        out.append(last_post(gw, more))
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
.cover li span:first-child{text-align:right}.cover li i{font-style:normal;text-align:center;color:#b3afa5;font-weight:400}.cover p{font:32px Anton,Impact,sans-serif;color:#b3afa5;margin-top:26px;text-align:center}
.cover:not(.tall){display:grid;grid-template:1fr auto/610px 1fr;column-gap:56px;padding:56px 64px}.cover:not(.tall) h1{font-size:148px;align-self:center}
.cover:not(.tall) h1 span{font-size:112px}.cover:not(.tall) ul{grid-area:1/2/3/3;margin:0;padding:0 0 0 48px;border-top:0;border-left:3px solid #d0a732}
.cover:not(.tall) li{font-size:33px;grid-template-columns:1fr 44px 34px 44px 1fr;gap:14px}.cover:not(.tall) p{text-align:left;margin:0;font-size:27px;white-space:nowrap}"""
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


def cover_card(gw, games, note=''):
    rows = ''.join('<li><span>%s</span>%s<i>v</i>%s<span>%s</span></li>' % (
        html.escape(CLUBS[h][1]), shirt(h), shirt(a), html.escape(CLUBS[a][1])) for h, a, _ in games)
    return '<h1>Predicted XIs <span style="color:#d0a732">Gameweek %d</span></h1><ul>%s</ul><p>%sthedraftsociety.com</p>' % (gw, rows, html.escape(note))


def draw(card, path, tall=False, cover=False, least=40000):
    """A picture of the card: 1600x900 for X, 1080x1350 (tall) for Instagram. A text in tall is a class for the page."""
    chrome = os.environ.get('CHROME') or next(filter(None, map(shutil.which, ('google-chrome', 'chromium', 'chrome'))), None)
    if not chrome:
        raise RuntimeError('no Chrome to draw the pictures with')
    doc = ('<!DOCTYPE html><meta charset="utf-8"><link href="https://fonts.googleapis.com/css2?family=Anton&family=Open+Sans:wght@400;700" rel="stylesheet">'
           '<style>%s</style><body class="%s">%s%s' % (CSS, ('tall ' if tall else '') + (tall if isinstance(tall, str) else '') + 'cover' * cover, card, FIT))
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'card.html')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(doc)
        subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--disable-background-networking', '--disable-component-update',
                        '--window-size=' + ('1080,1920' if tall == 'story' else '1080,1350' if tall else '1600,900'), '--force-device-scale-factor=1',
                        '--user-data-dir=' + os.path.join(tmp, 'profile'), '--virtual-time-budget=10000', '--screenshot=' + path, 'file://' + src],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    if not os.path.exists(path) or os.path.getsize(path) < (15000 if 'bare' in str(tall) else least):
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
    seen = []
    for org in buffer('{ account { organizations { id } } }')['account']['organizations']:
        for c in buffer('{ channels(input: %s) { id name service } }' % gql({'organizationId': org['id']}))['channels']:
            if c['service'].lower() not in SERVICES[network]:
                continue
            seen.append(c['name'] or '')
            if want and seen[-1].lower().lstrip('@') == want:
                return org['id'], c['id']
    raise Refused('the account @%s is not connected in Buffer (it has: %s)' % (account, ', '.join(seen) or 'none'))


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
    posts: the texts; ids: [(asset id, description)]. On X the links have no picture, on Instagram there is one text.
    Sent once only: after a timeout nobody knows if it went through, and a retry could post it twice."""
    assets = [{'image': {'id': i, 'metadata': {'altText': alt}}} for i, alt in ids]
    inp = {'text': posts[0], 'channelId': channel, 'schedulingType': Enum('automatic')}
    if network == 'x':
        inp['metadata'] = {'twitter': {'thread': [
            {'text': t, **({'assets': [assets[i]]} if i < len(assets) else {})} for i, t in enumerate(posts)]}}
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


def read():
    """(gameweek on the page, teams, the feed). NotReady if either can't be read."""
    if not os.environ.get('LINEUPS_FEED_URL'):
        raise NotReady('the LINEUPS_FEED_URL secret is missing')
    try:
        feed = json.loads(http(os.environ['LINEUPS_FEED_URL']))
    except (RuntimeError, ValueError) as e:
        raise NotReady('the lineups sheet could not be read (%s)' % (e if isinstance(e, RuntimeError) else 'not an answer'))
    try:
        return (*parse_page(http('%s?t=%d' % (PAGE, time.time()))), feed)
    except RuntimeError as e:
        raise NotReady('the lineups page could not be read (%s)' % e)


def ready(seen, gw, teams, feed, t):
    """Has the editor finished all the teams? None if so, otherwise what is missing.
    check() has already compared every club's opponent and eleven."""
    before = seen.get(str(gw - 1))
    if not before:
        return "I don't have last week's lineups to compare with"
    n = len(changes(before, teams))
    if n < OPTS['minChangedClubs']:
        return 'only %d clubs differ from last week, so the players do not look updated yet' % n
    quiet = t - when(feed['updated'])
    if quiet < timedelta(hours=OPTS['settleHours']):
        return 'the sheet changed %d minutes ago' % (quiet.total_seconds() / 60)
    return None


def pictures(network, gw, games, teams, pos, folder, note=''):
    """[(file, description)]: a cover, then one per match by kickoff."""
    tall, out = network == 'instagram', []
    name = os.path.join(os.path.abspath(folder), 'gw%d-%s-' % (gw, network))
    out.append((name + '00-cover.png', 'Predicted lineups for Premier League Gameweek %d. ' % gw + ', '.join('%s v %s' % (CLUBS[h][1], CLUBS[a][1]) for h, a, _ in games)))
    draw(cover_card(gw, games, note), out[0][0], tall, cover=True)
    for i, (h, a, _) in enumerate(games, 1):
        out.append(('%s%02d-%s-%s.png' % (name, i, h, a), 'Predicted lineups. ' + ' '.join(
            '%s (%s): %s.' % (CLUBS[c][1], teams[c][0], ', '.join(teams[c][1])) for c in (h, a))))
        draw(match_card(gw, h, a, teams, pos), out[-1][0], tall)
    log('drawn: %d pictures for %s' % (len(out), network))
    return out


class Run:
    def __init__(self, st, gw):
        self.st, self.gw = st, gw
        self.week = st.setdefault(str(gw), {})

    def save(self):
        save_state(STATE, self.st)
        commit_state('lineups thread state')

    def tell(self, network, text, again=False):
        """Telegram, and the state file, which the editor's button shows. The same problem is told once per gameweek."""
        text = 'Predicted lineups, Gameweek %d: %s' % (self.gw, text)
        log(text)
        mine = self.week.setdefault(network, {})
        if again or mine.get('told') != text:
            telegram(text)
            mine.update(told=text, toldAt=now().isoformat(timespec='seconds'))
            self.save()

    @staticmethod
    def story(network, org, channel, files, at=None):
        """The cover of the Instagram carousel in the Story. All the matches follow with the Reel, the evening before the first one."""
        if network != 'instagram':
            return ''
        import stories                                      # it needs this module itself
        return stories.slides(org, channel, files[:1], 'All 20 lineups on our page', at)

    def send(self, network, games, teams, pos, more, at=None, update=False):
        """One network's post, start to finish; without `at` a draft. True if it went to Buffer."""
        label, mine = LABEL[network], self.week.setdefault(network, {})
        old, sent, t = dict(mine), False, now()
        diff = changes(mine['xi'], teams) if update and mine.get('xi') else None
        if update and mine.get('sending') and t - when(mine['sending']) < timedelta(minutes=30):
            self.tell(network, 'the %s was not updated: the last one is less than 30 minutes old.' % label, True)
            return False
        if diff == {}:
            self.tell(network, 'the %s was not updated: no player has changed since the last post.' % label, True)
            return False
        try:
            posts = texts(network, self.gw, teams, games, diff, t, more, mine.get('links') if diff else None)
            org, channel = find_channel(network)
            with tempfile.TemporaryDirectory() as tmp:
                note = 'Updated %s  |  ' % clock(t) if diff else ''
                files = pictures(network, self.gw, games, teams, pos, tmp, note)
                ids = [(upload(p, org), alt) for p, alt in files]
                if not at:
                    create(network, channel, posts, ids)
                    self.story(network, org, channel, files)
                    log('draft saved in Buffer: %s' % label)
                    return True
                at = max(at, now() + timedelta(minutes=5 if update else 10))
                mine.pop('id', None)
                mine.update(sending=at.isoformat(), xi=names(teams), links=last_post(self.gw, more))    # written down before sending, so it can never go out twice
                self.save()
                if not pushed():
                    log('could not save the state: not sending')
                    return False
                sent = True
                mine['id'] = create(network, channel, posts, ids, at)
                self.save()
                self.tell(network, 'the %s%s is scheduled for %s%s. To stop it, delete it in Buffer.' % (label, ' update' if diff else '', clock(at), self.story(network, org, channel, files, at)))
                discord('Predicted lineups%s, Gameweek %d' % (' update' if diff else '', self.gw), network, at)
                return True
        except Refused as e:
            told = {k: mine[k] for k in ('told', 'toldAt') if k in mine}
            mine.clear()
            mine.update(old, **told)                        # Buffer said no: as if this run had not happened
            why = str(e)
        except Exception as e:
            why = type(e).__name__ + ('' if isinstance(e, subprocess.SubprocessError) else ': %s' % e)
            if sent:
                why += '. It may have been scheduled anyway: look in Buffer. I will not try again by myself'
        if at:
            self.tell(network, 'the %s was not sent: %s.' % (label, why), update)
        else:
            log('no draft of the %s: %s' % (label, why))
        return False


def main(args):
    t = now()
    boot = fpl('bootstrap-static/')
    gw, deadline = next_gameweek(boot, t)
    if not gw:
        log('the season is over')
        return 1
    draft, update, preview = '--draft' in args, '--update' in args, '--preview' in args
    st = load_state(STATE, {})
    run = Run(st, gw)
    todo = [n for n, o in OPTS['networks'].items() if draft or preview or (update and '--only' in args) or (o['enabled'] and (update or not run.week.get(n, {}).get('sending')))]
    if '--only' in args:
        todo = [n for n in todo if n == args[args.index('--only') + 1]]
    alone = not (draft or update or preview)               # nobody asked for this run
    if not todo and not alone:
        log('nothing to do for gameweek %d' % gw)
        return 0
    warn = alone and day_before(deadline, OPTS['postHoursUK'][1] - 1) <= t    # the last chance is going by
    try:
        page_gw, teams, feed = read()
        if alone and st.get('seen', {}).get(str(page_gw)) != names(teams):
            # what each gameweek's lineups looked like, to see when the next ones are really in
            st['seen'] = {k: v for k, v in st.get('seen', {}).items() if int(k) == page_gw - 1}
            st['seen'][str(page_gw)] = names(teams)
            run.save()
        if not todo:                                       # already posted: only remember the lineups, for next week
            log('nothing to do for gameweek %d' % gw)
            return 0
        games = matches(boot, fpl('fixtures/?event=%d' % gw), gw)
        pos = check(gw, page_gw, teams, feed, games)
        # once a post went out this gameweek, by itself or with the button, the editor is ready: the other network follows
        said = any(isinstance(w, dict) and w.get('sending') for w in run.week.values())
        why = ready(st.get('seen', {}), gw, teams, feed, t) if alone and not said else None
        if why:
            raise NotReady(why)
    except NotReady as e:
        log('not ready:', e)
        if update or warn:
            for n in todo:
                run.tell(n, 'the %s was not sent: %s.' % (LABEL[n], e), update)
        return 0 if alone else 1

    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        for n in todo:
            pictures(n, gw, games, teams, pos, folder)
            print('\n===== %s =====\n' % LABEL[n] + '\n\n---\n\n'.join(texts(n, gw, teams, games, more=prep(gw))))
        return 0
    at = None if draft else slot(t) if alone else t
    if alone and not at:
        log('ready, waiting for the posting hours')
        return 0
    more = prep(gw)
    return 0 if all([run.send(n, games, teams, pos, more, at, update) for n in todo]) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
