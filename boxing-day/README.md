# Boxing Day

A yearly prediction pool built around the Premier League's Boxing Day fixtures. Every player predicts match scores plus a set of stat-based bets, and picks an 11-player fantasy squad (drawn only from clubs actually playing that day) whose combined FPL points becomes its own bet category. Everything - app, data, and submissions - lives in the `boxing-day/` folder of the [`fpl-draft-stats`](https://github.com/Scorelax/fpl-draft-stats) repo, no external services. The site runs itself year to year with no manual upkeep: one job opens each cycle, one closes it (see "The yearly cycle" below).

**Live site:** https://scorelax.github.io/fpl-draft-stats/boxing-day/ (see Status below)

## Structure

```
index.html      Rules / Overview / Edit form (this year) + History: All-time + one tab per past season
data/
  matches.csv             every season's Boxing Day fixtures, accumulating - never cleared
  eligible-players.csv     every season's eligible-player pool, accumulating - same
  categories.csv           the bet categories, their point values, and how each is answered (static)
  submissions.csv          everyone's answers ever, one row per answer, accumulating
  results.csv              the actual correct answers, one row per category per season - filled in
                            live by fetch_match_results.py (all but var_omgjoringer, which is manual)
  player-points.csv        actual FPL points each eligible player earned, per season - only needed
                            to score fpl_score; also filled in live by fetch_match_results.py
  live.json                written by fetch_match_results.py: each match's status/clock, how many
                            have finished, and when results were last updated - the site's live banner
  current-season.txt       empty, or the one season currently open for submissions - see below
scripts/
  fetch_boxing_day.py           the Dec-25 job - see below
  process_submission.py         validates + records a submission from the site's form - see below
  fetch_match_results.py        fills in results/player points live, every 10 min on the day - see below
  close_season.sh               what the Pi's cron runs Dec 27-31: archive_season.py, then commit + push
  fetch_fixtures.sh             what the Pi's cron runs on Dec 25 + Dec 26 morning: fetch_boxing_day.py, then commit + push
  live_results.sh               what the Pi's cron runs on the day: fetch_match_results.py, then commit + push
  archive_season.py             the closing job - see below
../.github/   (the repo root's - GitHub only reads these from there)
  workflows/
    boxing-day-fetch-boxing-day.yml       manual fallback for the Pi's fixtures + players runs
    submissions.yml                       records a submission from the form (shared with Table Predictions)
    boxing-day-live-results.yml           manual fallback for the Pi's live run on Dec 26
    boxing-day-archive-season.yml         manual fallback for the Pi's closing run, Dec 27-31
```

## The yearly cycle

Every data file that matters long-term (`matches.csv`, `eligible-players.csv`, `submissions.csv`, `results.csv`, `player-points.csv`) accumulates forever, keyed by a `season` column like `2026/27` - nothing is ever deleted. The only thing that resets each year is **`data/current-season.txt`**, a single line naming whichever season is currently open for submissions (or empty, between cycles):

1. **Dec 25, 06:00 UTC - `fetch_boxing_day.py`** fetches the year's confirmed fixtures/eligible players - **the Premier League matches played on December 26th, and only those** (`ROUND_DATE` in the script; in 2026: 7 matches on Saturday the 26th - the 3 on Sunday the 27th are not part of it). Nothing picks another day automatically - see "Changing the date" below - writes them into the accumulating CSVs (replacing only that season's own rows, so prior seasons are untouched), regenerates the submission form, and sets `current-season.txt` to the new season string.
2. Boxing Day happens. Rules/Overview/Edit form all filter to whatever's in `current-season.txt`, so they naturally show only this year's stuff. **Every 10 minutes from 11:07 UTC on Dec 26 - `fetch_match_results.py`** (see "Live results" below) recomputes every result from the live APIs, so Overview's standings update during the matches. The first run after the last match has finished makes the result final (see "Live results"), and the winner is named then, the same evening.
3. **09:00 UTC the morning after - `archive_season.py`** (scheduled Dec 27-31, but it does nothing until `live.json` says every match of the season has finished) clears `current-season.txt` back to empty. That's its *entire* job - it doesn't touch any other file. But since Rules/Overview/Edit form all derive their "this year" view from that one file, clearing it is enough to instantly reset all three to their pristine pre-season states (the exact same "not open yet" messages shown before step 1 ever ran) - ready for next year, with zero risk of the historical data underneath ever being touched.
4. The season that just closed automatically gets its own **History** tab, because "past seasons" is computed as *every season present in the data other than whatever's in `current-season.txt`* - there's no separate archiving step that copies data anywhere.

