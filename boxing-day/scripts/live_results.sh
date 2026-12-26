#!/bin/bash
# Runs fetch_match_results.py and pushes the result. Started by the home Pi's
# cron every 10 minutes on Dec 26 (boxing-day/README.md, "Live results").
#
# Only run this in a clone of its own (~/boxing-day-live on the Pi): every
# attempt first throws away whatever differs from GitHub. That's safe there -
# each run recomputes everything from scratch - and means a failed push can
# never block the runs after it.
set -u
if [ "${LIVE_CLONE:-}" != "1" ]; then
  echo "Refusing to run: this resets the clone it's in to origin/main. Set LIVE_CLONE=1 if that's what you want."
  exit 1
fi

attempt() {
  git fetch -q origin main && git reset -q --hard origin/main || return 1
  (cd boxing-day && timeout 240 python3 scripts/fetch_match_results.py) || return 1
  # live.json is new the first time - stage, then check
  git add boxing-day/data/results.csv boxing-day/data/matches.csv boxing-day/data/player-points.csv || return 1
  if [ -f boxing-day/data/live.json ]; then git add boxing-day/data/live.json || return 1; fi
  if git diff --cached --quiet; then
    echo "[$(date)] No changes."
    return 0
  fi
  git commit -q -m "Boxing Day live results: $(date -u +%Y-%m-%dT%H:%MZ)" || return 1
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
