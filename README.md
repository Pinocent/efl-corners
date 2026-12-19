# EFL Corners Board

Predicts corners, corner handicaps and goals for the Championship, League 1
and League 2, logs every prediction, and marks it against the result.

## December 2026 rebuild: what changed

- **Results with no Claude credits.** `espn_results.py` runs inside the GitHub
  job (every 2 hours) and takes finished matches from ESPN's free feed into
  `manual_results.csv`; the official feed replaces corners, goals and cards a
  day or two later. The Mac's nightly Claude task is switched off and nothing
  needs approving: the job commits and publishes by itself.
- **Market rules (user-confirmed), one place:** `MARKETS` / `offered()` in
  `tracker/evaluate.py`. League 2: no corner handicaps, no corner unders, no
  team corners. Championship and League 1: Sky Bet sets its own whole-number
  corner handicap (usually around 3 or 4), so the board never suggests a line;
  each match shows the chance at lines 1-5 (win / tie / lose) instead. Cards:
  Championship only. Acca legs never use handicaps.
- **Today's bets** at the top of the Gameweek page: the next matchday's bets
  (team N+ corners, most corners, totals) with the model's chance and the
  minimum odds worth taking, plus a 4-leg acca when four legs reach 85%.
- Sky Bet prices are no longer collected (Oddschecker blocks scripts).
  Sections below about the nightly task and price checks are history.

## Run it

- **On the Mac:** double-click `Update Dashboard.command`. It opens `docs/index.html`.
- **In the cloud:** push this folder to a GitHub repo and turn on Pages
  (Settings → Pages → Deploy from branch → `main` / `docs`). The workflow in
  `.github/workflows/update.yml` then republishes the dashboard, with no
  terminal involved. Pushing `manual_results.csv`, `referees.csv`,
  `last_sync.txt`, `run.py` or anything in `tracker/` starts a run straight
  away, so the Mac's nightly sync (below) is what refreshes the board at about
  22:35. GitHub's own timer runs it every three hours as a backstop, but it
  starts scheduled runs when it has capacity: here they have started 4-8 hours
  late or not at all. The "Updated" time on the page is when the build
  actually ran.

No packages to install. Python 3.9+ standard library only.

## Nightly collection (Claude scheduled task)

A scheduled task in the Claude desktop app, **EFL board: collect results,
cards and referees**, runs every evening at 22:30 while the app is open (if
the app is closed then, it runs the next time the app opens):

1. `python3 collect_todo.py` lists EFL matches from the last 4 days that the
   board has no result for, and the board's calls that need a Sky Bet price.
   If both lists are empty, the task stops without opening a website.
2. Two Haiku subagents run at once, each in its own browser tab:
   - one runs `flashscore_stats.js` on flashscore.co.uk. It reads every
     match's Summary and Stats pages in hidden frames (goals, corners, yellow
     and red cards, fouls, possession, crosses, referee) and the task saves
     the result as `flashscore_pending.json` (local only, not uploaded);
   - one runs `skybet_prices.js` on oddschecker and saves `skybet_prices.json`.
3. `python3 espn_check.py` checks that `flashscore_pending.json` is an exact
   copy (it carries a checksum), sanity-checks every row, and compares goals,
   corners and fouls with ESPN's public match feed. Matches where they
   disagree go to a Sonnet subagent, which reads the Flashscore page itself;
   a row is kept only if Sonnet's reading matches the script's.
   `python3 espn_check.py --write` then appends the agreed and confirmed rows
   to `manual_results.csv`. Nothing is typed into the CSV by hand.
4. `./sync_to_github.sh` uploads the files, plus `last_sync.txt` (when it
   ran), so there's always something to push, even on nights with no new data.
   The push starts the cloud update, and the online board refreshes about two
   minutes later.

