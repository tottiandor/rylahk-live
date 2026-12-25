#!/usr/bin/env python3
"""A tweet for each of the gameweek's articles in config.json (`articleTweets`), sent through Buffer soon after the
article is published: what is in it, with its header picture, and the link in a reply (X shows posts with a link to
fewer people). Tuesday Tactical Takeaway is not one of them: Andrew tweets it himself.

Every article goes out once, one per run, between `postHoursUK`; on the deadline day from `lastDayHourUK` until an hour
before the deadline. An article for a gameweek whose deadline has passed is never tweeted.
Players are named only if anyone can read about them: the Waiver Wire's first three picks and the Sleepers XI.
Press photos are never posted: that article gets a drawn title picture.

Secret, in GitHub only and never printed: BUFFER_API_KEY.

    python article_tweets.py                normal run: sends if it is time and `enabled` in config.json
    python article_tweets.py --draft        save a draft in Buffer of every article of the gameweek that is out
    python article_tweets.py --preview DIR [GAMEWEEK]   save the pictures and print the texts, send nothing
"""
import html, os, re, sys, tempfile
from datetime import timedelta
import lineups_thread as lt
import prep_carousel as pc
from common import CFG, commit_state, fpl, load_state, log, now, save_state, telegram

STATE = 'article_tweets.json'
OPTS = CFG['articleTweets']
MAX_PICTURE = 4900000                                       # X takes pictures up to 5 MB
CSS = """<style>body{padding:0}.t{height:900px;display:flex;flex-direction:column;justify-content:center;padding:0 110px;border-bottom:18px solid #d0a732}
.t p{font:44px Anton,Impact,sans-serif;color:#b3afa5}.t h1{font-size:170px;margin:18px 0 34px}.t h2{font-size:64px;color:#d0a732}</style>"""


def when(t, deadline):
    """Is this the time to post?"""
    k, end = lt.london(t), lt.london(deadline)
    if k.date() == end.date():
        return k.hour >= OPTS['lastDayHourUK'] and t < deadline - timedelta(hours=1)
    first, last = OPTS['postHoursUK']
    return first <= k.hour < last


def due(feed, gw):
    """[(article, its texts in config.json)] of the gameweek, oldest first."""
    out = [(a, OPTS['articles'][s]) for a in pc.articles(feed, gw) for s in OPTS['articles'] if s.lower() in a['title'].lower()]
    return sorted(out, key=lambda x: -feed.find(x[0]['link']))


def picks(page, which):
    """[(name, rostered % or position)] that anyone can read about, or [] if they are not all there."""
    names = pc.players(page, which) if which else []
    text = html.unescape(re.sub(r'<[^>]+>', '', page)).replace('\xa0', ' ')
    out = []
    for n in names:
        m = re.search(re.escape(n) + (r' \(Ros (\d+)%\)' if which == 'free' else r' \(([GDMF])\b'), text)
        if not m:
            return []
        out.append((n, m[1]))
    return out


def length(text):
    """As X counts it, roughly: an emoji is two."""
    return sum(2 if ord(c) > 0x2000 else 1 for c in text)


def texts(gw, a, o, found):
    """[the tweet, the reply with the link]"""
    options = []
    if found and o['names'] == 'free':
        options = ['\n'.join('%s, %s%% rostered' % p for p in found)]
    elif found:
        options = ['\n'.join('%s: %s' % (label, ', '.join(f(n) for n, p in found if p == key)) for key, label in
                             (('G', 'GK'), ('D', 'DEF'), ('M', 'MID'), ('F', 'FWD')) if any(p == key for _, p in found)) for f in (str, lt.short)]
    first = next((t for t in (o['text'].format(gw=gw, picks=x) for x in options) if length(t) <= 280), None)
    if not first:
        first = o['plain'][gw % len(o['plain'])].format(gw=gw)
    return [first, o['reply'].format(gw=gw, link=a['link'])]


def picture(gw, a, folder):
    """(file, description): the article's own header, or a drawn title if it has none, a press photo or one too big for X."""
    data = pc.fetch(a['image']) if a['image'] else b''
    kind = 'png' if data[:4] == b'\x89PNG' else 'jpg' if data[:2] == b'\xff\xd8' else None
    name = os.path.join(os.path.abspath(folder), 'gw%d-%s' % (gw, re.sub(r'\W+', '-', a['name'].lower())))
    if kind and len(data) <= MAX_PICTURE and not pc.is_photo(data):
        path = '%s.%s' % (name, kind)
        with open(path, 'wb') as f:
            f.write(data)
    else:
        log('a drawn title instead of the header: %s' % a['title'])
        path = name + '.png'
        lt.draw(CSS + '<div class="t"><p>thedraftsociety.com</p><h1>%s</h1><h2>Gameweek %d</h2></div>' % (html.escape(a['name']), gw), path, least=15000)
    return path, a['title']


