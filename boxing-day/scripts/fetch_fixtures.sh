#!/bin/bash
# Runs fetch_boxing_day.py and pushes the result. Started by the home Pi's cron
# (boxing-day/README.md, "The Pi's cron"):
#   fetch_fixtures.sh           Dec 25: fixtures + eligible players, opens the round
#   fetch_fixtures.sh players   Dec 26, morning: players' points and injuries only
#
# Like live_results.sh, only run this in a clone of its own (~/boxing-day-live
# on the Pi): every attempt first resets the clone to what's on GitHub.
set -u
if [ "${LIVE_CLONE:-}" != "1" ]; then
  echo "Refusing to run: this resets the clone it's in to origin/main. Set LIVE_CLONE=1 if that's what you want."
  exit 1
fi
case "${1:-}" in
  "") unset PLAYERS_ONLY ;;
  players) export PLAYERS_ONLY=1 ;;
  *) echo "Unknown argument: $1 (only 'players' or nothing)"; exit 1 ;;
esac

attempt() {
  git fetch -q origin main && git reset -q --hard origin/main || return 1
  (cd boxing-day && timeout 240 python3 scripts/fetch_boxing_day.py) || return 1
  git add boxing-day/data/matches.csv boxing-day/data/eligible-players.csv boxing-day/data/current-season.txt || return 1
  if git diff --cached --quiet; then
    echo "[$(date)] No changes."
    return 0
  fi
  git commit -q -m "Fetch Boxing Day fixtures + eligible players: $(date -u +%Y)" || return 1
  git push -q origin HEAD:main || return 1   # someone else pushed meanwhile: start over from theirs
  echo "[$(date)] Pushed update."
}

# a function, so bash has read the whole file before the reset can replace it
main() {
  cd "$(dirname "$0")/../.." || exit 1
  # nobody can submit until this has worked, so keep trying for about an hour
  for wait in 10 60 300 900 1800 0; do
    attempt && exit 0
    sleep "$wait"
  done
  echo "[$(date)] FAILED after 6 attempts."
  exit 1
}
main
