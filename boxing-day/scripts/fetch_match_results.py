#!/usr/bin/env python3
"""Fill in a season's results live: data/results.csv, data/player-points.csv,
the scores, shots, passes and cards in data/matches.csv, and data/live.json - safe to re-run as often
as you like, before, during and after the matches.

Every run recomputes everything from scratch from the two public APIs and
overwrites the automated rows, so a provisional value from mid-match (or a
late correction from the data providers) is always replaced by the latest.
Only matches that have kicked off count; until the first kickoff the script
changes nothing.

The result is final at the first run after the last match has finished - by
the Premier League's feed, and by FPL's (`finished_provisional`: the match's
bonus points are in). That run sets "final" in live.json, and every later run
leaves everything as it is: bonus points FPL confirms or corrects afterwards
don't count (the league's rule). FORCE=1 recomputes a final season anyway.

Sources:
  footballapi.pulselive.com (what premierleague.com's match centre runs on):
    GET /football/fixtures/<id>      status (U upcoming / L live / C complete),
                                     score, clock, and the events feed - a
                                     penalty attempt is its own event, "P" if
                                     scored, "MP" if missed, so penalties
                                     awarded = count of P+MP
    GET /football/stats/match/<id>   per-team Opta stats: total_yel_card,
                                     total_red_card, total_scoring_att (shots),
                                     total_pass, possession_percentage
  draft.premierleague.com (same API the FPL Draft stats use):
    GET /api/event/<gw>/live         per-player total_points and saves for the
                                     gameweek - for spiller_mest_fpl,
                                     keeper_flest_saves and player-points.csv

Category definitions (verified against the hand-recorded 2025/26 results):
  kamper                 "H-A" per match
  gule_kort / rode_kort  total yellow / red cards, all matches
  straffer               total penalties awarded (scored or missed)
  lag_flest_gule         team name(s) with the most yellow cards
  kamp_flest_kort        match_id(s) with the most cards, yellow + red
  lag_flest_scoringer    team name(s) with the most goals scored
  kamp_flest_scoringer   match_id(s) with the most goals
  clean_sheets           number of teams that conceded 0
  totalt_mal             total goals
  kamp_flest_skudd       match_id(s) with the most shots, both teams
  kamp_flest_pasninger   match_id(s) with the most passes, both teams
  hoyeste_ballbesittelse highest single-team possession %, rounded down
  spiller_mest_fpl       element_id(s) with the most FPL points
  keeper_flest_saves     goalkeeper element_id(s) with the most saves
A tie is written as every tied answer joined by "|" - the site counts any of
them as correct. var_omgjoringer has no data source and stays hand-edited;
this script never touches it.

The FPL part needs the Boxing Day gameweek in the draft API's *current*
season, so for a past season (e.g. BOXING_DAY_YEAR=2025) only the pulselive
categories are filled in.

Season: data/current-season.txt if a cycle is open, else BOXING_DAY_YEAR /
the current year - same convention as fetch_boxing_day.py:
  BOXING_DAY_YEAR=2025 python scripts/fetch_match_results.py
Set DRY_RUN=1 to print the results without writing anything.
"""
import csv
import datetime
import json
import math
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PULSE = "https://footballapi.pulselive.com/football"
DRAFT = "https://draft.premierleague.com/api"

# categories this script owns in results.csv - anything else (var_omgjoringer)
# is left exactly as it is
AUTO_CATEGORIES = [
    "kamper", "gule_kort", "rode_kort", "straffer", "lag_flest_gule", "kamp_flest_kort",
    "lag_flest_scoringer", "kamp_flest_scoringer", "clean_sheets", "totalt_mal",
    "spiller_mest_fpl", "keeper_flest_saves", "kamp_flest_skudd", "kamp_flest_pasninger",
    "hoyeste_ballbesittelse",
]
FPL_CATEGORIES = {"spiller_mest_fpl", "keeper_flest_saves"}


def fetch_json(url, origin=None):
    headers = {"User-Agent": "boxing-day-bets-sync/1.0"}
    if origin:
        headers["Origin"] = origin
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5)


def pulse(path):
    return fetch_json(f"{PULSE}/{path}", origin="https://www.premierleague.com")