def make(gw, a, o):
    return texts(gw, a, o, picks(lt.http(a['link']), o.get('names')))


def already(org, channel, gw, a):
    """Has someone already posted this article on X, or is it waiting in Buffer? Buffer shows what went through it;
    what somebody typed straight into X may not be there."""
    q = ('{ posts(first: 50, input: %s) { edges { node { text metadata { ... on TwitterPostMetadata { thread { text } } } } } } }' % lt.gql({
        'organizationId': org, 'sort': [{'field': lt.Enum('createdAt'), 'direction': lt.Enum('desc')}],
        'filter': {'channelIds': [channel], 'status': [lt.Enum(x) for x in ('sent', 'sending', 'scheduled', 'needs_approval')]}}))
    slug = a['link'].split('/post/')[-1].lower()
    for e in lt.buffer(q)['posts']['edges'] or []:
        n = e['node']
        for text in [n['text']] + [x['text'] for x in (n.get('metadata') or {}).get('thread') or []]:
            text = (text or '').lower()
            if re.search(re.escape(slug) + r'(?![\w-])', text) or a['name'].lower() in text and re.search(r'\b(gameweek|gw) ?%d\b' % gw, text):
                return True
    return False


def main(args):
    t, draft, preview = now(), '--draft' in args, '--preview' in args
    alone = not (draft or preview)
    if alone and not OPTS['enabled']:
        log('the article tweets are off')
        return 0
    gw, deadline = lt.next_gameweek(fpl('bootstrap-static/'), t)
    if preview and args[-1].isdigit():
        gw = int(args[-1])
    if not gw:
        return 0
    if alone and (gw < OPTS['fromGameweek'] or not when(t, deadline)):
        log('not the time for article tweets')
        return 0
    todo = due(lt.http(lt.BLOG), gw)
    if preview:
        folder = args[args.index('--preview') + 1]
        os.makedirs(folder, exist_ok=True)
        for a, o in todo:
            print('\n===== %s =====\n%s\n%s' % (a['title'], picture(gw, a, folder)[0], '\n---\n'.join(make(gw, a, o))))
        return 0
    if draft:
        org, channel = lt.find_channel('x')
        for a, o in todo:
            log('%s: %s in Buffer' % (a['title'], 'already' if already(org, channel, gw, a) else 'not yet'))
            with tempfile.TemporaryDirectory() as tmp:
                path, alt = picture(gw, a, tmp)
                lt.create('x', channel, make(gw, a, o), [(lt.upload(path, org), alt)])
            log('draft saved in Buffer: %s' % a['title'])
        return 0

    st = load_state(STATE, {})
    mine = st.get(str(gw), {})
    todo = [(a, o) for a, o in todo if not mine.get(a['link'], {}).get('sending')]
    if not todo:
        log('no new article to tweet')
        return 0
    # Buffer holds one scheduled thread at a time, and the lineups go first
    if any(w > t for w in (lt.when(x['sending']) for x in [load_state(lt.STATE, {}).get(str(gw), {}).get('x', {}), *mine.values()] if x.get('sending'))):
        log('another thread is about to go out: next time')
        return 0
    a, o = todo[0]
    it = mine.setdefault(a['link'], {})

    def save():
        save_state(STATE, {str(gw): mine})
        commit_state('article tweets state')

    def tell(text):
        text = '%s, tweet: %s' % (a['title'], text)
        log(text)
        if it.get('told') != text:
            telegram(text)
            it['told'] = text
            save()

    sent = False
    try:
        org, channel = lt.find_channel('x')
        if already(org, channel, gw, a):
            it['sending'] = t.isoformat()
            save()
            tell('someone has already posted this one, so I leave it.')
            return 0
        posts = make(gw, a, o)
        with tempfile.TemporaryDirectory() as tmp:
            path, alt = picture(gw, a, tmp)
            ids = [(lt.upload(path, org), alt)]
        at = now() + timedelta(minutes=10)
        it['sending'] = at.isoformat()                      # written down before sending, so it can never go out twice
        save()
        if not lt.pushed():
            log('could not save the state: not sending')
            return 1
        sent = True
        it['id'] = lt.create('x', channel, posts, ids, at)
        save()
        tell('scheduled for %s. To stop it, delete it in Buffer.' % lt.clock(at))
        return 0
    except lt.Refused as e:
        it.pop('sending', None)                             # Buffer said no: nothing was created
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
