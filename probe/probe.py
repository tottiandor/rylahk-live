"""One-off probe, round 2: RotoWire's line-up markup, ESPN before kickoff, ESPN cup slugs. Reads only."""
import json, re, urllib.request, urllib.error
from datetime import datetime, timezone
UA = 'Mozilla/5.0 (rylahk-live; read-only)'

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300]
    except Exception as e:
        return 'ERR', str(e).encode()

B = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
for slug in ['eng.1', 'eng.league_cup', 'eng.fa', 'uefa.champions', 'uefa.europa', 'uefa.europa.conf',
             'fifa.friendly', 'fifa.worldq.uefa', 'uefa.nations', 'fifa.world', 'uefa.euroq']:
    c, b = get(B + slug + '/scoreboard?dates=20261215-20261221')
    evs = json.loads(b).get('events', []) if c == 200 else []
    print('==', slug, c, [(e['id'], e['shortName'], e['date'], e['status']['type']['name']) for e in evs][:12])
    for e in evs:
        k = datetime.fromisoformat(e['date'].replace('Z', '+00:00'))
        mins = (k - datetime.now(timezone.utc)).total_seconds() / 60
        if mins < 48 * 60:
            c2, s = get(B + slug + '/summary?event=' + e['id'])
            if c2 != 200:
                print('   summary', e['id'], c2); continue
            s = json.loads(s)
            rs = s.get('rosters') or []
            print('   pre/in-match', e['shortName'], 'kickoff in %d min' % mins, 'status', e['status']['type']['name'],
                  'rosters', [(r.get('team', {}).get('displayName'), len(r.get('roster') or []),
                               sum(1 for a in r.get('roster') or [] if a.get('starter')), sorted(k for k in r.keys() if k != 'roster')) for r in rs])

c, b = get('https://www.rotowire.com/soccer/lineups.php')
t = b.decode('utf-8', 'ignore')
print('== rotowire', c, len(t))
i = t.find('class="lineup is-soccer')
if i < 0:
    i = t.find('lineup__box')
print(t[i - 300:i + 9000])
print('== status lines', sorted(set(re.findall(r'lineup__status[^>]*>\s*([^<]{0,60})', t))))
print('== status classes', sorted(set(re.findall(r'class="(lineup__status[^"]*)"', t))))