def season_string(year):
    return f"{year}/{str(year + 1)[2:]}"


def target_season():
    override = os.environ.get("BOXING_DAY_YEAR")
    if override:
        return season_string(int(override))
    current = DATA / "current-season.txt"
    if current.exists() and current.read_text(encoding="utf-8").strip():
        return current.read_text(encoding="utf-8").strip()
    return season_string(datetime.datetime.now(datetime.timezone.utc).year)


def read_csv(path):
    with path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames, list(reader)


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def replace_season_rows(rows, season, keep, new_rows):
    """Drop this season's rows that `keep` rejects and put new_rows where the
    season's block sits, so the file stays grouped by season."""
    idx = [i for i, r in enumerate(rows) if r["season"] == season]
    insert_at = idx[0] if idx else len(rows)
    kept_before = [r for r in rows[:insert_at]]
    rest = [r for r in rows[insert_at:] if r["season"] != season or keep(r)]
    return kept_before + new_rows + rest


def leaders(values):
    """All keys sharing the top value, '|'-joined (stable order)."""
    if not values:
        return None
    top = max(values.values())
    return "|".join(str(k) for k, v in values.items() if v == top)


def stat(team_stats, name):
    return team_stats.get(name) or 0


# ---------- pulselive: match results and stats ----------

def fetch_matches(season):
    header, rows = read_csv(DATA / "matches.csv")
    season_rows = [r for r in rows if r["season"] == season]
    if not season_rows:
        sys.exit(f"ERROR: no rows for season {season} in data/matches.csv - run fetch_boxing_day.py first.")
    for r in season_rows:
        if not r["match_id"].isdigit():
            sys.exit(
                f"ERROR: {season}'s match_id {r['match_id']!r} isn't a real pulselive fixture ID "
                f"(hand-imported season). Only seasons fetched by fetch_boxing_day.py (2025/26 on) work."
            )

    out = []
    for r in season_rows:
        fx = pulse(f"fixtures/{r['match_id']}")
        m = {"row": r, "id": r["match_id"], "status": fx["status"],
             "clock": (fx.get("clock") or {}).get("label", "")}
        if fx["status"] == "U":
            out.append(m)
            continue
        home_id, away_id = r["home_team_id"], r["away_team_id"]
        scores = {str(t["team"]["id"]): t.get("score") or 0 for t in fx["teams"]}
        team_stats = {tid: {x["name"]: x["value"] for x in v.get("M", [])}
                      for tid, v in (pulse(f"stats/match/{r['match_id']}").get("data") or {}).items()}
        h, a = team_stats.get(home_id, {}), team_stats.get(away_id, {})
        m.update(
            started=True,
            home_goals=scores.get(home_id, 0), away_goals=scores.get(away_id, 0),
            home_yellow=stat(h, "total_yel_card"), away_yellow=stat(a, "total_yel_card"),
            red=stat(h, "total_red_card") + stat(a, "total_red_card"),
            shots=stat(h, "total_scoring_att") + stat(a, "total_scoring_att"),
            passes=stat(h, "total_pass") + stat(a, "total_pass"),
            possession=max(stat(h, "possession_percentage"), stat(a, "possession_percentage")),
            penalties=sum(1 for e in fx.get("events", []) if e.get("type") in ("P", "MP")),
        )
        out.append(m)
    return header, rows, out