Both jobs are also runnable manually from the Actions tab (`workflow_dispatch`), and `fetch_boxing_day.py` takes an optional `year` override for testing against a year other than "now".

## The site

Two independent tab groups:

- **Rules / Overview / Edit form** - always about whichever season is in `current-season.txt`. Overview shows every submission next to its earned points, live, updating as `results.csv`/`player-points.csv` fill in - not a separate "leaderboard", the same view serves both purposes. Edit form has the submit/edit links and the eligible-players lookup.
- **History: All-time + one tab per past season** - browses everything *not* currently open. Each season tab reuses the exact same scoring/rendering as Overview, just pointed at that season instead of the current one. All-time sums total points across every season that has recorded results.

## How a submission actually works

The form is built into the site's **Edit form** tab. It's shared with Table Predictions; the full picture and the one-time setup are in [`apps-script/README.md`](../apps-script/README.md).

1. **`scripts/fetch_boxing_day.py`** (Dec 25, see above) fetches the year's real fixtures and eligible players. The page builds the form from those: a score per match, an input per category (number, team or match dropdown), and a player popup with search and club and position filters, used both for the two player bets and for the squad, where it checks the squad rules as you pick (1 GK, 3-5 DEF, 3-5 MID, 1-3 FWD, max 3 per club, 11 in total).
2. A player **signs in with Google**. The first time, they pick their name from the list (everyone who has played before) or choose *New player…*; the account is linked to that name on their first submission, and after that the name fills in by itself (see [`apps-script/README.md`](../apps-script/README.md)). Knowing the name fills in whatever they already submitted, so editing means changing just what they want to. The page checks everything before sending and lists anything still missing.
3. The page posts the answers to the **Google Apps Script receiver** (`apps-script/Code.gs`). It verifies the Google sign-in, checks the account may use that name, and fires a `boxing-day-submission` `repository_dispatch` event with `{player, submitted_at, answers}`, where `submitted_at` is set by the receiver, not the browser.
4. **`.github/workflows/submissions.yml`** runs **`scripts/process_submission.py`**, which:
   - Refuses anything if `current-season.txt` is empty, or if `submitted_at` is after the **13:30 Norwegian time (12:30 UTC), Dec 26** deadline.
   - Validates everything again against the real data files: every match has an `H-A` score, every category answer exists (a real team, match or eligible player of the right position), and the squad follows the rules. It never trusts the page.
   - **Valid:** replaces that player's rows for the season in `data/submissions.csv` and commits. If the push loses a race against another commit, it resets to the latest `main` and applies the submission again.
   - **Invalid:** records nothing and fails the run. GitHub emails the repo owner, and the log lists every problem.
5. The page reloads at once and shows the submission straight away: the browser keeps the new rows (localStorage, `submit-client.js`) and lays them over `data/submissions.csv` until GitHub has published them, usually within 1-2 minutes; then the copy is dropped. If they still aren't published after 10 minutes (GitHub rejected them), the copy is dropped and the page asks the player to submit again. Other visitors see the submission once GitHub has published it.

The Overview tab shows each player's FPL squad on a pitch, one shirt per player in their club's colours (`KITS` in `index.html`; a club missing there gets a plain shirt, so add it when a new club comes up). The shirts carry FPL's short names (`web_name` in `data/eligible-players.csv`) and, once known, each player's points.

