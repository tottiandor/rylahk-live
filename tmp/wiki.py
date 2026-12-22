"""One-off: playing position of players with no senior starts, from Wikipedia infoboxes."""
import json, re, sys, os, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import norm
def api(**k):
    k.update(format='json', formatversion=2)
    r = urllib.request.Request('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode(k), headers={'User-Agent': 'football-position-lookup/1.0'})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())
out = {}
for n, club, p in json.load(open('tmp/lookup.json')):
    try:
        hits = api(action='query', list='search', srsearch='"%s" footballer %s' % (n, club), srlimit=4)['query']['search']
        for h in hits:
            t = re.sub(r'\(.*?\)', '', h['title']).strip()
            if not set(norm(t).split()) & set(norm(n).split()) or norm(t).split()[-1] != norm(n).split()[-1]: continue
            w = api(action='query', prop='revisions', rvprop='content', rvslots='main', titles=h['title'])['query']['pages'][0]['revisions'][0]['slots']['main']['content']
            m = re.search(r'\|\s*position\s*=\s*(.*)', w)
            lead = re.search(r"plays? (?:primarily |mainly |usually )?as an? ([^.]{3,140})", re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', w))
            club_ok = club.split()[0] in w
            out[n] = {'title': h['title'], 'pos': re.sub(r'<ref.*', '', re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', m.group(1))).strip()[:120] if m else '', 'lead': lead.group(1)[:140] if lead else '', 'club_ok': club_ok}
            break
    except Exception as e:
        out[n] = {'error': str(e)[:80]}
    time.sleep(0.5)
print(len(out)); json.dump(out, open('tmp/wiki.json', 'w'), ensure_ascii=False, indent=0)
