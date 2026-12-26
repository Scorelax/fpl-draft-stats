#!/usr/bin/env python3
"""Fetch the confirmed Boxing Day fixtures and the eligible-player pool.

Meant to run once a year, the day before (Dec 25) - by then the Premier
League's kickoff times/pairings for Dec 26 are finalized, unlike
months out when only a provisional round pairing exists. Writes:

  data/matches.csv           this year's confirmed Boxing Day fixtures
  data/eligible-players.csv  every player whose club is playing that day
                              (the pool the squad-picker form draws from)
  data/current-season.txt    set to this year's season string - the
                              signal the site uses to know a cycle is open

Both CSVs are keyed by a `season` column and only *this* season's block
is replaced on each run - prior seasons' rows are kept, since the whole
point of the site is to build up multi-year history (see
scripts/archive_season.py, which clears current-season.txt once the day
is over so next year starts clean without ever touching this history).

PLAYERS_ONLY=1 refreshes just eligible-players.csv (FPL points so far and
injury status) for the clubs already in this season's matches.csv, leaving
the fixtures and current-season.txt alone - the Dec 26 morning run.
"""
import csv
import datetime
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def fetch_json(url, origin=None):
    headers = {"User-Agent": "boxing-day-bets-sync/1.0"}
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def target_year():
    override = os.environ.get("BOXING_DAY_YEAR")
    if override:
        return int(override)
    return datetime.datetime.utcnow().year


def season_string(year):
    """Boxing Day <year> falls in the <year>/<year+1> Premier League season."""
    return f"{year}/{str(year + 1)[2:]}"


def replace_season_block(csv_path, header, season, new_rows):
    """Keep every other season's rows, replace this season's block wholesale."""
    existing = []
    if csv_path.exists():
        with csv_path.open(encoding="utf-8") as fh:
            existing = [row for row in csv.DictReader(fh) if row.get("season") != season]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([row.get(h, "") for h in header] for row in existing)
        writer.writerows(new_rows)


# The round is the Premier League matches played on this day (MM-DD): Boxing
# Day, December 26th. Nothing picks another day automatically - if the round
# is ever played on a different date, change this by hand, along with the
# submission deadline and the live-results schedule (README: "Changing the date").
ROUND_DATE = "12-26"


def main():
    year = target_year()
    season = season_string(year)
    if os.environ.get("PLAYERS_ONLY"):
        with (DATA / "matches.csv").open(encoding="utf-8") as fh:
            clubs = {abbr for m in csv.DictReader(fh) if m["season"] == season for abbr in (m["home_abbr"], m["away_abbr"])}
        if not clubs:
            sys.exit(f"ERROR: no {season} fixtures in matches.csv - run the full fetch first.")
        write_players(season, clubs)
        return
    # Only the matches played on ROUND_DATE count - see the constant's comment.
    # Dates are UK dates, which in December are UTC.
    day = f"{year}-{ROUND_DATE}"
    candidates = fetch_json(
        f"https://footballapi.pulselive.com/football/fixtures?comps=1&startDate={day}&endDate={day}&pageSize=40",
        origin="https://www.premierleague.com",
    )["content"]

    def kickoff_date(f):
        return datetime.datetime.fromtimestamp(f["kickoff"]["millis"] / 1000, datetime.timezone.utc).date().isoformat()

    fixtures = [f for f in candidates if kickoff_date(f) == day]
    if not fixtures:
        sys.exit(f"ERROR: no Premier League fixtures found on {day}. Has the round been scheduled yet? "
                 f"If it's on another day this year, change ROUND_DATE by hand (see README).")

    match_rows = []
    playing_team_abbrs = set()
    for f in fixtures:
        home, away = f["teams"][0], f["teams"][1]
        home_club, away_club = home["team"].get("club", {}), away["team"].get("club", {})
        playing_team_abbrs.add(home_club.get("abbr"))
        playing_team_abbrs.add(away_club.get("abbr"))
        home_score = home.get("score")
        away_score = away.get("score")
        match_rows.append([
            season, int(f["id"]),
            home["team"]["name"], int(home["team"]["id"]), home_club.get("abbr", ""),
            away["team"]["name"], int(away["team"]["id"]), away_club.get("abbr", ""),
            f["kickoff"]["label"],
            home_score if home_score is not None else "",
            away_score if away_score is not None else "",
        ])

    difficulty = fixture_difficulty(day)
    for r in match_rows:
        r.extend(difficulty.get((r[4], r[7]), ("", "")))
        r.extend([""] * 5)   # shots ... cards: filled in live by fetch_match_results.py
    match_header = ["season", "match_id", "home_team", "home_team_id", "home_abbr",
                     "away_team", "away_team_id", "away_abbr", "kickoff", "home_score", "away_score",
                     "home_difficulty", "away_difficulty", "shots", "passes",
                     "home_yellow", "away_yellow", "cards"]
    replace_season_block(DATA / "matches.csv", match_header, season, match_rows)
    print(f"{season}: wrote {len(match_rows)} fixture(s), {len(playing_team_abbrs)} clubs playing.")

    write_players(season, playing_team_abbrs)

    (DATA / "current-season.txt").write_text(season, encoding="utf-8")
    print(f"current-season.txt set to {season}.")


