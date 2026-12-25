import sys
from datetime import datetime, timedelta
import lineups_thread as lt
from common import commit_state, load_state, log, now, save_state
st = load_state('waiver_wrap.json', {}); mine = st['2026-12-24T15:00:00+00:00']
for n in ('x', 'instagram'):
    p = mine[n]
    if now() > datetime.fromisoformat(p['sending']) - timedelta(seconds=45):
        log(n, 'too late to swap'); continue
    try:
        r = lt.buffer('mutation { deletePost(input: {id: "%s"}) { __typename ... on MutationError { message } } }' % p['id'], tries=1)['deletePost']
    except Exception as e:
        log(n, 'not deleted:', e); continue
    log(n, r)
    if 'Error' not in r['__typename'] and not r.get('message'):
        del mine[n]
save_state('waiver_wrap.json', st); commit_state('waiver wrap state')
sys.exit(0 if lt.pushed() else 1)
