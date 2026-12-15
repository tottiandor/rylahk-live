#!/usr/bin/env python3
"""Match-day alerts for your own players, in every league's chat (this replaced FotMob,
which started refusing the bot in December 2026):

  📋 line-ups  - once the line-ups are out (about an hour before kickoff): starts, on the
                 bench, or not in the squad (with RotoWire's injury tag when it has one)
  🚑 injuries  - a substitution ESPN's commentary marks "because of an injury", within minutes

Source: ESPN's match feed (site.api.espn.com, the one its own site uses: no key, but not a
published API, so it can change without notice). Before the line-ups are announced ESPN
lists nobody, so whatever it lists is the real XI and bench.
Backup for Premier League line-ups: RotoWire's line-ups page, used only when ESPN has no
line-up for a match by kickoff and RotoWire marks both teams "Confirmed".

Covers the Premier League, the European cups, the domestic cups and men's national teams
(config.json "espnLeagues"). It only opens a match from 75 minutes before kickoff to 150
minutes after. Everything here is a read.

Players are joined on ids: an ESPN player id is tied to a Fantrax player the first time
name and club agree in a club game (state/espn.json "ids"), and only ids are used after
that. National teams carry no club, so internationals use ids only.

Run by live.py during Premier League games and by injuries.py the rest of the time.
    python espn.py --dry      check now, print instead of sending
"""
import gzip, json, sys, urllib.request
from datetime import datetime, timedelta, timezone
from common import (CFG, UA, roster, telegram, esc, log, norm, now, local_hm,
                    load_state, save_state, leagues)
import rotowire

BASE = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
CLUB_COMPS = ['eng.1', 'uefa.champions', 'uefa.europa', 'uefa.europa.conf', 'eng.fa', 'eng.league_cup']
NATIONAL = ['fifa.friendly', 'uefa.nations', 'fifa.worldq.uefa', 'uefa.euroq', 'fifa.world', 'uefa.euro']
PL = 'eng.1'
BEFORE, AFTER = timedelta(minutes=75), timedelta(minutes=150)
SCHEDULE_MINUTES = 30            # kickoff times are re-read at most every 30 minutes
CLUBS = CFG.get('clubNames') or CFG.get('fotmobClubs', {})


def get(path):
    req = urllib.request.Request(BASE + path, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
    last = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    body = gzip.decompress(body)
                return json.loads(body.decode('utf-8'))
        except Exception as e:
            last = e
    raise RuntimeError('request failed: %s (%s)' % (BASE + path, last))


def comps():
    club = CFG.get('espnLeagues', {}).get('club', CLUB_COMPS)
    return [(c, True) for c in club] + [(c, False) for c in CFG.get('espnLeagues', {}).get('national', NATIONAL)]


def schedule(st, t):
    """Every match of the watched competitions on the days around t, kept for half an
    hour. ESPN refuses date ranges, so one call per competition and day."""
    days = sorted({(t - AFTER).strftime('%Y%m%d'), (t + BEFORE).strftime('%Y%m%d')})
    sc = st.get('sched') or {}
    if sc.get('days') == days and t.timestamp() - sc.get('t', 0) < SCHEDULE_MINUTES * 60:
        return sc['matches']
    out, failed = {}, 0
    for slug, club in comps():
        for day in days:
            try:
                evs = get('%s/scoreboard?dates=%s' % (slug, day)).get('events', [])
            except Exception as e:
                failed += 1
                log('ESPN', slug, day, 'unavailable:', e)
                continue
            for e in evs:
                comp = (e.get('competitions') or [{}])[0]
                if ((e.get('status') or {}).get('type') or {}).get('name') in ('STATUS_POSTPONED', 'STATUS_CANCELED'):
                    continue
                teams = {c.get('homeAway'): (c.get('team') or {}).get('displayName') for c in comp.get('competitors', [])}
                out[e['id']] = {'id': e['id'], 'slug': slug, 'club': club, 'kickoff': e['date'],
                                'home': teams.get('home'), 'away': teams.get('away')}
    if failed == len(comps()) * len(days):
        raise RuntimeError('ESPN answered no schedule call')
    st['sched'] = {'t': t.timestamp(), 'days': days, 'matches': list(out.values())}
    return st['sched']['matches']


def kickoff(m):
    return datetime.fromisoformat(m['kickoff'].replace('Z', '+00:00'))


def same_club(team, fantrax_code):
    want = norm(CLUBS.get(fantrax_code, fantrax_code))
    have = norm(team or '')
    return bool(want and have) and (want in have or have in want)


def same_name(a, b):
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or a.split()[-1] == b.split()[-1])


