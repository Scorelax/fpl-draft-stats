#!/usr/bin/env python3
"""Validate a Boxing Day submission from the site's form and record it in
data/submissions.csv.

The page posts to the Google Apps Script receiver (apps-script/Code.gs),
which fires a `boxing-day-submission`
repository_dispatch event; .github/workflows/submissions.yml then runs this.
The payload (github.event.client_payload):

  {"player": "Kriss", "submitted_at": "2026-12-20T10:00:00.000Z",
   "answers": {"kamper": {"<match_id>": "2-1", ...},
               "cats": {"<category_id>": "<answer>", ...},
               "squad": ["<element_id>", ... 11 of them]}}

with each category answer in the form submissions.csv stores it: a whole
number, a team name, a match_id, or an element_id. The page checks all of
this before sending; this is the authoritative check. A rejected submission
fails the workflow run (GitHub emails the repo owner) and records nothing.

Submitting again replaces that player's earlier answers for the season, so
anyone can change their answers until the deadline.

Local test: python scripts/process_submission.py payload.json
Set DRY_RUN=1 (or "dry_run": true in the payload or its answers) to validate without writing.
"""
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

SQUAD_SIZE = 11
SQUAD_RULES = {"GKP": (1, 1), "DEF": (3, 5), "MID": (3, 5), "FWD": (1, 3)}
MAX_PER_CLUB = 3

# 13:30 Norwegian time on Boxing Day == 12:30 UTC (Norway is on CET, UTC+1, in December)
DEADLINE_MONTH, DEADLINE_DAY, DEADLINE_HOUR, DEADLINE_MINUTE = 12, 26, 12, 30

HEADER = ["season", "player_name", "submitted_at", "category_id", "ref_id", "answer", "issue_number", "override_points"]


def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_payload():
    if len(sys.argv) > 1:
        return json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    return event["client_payload"]


def validate(payload):
    """-> (season, player, submitted_at, rows) or exits with every problem found."""
    season = (DATA / "current-season.txt").read_text(encoding="utf-8").strip() \
        if (DATA / "current-season.txt").exists() else ""
    if not season:
        sys.exit("REJECTED: no Boxing Day season is open.")
    matches = [m for m in read_csv(DATA / "matches.csv") if m["season"] == season]
    players = [p for p in read_csv(DATA / "eligible-players.csv") if p["season"] == season]
    # a category with last_season set was retired after that season
    categories = [c for c in read_csv(DATA / "categories.csv")
                  if not c.get("last_season") or season <= c["last_season"]]
    if not matches or not players:
        sys.exit(f"REJECTED: {season}'s fixtures/eligible players haven't been fetched.")

    player = str(payload.get("player", "")).strip()
    submitted_at = str(payload.get("submitted_at", ""))
    answers = payload.get("answers") or {}
    errors = []
    if not player:
        errors.append("missing player name")
    elif len(player) > 30 or any(c in player for c in ';<>"'):
        errors.append(f"not a usable name: {player!r}")
    try:
        when = datetime.fromisoformat(submitted_at.replace("Z", "+00:00"))
    except ValueError:
        sys.exit(f"REJECTED: bad submitted_at {submitted_at!r}.")
    deadline = datetime(int(season[:4]), DEADLINE_MONTH, DEADLINE_DAY, DEADLINE_HOUR, DEADLINE_MINUTE, tzinfo=timezone.utc)
    if when > deadline:
        sys.exit(f"REJECTED: {player} submitted at {submitted_at}, after the deadline (13:30 Norwegian time, Dec 26).")

    rows = []
    scores = answers.get("kamper") or {}
    for m in matches:
        v = str(scores.get(m["match_id"], "")).strip()
        mo = re.fullmatch(r"(\d{1,2})-(\d{1,2})", v)
        if not mo:
            errors.append(f'score for {m["home_team"]} vs {m["away_team"]}: got "{v}", expected e.g. "2-1"')
            continue
        rows.append(("kamper", m["match_id"], f"{int(mo.group(1))}-{int(mo.group(2))}"))

    by_id = {p["element_id"]: p for p in players}
    team_names = {m["home_team"] for m in matches} | {m["away_team"] for m in matches}
    match_ids = {m["match_id"] for m in matches}
    cats = answers.get("cats") or {}
    for c in categories:
        if c["id"] in ("kamper", "fpl_score"):
            continue
        v = str(cats.get(c["id"], "")).strip()
        label = c["label_en"]
        if not v:
            errors.append(f'missing answer for "{label}"')
        elif c["type"] == "number" and not re.fullmatch(r"\d{1,4}", v):
            errors.append(f'"{label}" must be a whole number (got "{v}")')
        elif c["type"] == "team_pick" and v not in team_names:
            errors.append(f'"{v}" isn\'t one of this year\'s teams (for "{label}")')
        elif c["type"] == "match_pick" and v not in match_ids:
            errors.append(f'"{v}" isn\'t one of this year\'s matches (for "{label}")')
        elif c["type"] == "player_pick" and v not in by_id:
            errors.append(f'player {v} isn\'t eligible this year (for "{label}")')
        elif c["type"] == "player_pick" and c.get("position_filter") and by_id[v]["position"] != c["position_filter"]:
            errors.append(f'{by_id[v]["name"]} is a {by_id[v]["position"]}, not a {c["position_filter"]} (for "{label}")')
        else:
            rows.append((c["id"], "", str(int(v)) if c["type"] == "number" else v))

    squad = [str(x) for x in (answers.get("squad") or [])]
    unknown = [x for x in squad if x not in by_id]
    if unknown:
        errors.append(f"squad: players not eligible this year: {', '.join(unknown)}")
    elif len(squad) != SQUAD_SIZE or len(set(squad)) != SQUAD_SIZE:
        errors.append(f"squad must be exactly {SQUAD_SIZE} different players (got {len(squad)}, {len(set(squad))} different)")
    else:
        pos_count, club_count = {}, {}
        for pid in squad:
            p = by_id[pid]
            pos_count[p["position"]] = pos_count.get(p["position"], 0) + 1
            club_count[p["team"]] = club_count.get(p["team"], 0) + 1
        for pos, (lo, hi) in SQUAD_RULES.items():
            if not lo <= pos_count.get(pos, 0) <= hi:
                errors.append(f"squad needs {lo}-{hi} {pos}, got {pos_count.get(pos, 0)}")
        for club, n in club_count.items():
            if n > MAX_PER_CLUB:
                errors.append(f"squad has {n} players from {club} (max {MAX_PER_CLUB})")
    rows.append(("fpl_score", "", ";".join(squad)))

    if errors:
        sys.exit(f"REJECTED submission from {player or '?'}:\n" + "\n".join(f"  - {e}" for e in errors))
    return season, player, submitted_at, rows