A run that stops to ask for approval, or gets stuck, blocks the next night's
until it finishes or is stopped (one sat at a BBC Sport page for 25 hours).
Open the task in the Scheduled list and approve it ("always allow", so it
doesn't ask again) or stop it. The board shows "Nightly Flashscore check:
nothing since ..." in its header once two days pass without a sync.

The official results feed replaces the Flashscore corners, goals and cards
when it publishes them, usually a day or two later. Possession, crosses and
referees are kept.

Cards are counted the way football-data counts them: a second yellow is one
yellow and one red, and cards shown to players not on the pitch don't count.
Checked on 26 matches from 7 and 14 November 2026, the script matched
football-data on every goal, corner and foul. ESPN agreed on all 26 too. (On
the 7 November Championship round, football-data's own card columns disagree
with both Flashscore and ESPN.)

Referees aren't browsed for: `tracker/efl.py` reads the EFL's appointment
articles and football-data's fixtures file has the rest.

To run it by hand: "Run now" on the task in the Claude app's Scheduled list,
or double-click `Send Flashscore Results.command` after editing the CSVs
yourself.

## Referee appointments and called-off matches

The EFL announces each round's officials in a news article ("Referee
appointments: 3-6 October", one to five days before). Every run reads the
articles linked from efl.com/news (`tracker/efl.py`) and saves them to
`efl_referees.csv`, so the cards predictions use the appointed referee as soon
as it's out, and a blocked download falls back on the saved copy.
football-data's fixtures file, the day before, still wins if it differs.

The article is also the earliest sign of a postponement: the fixture list keeps
a called-off match on its old date until it's rearranged, but the appointments
list only the matches going ahead (on 26 Sep, exactly the 14 of 24 that were
played). So a fixture on a date and division the article covers, but not in
it, is taken as called off: it isn't predicted or counted, and the gameweek
lists it under "fixtures called off". It gets a fresh prediction once
rearranged. If the article names a club the board doesn't recognise, that day
and division are left alone and the page says which name to add to
`tracker/teams.py`.

## Sky Bet price check

Calls are made from the statistics alone, and only in markets Sky Bet offers for
the division (`SKYBET` in `tracker/evaluate.py`: cards in the Championship only,
no corner unders or home/away corners in League 2). On any night with calls in
the next three days, the nightly task runs `skybet_prices.js` in the browser on
oddschecker (which refuses anything but a browser) and saves Sky Bet's price for
each call to `skybet_prices.json`. The cloud puts each price on its call, keeps
the latest before kick-off and freezes it then, and the page shows whether the
model's chance beats the price ("value") or not ("short"). The track record adds
what £1 on each priced call would have made. "Both 4+ corners" has no single
price: it's a bet builder of both sides' corners.

## Model changes, October 2026

Tested with `backtest.py`: chosen on 2018-19 and 2021-24, checked on 2024-26.

- **Game state** (`state_k` -0.15, `tracker/model.py`): the side expected to
  score more takes even more of the corners than its corner ratings say. On
  2024-26, corner dominance calls went from 529 to 806 at 73.6% landed (74.9%
  before), and every corner score improved. Kept.
- **Championship cards bar** 62% (was 60%): card calls are Championship-only now,
  and at 60% they landed 60.5% on 2024-26 when the model said 64%. Kept.
- **Manager changes** (`tracker/managers.py`, `managers.csv` from Wikipedia):
  counting a club's matches before a recent manager change for less gave a tiny
  gain on 2018-24 that didn't hold on 2024-26, for corners or cards. Left off
  (`mgr_weight` 1.0); the data is kept so it can be retested.

## Changes, November 2026: bet on price, not just confidence

Live calls from 28 Aug to 27 Nov landed 62.5% against the 64.9% the model gave
them: close. But Sky Bet's prices averaged about 1.45, which needs 69% to break
even, so £1 on each of the 87 priced calls lost 14.5%. Accumulators multiply that
loss with every leg (about -9% a single, -24% a treble, -42% a 6-fold).

- **Bet slip** (replaces "Recommended accumulator"): only calls whose price
  beats the model's chance less 2.5 points (`BET_SHADE` in
  `tracker/evaluate.py`), one per match, best edge first. Singles are the main
  bet, then a double, and a small-stake acca. Calls without a
  price are never on the slip.
- **Corner dominance bar** 70% (was 65%): fewer calls, landing 76% on 2024-26.
- **Expected corner totals** pulled 20% towards the league mean (`total_shrink`
  0.8, `tracker/model.py`): a small, consistent gain on both the tuning and
  test seasons.

## Bet checker

