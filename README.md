# rylahk-live

Telegram feed for a Fantrax league, run by GitHub Actions: nothing needs to be on at home.

- **Live scores** (`live.py`, every 15 min, stays on during games): every change for your team
  and this round's opponent. Goals, assists, cards, penalties, own goals, clean sheets and
  goals conceded arrive instantly; everything else comes as a digest every 15 minutes and at
  every full time. Each message carries the matchup score, summed from Fantrax's own points.
- **Injuries** (`injuries.py`, every 10 min): FPL status/news and Fantrax injury flags for
  every player on a roster in the league.
- **Line-ups and injury subs** (`espn.py`, run by the live feed during games and by the injury
  check otherwise): whether your players start, sit on the bench or miss out, once the
  line-ups are out, and any of them going off injured. From ESPN's match feed, with RotoWire's
  line-ups page as the backup for Premier League line-ups.

- **Points ledger** (`ledger.py`, run inside the live feed): a timestamped log of every
  Fantrax points change for every team's active players, plus ESPN's events (with times),
  line-ups and commentary for each Premier League match, for analysing when and why points come. Sends nothing; writes to
  `ledger/`. About 36 hours after a round, the injuries run saves one final read
  (`r<round>-final.json`) once Fantrax's corrections are in. Bench and unowned players are
  not in Fantrax's live feed, so they are not logged.

- **Slots** (`slots.py`, run by the injury check): what each Premier League player really plays,
  for the predicted line-ups page on thedraftsociety.com. `positions.json` is the locked book: real
  roles with side, from line-ups or entered by hand, never from Fantrax. Edit it by hand to correct
  someone; the bot never changes it. `state/slots.json` is the book plus anyone new who has
  started, each club's recent formations, and `moved`: men whose last starts disagree with it.

- **Lineups posts** (`lineups_thread.py`): once a gameweek, a thread on X and a carousel on
  Instagram through Buffer, a cover and one picture per match, from the public predicted lineups page. They go
  out once every club has its 11 and the right opponent and the sheet has been left alone for
  `settleHours`, between `postHoursUK`. It posts nothing unless the page, the lineups sheet
  and the official fixtures agree. A button outside this repo starts *update*: a new post with
  who came in and who went out. `enabled` in `config.json` turns each network on. Actions tab →
  **lineups thread** → Run workflow → *draft* saves drafts in Buffer instead. Secrets:
  `BUFFER_API_KEY` (scopes: posts, account, assets) and `LINEUPS_FEED_URL`.
- **Lineups race** (`lineups_race.py`, same workflow, hourly): when each gameweek's full set of predicted lineups
  was first seen on our page and on RotoWire, Fantasy Football Hub, Fantasy Football Scout and Sports Gambler.
  Telegram hears when another site is up before us, and after each deadline who was first. It only counts as
  first when our lineups were up before the last look at which the other site's were not. Posts nothing.
  A second race starts at the previous gameweek's final whistle: who first completed, or updated, a full set after it.
  It also scores them (`lineups_score.py`): the lineups each site showed at the last look before the deadline, and when it
  first had them all, against the real starters from the official FPL game. Telegram gets the result once a
  gameweek is over. Sports Gambler is only timed. A name it can't place is reported; add it to `HAND`.
- **Lineup Reel** (`lineups_reel.py`, its own workflow **lineups reel**): all the gameweek's lineups as one
  Instagram Reel at 19:00 UK on the evening before the first match. The same checks as the lineups posts. `reel/`
  draws the video with Chrome and ffmpeg. Actions → **lineups reel** → *draft* saves a draft in Buffer instead.
- **Waiver wrap** (`waiver_wrap.py`, its own workflow **waiver wrap**): the biggest weekly changes in rostered % across Fantrax,
  then the top winning bids in IGL and the Community League, as a short video on X and Instagram after the main waiver
  run, once Fantrax has updated the %. Never names a team or manager. On or off: `waiverWrap.enabled`. Actions →
  **waiver wrap** → *now* posts the last run right away, *draft* saves drafts in Buffer instead.
- **Top player** (`top_player.py`, its own workflow **top player**): every Wednesday at 13:00 UK, when Fantrax's stat
  corrections are in, the top scorer of the last finished gameweek as a video on X and Instagram: every stat in match
  order, shots on the pitch, and the Scouting Tool at the end. His XXPts are handed over by the weekly Waiver Wire data
  pull (`--top` says whose are needed, Actions → **top player** → *xx* keeps them); without them the video goes out
  without XXPts. `PITCHAPI_KEY` (optional secret) adds xG circle sizes and the glow. On or off: `topPlayer.enabled`.