def lineup(summary):
    """[(espn id, name, team name, 'starter' or 'bench')] for both teams; empty until
    the line-ups are announced."""
    out = []
    for r in summary.get('rosters') or []:
        team = (r.get('team') or {}).get('displayName')
        for a in r.get('roster') or []:
            ath = a.get('athlete') or {}
            if ath.get('id'):
                out.append((str(ath['id']), ath.get('displayName'), team, 'starter' if a.get('starter') else 'bench'))
    return out


def announced(people):
    teams = {}
    for _, _, team, role in people:
        teams[team] = teams.get(team, 0) + (role == 'starter')
    return len(teams) == 2 and all(n == 11 for n in teams.values())


def learn_ids(people, players, ids, club_game):
    """Tie ESPN ids to Fantrax players: by name and club, in club games only, once."""
    if not club_game:
        return
    known = set(ids.values())
    for eid, name, team, _ in people:
        if eid in ids:
            continue
        hit = [pid for pid, p in players.items()
               if pid not in known and same_name(name, p['name']) and same_club(team, p['club'])]
        if len(hit) == 1:
            ids[eid] = hit[0]
            known.add(hit[0])


def injury_subs(summary):
    """[(espn id of the player who went off, minute)] for injury substitutions."""
    out = []
    for k in summary.get('keyEvents') or []:
        if ((k.get('type') or {}).get('type')) != 'substitution':
            continue
        if 'because of an injury' not in (k.get('text') or ''):
            continue
        parts = k.get('participants') or []
        if len(parts) > 1:                      # [coming on, going off]
            off = (parts[1].get('athlete') or {}).get('id')
            if off:
                out.append((str(off), (k.get('clock') or {}).get('displayValue', '')))
    return out


class RotoWire:
    """RotoWire's line-ups page, read at most once a run and only when needed."""
    def __init__(self):
        self.page = None

    def games(self):
        if self.page is None:
            try:
                self.page = rotowire.lineups()
            except Exception as e:
                log('RotoWire line-ups unavailable:', e)
                self.page = []
        return self.page

    def game(self, m):
        for g in self.games():
            if same_team(g['home'], m['home']) and same_team(g['away'], m['away']):
                return g
        return None


def same_team(a, b):
    a, b = norm(a), norm(b)
    return bool(a and b) and (a in b or b in a)


def rw_maps():
    """RotoWire player -> Fantrax id, as the injury feed has learnt them."""
    out = {}
    for s in load_state('injuries.json', {}).values():
        if isinstance(s, dict):
            out.update((s.get('rw') or {}).get('map') or {})
    return out


def rw_pid(rwp, players, rwmap):
    pid = rwmap.get(rwp['player'])
    if pid in players:
        return pid
    if pid:
        return None
    hit = [pid for pid, p in players.items()
           if norm(p['name']) == norm(rwp['name']) and same_club(rwp['team'], p['club'])]
    return hit[0] if len(hit) == 1 else None


def lineup_lines(m, players, people, ids, tags):
    """The line-up message's lines for one fantasy team. people as from lineup()."""
    lines = []
    by_pid = {}
    for eid, _, _, role in people:
        if ids.get(eid) in players:
            by_pid.setdefault(ids[eid], role)
    for pid, p in players.items():
        role = by_pid.get(pid)
        if role == 'starter':
            lines.append('✅ %s starts' % esc(p['name']))
        elif role == 'bench':
            lines.append('🪑 %s on the bench' % esc(p['name']))
        elif m['club'] and any(same_club(x, p['club']) for x in (m['home'], m['away'])):
            tag = tags.get(pid)
            lines.append('❌ %s not in the squad%s' % (esc(p['name']), ' (%s)' % esc(tag) if tag else ''))
    return list(dict.fromkeys(lines))


