#!/bin/bash
# Runs archive_season.py and pushes the result. Started by the home Pi's cron
# every morning Dec 27-31 (boxing-day/README.md, "The Pi's cron"); it changes
# nothing until every match has finished, or once the season is closed.
#
# Like live_results.sh, only run this in a clone of its own (~/boxing-day-live
# on the Pi): every attempt first resets the clone to what's on GitHub.
set -u
if [ "${LIVE_CLONE:-}" != "1" ]; then
  echo "Refusing to run: this resets the clone it's in to origin/main. Set LIVE_CLONE=1 if that's what you want."
  exit 1
fi

attempt() {
  git fetch -q origin main && git reset -q --hard origin/main || return 1
  (cd boxing-day && python3 scripts/archive_season.py) || return 1
  git add boxing-day/data/current-season.txt || return 1
  if git diff --cached --quiet; then
    echo "[$(date)] No changes."
    return 0
  fi
  git commit -q -m "Archive season: $(date -u +%Y-%m-%d)" || return 1
  git push -q origin HEAD:main || return 1   # someone else pushed meanwhile: start over from theirs
  echo "[$(date)] Pushed update."
}

# a function, so bash has read the whole file before the reset can replace it
main() {
  cd "$(dirname "$0")/../.." || exit 1
  for _ in 1 2 3; do
    attempt && exit 0
    sleep 10
  done
  echo "[$(date)] FAILED after 3 attempts."
  exit 1
}
main
