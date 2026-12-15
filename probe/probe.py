"""One-off probe: which line-up sources answer from a GitHub Actions runner. Reads only."""
import json, urllib.request, urllib.error
UA = 'Mozilla/5.0 (rylahk-live; read-only)'

def get(url, headers=None):
    req = urllib.request.Request(url, headers=dict({'User-Agent': UA}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300]
    except Exception as e:
        return 'ERR', str(e).encode()

def show(name, url, headers=None):
    code, body = get(url, headers)
    print('==', name, code, len(body))
    return code, body

code, b = show('espn scoreboard', 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261213')
code2, b2 = show('espn scoreboard 14th', 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261214')
evs = (json.loads(b).get('events', []) if code == 200 else []) + (json.loads(b2).get('events', []) if code2 == 200 else [])
print('events', [(e['id'], e['name'], e.get('date')) for e in evs])
for e in evs:
    c, s = show('espn summary ' + e['id'], 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/summary?event=' + e['id'])
    if c != 200:
        continue
    s = json.loads(s)
    print('  keys', sorted(s.keys()))
    for r in s.get('rosters', []):
        ath = r.get('roster', [])
        print('  ', r.get('team', {}).get('abbreviation'), r.get('formation'), 'roster', len(ath), 'starters', sum(1 for a in ath if a.get('starter')))
        if ath:
            print('     player keys', sorted(ath[0].keys()))
            print('     sample', [(a['athlete'].get('displayName'), a['athlete'].get('id'), a.get('starter'), a.get('subbedIn'), a.get('subbedOut')) for a in ath[:3]])
    for k in s.get('keyEvents', []):
        if 'sub' in (k.get('type', {}).get('text') or '').lower():
            print('   sub', k.get('clock', {}).get('displayValue'), (k.get('text') or '')[:200])
    for k in s.get('commentary') or []:
        t = k.get('text') or ''
        if 'injur' in t.lower() or 'substitution' in t.lower():
            print('   commentary', k.get('time', {}).get('displayValue'), t[:200])
show('espn site.web.api', 'https://site.web.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard')
c, b = show('rotowire lineups', 'https://www.rotowire.com/soccer/lineups.php')
if c == 200:
    t = b.decode('utf-8', 'ignore')
    import re
    print('  confirmed markers', len(re.findall(r'(?i)confirmed', t)), 'predicted/expected', len(re.findall(r'(?i)(predicted|expected) lineup', t)))
    print('  lineup classes', sorted(set(re.findall(r'class="(lineup__[a-z_-]+)', t)))[:40])