def write(season, player, submitted_at, rows):
    """Replace this player's rows for the season with the new ones."""
    path = DATA / "submissions.csv"
    kept = [r for r in read_csv(path) if not (r["season"] == season and r["player_name"] == player)]
    new = [dict(zip(HEADER, [season, player, submitted_at, cid, ref, ans, "web", ""])) for cid, ref, ans in rows]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows([{h: r.get(h, "") for h in HEADER} for r in kept] + new)


def git(*args, check=True):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=check)


def main():
    payload = load_payload()
    # "dry_run" can also ride inside answers - the only part the Apps Script
    # receiver passes through - to test the whole chain without recording
    dry = (os.environ.get("DRY_RUN") == "1" or payload.get("dry_run") is True
           or (payload.get("answers") or {}).get("dry_run") is True)
    season, player, submitted_at, rows = validate(payload)
    print(f"Valid: {player}, {season}, {len(rows)} answers, submitted {submitted_at}.")
    if dry:
        print("Dry run - nothing written.")
        return

    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "github-actions[bot]@users.noreply.github.com")
    # Other submissions, workflows and the Pi push to this repo too. If the push
    # loses a race, start over from the latest main and apply this submission
    # again, rather than trying to merge two rewrites of submissions.csv.
    for attempt in range(6):
        if attempt:
            time.sleep(5 + 5 * attempt)
            git("fetch", "origin", "main")
            git("reset", "--hard", "origin/main")
            season, player, submitted_at, rows = validate(payload)
        write(season, player, submitted_at, rows)
        git("add", "data/submissions.csv")
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            print("Identical to what's already recorded - nothing to commit.")
            return
        git("commit", "-m", f"Boxing Day submission: {player} ({season})")
        if git("push", "origin", "HEAD:main", check=False).returncode == 0:
            print(f"Recorded {player}'s submission.")
            return
        print(f"Push rejected (attempt {attempt + 1}) - retrying on the latest main.")
    sys.exit("ERROR: couldn't push after 6 attempts.")


if __name__ == "__main__":
    main()