A section on the board, under the accas, that checks a slip you are about to
back. It only knows matches in the next two gameweeks (`run.py` writes their
line table and joint corner distribution into `docs/data.json`; about 160 KB).

- **Paste or build.** Paste a slip ("Wrexham +1.5 corners 4/9", "Over 10.5
  corners 5/6", "Wrexham 5+ corners", "Both teams 4+ corners", "Corners
  Handicap Wrexham -1.5", "Most Corners: Birmingham", "Match: X v Y") and
  press Read slip, or fill the leg rows by hand. Odds can be `4/6`, `evs` or
  `1.67`. Lines the parser can't read are listed; fix them in the rows.
- **What it says per leg.** Model chance (priced from the joint home/away
  corner distribution, `tracker/checker.py`), fair odds, your odds' implied
  chance, the edge (chance x odds - 1) and a verdict: price too short, below
  the banker level (with the next safer line that clears it), very safe, long
  shot, or backing the lower-corner side. Legs on the same match are priced
  together. The summary gives the combined chance, odds and expected return,
  and a suggested slip. No verdict is given for matches that aren't coming up.
- **Ask Claude (optional).** Paste an Anthropic API key to have Claude read a
  slip the parser couldn't, or comment on the results. The key is kept in this
  browser only (localStorage) and sent only to api.anthropic.com; use Forget
  key to remove it, and set a monthly spend limit in the Anthropic Console.
  Claude is given only the page's own numbers and is told not to invent any.
  Cost is roughly 1-2p per slip on Sonnet or Haiku, more on Opus. The checker
  works fully without a key.

## Banker, Medium and Long shot accas

Three separate accumulators for each gameweek, all corner markets, pre-match, across all three leagues, one leg
per match (`tracker/accas.py`; the cards at the top of the Gameweek page, with
their running record).

- **Banker acca: lands most weeks, small price.** Not the board's calls: very
  safe corner legs read from the model's joint home/away corner distribution.
  "Fav" is the side with the higher expected corners. Each match gets its best
  leg that clears its own bar, frozen with the prediction (the `bank` column of
  `data/predictions.csv`). Legs above 93% are dropped (the price is worthless).
  The acca is the four strongest, one per match; the top three are shown as a
  3-leg alternative.

  | Leg | Bar | 2024-25 | 2025-26 |
  |---|---|---|---|
  | Fav +1.5 corner handicap | 88.6% | 97% | 92% |
  | Fav +2.5 handicap | 84.7% | 89% | 87% |
  | Fav +0.5 handicap | 83.6% | 90% | 87% |
  | Fav 4+ corners | 86.0% | 93% | 92% |
  | Away team 3+ corners | 83.7% | 85% | 87% |
  | Total under 13.5 | 86.3% | 91% | 90% |
  | Total under 12.5 | 85.7% | 95% | 91% |
  | Total over 7.5 | 82.0% | 84% | 94% |

  Bars chosen on 2018-19 and 2021-24, legs checked on the two seasons after
  (walk-forward, no peeking), all at least 85%, so the bars didn't need
  changing. Never used: plain dominance, both teams 3+/4+, over 8.5, underdog
  handicaps. Backtested, the 4-leg acca landed in 76% of gameweeks in 2024-25
  and 64% in 2025-26 (legs 93% and 90%); the 3-leg 91% and 72%. Sky Bet's price
  for four such legs is short (the model's fair price is about 1.4), so the page
  shows the fair price: only worth backing if the real price is longer.
- **Medium acca: the Banker made longer.** The same safest-leg pool and
  ranking as the Banker, taken seven deep (`MEDIUM_LEGS`), one leg per match.
  Its first four legs are the Banker's. Built only when seven matches have a
  Banker leg. Back-tested at 6, 7 and 8 legs (2017-18 to 2025-26): 6 legs landed
  51-67% at a fair price of about 1.8-1.9, 7 legs 38-63% at about 2.0-2.2, 8
  legs 36-57% at about 2.2-2.5. Seven kept: it lands clearly less often than
  the Banker (51% against 66% overall) and clearly more than the Long shot
  (33%), with a bigger price at each step.
- **Long shot: a 12-fold from the calls, thresholds lowered.** Each match's
  strongest board corner call (Corner dominance, Corners total, Both 4+
  corners) is stepped down line by line to a safer one of the same kind
  (`step_down`, using `checker.safer`: home most corners to home +0.5 to +1.5,
  over 10.5 to over 9.5 to over 8.5, under 10.5 to under 11.5, both 4+ to both
  3+) until the model gives that line at least `LONG_STEP` = 90%. The acca is
  the 12 (`LONG_LEGS`) most likely, one per match; legs can sit on the same
  matches as the Banker's. If fewer than 12 matches have a call, the rest are
  topped up from the other matches' leanings (the side expected to win more
  corners, or the total over/under the league's main line, whichever the model
  rates higher), stepped down the same way. Every leg is stepped to 90% where
  the lines allow; where they run out (under 14.5, +3.5) a leg still counts
  from `LONG_FLOOR` = 85%. Past 12, any further match whose leg is at least
  `LONG_EXTRA` = 93% joins too (up to `LONG_MAX` = 20 legs). With fewer than 12 matches that qualify there is no
  Long shot. Replayed 2017-26 it was built in about 4 gameweeks in 5 and
  landed in 32% of them, typical fair price about 3.0. Calls are the ones
  frozen with each prediction (`calls` column of `data/predictions.csv`); for a
  replay, `evaluate.corner_calls` works them out again from `eh`, `ea`.

  `LONG_STEP` was chosen by back-test as the highest of 0.85, 0.88, 0.90 (0.92
  and above are built in too few gameweeks) that keeps the ladder in every
  season: Long shot landing below the Medium's, at a bigger price. Walk-forward
  replay (calls and corner lines recomputed, line = the league's season average
  so far). Built / landed % / typical fair odds:

  | Season | Banker | Medium (7) | Long shot, 0.90 | Long, 0.88 | Long, 0.85 |
  |---|---|---|---|---|---|
  | 2017-18 | 58 / 67% / 1.5 | 52 / 38% / 2.2 | 36 / 33% / 2.9 | 46 / 26% / 3.3 | 53 / 17% / 4.5 |
  | 2018-19 | 54 / 63% / 1.5 | 51 / 55% / 2.1 | 31 / 26% / 2.8 | 46 / 17% / 3.3 | 50 / 14% / 4.5 |
  | 2021-22 | 63 / 70% / 1.5 | 60 / 52% / 2.1 | 40 / 40% / 2.7 | 50 / 28% / 3.3 | 54 / 24% / 4.5 |
  | 2022-23 | 58 / 71% / 1.4 | 57 / 53% / 2.0 | 44 / 34% / 2.8 | 49 / 31% / 3.2 | 55 / 18% / 4.6 |
  | 2023-24 | 60 / 53% / 1.5 | 55 / 49% / 2.0 | 40 / 30% / 2.8 | 47 / 21% / 3.3 | 53 / 26% / 4.6 |
  | 2024-25 | 58 / 78% / 1.4 | 54 / 63% / 2.0 | 44 / 39% / 2.8 | 48 / 40% / 3.3 | 54 / 18% / 4.7 |
  | 2025-26 | 59 / 63% / 1.4 | 58 / 50% / 2.0 | 46 / 30% / 2.7 | 50 / 28% / 3.2 | 56 / 14% / 4.6 |
  | All | 410 / 66% | 387 / 51% | 281 / 33% | 336 / 27% | 375 / 19% |

  Banker and Medium are not tuned; the Long shot's step was the only choice.
- **Fair prices only.** Neither the Medium nor the Long shot has a Sky Bet price
  on the page: the legs include lines the nightly price check doesn't collect.
  Their legs can be loaded into the Bet checker (the "Check in bet checker"
  button on each card) to compare with the real price.
- **Record.** Legs and accas are marked against the result like any call. Legs
  can change until a gameweek's last kick-off, so only finished gameweeks
  count. The Medium's legs come from the Banker legs frozen in the predictions
  log (`bank`) and the Long shot's from the calls frozen there (and expected
  corners `eh`, `ea` for the top-up), so the record to date is rebuilt for
  every earlier gameweek this season in the same way as the live accas
  (nothing extra is stored). Replayed from the log on 29 Nov 2026: banker 64 of
  72 legs, 12 of 18 gameweeks; medium 99 of 112 legs, 6 of 16; long shot 104 of
  120 legs, 2 of 10. Changing a pool, step or leg count changes that record
  retroactively.