In the form the same pitch shows the open places: tap one to add a player for that position, or tap a player to swap them. The picker sorts by FPL points so far this season (`season_points` in `data/eligible-players.csv`, written by the Dec 25 fetch and refreshed at 09:05 UTC (10:05 Norwegian time) on Dec 26 with `PLAYERS_ONLY=1`, which rewrites only this season's `eligible-players.csv`, for the clubs already in `matches.csv`). Above the pitch the form lists the day's matches, and the picker and the pitch show each player's opponent, (H)ome or (A)way, coloured by FPL's fixture difficulty (`home_difficulty`/`away_difficulty` in `data/matches.csv`, from FPL's `/api/fixtures/` in the Dec 25 fetch; left blank if that call fails). Injured, doubtful, suspended and departed players are marked in the picker and on the pitch, from FPL's `status`, `chance` and `news` (same fetch).

### `data/categories.csv`
The things players predict each year, with a `type` telling the form and the scoring how that category is answered, a `points` value (see Scoring), and `last_season`: blank for active categories, or the last season a retired category was played. `var_omgjoringer` was retired after 2025/26, since there's no data source for it. It still counts in the seasons it was played.

| type | meaning |
|---|---|
| `match_score` | Not one category — one exact-score guess per match in `matches.csv`, scored separately (see Scoring) |
| `number` | Guess a single total (e.g. total yellow cards across all matches) |
| `team_pick` | Pick one club from the pool of clubs playing that day (dropdown) |
| `match_pick` | Pick one of the day's matches (dropdown) |
| `player_pick` | Pick one player from the pool of eligible players (free text, `Full Name (CLUB)`) |
| `fpl_squad` | The one-time fantasy squad bet — see below |

The site (and every generated form field) shows `label_en`; `label_no` is kept in the file purely as a reference to the group's original Norwegian wording it was translated from. A `position_filter` column (e.g. `GKP` on the keeper-saves category) restricts which eligible players are valid for that one category.

## Scoring

- **Match predictions (`kamper`)**: per match, **3 points** for the exact score, **1 point** for correctly picking the result (W/L/D) without the exact score, **0** otherwise.
- **Every other category**: worth its fixed `points` value from `categories.csv` if the submitted answer exactly matches `results.csv`'s recorded answer for that category, **0** otherwise. Ties are common and fine - e.g. if two players both correctly picked the team with most yellow cards, both get the full points; it's not "closest wins."
- **`fpl_score`** is the one exception - there's no single "correct answer" to compare against. Instead, each submitter's squad total is computed by summing `player-points.csv` for their 11 picked players, and whichever total is highest wins the category's points (ties split it - everyone tied for the top total gets the full points).
- **`hoyeste_ballbesittelse`** (highest possession %) is answered as a whole number - **round down** when recording the actual result (66.9% counts as 66), same as everyone answers it.

Computed entirely client-side (`index.html`'s `computeSeasonScoring()`, shared by Overview and every History tab) from `submissions.csv` + `results.csv` + `player-points.csv` - verified by running the actual logic in Node against hand-checked test scenarios, including a two-player single-season case (mixed exact/result-only/wrong predictions, mixed category hits/misses, two squads with different totals) and a two-season case (one fully scored/archived, one in-progress with no results yet) confirming per-season filtering, the "–"/pending display for unscored categories, and All-time's cross-season summing all come out right.

## The FPL squad bet ("FPL score")

Each player also drafts a one-time, one-day fantasy XI. The category's score is the combined FPL points those 11 players earn from their Boxing Day matches. Squad rules:

- **11 players total**
- **1 goalkeeper**
- **3–5 defenders**
- **3–5 midfielders**
- **1–3 forwards**
- **Max 3 players from any single real-world club**
- Only players whose club is playing on Boxing Day are eligible (drawn from `data/matches.csv` for that year — this changes every year since not all 20 PL clubs play on Boxing Day)

## `data/submissions.csv` schema

One row per **answer**, not per submission — a "long" format so adding a category later never requires a schema migration:

| column | meaning |
|---|---|
| `season` | e.g. `2026/27` |
| `player_name` | as typed in the "Your name" field |
| `submitted_at` | ISO timestamp of this recording (updates on every valid edit) |
| `category_id` | matches `categories.csv`'s `id` |
| `ref_id` | the match a `kamper` score belongs to (blank for every other category) |
| `answer` | the guess itself: `"2-1"` for a score, a plain number, a team/club name, a `match_id`, an `element_id` — or, for `fpl_score`, all 11 selected `element_id`s joined with `;` |
| `issue_number` | where the row came from: `web` (the site's form), `manual` (historical import), or an issue number (the old GitHub-issue form, used before December 2026). A new submission replaces the same player's earlier rows for that season. |
| `override_points` | blank for every real/normal submission; if set, `computeSeasonScoring` uses this number directly as the row's points instead of comparing `answer` against `results.csv` |

`override_points` exists for one reason: some past seasons scored certain categories with rules the current site can't reproduce (partial credit for a close guess, or crediting multiple tied answers) - `2022/23`'s handicap categories are the only current example. It lets a historical import record the *actual* points a category earned that year even when there's no single "correct answer" a normal category comparison could reconstruct. Live/current-season submissions never set it - the form and `process_submission.py` don't have a field for it, so it's only ever populated by hand during a historical import.

`fpl_score`'s `answer` also accepts a **single bare number** instead of 11 `element_id`s - the season's total is used directly rather than summed from `player-points.csv`. This is for importing historical data where only a squad's final total was recorded, not its individual players (e.g. `2025/26`, imported from a spreadsheet that only tracked totals) - going forward, real submissions always carry the full 11-player breakdown, since that's what the form actually collects.

## `data/results.csv` and `data/player-points.csv` schemas

`results.csv`: `season, category_id, ref_id, answer` - one row per match (`category_id=kamper`, `ref_id=<match_id>`, `answer="H-A"`) plus one row per other category except `fpl_score` (`ref_id` blank), in the exact same `answer` format submissions use (a team/club name, a `match_id`, an `element_id`) so they compare equal. Currently filled in **by hand** after Boxing Day - no automated pipeline yet (see Status).

`player-points.csv`: `season, element_id, points, saves` - one row per eligible player with the FPL points they actually earned that day. Only needed for `fpl_score`; also currently manual.

## `data/matches.csv` and `data/eligible-players.csv`

Both accumulate across seasons (one block per `season`, replaced wholesale on each `fetch_boxing_day.py` run, other seasons left untouched). `match_id` is the fixture's ID in `footballapi.pulselive.com` (see "Live match data" below), so a later script could pull that specific match's live result/stats directly. Season strings follow the football-season convention: Boxing Day in calendar year `Y` belongs to season `Y/Y+1` (e.g. Boxing Day 2026 → `"2026/27"`), matching the sibling `fpl-draft-stats` project's convention.

Run by hand:
```bash
BOXING_DAY_YEAR=2026 python scripts/fetch_boxing_day.py
BOXING_DAY_YEAR=2026 python scripts/fetch_match_results.py   # once that season's matches have all finished
python scripts/archive_season.py   # only once you actually want to close the cycle
```
(`BOXING_DAY_YEAR` defaults to the current year if unset — only useful for testing against a year other than "now".)

Cross-referencing the two APIs' clubs (fixtures vs. FPL's player list) is done by matching their 3-letter abbreviations (`ARS`, `BHA`, etc.) — confirmed these line up exactly between the two systems, since they don't share numeric team IDs.

## Status

This repo is scaffolding, set up ahead of the 2026-12-26 event while the plan is fresh. Built and verified end-to-end: fixture/eligible-player fetching with correct multi-season accumulation (tested by fetching two different years back to back and confirming both coexist and re-fetching one is idempotent), the generated submission form (correctly scoped to only the current season once multiple seasons' data exists), the parse-validate-record pipeline (tested against real player data with both a passing and a rule-breaking squad, plus the fix-and-resubmit loop), deadline enforcement, the Dec-25/Dec-27 open/close cycle, and the full site including Overview's merged live-scoring and the All-time/History tabs (verified in Node against hand-checked single- and multi-season scenarios).

Not built yet:

1. **`var_omgjoringer`** has no automatable source (see "Live match data") - fill it into `results.csv` by hand after the day. Everything else is automated; see "Live results".
2. **Historical data for seasons before `2022/23`** - the group's Google Sheet doesn't track anything earlier than that.

### `2025/26` import

Imported from the group's spreadsheet as the first real test of the whole system end-to-end - matches, all 4 players' full submissions, and every result that could be either read straight from that sheet or cross-checked against the real Premier League match data. All 4 players' final totals (Kriss 12, Seb 11, Simon 16, Morten 10) were recomputed by the site's actual scoring code from scratch and matched the spreadsheet exactly, which is strong end-to-end confirmation the whole pipeline - import, scoring, ranking, Overview/History rendering - is correct.

Left unrecorded in `results.csv` (nobody's spreadsheet answer was correct, so there's no way to reverse-engineer the true value from points alone, and the relevant match/gameweek stats aren't available from the free data sources used elsewhere in this project): `spiller_mest_fpl`, `keeper_flest_saves`, `var_omgjoringer`. Confirmed this doesn't matter for standings - all three are worth 0 points to everyone regardless (nobody guessed right), so leaving them unrecorded changes nothing about anyone's total; recording them is only useful for its own sake, not required for correct scoring.

`straffer` was later filled in by `scripts/fetch_match_results.py` once the pulselive events feed's penalty handling was confirmed (see "Live match data") - the real answer is `0` (no penalties across all 7 fixtures), which, same as the above, doesn't change anyone's total either (nobody guessed 0).

`hoyeste_ballbesittelse` turned out to be a `number` category (guess the actual highest single-team possession %, as a whole number - **round down**, so 66.9% counts as 66), not `team_pick` as originally defined - fixed in `categories.csv`. The real answer (Liverpool, 66.6% → 66) is now recorded; nobody guessed it, so this didn't change anyone's total either, but it's a real recorded result rather than a pending one.

### `2024/25` import

Imported the same way from the group's spreadsheet - 8 matches, 6 players (Kriss, Seb, Simon, Morten, Chat GPT, Leo), and every kamper/`straffer`/`lag_flest_gule`/`keeper_flest_saves` result needed to reproduce the spreadsheet's points exactly. The 8 exact match scores were cross-checked against real match reports (not just derived from points), which caught one transcription slip in the sheet parse (a swapped prediction) before it shipped. All 6 players' final totals (Kriss 6, Seb 3, Simon 9, Morten 12, Chat GPT 4, Leo 8) were recomputed from scratch by the site's scoring code and matched exactly.

Same as `2025/26`: `gule_kort`, `rode_kort`, `lag_flest_scoringer`, `kamp_flest_kort`, `kamp_flest_scoringer`, `clean_sheets`, `totalt_mal`, `spiller_mest_fpl`, `kamp_flest_skudd`, `kamp_flest_pasninger`, `hoyeste_ballbesittelse`, and `var_omgjoringer` are left unrecorded - nobody's guess was correct for any of them, so they're worth 0 to everyone regardless of the true value. Match IDs for this season are synthetic (`2024_<HOMEABBR>_<AWAYABBR>`) rather than real pulselive fixture IDs, since they only need to be stable join keys within this dataset.

### `2023/24` import

5 matches, 5 players (Kriss, Seb, Simon, Morten, Henrik). All 5 exact match scores cross-checked against real match reports. All 5 final totals (Kriss 10, Seb 5, Simon 12, Morten 6, Henrik 13) recomputed from scratch and matched exactly. Recorded results: `kamper` (all 5), `straffer`, `rode_kort`, `clean_sheets`, `kamp_flest_scoringer`, `keeper_flest_saves`, `kamp_flest_skudd`, `kamp_flest_pasninger`, `hoyeste_ballbesittelse`, `var_omgjoringer` - everything that scored non-zero for at least one player. `gule_kort`, `lag_flest_gule`, `kamp_flest_kort`, `lag_flest_scoringer`, `totalt_mal`, and `spiller_mest_fpl` are left unrecorded (nobody scored on them). One case of two players giving the same answer with different capitalization (`Trafford`/`trafford` for `keeper_flest_saves`) was normalized to one spelling in `submissions.csv` so the case-sensitive equality check in `computeSeasonScoring` scores both correctly - the spreadsheet's own point totals confirm both were meant to count as correct.

### `2022/23` import

The oldest season in the group's tracked history - 7 matches, 4 players (Kriss, Seb, Simon, Morten). This season predates the `fpl_score`, `var_omgjoringer`, `kamp_flest_skudd`, `kamp_flest_pasninger`, and `hoyeste_ballbesittelse` bets, so those categories simply have no rows for `2022/23` (correctly rendered as "no submission" rather than left unrecorded/pending, since the bet genuinely didn't exist that year).

Two of that year's categories - `gule_kort` and `totalt_mal` - are explicitly labeled "(Handicap)" in the spreadsheet and used closest-guess-wins partial credit instead of exact-match-or-nothing (e.g. `gule_kort`: guesses of 18/19/20/30 against the real total scored 3/2/1/0 points respectively). Two more - `lag_flest_scoringer` and `kamp_flest_scoringer` - show every player scoring the same points despite giving different answers, consistent with genuine ties that day. None of this fits `computeSeasonScoring`'s one-shared-answer-per-category model, so `submissions.csv` gained an `override_points` column (see its schema section above): when set, it's used as that row's points directly instead of comparing `answer` against `results.csv`. It's populated only for these four categories in this one season - every other row, in every other season, leaves it blank and scores the normal way.

All 4 final totals (Kriss 23, Seb 11, Simon 15, Morten 6) were recomputed from scratch and matched exactly. Getting there caught two real transcription bugs before shipping: a misread spreadsheet column (Seb and Simon's `clean_sheets` guesses were swapped in an early pass) and a scoring bug where Morten's reversed-order match guess (`WOL-EVE` instead of `EVE-WOL`, same fixture) would have accidentally matched the actual answer and over-awarded him a point that the original spreadsheet didn't give him - fixed with a same-season `override_points` of `0` on that one row.

### Live match data

`footballapi.pulselive.com` is the (undocumented, unofficial, no-API-key-required) API that actually powers premierleague.com's live match center. Confirmed against real fixtures that it has: `possession_percentage`, `total_scoring_att`/`ontarget_scoring_att` (shots/shots on target), `total_pass`/`accurate_pass`, `total_yel_card`, corners, saves, goals — and cards/goals also come through a timestamped per-match `events` feed on `GET /football/fixtures/<matchId>`, each with a `type`/`description` pair: `G`/`G` (goal), `O`/`O` (own goal), `B`/`Y` and `B`/`R` (yellow/red card), `S`/`ON`+`S`/`OFF` (substitution), `PS`/`PE` (period start/end).

**Penalties: confirmed.** A penalty attempt is its own event - `P`/`P` if scored, `MP`/`MP` if missed (saved or off target) - one event per attempt regardless of outcome, so "penalties awarded" is just the count of `P`+`MP` events. Cross-checked against that same match's aggregate stats (`GET /football/stats/match/<matchId>`), which carry matching `penalty_won`/`penalty_conceded`/`penalty_faced` counts per team. Verified against GW1 2026/27 (real finished matches): Brentford's Igor Thiago missed a penalty (55', Brentford 3-0 Tottenham) and Liverpool's Dominik Szoboszlai scored a 90+9' penalty (Newcastle 2-2 Liverpool) - both picked up correctly, and no false positives across the other 8 matches. `scripts/fetch_match_results.py` implements this for `straffer`.

**VAR overturns: confirmed absent.** Checked the events feed, the full fixture-detail response, and every one of the ~200 Opta fields in the match-stats endpoint (across all 10 GW1 fixtures) for anything VAR-related. The only mention anywhere is `matchOfficials` listing who served as the VAR official that match (`role: "VAR"`) - there's no decision/review/overturn event or flag. `var_omgjoringer` isn't automatable from this API; it stays manual (or needs a different source) until/unless that changes.

Since it's unofficial, it could change or get blocked without warning; low risk for one day a year, but worth knowing.

FPL's own API (`draft.premierleague.com/api/bootstrap-static`, same one used by the sibling `fpl-draft-stats` project) covers the FPL-specific bets: player/keeper points and saves, and the squad bet's live scoring.

## The Pi's cron

The home Pi opens the round, keeps it updated and closes it, since GitHub's scheduled jobs can start hours late or not at all. The fixtures and closing lines in its crontab (Oslo time, so 06:00 UTC on Dec 25, 09:05 UTC on Dec 26 and 09:00 UTC on Dec 27-31; the live-results lines are under "Live results"):

```
0 7 25 12 * LIVE_CLONE=1 flock -w 300 /tmp/boxing-day-live.lock /home/scorelax/boxing-day-live/boxing-day/scripts/fetch_fixtures.sh >> /home/scorelax/logs/fpl/boxing-day-fetch.log 2>&1
5 10 26 12 * LIVE_CLONE=1 flock -w 300 /tmp/boxing-day-live.lock /home/scorelax/boxing-day-live/boxing-day/scripts/fetch_fixtures.sh players >> /home/scorelax/logs/fpl/boxing-day-fetch.log 2>&1
0 10 27-31 12 * LIVE_CLONE=1 flock -w 300 /tmp/boxing-day-live.lock /home/scorelax/boxing-day-live/boxing-day/scripts/close_season.sh >> /home/scorelax/logs/fpl/boxing-day-close.log 2>&1
```

`scripts/fetch_fixtures.sh` keeps retrying for about an hour if something fails. If the Pi is down, run "Fetch Boxing Day fixtures + eligible players" from the Actions tab; tick "Only refresh the players' points and injuries" for the Dec 26 run, otherwise leave it off. The closing job's fallback there is "Archive the Boxing Day season".

## Changing the date

The round is always December 26th's matches - nothing switches to another day by itself. If the round is ever played on a different date, change it by hand in these places before Dec 25:

1. `ROUND_DATE` in `scripts/fetch_boxing_day.py` (`"MM-DD"`).
2. The submission deadline - it's hardcoded to 12:30 UTC on the 26th in three places: `DEADLINE_MONTH, DEADLINE_DAY, ...` in `scripts/process_submission.py`, `Date.UTC(calYear,11,26,12,30)` and the "on Boxing Day (26th)" text in `index.html`'s Edit form tab.
3. The days in the Pi's fixtures and live-results crontab lines (see "The Pi's cron" above and "Live results" below).

The archive job needs no change: it runs every morning Dec 27-31 and only closes the cycle once every match has finished.

## Live results

`scripts/fetch_match_results.py` fills in `results.csv` (every category except `var_omgjoringer`), `player-points.csv`, the scores and each match's `shots`, `passes`, `cards` (both teams together) and `home_yellow`/`away_yellow` in `matches.csv`, and `live.json`. Those counts, and the goalkeepers' `saves` in `player-points.csv`, are what the site shows next to the "most ..." bets; the scoring doesn't use them. Each run recomputes everything from scratch for the season in `current-season.txt` and overwrites the rows it owns, so a provisional mid-match value is simply replaced by the next run's. Only matches that have kicked off count; before the first kickoff it changes nothing. 

**Cron on the home Pi** runs it every 10 minutes on the day, through `scripts/live_results.sh`, which also commits and pushes. GitHub's own schedule did this job at first, but on Dec 26 2026 it never started. The crontab lines (Oslo time, 12:07-00:57, i.e. 11:07-23:57 UTC - the countdown on Overview assumes these times):

```
7-59/10 12-23 26 12 * LIVE_CLONE=1 flock -n /tmp/boxing-day-live.lock /home/scorelax/boxing-day-live/boxing-day/scripts/live_results.sh >> /home/scorelax/logs/fpl/boxing-day-live.log 2>&1
7-59/10 0 27 12 * LIVE_CLONE=1 flock -n /tmp/boxing-day-live.lock /home/scorelax/boxing-day-live/boxing-day/scripts/live_results.sh >> /home/scorelax/logs/fpl/boxing-day-live.log 2>&1
```

It has its own clone, `~/boxing-day-live`, separate from the one the daily FPL update uses, because every run resets the clone to what's on GitHub. The log is `~/logs/fpl/boxing-day-live.log`. If the Pi is down, run "Boxing Day live results" from the Actions tab (`.github/workflows/boxing-day-live-results.yml`, manual only).

Definitions, all verified against the hand-recorded `2025/26` results (all 19 recorded values reproduced exactly):
- **Cards** come from Opta's per-team match stats (`total_yel_card`, `total_red_card`), which count **players only** - the events feed also carries cards shown to managers/staff (no `personId`), and those don't count; that's also how `2025/26` was recorded (27, where the events feed says 29). A second yellow counts as a red, not as a second yellow (Opta's convention; checked against every 2026/27 match with a red card between mid-October and mid-December: all 17 reds agree with the events feed).
- **Penalties** = `P` + `MP` events (scored + missed), as before. **Clean sheets** = teams that conceded 0. **Shots/passes** = both teams combined. **Possession** = highest single-team %, rounded down.
- **FPL**: per-player `total_points` and `saves` from the draft API's `/event/<gw>/live` for the gameweek holding the Boxing Day fixtures (found automatically; GW17 in 2026/27). Checked against `fpl-draft-stats`' own `player-gameweeks.csv` for GW14: 88/88 players identical. Bonus points show up live (provisional) during the matches, and are in once FPL marks a fixture `finished_provisional`. Only works for the draft API's current season, so re-running an old season skips the FPL categories.
- **Final** (the league's rule, also on the Rules tab): the result is final at the first run after the day's last match has finished, by the pulselive feed and by FPL (`finished_provisional` on every round fixture). That run writes `"final": true` to `live.json`, Overview names the winner, and every later run exits without changing anything, so bonus points FPL confirms or corrects later (it only confirms once the whole gameweek is over) don't count. `FORCE=1` recomputes a final season anyway, e.g. to fix a data error by hand.
- **Ties**: every tied answer is written joined by `|` (e.g. `Fulham|Bournemouth`), and the site counts any of them as correct.

`DRY_RUN=1` prints the results without writing; `BOXING_DAY_YEAR=2025` targets another season.

## Running locally

```bash
python -m http.server 8000
```
then open `http://localhost:8000/` — same `fetch()`-blocks-`file://` caveat as the sibling project.
