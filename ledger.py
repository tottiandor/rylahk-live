#!/usr/bin/env python3
"""Points ledger: a timestamped record of every Fantrax points change during a round,
for analysing when and why players score (game state, substitutions, and so on).
It sends nothing anywhere; it only writes files under ledger/.

  ledger/<league key>/<seasonId>/r<round>.jsonl        one line per change, written live
  ledger/<league key>/<seasonId>/r<round>-final.json   every team's stats, read once ~36h
                                                       after the round, after Fantrax's corrections
  ledger/fotmob/clock-<YYYYMMDD>.jsonl                 FotMob's live minute and score per
                                                       Premier League match, at every poll
  ledger/fotmob/<YYYYMMDD>-<matchId>.json              FotMob's events and line-ups, once a
                                                       match is over

Lines in r<round>.jsonl (t = poll time, UTC):
  {"t", "labels": {statId: name}}               first line of a file
  {"t", "base": {playerId: {statId: [count, points]}}}
        what was already there when logging started with no file (older files: "baseline",
        per fantasy team)
  {"t", "p", "s", "n": [old, new], "f": [old, new]}   one stat of one player changed; a player
        is logged once per league (older files also carry "team"). Minutes played ticks
        every minute he is on the pitch, which shows when he came on or went off.
  {"t", "g": gameId, "st": status}               Fantrax's game status changed: it carries the
        live score and match minute, e.g. "EVE 0 @ BHA 1 36'|06m9d|2"

Only Fantrax's live feed is used, which lists each fantasy team's 11 active players: bench
and unowned players are not in it. Every call is a read. Nothing here may stop the
Telegram feed: live.py calls it inside try/except.

    python ledger.py --finals      do any due end-of-round re-reads now
"""
import glob, json, os, sys
from datetime import datetime, timedelta, timezone
from common import HERE, live_scores, log, now, load_state, save_state, leagues
import fotmob

ROOT = os.path.join(HERE, 'ledger')
PL = 47                                  # FotMob's Premier League id
FINAL_AFTER = timedelta(hours=36)        # Fantrax corrects stats for about a day


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def round_path(lg, period):
    return os.path.join(ROOT, lg['key'], str(lg['seasonId']), 'r%s.jsonl' % period)


def append(path, rows):
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n')


def read_rows(path):
    out = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass                # a line cut short by a stopped run
    return out


class Round:
    """The ledger of one league's round. The last known values are rebuilt from the file,
    so a new run carries on where the last one stopped without extra state."""

    def __init__(self, lg, period, labels):
        self.path = round_path(lg, period)
        self.prev, self.games = {}, {}
        rows = read_rows(self.path)
        for r in rows:
            if 'base' in r:
                for pid, stats in r['base'].items():
                    self.prev[pid] = {k: list(v) for k, v in stats.items()}
            elif 'baseline' in r:           # first format: per fantasy team
                for pl in r['baseline'].values():
                    for pid, stats in pl.items():
                        self.prev[pid] = {k: list(v) for k, v in stats.items()}
            elif 'p' in r:
                self.prev.setdefault(r['p'], {})[r['s']] = [r['n'][1], r['f'][1]]
            elif 'g' in r:
                self.games[game_key(r['g'], r['st'])] = r['st']
        self.fresh = not rows
        if self.fresh:
            append(self.path, [{'t': iso(now().timestamp()), 'labels': labels}])

    def record(self, snap, clock):
        """A player is logged once per league, however many fantasy teams start him
        (leagues split into divisions have him on one team per division)."""
        t = iso(clock)
        rows = []
        players, games = {}, {}
        for v in snap.values():
            players.update(v['players'])
            games.update(v.get('games') or {})
        if self.fresh:
            self.fresh = False
            if any(abs(x[1]) > 1e-9 for st in players.values() for x in st.values()):
                # joined mid-round: what is there already has no time; keep it as a baseline
                rows.append({'t': t, 'base': players})
                self.prev = {pid: {k: list(x) for k, x in st.items()} for pid, st in players.items()}
        for pid, stats in players.items():
            old = self.prev.setdefault(pid, {})
            for scip, (av, fp) in stats.items():
                oav, ofp = old.get(scip, [0, 0])
                if abs(av - oav) > 1e-9 or abs(fp - ofp) > 1e-9:
                    rows.append({'t': t, 'p': pid, 's': scip, 'n': [oav, av], 'f': [ofp, fp]})
                    old[scip] = [av, fp]
        for g in games.values():
            gid = g.split('|')[1] if '|' in g else g.split('|')[0].strip()
            k = game_key(gid, g)
            if self.games.get(k) != g:
                self.games[k] = g
                rows.append({'t': t, 'g': gid, 'st': g})
        append(self.path, rows)
        return len(rows)


