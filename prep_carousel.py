#!/usr/bin/env python3
"""The gameweek's articles as an Instagram carousel, sent through Buffer: one slide per article,
with the article's own header picture. Runs right after lineups_thread.py, every hour.

It goes out once, when every series in `series` has its article for the gameweek, between
`postHoursUK`. An `optional` series (Trade Advice) is added if it is out and never waited for. On the deadline day it can go out from
`deadlineDayHourUK`. If one is still missing at the last hourly check before the deadline (some weeks a series
is skipped), it goes out with the articles there are, if there are at least two.
Press photos are never posted: an article with one gets a slide without a picture.

Secret, in GitHub only and never printed: BUFFER_API_KEY.

    python prep_carousel.py                normal run: sends if it is time and `enabled` in config.json
    python prep_carousel.py --draft        save it as a draft in Buffer, with the articles there are
    python prep_carousel.py --preview DIR  draw the slides and print the caption, send nothing
"""
import base64, html, os, re, sys, tempfile, time, urllib.request
from datetime import timedelta
import lineups_thread as lt
import stories
from common import CFG, UA, commit_state, discord, fpl, load_state, log, now, save_state, telegram

STATE = 'prep_carousel.json'
OPTS = CFG['prepCarousel']
WORDS = 'Read it: link in our bio'                           # under each article in the Story
CSS = """<style>.prep{padding:0;display:flex;flex-direction:column}.prep .top{margin:0;padding:30px 44px 24px}
.prep .art{flex:none;background:#0c0c0c;border-bottom:3px solid #d0a732}.prep .art img{display:block;width:100%;min-height:760px;max-height:900px;object-fit:cover}
.prep .square img{object-fit:contain}
.prep .say{flex:1;display:flex;flex-direction:column;justify-content:center;padding:20px 44px}.prep h2{font-size:150px;line-height:1.1;white-space:nowrap}
.prep .say p{font-size:38px;line-height:1.35;color:#d8d4ca;margin-top:12px}.prep .say b{font:38px Anton,Impact,sans-serif;color:#d0a732;margin-top:20px}
.prep.bare h2{white-space:normal}</style>"""
# a long name shrinks until it fits on one line
FIT = ("<script>document.fonts.ready.then(()=>{const h=document.querySelector('.prep:not(.bare) h2');if(!h)return;let z=parseFloat(getComputedStyle(h).fontSize);"
       "while(h.scrollWidth>h.clientWidth&&z>60)h.style.fontSize=(z-=2)+'px';const i=document.querySelector('.art img');"
       "if(i&&i.naturalHeight>i.naturalWidth*.84){i.parentNode.classList.add('square');if(z>110)h.style.fontSize='110px'}})</script>")


def series(title):
    """'Gameweek 17 Sleepers XI: Draft EPL' is 'Sleepers XI'."""
    t = re.sub(r'\b(Gameweek \d+|Fantrax EPL|Draft EPL|Draft Premier League)\b', ' ', title)
    return re.sub(r'\s+', ' ', re.sub(r'\s*[:|]\s*', ' ', t)).strip()


def articles(feed, gw):
    """[{title, name, link, image}] for the gameweek, in the order of `series`, anything else after them.
    A series marked `looksBack` has last week's number in its title."""
    found = {}
    for item in re.findall(r'<item>(.*?)</item>', feed, re.S):
        def tag(name):
            m = re.search(r'<%s[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</%s>' % (name, name), item, re.S)
            return html.unescape(m[1]).strip() if m else ''
        title, num = tag('title'), re.search(r'\bGameweek (\d+)\b', tag('title'), re.I)
        if not num or OPTS['category'] not in re.findall(r'<category>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</category>', item):
            continue
        known = next((s for s in OPTS['series'] if s['match'].lower() in title.lower()), None)
        if int(num[1]) != gw - bool(known and known.get('looksBack')):
            continue
        img = re.search(r'<enclosure url="(https://static\.wixstatic\.com/media/[^"/]+)', item)
        found.setdefault(known['match'] if known else title, {
            'title': title, 'name': series(title), 'link': tag('link'), 'image': img and img[1],
            'line': known['line'] if known else '', 'names': known.get('names') if known else None, 'players': []})
    order = [s['match'] for s in OPTS['series']]
    return [found[k] for k in order if k in found] + [a for k, a in found.items() if k not in order]


def players(page, which):
    """The names for the caption, from the article's page as anyone can read it: 'free' = the Waiver Wire's first three
    picks, never one after the "Want to read more?" of the paywall; 'xi' = the Sleepers XI. None if they are not all there."""
    text = re.sub(r'<(script|style)\b.*?</\1>', '', page, flags=re.S)
    text = html.unescape(re.sub(r'<[^>]+>', '', re.sub(r'<br[^>]*>|</(?:p|h\d|li|div)>', '\n', text))).replace('\xa0', ' ')
    text = text.split('Want to read more?')[0]
    if which == 'free':
        found = re.findall(r'^\s*([^\n(]{3,40}?) \(Ros[^\n)]*\)\s*$', text, re.M)[:3]
        return found if len(set(found)) == 3 else []
    found = re.findall(r'^\s*([^\n(]{3,40}?) \(([GDMF])[^\n)]*, ?[^\n)]+\)\s*$', text, re.M)
    return [n for n, _ in found] if len(set(found)) == len(found) == 11 and [p for _, p in found].count('G') == 1 else []


def add_players(arts):
    """Names help people find the post, but it goes out without them too."""
    for a in arts:
        if a['names']:
            try:
                a['players'] = players(lt.http(a['link']), a['names'])
            except RuntimeError as e:
                log('could not read %s: %s' % (a['title'], e))
            if not a['players']:
                log('no names for the caption from %s' % a['title'])