def from_rotowire(g, players, rwmap):
    """(people, tags) from a confirmed RotoWire game, in lineup()'s shape, with
    Fantrax ids in place of ESPN ids (RotoWire lists no bench)."""
    people, tags = [], {}
    for side in ('home', 'away'):
        for rwp in g[side + 'XI']:
            pid = rw_pid(dict(rwp, team=g[side]), players, rwmap)
            if pid:
                people.append(('fx:' + pid, rwp['name'], g[side], 'starter'))
        for rwp in g[side + 'Out']:
            pid = rw_pid(dict(rwp, team=g[side]), players, rwmap)
            if pid and rwp.get('tag'):
                tags[pid] = rwp['tag']
    return people, tags


def run(dry=False):
    """Returns {ESPN match id: (match, summary)} for the matches it read, for the ledger."""
    t = now()
    st = load_state('espn.json', {'sent': [], 'ids': {}})
    ids = st.setdefault('ids', {})
    try:
        ms = [m for m in schedule(st, t) if kickoff(m) - BEFORE <= t <= kickoff(m) + AFTER]
    except Exception as e:
        save_state('espn.json', st)
        log('ESPN unavailable:', e)
        return {}
    if not ms:
        save_state('espn.json', st)
        log('ESPN: no match in its window')
        return {}
    sent = set(st['sent'])
    own = []                       # (league, {pid: player}) - your team in each league
    for lg in leagues():
        try:
            own.append((lg, roster(lg, lg['myTeamId'])['players']))
        except Exception as e:
            log(lg['name'], 'roster unavailable:', e)
    everyone = {}
    for _, players in own:
        everyone.update(players)
    rw, rwmap, read = RotoWire(), None, {}
    for m in ms:
        try:
            summary = get('%s/summary?event=%s' % (m['slug'], m['id']))
        except Exception as e:
            log('ESPN match', m['id'], 'unavailable:', e)
            summary = None
        if summary is not None:
            read[m['id']] = (m, summary)
        title = '%s v %s' % (m['home'], m['away'])
        people = lineup(summary or {})
        learn_ids(people, everyone, ids, m['club'])
        source, tags = None, {}
        waiting = any('%s|%s|lineup' % (m['id'], lg['leagueId']) not in sent for lg, _ in own)
        if announced(people):
            source = people
        elif waiting and m['slug'] == PL and t >= kickoff(m):
            # no line-up from ESPN by kickoff: RotoWire, if it has both teams confirmed
            g = rw.game(m)
            if g and g['confirmed']:
                rwmap = rw_maps() if rwmap is None else rwmap
                source, tags = from_rotowire(g, everyone, rwmap)
        if source is not None and waiting and m['slug'] == PL and not tags:
            g = rw.game(m)              # RotoWire's injury tags for "not in the squad"
            if g:
                rwmap = rw_maps() if rwmap is None else rwmap
                tags = from_rotowire(g, everyone, rwmap)[1]
        for lg, players in own:
            chat = lg.get('chatId')
            pre = '[%s] ' % lg['name'] if lg.get('shared') else ''
            key = '%s|%s|lineup' % (m['id'], lg['leagueId'])
            if source is not None and key not in sent:
                sent.add(key)
                fid = dict(ids, **{e: e[3:] for e, _, _, _ in source if e.startswith('fx:')})
                lines = lineup_lines(m, players, source, fid, tags)
                if lines:
                    telegram('%s📋 <b>Line-ups: %s</b> (%s)\n%s' % (pre, esc(title), local_hm(kickoff(m)),
                                                                 '\n'.join(lines)), dry, chat)
            for off, minute in injury_subs(summary or {}):
                pid = ids.get(off)
                if pid not in players:
                    continue
                key = '%s|%s|inj|%s' % (m['id'], lg['leagueId'], off)
                if key in sent:
                    continue
                sent.add(key)
                telegram("%s🚑 <b>%s forced off injured</b>, %s\n<i>%s</i>" % (
                    pre, esc(players[pid]['name']), esc(minute), esc(title)), dry, chat)
    st['sent'] = sorted(sent)[-2000:]
    save_state('espn.json', st)
    log('ESPN: %d match(es) checked' % len(ms))
    return read


if __name__ == '__main__':
    run('--dry' in sys.argv)
