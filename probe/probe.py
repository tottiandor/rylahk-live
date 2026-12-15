"""One-off probe, round 3: ESPN slugs with single dates, sub event participants, ESPN before kickoff. Reads only."""
import json, urllib.request, urllib.error
from datetime import datetime, timezone
UA = 'Mozilla/5.0 (rylahk-live; read-only)'

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200]
    except Exception as e:
        return 'ERR', str(e).encode()

B = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
c, b = get(B + 'all/scoreboard?dates=20261215')
print('== all', c, len(b))
if c == 200:
    for e in json.loads(b).get('events', [])[:60]:
        print('  ', e.get('season', {}).get('slug'), e['id'], e['shortName'], e['date'], [l.get('slug') for l in e.get('leagues', [])][:1] if e.get('leagues') else '')
for slug, days in [('eng.league_cup', ['20261215', '20261216', '20261217']), ('uefa.champions', ['20261209', '20261210']),
                   ('uefa.europa', ['20261211']), ('uefa.europa.conf', ['20261211']), ('eng.fa', ['20270109']),
                   ('fifa.friendly', ['20261117']), ('fifa.worldq.uefa', ['20261117']), ('uefa.nations', ['20261116'])]:
    for d in days:
        c, b = get(B + slug + '/scoreboard?dates=' + d)
        evs = json.loads(b).get('events', []) if c == 200 else []
        print('==', slug, d, c, [(e['id'], e['shortName'], e['date'], e['status']['type']['name']) for e in evs][:8])
        for e in evs:
            k = datetime.fromisoformat(e['date'].replace('Z', '+00:00'))
            mins = (k - datetime.now(timezone.utc)).total_seconds() / 60
            if -200 < mins < 72 * 60:
                c2, s = get(B + slug + '/summary?event=' + e['id'])
                s = json.loads(s) if c2 == 200 else {}
                rs = s.get('rosters') or []
                print('   upcoming', e['shortName'], 'kickoff in %d min' % mins, e['status']['type']['name'], 'rosters',
                      [(r.get('team', {}).get('displayName'), len(r.get('roster') or []), sum(1 for a in r.get('roster') or [] if a.get('starter'))) for r in rs])
c, s = get(B + 'eng.1/summary?event=401879205')
s = json.loads(s)
for k in s.get('keyEvents', []):
    if 'injury' in (k.get('text') or ''):
        print('== injury sub event', json.dumps({x: k.get(x) for x in ('type', 'text', 'clock', 'team', 'participants', 'wallclock')})[:900])
print('== header competitions', json.dumps(s.get('header', {}).get('competitions', [{}])[0].get('status'))[:300])