def match_results(season, played):
    res = []
    add = lambda cat, answer, ref="": res.append(
        {"season": season, "category_id": cat, "ref_id": ref, "answer": str(answer)})
    for m in played:
        add("kamper", f"{m['home_goals']}-{m['away_goals']}", m["id"])

    team_goals, team_yellow = {}, {}
    for m in played:
        r = m["row"]
        team_goals[r["home_team"]] = team_goals.get(r["home_team"], 0) + m["home_goals"]
        team_goals[r["away_team"]] = team_goals.get(r["away_team"], 0) + m["away_goals"]
        team_yellow[r["home_team"]] = team_yellow.get(r["home_team"], 0) + m["home_yellow"]
        team_yellow[r["away_team"]] = team_yellow.get(r["away_team"], 0) + m["away_yellow"]

    add("gule_kort", int(sum(m["home_yellow"] + m["away_yellow"] for m in played)))
    add("rode_kort", int(sum(m["red"] for m in played)))
    add("straffer", sum(m["penalties"] for m in played))
    add("lag_flest_gule", leaders(team_yellow))
    add("kamp_flest_kort", leaders({m["id"]: m["home_yellow"] + m["away_yellow"] + m["red"] for m in played}))
    add("lag_flest_scoringer", leaders(team_goals))
    add("kamp_flest_scoringer", leaders({m["id"]: m["home_goals"] + m["away_goals"] for m in played}))
    add("clean_sheets", sum((m["away_goals"] == 0) + (m["home_goals"] == 0) for m in played))
    add("totalt_mal", sum(m["home_goals"] + m["away_goals"] for m in played))
    add("kamp_flest_skudd", leaders({m["id"]: m["shots"] for m in played}))
    add("kamp_flest_pasninger", leaders({m["id"]: m["passes"] for m in played}))
    add("hoyeste_ballbesittelse", math.floor(max(m["possession"] for m in played)))
    return res


# ---------- draft FPL API: player points and saves ----------

def fpl_points(season, matches):
    """(gw, {element_id: (points, saves)}, done) for every player in the
    Boxing Day fixtures that have kicked off - done is True once FPL has
    marked every one of those fixtures `finished_provisional` (over, bonus
    points added). (None, None, None) if this season's gameweek isn't in the
    draft API (a past season)."""
    year = int(season[:4])
    bootstrap = fetch_json(f"{DRAFT}/bootstrap-static")
    abbr = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    events = bootstrap["events"]["data"] if isinstance(bootstrap["events"], dict) else bootstrap["events"]
    # the Boxing Day gameweek's deadline falls in the week before the round
    candidates = [e["id"] for e in events
                  if f"{year}-12-15" <= e["deadline_time"][:10] <= f"{year}-12-28"]
    pairs = {(m["row"]["home_abbr"], m["row"]["away_abbr"]) for m in matches}
    started_teams = {t for m in matches if m.get("started")
                     for t in (m["row"]["home_abbr"], m["row"]["away_abbr"])}

    for gw in candidates:
        live = fetch_json(f"{DRAFT}/event/{gw}/live")
        bd_fixtures = {f["id"] for f in live["fixtures"] if (abbr[f["team_h"]], abbr[f["team_a"]]) in pairs}
        if len(bd_fixtures) < len(pairs):
            continue
        # a club with a second fixture in the same gameweek (a double GW) would
        # make the gameweek totals overcount - count only Boxing Day fixtures then
        other = {abbr[f[side]] for f in live["fixtures"] if f["id"] not in bd_fixtures for side in ("team_h", "team_a")}
        team_of = {p["id"]: abbr[p["team"]] for p in bootstrap["elements"]}
        out = {}
        for eid, el in live["elements"].items():
            team = team_of.get(int(eid))
            if team not in started_teams:
                continue
            if team in other:
                blocks = [b for b in el["explain"] if b[1] in bd_fixtures]
                pts = sum(s["points"] for b in blocks for s in b[0])
                saves = sum(s["value"] for b in blocks for s in b[0] if s["stat"] == "saves")
                print(f"WARNING: {team} has another fixture in GW{gw}; player {eid}'s saves may undercount.")
            else:
                pts, saves = el["stats"].get("total_points", 0), el["stats"].get("saves", 0)
            out[int(eid)] = (pts, saves)
        done = all(f["finished_provisional"] or f["finished"] for f in live["fixtures"] if f["id"] in bd_fixtures)
        return gw, out, done
    return None, None, None