def game_key(gid, status):
    """Before kick-off Fantrax shows a game differently for each side ('TOT~...' and
    '@HUL~...'): keep one last status per side, or the two would be logged every poll."""
    head = status.split('|')[0].strip()
    return '%s|%s' % (gid, head.lstrip('@')[:3] if '~' in head else '')


class Ledger:
    def __init__(self):
        self.rounds = {}
        self.st = load_state('ledger.json', {'fotmobSaved': [], 'clock': {}})

    def record(self, m, snap, clock):
        """After each Fantrax poll of a league (m: live.Matchup)."""
        key = (m.lg['key'], m.st['period'])
        r = self.rounds.get(key)
        if r is None:
            r = self.rounds[key] = Round(m.lg, m.st['period'], m.st.get('labels') or {})
        return r.record(snap, clock)

    # ----- FotMob: its clock and, once a match is over, its events (every 2 minutes) -----
    def clock(self, clock):
        t = datetime.fromtimestamp(clock, timezone.utc)
        days = sorted({(t - timedelta(hours=4)).strftime('%Y%m%d'), t.strftime('%Y%m%d')})
        seen = self.st.setdefault('clock', {})
        saved = set(self.st.get('fotmobSaved', []))
        rows, finished = [], []
        for day in days:
            for lg in fotmob.get('data/matches?date=' + day).get('leagues', []):
                if lg.get('primaryId') != PL:
                    continue
                for mt in lg.get('matches', []):
                    st = mt.get('status') or {}
                    if not st.get('started') and not st.get('ongoing'):
                        continue
                    h, a = mt.get('home') or {}, mt.get('away') or {}
                    cur = {'status': st, 'hs': h.get('score'), 'as': a.get('score')}
                    mid = str(mt.get('id'))
                    if st.get('finished') and mid not in saved:
                        finished.append((day, mid))
                    if (seen.get(mid) or {}).get('v') != cur:
                        seen[mid] = {'v': cur, 'day': day}
                        rows.append(dict({'t': iso(clock), 'm': mid, 'h': h.get('name'),
                                          'a': a.get('name')}, **cur))
        append(os.path.join(ROOT, 'fotmob', 'clock-%s.jsonl' % t.strftime('%Y%m%d')), rows)
        for day, mid in finished:
            try:
                self.save_match(day, mid)
                saved.add(mid)
            except Exception as e:
                log('ledger: FotMob events for match', mid, 'not saved yet:', e)
        self.st['fotmobSaved'] = sorted(saved)[-500:]
        # only the days still being looked at are worth remembering
        self.st['clock'] = {k: v for k, v in seen.items() if v.get('day') in days}
        save_state('ledger.json', self.st)

    def save_match(self, day, mid):
        content = fotmob.get('data/matchDetails?matchId=%s' % mid).get('content') or {}
        keep = {'matchId': mid, 'savedAt': iso(now().timestamp()),
                'events': ((content.get('matchFacts') or {}).get('events') or {}).get('events') or [],
                'lineup': content.get('lineup') or {}}
        path = os.path.join(ROOT, 'fotmob', '%s-%s.json' % (day, mid))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(keep, f, ensure_ascii=False, separators=(',', ':'))
        log('ledger: saved FotMob events for match', mid)


# ---------- end-of-round re-read, after Fantrax's corrections ----------

def finals():
    """Run by injuries.py every ~10 minutes. A round gets its final read once its ledger
    has been quiet for 36 hours and Fantrax says every game in it is finished."""
    lgs = {lg['key']: lg for lg in leagues()}
    for path in sorted(glob.glob(os.path.join(ROOT, '*', '*', 'r*.jsonl'))):
        final = path[:-len('.jsonl')] + '-final.json'
        if os.path.exists(final):
            continue
        rows = read_rows(path)
        if not rows:
            continue
        last = datetime.fromisoformat(rows[-1]['t'].replace('Z', '+00:00'))
        if now() - last < FINAL_AFTER:
            continue
        key = os.path.basename(os.path.dirname(os.path.dirname(path)))
        lg = lgs.get(key)
        if not lg:
            continue
        period = os.path.basename(path)[1:-len('.jsonl')]
        try:
            snap, done = live_scores(lg, int(period))
        except Exception as e:
            log('ledger final read failed:', lg['name'], period, e)
            continue
        if not done:
            continue
        with open(final, 'w', encoding='utf-8') as f:
            json.dump({'t': iso(now().timestamp()), 'teams': snap}, f, ensure_ascii=False,
                      separators=(',', ':'))
        log('ledger: final read saved for', lg['name'], 'round', period)


if __name__ == '__main__':
    if '--finals' in sys.argv:
        finals()