- **Week posts** (`week_posts.py`, its own workflow **week posts**): one picture each on X and Instagram. Team of the Week,
  the best XI a Fantrax team could field, at 14:00 UK the day after the gameweek's last match. Ghosters of the Week, the five
  best scores by outfield players without a goal, assist or clean sheet, at 17:00 UK the day after that, or the same day if
  that is Wednesday or the next deadline day. On or off: `weekPosts.enabled`. Actions → **week posts** → *draft* saves
  drafts in Buffer instead.
- **Article tweets** (`article_tweets.py`, its own workflow **article tweets**): a tweet for each Waiver Wire, Ghost Point
  Hunters, Trade Advice and Sleepers XI, soon after it is published, with its header picture and the link in a reply.
  One per hour at most, each article once. It tags the writer shown on the article (`writers`). Texts and hours: `articleTweets`
  in `config.json`; `enabled` turns it off. Actions → **article tweets** → *draft* saves drafts in Buffer instead.
- **Stories** (`stories.py`): every automated Instagram post also goes in the Story, `minutesAfter` it. Videos as
  they are, carousels as upright frames. A Story that fails never stops the post; the Telegram message says so.
- **Discord notices** (`discord` in `common.py`): each time one of these posts is scheduled, a Discord channel hears what,
  where and when. Problems go to Telegram only. The channel's webhook address is the GitHub secret `DISCORD_WEBHOOK_URL`; without
  it nothing is sent there. Actions → **discord test** sends one test message.
- **Articles carousel** (`prep_carousel.py`, same workflow): the gameweek's articles on Instagram, one
  slide each with the header picture, once every series in `prepCarousel` is published (Trade Advice is
  added if it is out, never waited for). On the deadline
  day it can go out from 9:00 UK, and at the last hourly check, 1 to 2 hours before the deadline, it goes
  out with the articles there are. Press photos are left out. *articles-draft*
  in Run workflow saves a draft.

Every Fantrax call is a read, with no login: the league must stay publicly viewable on Fantrax.

## Setup (once)
1. Send your bot any message in Telegram.
2. `python setup_telegram.py`: paste the token when asked. It saves the token and your chat
   id as hidden GitHub secrets and sends a test message.

## Adding a league (from Telegram)
1. Make a Telegram group for it and add the bot.
2. In the group: `/add <Fantrax league link>`; the bot lists the teams.
3. `/team <number>` for yours. Done: that league's live scores and injuries go to that group.

`/list` and `/remove` work in any chat. Only the owner's commands are obeyed. The league must
be publicly viewable on Fantrax. Answers take up to ~10 minutes (GitHub runs `bot.py` every 5).

## Running on a server (fixed IP)
GitHub's runners change IP every run. To run from one fixed address (Fantrax API keys are
tied to listed IPs), rent a small Ubuntu 24.04 server and, logged in as root, run once:

    bash <(curl -fsSL https://raw.githubusercontent.com/tottiandor/rylahk-live/main/deploy/setup.sh)

It asks you to add a deploy key on GitHub (write access to this repo only) and to type the
Telegram token, which goes in `/etc/rylahk-live.env`, readable only by the server's `rylahk` user.
Then it starts the live feed (always on), injuries (every 10 min) and bot commands (every
minute), each in its own copy of the repo, committing state and ledger as before. Last, set
the repository variable `ON_SERVER` to `1` (Settings > Secrets and variables > Actions >
Variables) so the GitHub timers stop; delete it to go back to GitHub. Manual runs (the replay
test) still work on GitHub. Logs on the server: `journalctl -u rylahk-live -f`.

## Test
Actions tab → **live** → Run workflow → replay `2` (tick *send* to get it in Telegram, marked TEST).

## Settings (`config.json`)
| | |
|---|---|
| `leagues` | leagues to watch: `leagueId`, `seasonId`, `myTeamId`. Add a block for each extra league |
| `instant` | categories sent at once; the rest go in the digest |
| `digestMinutes` | how often the digest goes out |
| `injuryScope` | `league` (every rostered player) or `mine` (you and this round's opponent) |

`state/` is the bot's memory (what it has already told you). It is committed by the bot; delete a
file there to make it start fresh.
