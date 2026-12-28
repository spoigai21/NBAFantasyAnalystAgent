#!/usr/bin/env python3
"""Which projections the TOUCHES disagree with — a usage-first screen.

Asked for by the user, 28 Dec 2026: "can u find a way to monitor players whos usage has
been really low in the past 2 weeks when deciding which players i got wrong or missed."

WHY THIS IS A SEPARATE TOOL AND NOT ANOTHER COLUMN ON THE BOARD
---------------------------------------------------------------
`rankings.py` bands on FANTASY POINTS and consults usage only to LABEL a gap it has
already found. So a player whose touches have gone but whose scoring has not fallen far
enough to trip the 3.5-point band is invisible there — and CLAUDE.md rule 32 measured
FADE (usage) at 90% persistence, the strongest signal in the whole file, against 65% for
minutes and 7% for a buy-low. The thing that predicts best is the thing the board is
least able to surface on its own. This screen inverts the order: start from usage, then
ask what the projection says.

TWO NUMBERS, AND THEY ANSWER DIFFERENT QUESTIONS (rule 27)
----------------------------------------------------------
  LEVEL  `usg`        his actual USG%. 20.0 is league average BY DEFINITION, so this
                      says how big a slice of his team he is.
  RATIO  `usg_ratio`  actual over his OWN projected usage. This says whether that slice
                      has MOVED.
A low level on an intact ratio is a small role he has always had — Walker Kessler lives
at 12% and is a top-20 player, because blocks and rebounds at +4/+1 do not need the ball.
A normal level on a collapsed ratio is a big role shrinking. **Never flag on the level
alone**; the level is context, the ratio is the signal.

WHAT IT PRINTS
--------------
  GOT WRONG   touches down (ratio < 0.90) AND the projection still sits above what he
              is actually scoring. The projection has not caught up to a role change.
  MISSED      touches up (ratio > 1.10) AND he is outscoring the projection. A role
              arriving before the forward number notices.
  CONTEXT     the lowest raw usage levels in the league, flagged by whether the ratio
              says the role moved or has always been this size.

⚠ Everything here is a POINTER, never a verdict (rule 30). It says go look; the finding
gets reported in fantasy points, minutes and attempts.

Usage:  python3 fantasy/usage_watch.py [--days 14] [--min-games 4] [--all]
"""
import argparse
import datetime
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "league.db"

USG_DOWN = 0.90   # same cut the form screen uses, chosen for symmetry with minutes
USG_UP = 1.10
GAP = 3.0         # fantasy points between projection and the window before it is worth saying
OUT_FLAGS = {"OUT", "INJURY_RESERVE", "SUSPENSION"}


def window(db, lo, hi):
    return {r["player"]: r for r in db.execute(
        """SELECT player, COUNT(*) n, AVG(fpts) fpts, AVG(usg) usg,
                  AVG(usg_ratio) ur, AVG(min_ratio) mr, AVG(min) mins
           FROM game_grades
           WHERE date >= ? AND date <= ? AND fpts IS NOT NULL
           GROUP BY player""", (lo, hi))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--min-games", type=int, default=4)
    ap.add_argument("--mine", action="store_true", help="only my roster")
    ap.add_argument("--all", action="store_true", help="do not truncate the lists")
    a = ap.parse_args()

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    last = db.execute("SELECT MAX(date) d FROM game_grades").fetchone()["d"]
    end = datetime.date.fromisoformat(last)
    lo = (end - datetime.timedelta(days=a.days - 1)).isoformat()
    plo = (end - datetime.timedelta(days=2 * a.days - 1)).isoformat()
    phi = (end - datetime.timedelta(days=a.days)).isoformat()

    cur, prior = window(db, lo, last), window(db, plo, phi)

    # The projected number is whatever the board last published, overrides included —
    # that is the number the screen is testing, not the raw blend.
    asof = db.execute("SELECT MAX(asof) d FROM rankings").fetchone()["d"]
    board = {r["name"]: r for r in db.execute(
        "SELECT name, projected, current, injury, fantasy_team FROM rankings WHERE asof = ?",
        (asof,))}

    rows = []
    for name, c in cur.items():
        b = board.get(name)
        if not b or c["n"] < a.min_games or c["ur"] is None:
            continue
        if a.mine and "Freaky" not in (b["fantasy_team"] or ""):
            continue
        if (b["injury"] or "") in OUT_FLAGS:
            continue
        p = prior.get(name)
        rows.append(dict(
            name=name, n=c["n"], fpts=c["fpts"], usg=c["usg"], ur=c["ur"], mr=c["mr"],
            mins=c["mins"], proj=b["projected"],
            gap=c["fpts"] - b["projected"],
            dusg=(c["usg"] - p["usg"]) if p and p["usg"] is not None else None,
            mine="Freaky" in (b["fantasy_team"] or ""),
            team=b["fantasy_team"] or "",
        ))

    def show(title, sel, key, note):
        print(f"\n{'=' * 104}\n{title}\n{note}\n{'=' * 104}")
        sel = sorted(sel, key=key)
        if not a.all:
            sel = sel[:18]
        if not sel:
            print("  (none)")
            return
        print(f"  {'PLAYER':<24}{'USG%':>6}{'Δ14':>7}{'touches':>9}{'mins':>7}"
              f"{'fpts':>7}{'proj':>7}{'vs proj':>9}{'g':>3}  TEAM")
        for r in sel:
            d = f"{r['dusg']:+.1f}" if r["dusg"] is not None else "   —"
            star = " ←MINE" if r["mine"] else ""
            print(f"  {r['name']:<24}{r['usg']:>6.1f}{d:>7}{r['ur']:>9.2f}{r['mr']:>7.2f}"
                  f"{r['fpts']:>7.1f}{r['proj']:>7.1f}{r['gap']:>+9.1f}{r['n']:>3}"
                  f"  {r['team'][:16]}{star}")

    print(f"USAGE WATCH — last {a.days} days ({lo} to {last}), {a.min_games}+ games, "
          f"board asof {asof}")
    print("touches = actual USG% over his OWN projected USG%. 1.00 = the role he was "
          "expected to have.\nmins = the same ratio for minutes. Δ14 = change in raw "
          "USG% against the previous 14 days.")

    show("GOT WRONG — touches are DOWN and the projection is still above his scoring",
         [r for r in rows if r["ur"] < USG_DOWN and r["gap"] <= -GAP],
         lambda r: (r["ur"], r["gap"]),
         "Rule 32 measured this at 90% persistence — the strongest signal in the file. "
         "These projections are the ones to cut first.")

    show("MISSED — touches are UP and he is already outscoring the projection",
         [r for r in rows if r["ur"] > USG_UP and r["gap"] >= GAP],
         lambda r: -r["gap"],
         "A role arriving before the forward number noticed. Raise, or buy.")

    show("CONTEXT — lowest raw usage in the league",
         rows, lambda r: r["usg"],
         "⚠ Low LEVEL is not a signal. Read the touches column: near 1.00 means this is "
         "simply a small role he has always had (Kessler at 12% is a top-20 player on "
         "blocks and boards), below 0.90 means it shrank.")
    print()


if __name__ == "__main__":
    main()