def main():
    season = target_season()
    dry = os.environ.get("DRY_RUN") == "1"
    try:
        old = json.loads((DATA / "live.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    if old.get("season") == season and old.get("final") and not os.environ.get("FORCE"):
        print(f"{season} is final since {old.get('updated_at')} - nothing changes any more (FORCE=1 to recompute).")
        return
    match_header, all_match_rows, matches = fetch_matches(season)
    played = [m for m in matches if m.get("started")]
    finished = sum(m["status"] == "C" for m in matches)
    print(f"{season}: {len(played)}/{len(matches)} matches kicked off, {finished} finished.")
    if not played:
        print("Nothing to record yet.")
        return

    results = match_results(season, played)

    _, players = read_csv(DATA / "eligible-players.csv")
    players = [p for p in players if p["season"] == season]
    gw, fpl, fpl_done = (None, None, None)
    if players:
        gw, fpl, fpl_done = fpl_points(season, matches)
    point_rows = None
    if fpl is not None:
        started_teams = {t for m in played for t in (m["row"]["home_abbr"], m["row"]["away_abbr"])}
        live_players = [p for p in players if p["team"] in started_teams]
        pts = {p["element_id"]: fpl.get(int(p["element_id"]), (0, 0))[0] for p in live_players}
        saves = {p["element_id"]: fpl.get(int(p["element_id"]), (0, 0))[1]
                 for p in live_players if p["position"] == "GKP"}
        results.append({"season": season, "category_id": "spiller_mest_fpl", "ref_id": "", "answer": leaders(pts)})
        results.append({"season": season, "category_id": "keeper_flest_saves", "ref_id": "", "answer": leaders(saves)})
        point_rows = [{"season": season, "element_id": p["element_id"], "points": pts.get(p["element_id"], 0),
                       "saves": saves.get(p["element_id"], "")}   # goalkeepers whose match has kicked off
                      for p in players]
        print(f"FPL: GW{gw}, points for {len(live_players)} players from clubs that have kicked off"
              f" - {'all finished in FPL, bonus in' if fpl_done else 'not all finished in FPL yet'}.")
    else:
        print("FPL: no Boxing Day gameweek in the draft API's current season - skipping FPL categories.")

    names = {p["element_id"]: p["name"] for p in players}
    for r in results:
        if r["category_id"] in FPL_CATEGORIES:
            shown = " | ".join(f"{names.get(i, i)} ({i})" for i in r["answer"].split("|"))
        else:
            shown = r["answer"]
        print(f"  {r['category_id']:<24}{r['ref_id']:<8} {shown}")
    if dry:
        print("DRY_RUN=1 - nothing written.")
        return

    # results.csv: replace only the categories this run computed
    computed = {r["category_id"] for r in results}
    header, rows = read_csv(DATA / "results.csv")
    write_csv(DATA / "results.csv", header,
              replace_season_rows(rows, season, lambda r: r["category_id"] not in computed, results))

    if point_rows is not None:
        header, rows = read_csv(DATA / "player-points.csv")
        if "saves" not in header:
            header = header + ["saves"]
        write_csv(DATA / "player-points.csv", header,
                  replace_season_rows(rows, season, lambda r: False, point_rows))

    by_id = {m["id"]: m for m in played}
    # each match's counts: shown next to the "most ..." bets on the site, not
    # scored from here. shots, passes and cards (yellow + red) are both teams'
    counts = ("shots", "passes", "home_yellow", "away_yellow", "cards")
    match_header = match_header + [c for c in counts if c not in match_header]
    for r in all_match_rows:
        for c in counts:
            r.setdefault(c, "")
        if r["season"] == season and r["match_id"] in by_id:
            r["home_score"], r["away_score"] = by_id[r["match_id"]]["home_goals"], by_id[r["match_id"]]["away_goals"]
            m = by_id[r["match_id"]]
            for c in counts:
                r[c] = int(m["home_yellow"] + m["away_yellow"] + m["red"] if c == "cards" else m[c])
    write_csv(DATA / "matches.csv", match_header, all_match_rows)

    # every match over, by both sources (no FPL data for a past season: the feed alone)
    final = finished == len(matches) and fpl_done is not False
    if final:
        print("Every match has finished - this is the final result.")
    live = {
        "season": season,
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "matches_total": len(matches),
        "matches_finished": finished,
        # true from the first run after the last match: nothing changes after that
        "final": final,
        "matches": {m["id"]: {"status": m["status"], "clock": m["clock"]} for m in matches},
    }
    (DATA / "live.json").write_text(json.dumps(live, indent=2) + "\n", encoding="utf-8")
    print("Wrote results.csv, matches.csv, live.json" + (", player-points.csv" if point_rows is not None else "") + ".")


if __name__ == "__main__":
    main()