## Goal-difference form (tested, off)

`gd_k` in `tracker/model.py`: each club's recency-weighted goal difference per
match (half-life 90 days, shrunk by 8 matches) shifts the corner split by
`gd_k` log-odds per goal of difference between the sides, keeping the total.
It was the only new signal that held on both test seasons. Through the real
model, walk-forward, with `gd_k` 0.146:

| | LL team, 2024-25 | LL team, 2025-26 | 70%+ dominance calls |
|---|---|---|---|
| off | 2.3101 | 2.3390 | 431, 76.6% landed |
| on | 2.3078 | 2.3372 | 553, 75.9% landed |

Team-corner log loss improves in both seasons, but the hit rate of the 70%+
dominance calls falls in both (77.6% to 77.4%, 75.5% to 74.3%) while the number
of calls rises 28%. The rule was to keep it only if that hit rate didn't fall,
so it is **off** (`gd_k` 0.0). Set 0.146 to turn it on; the code and tests are in.

## The weekly self-review

After each gameweek is marked, the model checks itself (`tracker/review.py`)
and shows the result at the top of the Track record page:

- every market: how often it happened against the chance the model gave, and
  whether its confident predictions were too confident or too timid
- expected corners, cards and goals against what happened, per division
- calls: landing at the rate the model gave them, or not