def missing(arts):
    return [s['match'] for s in OPTS['series'] if not s.get('optional') and not any(s['match'].lower() in a['title'].lower() for a in arts)]


def when(t, deadline, complete):
    """When to post, seen from t. None: not now."""
    k, end = lt.london(t), lt.london(deadline)
    if k.date() == end.date():
        last_check = t >= deadline - timedelta(hours=2)      # one hourly run falls between this and the hour kept free
        return t if (complete or last_check) and k.hour >= OPTS['deadlineDayHourUK'] and t < deadline - timedelta(hours=1) else None
    first, last = OPTS['postHoursUK']
    return t if complete and first <= k.hour < last else None


def fetch(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=60) as r:
                return r.read()
        except Exception as e:
            if i + 1 == tries:
                raise RuntimeError('a header picture could not be read (%s)' % type(e).__name__)
            time.sleep(3 * (i + 1))


def is_photo(data):
    """A camera or agency photo: a JPEG that still has its camera or caption data. TDS's drawn pictures have none."""
    return data[:2] == b'\xff\xd8' and any(m in data[:200000] for m in (b'Exif\0\0', b'Photoshop 3.0', b'photoshop:Credit', b'Iptc4xmpCore'))


def slide(gw, a, data):
    kind = 'png' if data and data[:4] == b'\x89PNG' else 'webp' if data and data[8:12] == b'WEBP' else 'jpeg'
    art = '<div class="art"><img src="data:image/%s;base64,%s"></div>' % (kind, base64.b64encode(data).decode()) if data else ''
    return ('%s<div class="top"><h1>Gameweek %d <span>Prep</span></h1><p>thedraftsociety.com</p></div>%s<div class="say"><h2>%s</h2>%s<b>Link in bio</b></div>%s'
            % (CSS, gw, art, html.escape(a['name']), '<p>%s</p>' % html.escape(a['line']) if a['line'] else '', FIT))


def pictures(gw, arts, folder):
    out = []
    for i, a in enumerate(arts, 1):
        data = fetch(a['image']) if a['image'] else None
        if data and is_photo(data):
            log('a press photo, left out: %s' % a['title'])
            data = None
        out.append((os.path.join(os.path.abspath(folder), 'gw%d-prep-%d.png' % (gw, i)), a['title']))
        lt.draw(slide(gw, a, data), out[-1][0], tall='prep' if data else 'prep bare')
    return out


def caption(gw, arts):
    return OPTS['text'].format(gw=gw, list='\n\n'.join(a['name'] + (': ' + a['line'] if a['line'] else '') + ('\n' + ', '.join(a['players']) if a['players'] else '') for a in arts)) + '\n\n' + OPTS['hashtags']


def main(args):
    t, draft, preview = now(), '--draft' in args, '--preview' in args
    alone = not (draft or preview)
    if alone and not OPTS['enabled']:
        log('the articles carousel is off')
        return 0
    gw, deadline = lt.next_gameweek(fpl('bootstrap-static/'), t)
    if not gw:
        return 0
    st = load_state(STATE, {})
    mine = st.get(str(gw), {})
    if alone and mine.get('sending'):
        log('the articles of gameweek %d are already out' % gw)
        return 0
    if alone and gw in OPTS['afterLineups'] and not load_state(lt.STATE, {}).get(str(gw), {}).get('x', {}).get('sending'):
        log('the articles of gameweek %d wait for the lineups thread' % gw)
        return 0
    arts = articles(lt.http(lt.BLOG), gw)[:10]
    gone = missing(arts)
    if len(arts) < 2 or alone and not when(t, deadline, not gone):
        log('articles for gameweek %d: %d, missing: %s' % (gw, len(arts), ', '.join(gone) or 'none'))
        return 0

    add_players(arts)

    def tell(text):
        text = 'Articles carousel, Gameweek %d: %s' % (gw, text)
        log(text)
        if alone and mine.get('told') != text:
            telegram(text)
            mine['told'] = text
            save()

    def save():
        save_state(STATE, {str(gw): mine})
        commit_state('articles carousel state')

    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        pictures(gw, arts, folder)
        print(caption(gw, arts))
        return 0
    sent = False
    try:
        org, channel = lt.find_channel('instagram')
        with tempfile.TemporaryDirectory() as tmp:
            files = pictures(gw, arts, tmp)
            ids = [(lt.upload(p, org), alt) for p, alt in files]
            if draft:
                lt.create('instagram', channel, [caption(gw, arts)], ids)
                stories.slides(org, channel, files, WORDS)
                log('draft saved in Buffer: articles carousel')
                return 0
            at = now() + timedelta(minutes=10)
            mine['sending'] = at.isoformat()                    # written down before sending, so it can never go out twice
            save()
            if not lt.pushed():
                log('could not save the state: not sending')
                return 1
            sent = True
            mine['id'] = lt.create('instagram', channel, [caption(gw, arts)], ids, at)
            save()
            tell('scheduled for %s with %d articles%s%s. To stop it, delete it in Buffer.' % (
                lt.clock(at), len(arts), ' (not out: %s)' % ', '.join(gone) if gone else '', stories.slides(org, channel, files, WORDS, at)))
            discord('Articles carousel, Gameweek %d' % gw, 'instagram', at)
            return 0
    except lt.Refused as e:
        mine.pop('sending', None)                           # Buffer said no: nothing was created
        why = str(e)
        if sent:
            save()
    except Exception as e:
        why = '%s: %s' % (type(e).__name__, e)
        if sent:
            why += '. It may have been scheduled anyway: look in Buffer. I will not try again by myself'
    tell('not sent: %s.' % why)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
