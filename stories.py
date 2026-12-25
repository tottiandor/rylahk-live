"""Every automated Instagram post also goes in the Story, a few minutes after it (`stories` in config.json).
The five scripts that post to Instagram call this once Buffer has taken the post itself. Nothing here ever raises:
a Story that fails is only mentioned in the Telegram message, and is not tried again.

A video (the lineup Reel, the waiver wrap, the top player) goes in as it is. A carousel is not Story-shaped, so its
slides become upright frames. A Story sent by itself cannot have a link sticker, so the frames only say where to look.

    video(channel, asset, length, at)         one video, already uploaded; length in seconds
    slides(org, channel, files, words, at)    1080x1350 pictures as frames, with words under them
Without `at` it is saved as a draft. Both return the end of the sentence for the Telegram message.
"""
import base64, html, os, tempfile
from datetime import timedelta
import lineups_thread as lt
from common import CFG, HERE, log

OPTS = CFG['stories']
FRAMES, LONGEST = 10, 60                                    # what Instagram takes: frames in a Story, seconds of a video


def font(name):
    with open(os.path.join(HERE, 'reel', name + '.woff2'), 'rb') as f:
        return base64.b64encode(f.read()).decode()


def frame(picture, words, path):
    """One upright frame: the slide on the comic background. Nothing sits in the top and bottom strips, which Instagram covers."""
    with open(picture, 'rb') as f:
        data = base64.b64encode(f.read()).decode()
    card = """<style>@font-face{font-family:AntonS;src:url(data:font/woff2;base64,%s)}
.story{width:1080px;height:1920px;padding:0;position:relative;background:repeating-conic-gradient(from 4deg at 50%% 48%%,#ffc21a 0 12.857deg,#ff9d14 12.857deg 25.714deg)}
.story:before{content:'';position:absolute;inset:0;background:radial-gradient(circle,#000 32%%,transparent 34%%) 0 0/22px 22px;opacity:.2;-webkit-mask:linear-gradient(transparent 45%%,#000)}
.story h1,.story p{position:absolute;left:0;width:100%%;text-align:center;font-family:AntonS,Anton,Impact,sans-serif;color:#fff;paint-order:stroke;-webkit-text-stroke:18px #120d14;text-shadow:9px 9px 0 #120d14;line-height:1.1}
.story h1{top:262px;font-size:128px;color:#e8232c;transform:rotate(-3deg)}.story p{top:1572px;font-size:70px}
.story img{position:absolute;left:92px;top:424px;width:872px;height:1090px;border:9px solid #120d14;box-shadow:16px 18px 0 #120d14;box-sizing:content-box}</style>
<h1>New post</h1><img src="data:image/png;base64,%s"><p>%s</p>""" % (font('anton'), data, html.escape(words))
    lt.draw(card, path, tall='story')


def create(channel, assets, at=None):
    """The Story in Buffer. Sent once only, like lt.create."""
    inp = {'text': '', 'channelId': channel, 'schedulingType': lt.Enum('automatic'), 'assets': assets,
           'metadata': {'instagram': {'type': lt.Enum('story'), 'shouldShareToFeed': False}}}
    if at:
        inp.update(mode=lt.Enum('customScheduled'), dueAt=(at + timedelta(minutes=OPTS['minutesAfter'])).strftime('%Y-%m-%dT%H:%M:%S.000Z'))
    else:
        inp.update(mode=lt.Enum('addToQueue'), saveToDraft=True)
    r = lt.buffer('mutation { createPost(input: %s) { ... on PostActionSuccess { post { id } } ... on MutationError { message } } }' % lt.gql(inp), tries=1)['createPost']
    if not r.get('post'):
        raise lt.Refused(r.get('message') or 'Buffer refused the Story')
    return r['post']['id']


def share(make, channel, at):
    if not OPTS['enabled']:
        return ''
    try:
        create(channel, make(), at)
    except Exception as e:
        log('no Story: %s: %s' % (type(e).__name__, e))
        return ', but not in the Story (%s)' % (str(e) if isinstance(e, (lt.Refused, ValueError)) else type(e).__name__)
    log('Story %s' % ('scheduled' if at else 'saved as a draft in Buffer'))
    return ', and in the Story %d minutes later' % OPTS['minutesAfter']


def video(channel, asset, length, at=None):
    def make():
        if length > LONGEST:
            raise ValueError('the video is longer than %d seconds' % LONGEST)
        return [{'video': {'id': asset}}]
    return share(make, channel, at)


def slides(org, channel, files, words, at=None):
    def make():
        with tempfile.TemporaryDirectory() as tmp:
            out = []
            for i, (picture, alt) in enumerate(files[:FRAMES]):
                path = os.path.join(tmp, 'story-%02d.png' % i)
                frame(picture, words, path)
                out.append({'image': {'id': lt.upload(path, org), 'metadata': {'altText': alt}}})
            return out
    return share(make, channel, at)