Nothing is flagged unless it's beyond chance over at least 100 predictions:
one gameweek is far too few matches to judge anything.

It may make two cautious corrections to **future** predictions (frozen ones
are never touched): raising or lowering a division's expected corners, cards
or goals (at most 10%, after 150+ matches), or making predictions bolder or
more cautious (after 300+). Both need the older and newer halves of the
evidence to agree, are rolled back automatically if the next 100 matches go
worse, and are listed on the page while in force. The tests in `tests/` check
this behaviour, and the cloud won't publish if they fail.

Bigger changes wait for a check-in between us, every seven weeks or when the
review flags something. `python3 self_review.py` prints the latest review;
`python3 self_review.py --checked-in` records a check-in.

## Files

| File | What it is |
|---|---|
| `data/matches.csv` | Every result this season: gameweek, corners, goals, xG, shots, cards, fouls, referee |
| `data/predictions.csv` | Every prediction and its calls, frozen at kick-off, with the result once known (`v3` = this model, `v2` = the old spreadsheet's) |
| `manual_results.csv` | Flashscore numbers for matches the feed hasn't published yet (filled nightly by the scheduled task) |
| `referees.csv` | Referee appointments for upcoming matches (filled nightly by the scheduled task) |
| `schedule_2627.csv` | The season's fixture list, saved on every good download; used when fixturedownload.com refuses the cloud |
| `skybet_prices.json` | Sky Bet's latest prices for the upcoming calls (nightly task, `skybet_prices.js`) |
| `managers.csv` | Manager changes since 2017-18, from Wikipedia (`tracker/managers.py`); used by `backtest.py` |
| `last_sync.txt` | When the Mac last synced (written by `sync_to_github.sh`); pushing it rebuilds the board |
| `efl_referees.csv` | The EFL's referee appointments, read from its news articles and saved (`tracker/efl.py`) |
| `docs/index.html` | The dashboard: Gameweek, Track record, Teams and Referees views, every section a dropdown |
| `backtest.py` | Replays every season since 2018-19: `python3 backtest.py` (corners and goals), `cards`, or `tune` / `cards-tune` to re-tune |
| `data/self_review.json` | The self-review's state: corrections in force, their history, a snapshot per reviewed gameweek |
| `tracker/` | The code: `accas.py` banker, medium and long shot accas, `rounds.py` gameweeks, `model.py` corners and goals, `cards.py` cards and referees, `markets.py` probabilities, `evaluate.py` calls and marking, `flags.py` warnings |

The old spreadsheet version is in `old version/`, untouched.

## Tuning

Model weights are in `PARAMS` at the top of `tracker/model.py`, and call
thresholds are in `CALL` in `tracker/evaluate.py`. After changing a weight,
run `python3 backtest.py 2526` and keep the change only if the Brier and
LL columns go down.