def fixture_difficulty(day):
    """{(home_abbr, away_abbr): (home_difficulty, away_difficulty)} for the day's
    matches: FPL's fixture difficulty rating, 1 (easy) to 5 (hard), for each
    side. Only shown in the form, so if FPL's API fails the columns stay blank."""
    try:
        teams = {t["id"]: t["short_name"] for t in fetch_json("https://fantasy.premierleague.com/api/bootstrap-static/")["teams"]}
        return {(teams[f["team_h"]], teams[f["team_a"]]): (f["team_h_difficulty"], f["team_a_difficulty"])
                for f in fetch_json("https://fantasy.premierleague.com/api/fixtures/")
                if (f.get("kickoff_time") or "").startswith(day)}
    except Exception as err:   # noqa: BLE001 - nice to have, never worth failing the fetch over
        print(f"WARNING: no fixture difficulty from FPL ({err}).")
        return {}


def write_players(season, playing_team_abbrs):
    bootstrap = fetch_json("https://draft.premierleague.com/api/bootstrap-static")
    pos_by_type = {t["id"]: t["singular_name_short"] for t in bootstrap["element_types"]}
    team_abbr_by_id = {t["id"]: t["short_name"] for t in bootstrap["teams"]}

    eligible = [
        p for p in bootstrap["elements"]
        if team_abbr_by_id.get(p["team"]) in playing_team_abbrs
    ]
    if not eligible:
        sys.exit(
            "ERROR: matched 0 eligible players against the playing clubs - the "
            "pulselive club abbreviations probably don't line up with FPL's "
            "team short_names this year. Check both APIs' team lists by hand."
        )

    player_rows = sorted(
        [[season, p["id"], f"{p['first_name']} {p['second_name']}".strip(),
          pos_by_type.get(p["element_type"], "?"), team_abbr_by_id.get(p["team"], "?"), p["web_name"],
          p.get("total_points", ""), p.get("status", ""),
          "" if p.get("chance_of_playing_next_round") is None else p["chance_of_playing_next_round"],
          " ".join(str(p.get("news") or "").split())]
         for p in eligible],
        key=lambda r: (r[3], r[4], r[2]),
    )
    # web_name is FPL's short display name ("Wan-Bissaka"), shown on the squad pitch;
    # season_points is their FPL total so far this season, which the form sorts by;
    # status (a available, d doubtful, i injured, s suspended, u/n unavailable),
    # chance (% chance of playing, blank when FPL gives none) and news mark who's out
    player_header = ["season", "element_id", "name", "position", "team", "web_name", "season_points",
                     "status", "chance", "news"]
    replace_season_block(DATA / "eligible-players.csv", player_header, season, player_rows)
    print(f"{season}: wrote {len(eligible)} eligible player(s) from {len(playing_team_abbrs)} clubs.")


if __name__ == "__main__":
    main()
