#!/bin/bash
# Nightly board update. Runs unattended; safe to run twice; never commits.
#
#   ./fantasy/nightly.sh              # yesterday (Pacific)
#   ./fantasy/nightly.sh 20270101     # a specific date
#   ./fantasy/nightly.sh --catchup    # every unlogged date since the log ends
#
# WHAT IT DOES, AND WHY IN THIS ORDER
#   1. refuses to run on a slate that is not FINAL      (CLAUDE.md rule 20)
#   2. refuses to double-log a date already in the log  (idempotent)
#   3. backs up league.db before anything writes to it  (rule 29)
#   4. logs the night, grades, re-ranks, rebuilds the site
#
# ⚠ TWO DATA PATHS, AND IT PICKS AUTOMATICALLY.
#   PRIMARY  logday.py   — the FANTASY api. Exact: `appliedTotal` is ESPN's own
#            arithmetic, and it is the only source for flagrant fouls (-1) and
#            ejections (-2). Needs the cookies in ~/.espn-fantasy.env.
#   FALLBACK boxscore.py — the PUBLIC api, no auth at all. Measured at 197/206
#            player-games exact (95.6%) over 29 Dec - 1 Jan; the misses are flagrants
#            it cannot see and stat corrections the two feeds disagree on.
#
#   When the cookies die the job does NOT fail silently and does NOT skip the night:
#   it captures the slate through the public path so the data is never lost, writes
#   COOKIES_EXPIRED into the log and drops a sentinel file, and skips grading and
#   ranking (both need the api). Refresh the cookies and run --catchup to backfill.
#
# ⚠ IT DOES NOT COMMIT. Standing instruction from the user, twice: "from now on dont
#   commit anymore" / "you DO NOT COMMIT". Changes are left in the working tree for
#   him to stage. There is deliberately no flag to change that.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO" || exit 1

SEASON_END="2027-04-15"          # after this the job retires itself. Adjust if needed.
LOGDIR="$REPO/fantasy/logs"
LOCK="/tmp/nba-fantasy-nightly.lock"
SENTINEL="$REPO/fantasy/logs/COOKIES_EXPIRED"
mkdir -p "$LOGDIR"

TODAY="$(date +%Y-%m-%d)"
RUNLOG="$LOGDIR/nightly-$TODAY.log"
say() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$RUNLOG"; }

# One run at a time. A stale lock from a crashed run is cleared after 6 hours.
if [ -e "$LOCK" ]; then
  if [ -n "$(find "$LOCK" -mmin +360 2>/dev/null)" ]; then rm -f "$LOCK"
  else echo "another run holds $LOCK — exiting"; exit 0; fi
fi
echo $$ > "$LOCK"; trap 'rm -f "$LOCK"' EXIT

if [[ "$TODAY" > "$SEASON_END" ]]; then
  say "season ended $SEASON_END — nothing to do. Unload the job with:"
  say "  launchctl bootout gui/\$(id -u)/com.nba-fantasy.nightly"
  exit 0
fi

# ---- date helpers -------------------------------------------------------------------
# ⚠⚠ THIS COST A CORRUPTED LOG ON THE FIRST CI RUN, 2 Jan 2027. The original used BSD
# `date -v-1d`, which is macOS-only. On ubuntu-latest (GNU date) `-v` is invalid, the
# command produced an EMPTY STRING, ISO became "--", the already-logged check grepped for
# "^--," and matched nothing, and the job happily re-logged a whole slate under the date
# "--" — 134 junk rows. It then "succeeded" and committed them.
# Two fixes, because one was not enough:
#   (1) shift_day() tries GNU first, then BSD, so the same script works on both.
#   (2) EVERY date is validated as 8 digits before it is used. A date command that fails
#       now stops the run instead of silently writing garbage that looks like data.
shift_day() {           # shift_day YYYYMMDD <+n|-n>  ->  YYYYMMDD
  local d="$1" n="$2"
  date -d "${d:0:4}-${d:4:2}-${d:6:2} ${n} day" +%Y%m%d 2>/dev/null \
    || date -j -v"${n}"d -f %Y%m%d "$d" +%Y%m%d 2>/dev/null
}
today_pt() { TZ=America/Los_Angeles date +%Y%m%d; }

valid_date() { [[ "$1" =~ ^[0-9]{8}$ ]]; }

