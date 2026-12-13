#!/usr/bin/env python3
"""Validate a Table Predictions submission from the site's form and record it
in data/submissions.csv.

The page posts to the Google Apps Script receiver (apps-script/Code.gs),
which fires a `table-prediction-submission`
repository_dispatch event; .github/workflows/submissions.yml then runs this.
The payload (github.event.client_payload):

  {"player": "Kriss", "submitted_at": "2027-08-01T10:00:00.000Z",
   "answers": {"order": ["ARS", "LIV", ... all 20 team_abbrs, 1st first]}}

The page builds the order by drag-and-drop, so it is always complete; this
is the authoritative check. A rejected submission fails the workflow run
(GitHub emails the repo owner) and records nothing.

Submitting again replaces that player's earlier prediction for the season,
so anyone can change it until the first kickoff (data/deadline.txt).

Local test: python scripts/process_submission.py payload.json
Set DRY_RUN=1 (or "dry_run": true in the payload or its answers) to validate without writing.
"""
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HEADER = ["season", "player_name", "submitted_at", "order", "issue_number"]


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
    """-> (season, player, submitted_at, team_ids) or exits with every problem found."""
    season = (DATA / "current-season.txt").read_text(encoding="utf-8").strip() \
        if (DATA / "current-season.txt").exists() else ""
    if not season:
        sys.exit("REJECTED: no Table Predictions season is open.")
    teams = [t for t in read_csv(DATA / "standings.csv") if t["season"] == season]
    if not teams:
        sys.exit(f"REJECTED: {season}'s team list hasn't been fetched.")

    player = str(payload.get("player", "")).strip()
    submitted_at = str(payload.get("submitted_at", ""))
    try:
        when = datetime.fromisoformat(submitted_at.replace("Z", "+00:00"))
    except ValueError:
        sys.exit(f"REJECTED: bad submitted_at {submitted_at!r}.")
    deadline_str = (DATA / "deadline.txt").read_text(encoding="utf-8").strip() \
        if (DATA / "deadline.txt").exists() else ""
    if deadline_str and when > datetime.fromisoformat(deadline_str):
        sys.exit(f"REJECTED: {player} submitted at {submitted_at}, after the season's first kickoff ({deadline_str}).")

    errors = []
    if not player:
        errors.append("missing player name")
    elif len(player) > 30 or any(c in player for c in ';<>"'):
        errors.append(f"not a usable name: {player!r}")
    by_abbr = {t["team_abbr"].strip().upper(): t for t in teams}
    order = [str(a).strip().upper() for a in ((payload.get("answers") or {}).get("order") or [])]
    if len(order) != len(teams):
        errors.append(f"the table must have all {len(teams)} teams (got {len(order)})")
    elif len(set(order)) != len(order):
        errors.append("every team must appear exactly once - found a duplicate")
    elif any(a not in by_abbr for a in order):
        errors.append(f"not a team this season: {', '.join(a for a in order if a not in by_abbr)}")
    if errors:
        sys.exit(f"REJECTED submission from {player or '?'}:\n" + "\n".join(f"  - {e}" for e in errors))
    return season, player, submitted_at, [by_abbr[a]["team_id"] for a in order]


def write(season, player, submitted_at, team_ids):
    """Replace this player's prediction for the season with the new one."""
    path = DATA / "submissions.csv"
    kept = [r for r in read_csv(path) if not (r["season"] == season and r["player_name"] == player)]
    new = dict(zip(HEADER, [season, player, submitted_at, ";".join(team_ids), "web"]))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows([{h: r.get(h, "") for h in HEADER} for r in kept] + [new])


def git(*args, check=True):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=check)


def main():
    payload = load_payload()
    # "dry_run" can also ride inside answers - the only part the Apps Script
    # receiver passes through - to test the whole chain without recording
    dry = (os.environ.get("DRY_RUN") == "1" or payload.get("dry_run") is True
           or (payload.get("answers") or {}).get("dry_run") is True)
    season, player, submitted_at, team_ids = validate(payload)
    print(f"Valid: {player}, {season}, submitted {submitted_at}.")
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
            season, player, submitted_at, team_ids = validate(payload)
        write(season, player, submitted_at, team_ids)
        git("add", "data/submissions.csv")
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            print("Identical to what's already recorded - nothing to commit.")
            return
        git("commit", "-m", f"Table prediction: {player} ({season})")
        if git("push", "origin", "HEAD:main", check=False).returncode == 0:
            print(f"Recorded {player}'s prediction.")
            return
        print(f"Push rejected (attempt {attempt + 1}) - retrying on the latest main.")
    sys.exit("ERROR: couldn't push after 6 attempts.")


if __name__ == "__main__":
    main()
