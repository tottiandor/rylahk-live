# rylahk-live

Telegram feed for Totti's Fantrax leagues (live matchup scoring + injury news), running on
GitHub Actions in the public repo `tottiandor/rylahk-live`. Sister project of `../TottiHL`
(league history site) and `../gw-scout`; same Fantrax page API (`/fxpa/req`).

Rules:
- Read-only against Fantrax. Never set a line-up, make a claim, change a roster or a league setting.
- No Fantrax login: it works because the league is publicly viewable. If Fantrax starts
  answering with a pageError, that is the first thing to check (ask Totti, don't change it).
- The Telegram token lives only in GitHub secrets and, when the bot runs on the server, in
  `/etc/rylahk-live.env` there (mode 600, typed in by Totti during `deploy/setup.sh`). Never
  write it to any other file, commit it or print it. Totti sets it with
  `python setup_telegram.py` in his own terminal.
- The Buffer key and the lineups feed address (`BUFFER_API_KEY`, `LINEUPS_FEED_URL`) also live only in
  GitHub secrets. `lineups_thread.py`, `prep_carousel.py` and the others that use `stories.py` post to X and Instagram with nobody checking first: keep their checks strict, and never post press photos (only TDS's own drawn pictures).
- `DISCORD_WEBHOOK_URL` too: anyone who has it can post in the channel. Never print it or an error that holds it.
- The repo is public: nothing private (e-mails, recipients) goes in it.
- Join Fantrax and FPL players on ids (`state/injuries.json` idmap, `idmap_manual.json`), never
  on names at alert time.

Environment: Windows, `python`, `PYTHONUTF8=1`. Standard library only.

`ledger/` is data, not state: the points ledger (`ledger.py`) appends to it during games.
Never rewrite or delete its files; the ledger must never stop the Telegram feed (always
called inside try/except).

Test without a live game: `python live.py --replay 2` prints a round replayed as if live.
