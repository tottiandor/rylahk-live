"""One-off: playing position of players with no senior starts, from Wikipedia infoboxes."""
import json, re, sys, os, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import norm
def api(**k):
    k.update(format='json', formatversion=2)
    r = urllib.request.Request('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode(k), headers={'User-Agent': 'football-position-lookup/1.0'})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())
def slow(**k):
    for i in range(6):
        try: return api(**k)
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            time.sleep(max(int(e.headers.get('Retry-After') or 0), 20 * (i + 1)))
    raise RuntimeError('still limited')
import urllib.error
plain = lambda x: re.sub(r'<ref.*', '', re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', x)).strip()
out = {k: v for k, v in json.load(open('tmp/wiki.json')).items() if 'title' in v}
for n, club, p in json.load(open('tmp/lookup.json')):
    if n in out: continue
    try:
        d = slow(action='query', generator='search', gsrsearch='"%s" footballer' % n, gsrlimit=5, prop='revisions', rvprop='content', rvslots='main')
        best = None
        for h in sorted(d.get('query', {}).get('pages', []), key=lambda x: x['index']):
            t = norm(re.sub(r'\(.*?\)', '', h['title']).strip()).split()
            if t[-1:] != norm(n).split()[-1:] or not set(t) & set(norm(n).split()): continue
            w = h['revisions'][0]['slots']['main']['content']
            m = re.search(r'\|\s*position\s*=\s*(.*)', w)
            lead = re.search(r'plays? (?:primarily |mainly |usually )?as an? ([^.]{3,140})', plain(w) if '<ref' not in w[:50] else w)
            r = {'title': h['title'], 'pos': plain(m.group(1))[:120] if m else '', 'lead': lead.group(1) if lead else '', 'club_ok': club.split()[0] in w}
            if best is None or r['club_ok'] and not best['club_ok']: best = r
        out[n] = best or {'none': True}
    except Exception as e:
        out[n] = {'error': str(e)[:80]}
    print(n, out[n], flush=True); time.sleep(4)
json.dump(out, open('tmp/wiki.json', 'w'), ensure_ascii=False, indent=0)
