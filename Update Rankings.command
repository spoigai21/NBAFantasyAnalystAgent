#!/bin/bash
# DOUBLE-CLICK THIS IN FINDER to update the board. No terminal commands to remember.
#
# macOS opens .command files in Terminal and runs them, so this is the whole interface:
# double-click, watch it run, read the summary, close the window.
#
# It runs fantasy/nightly.sh, which logs any unlogged slate, grades, re-ranks and
# rebuilds the site data. It is safe to run as often as you like — already-logged
# nights are skipped and an unfinished slate is left alone.
#
# ⚠ IT DOES NOT COMMIT. Changes are left in the working tree for you to stage.
#
# If Finder refuses to open it ("unidentified developer"), right-click > Open once,
# or run:  chmod +x "Update Rankings.command"  &&  xattr -d com.apple.quarantine "Update Rankings.command"
cd "$(dirname "$0")" || exit 1

printf '\033[1m\n  NBA FANTASY — BOARD UPDATE\033[0m\n'
printf '  %s\n\n' "$(date '+%A %d %B %Y, %H:%M')"

./fantasy/nightly.sh "$@"
status=$?

echo
case $status in
  0) printf '\033[32m  ✔ done\033[0m\n' ;;
  3) printf '\033[33m  ⚠ ESPN cookies have expired.\033[0m\n'
     printf '    The slate WAS saved — no data was lost — but grading and ranking were skipped.\n'
     printf '    Refresh ~/.espn-fantasy.env, then double-click this again.\n' ;;
  4) printf '\033[31m  ✘ grading failed — the board was NOT re-ranked, on purpose.\033[0m\n'
     printf '    A half-built game_grades would corrupt every form window.\n'
     printf '    Backup: fantasy/logs/league.db.bak\n' ;;
  *) printf '\033[31m  ✘ failed (exit %s) — see fantasy/logs/\033[0m\n' "$status" ;;
esac

printf '\n  Log: fantasy/logs/nightly-%s.log\n' "$(date +%Y-%m-%d)"
printf '  Press any key to close.\n'
read -r -n 1 -s