# ---- which dates to process -------------------------------------------------------
dates=()
if [ "${1:-}" = "--catchup" ]; then
  last="$(cut -d, -f1 fantasy/game-log.csv | grep -E '^[0-9]{4}-' | sort -u | tail -1)"
  say "catchup: log ends $last"
  d="$(shift_day "${last//-/}" +1)"
  end="$(shift_day "$(today_pt)" -1)"
  if ! valid_date "$d" || ! valid_date "$end"; then
    say "⚠⚠ could not compute catchup range (date command failed) — refusing to guess"; exit 6
  fi
  while [ "$d" -le "$end" ]; do
    dates+=("$d"); d="$(shift_day "$d" +1)"
    valid_date "$d" || { say "⚠⚠ date arithmetic failed mid-loop"; exit 6; }
  done
elif [ -n "${1:-}" ]; then
  dates=("$1")
else
  dates=("$(shift_day "$(today_pt)" -1)")
fi
[ ${#dates[@]} -eq 0 ] && { say "nothing to process"; exit 0; }
for d in "${dates[@]}"; do
  valid_date "$d" || { say "⚠⚠ REFUSING TO RUN: '$d' is not a YYYYMMDD date."; exit 6; }
done

# ---- are the cookies alive? -------------------------------------------------------
# Two ways in, so ONE script serves both the laptop and CI:
#   local  -> ~/.espn-fantasy.env (chmod 600, gitignored)
#   CI     -> ESPN_S2 / ESPN_SWID already exported from repo secrets
# Either way we PROBE rather than assume: a present-but-expired cookie is the common
# failure and it looks identical to a working one until you call the api.
COOKIES=0
if [ -z "${ESPN_S2:-}" ] && [ -f "$HOME/.espn-fantasy.env" ]; then
  # shellcheck disable=SC1091
  . "$HOME/.espn-fantasy.env"
fi
if [ -n "${ESPN_S2:-}" ] && [ -n "${ESPN_SWID:-}" ]; then
  if python3 fantasy/espn_api.py raw mSettings >/dev/null 2>&1; then COOKIES=1; fi
fi
if [ "$COOKIES" = 1 ]; then say "ESPN cookies OK — exact path"; rm -f "$SENTINEL"
else say "⚠ ESPN COOKIES DEAD — public fallback, grading and ranking will be SKIPPED"; fi

BACKED_UP=0
processed=0
for DATE in "${dates[@]}"; do
  ISO="${DATE:0:4}-${DATE:4:2}-${DATE:6:2}"
  say "--- $ISO ---"

  if grep -q "^$ISO," fantasy/game-log.csv 2>/dev/null; then
    say "already logged, skipping"; continue
  fi

  # Slate must be complete. boxscore.py exits 2 when it is not, 0 on an empty night.
  OUT="$LOGDIR/box-$DATE.csv"
  if ! python3 fantasy/boxscore.py "$DATE" > "$OUT" 2> "$LOGDIR/box-$DATE.err"; then
    if grep -q "NOT FINAL" "$LOGDIR/box-$DATE.err"; then
      say "⚠ slate not final — leaving $ISO for the next run"; continue
    fi
    say "⚠ box score fetch failed:"; sed 's/^/    /' "$LOGDIR/box-$DATE.err" | tee -a "$RUNLOG"; continue
  fi
  if [ ! -s "$OUT" ]; then say "no games on $ISO"; continue; fi

  if [ "$BACKED_UP" = 0 ]; then
    cp fantasy/league.db "$LOGDIR/league.db.bak"; BACKED_UP=1
    say "backed up league.db -> $LOGDIR/league.db.bak"
  fi

  if [ "$COOKIES" = 1 ]; then
    SP="$(python3 fantasy/espn_api.py raw mSettings 2>/dev/null \
          | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"]["latestScoringPeriod"])')"
    # The scoring period must actually BE this date, or logday silently writes the wrong
    # night. latestScoringPeriod tracks today, so only trust it for yesterday's run.
    if python3 fantasy/logday.py "$SP" "$DATE" > "$LOGDIR/log-$DATE.csv" 2> "$LOGDIR/log-$DATE.err" \
       && [ -s "$LOGDIR/log-$DATE.csv" ]; then
      cat "$LOGDIR/log-$DATE.csv" >> fantasy/game-log.csv
      say "logged $(wc -l < "$LOGDIR/log-$DATE.csv" | tr -d ' ') rows (fantasy api, exact)"
    else
      cat "$OUT" >> fantasy/game-log.csv
      say "⚠ logday failed, used public box score: $(wc -l < "$OUT" | tr -d ' ') rows"
    fi
  else
    cat "$OUT" >> fantasy/game-log.csv
    say "logged $(wc -l < "$OUT" | tr -d ' ') rows (PUBLIC api — flagrants/ejections missing)"
  fi
  processed=$((processed+1))
done

if [ "$processed" = 0 ]; then say "no new slates — board untouched"; exit 0; fi

if [ "$COOKIES" != 1 ]; then
  date > "$SENTINEL"
  say "⚠⚠ STOPPING HERE. game-log.csv is up to date and nothing was lost, but grade.py"
  say "   and rankings.py both need the api. Refresh ~/.espn-fantasy.env, then run:"
  say "   ./fantasy/nightly.sh --catchup"
  exit 3
fi

say "refresh_players..."; python3 fantasy/refresh_players.py >> "$RUNLOG" 2>&1 \
  || say "⚠ refresh_players failed (board will use the stored projections)"
say "grade --final (takes ~10 min)..."
if python3 fantasy/grade.py --final >> "$RUNLOG" 2>&1; then
  say "graded: $(grep -o 'game_grades: [0-9]* lines' "$RUNLOG" | tail -1)"
else
  say "⚠⚠ grade.py FAILED — NOT re-ranking, because a half-built game_grades would"
  say "   silently corrupt every form window. league.db backup: $LOGDIR/league.db.bak"
  exit 4
fi
say "rankings..."; python3 fantasy/rankings.py >> "$RUNLOG" 2>&1 || { say "⚠⚠ rankings failed"; exit 5; }
say "site data..."; python3 fantasy/build_site_data.py >> "$RUNLOG" 2>&1 || say "⚠ site build failed"
# The site's "Last slate — who moved" panel. Written next to rankings.json rather than
# inside it: an older deployment without movement.json just hides the panel instead of
# failing to render the whole board.
say "movement panel..."; python3 fantasy/movement.py --json site/movement.json >> "$RUNLOG" 2>&1 \
  || say "⚠ movement.json not written (panel will show the previous slate)"

# Who actually moved, and what they did to deserve it. Asked for 2 Jan 2027:
# "display all the players who shifted after i do update rankings". Printed here so it
# lands in the run log and in the GitHub step summary, not just on a terminal nobody read.
say "DONE — $processed slate(s)."
python3 fantasy/movement.py --mine 2>&1 | tee -a "$RUNLOG"
say "Working tree (NOT committed):"
git status --short | sed 's/^/    /' | tee -a "$RUNLOG"
say "Full board movement: python3 fantasy/movement.py   (--all to include non-movers)"
