#!/usr/bin/env python3
"""Who moved on the board after a slate, and what they did to deserve it.

    python3 fantasy/movement.py                 # the most recent slate
    python3 fantasy/movement.py 2027-01-01      # a specific night
    python3 fantasy/movement.py --mine          # my roster only
    python3 fantasy/movement.py --all           # everyone who played, not just movers

Asked for by the user, 2 Jan 2027: "is there a way for you to display all the players who
shifted after i do update rankings? like basically there stats from the game how many spots
did they move up down or stay the same and usage as well."

WHAT IT JOINS
  game-log.csv   the box line          (minutes, shots, the counting stats)
  game_grades    usage + fantasy points for that night
  rankings       current_rank on the two most recent boards -> the movement

⚠ MOVEMENT IS A RANK DELTA, NOT A VERDICT. A player can score 50 and drop a spot because
someone else scored 60; a player can sit still at the top because nobody near him played.
Rank change is a leaderboard fact about a whole night, not a statement about the player —
read the points and the usage next to it, which is why they are on the same line.

⚠ USAGE IS A LEVEL, against 20.0 = league average by definition (CLAUDE.md rule 27). It is
NOT the ratio the form screen bands on. A low level with an intact role (Kessler at 12%)
and a collapsed role read identically here, so the column says how big a slice he was that
night and nothing about whether it moved.
"""
import argparse
import csv
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "league.db")
LOG = os.path.join(HERE, "game-log.csv")
MINE = "Freaky"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("date", nargs="?", help="game date YYYY-MM-DD (default: latest graded)")
    ap.add_argument("--mine", action="store_true", help="only my roster")
    ap.add_argument("--all", action="store_true", help="include players who did not move")
    ap.add_argument("--top", type=int, default=40, help="max rows (default 40)")
    ap.add_argument("--json", metavar="PATH",
                    help="write site/movement.json instead of printing (feeds the site panel)")
    a = ap.parse_args()

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row

    date = a.date or db.execute("SELECT MAX(date) d FROM game_grades").fetchone()["d"]
    # ⚠ PICK THE BOARDS AROUND THE GAME, not simply the two newest. Boards are stamped
    # with the RUN date, and a re-run on a day with no new games produces a second board
    # identical to the first — comparing those two shows every player unmoved and looks
    # like a bug. The meaningful pair is: the first board built on or after the slate
    # (which contains it) against the last board built before it (which does not).
    now = db.execute("SELECT MIN(asof) a FROM rankings WHERE asof >= ?", (date,)).fetchone()["a"]
    prev = db.execute("SELECT MAX(asof) a FROM rankings WHERE asof < ?", (date,)).fetchone()["a"]
    if not now or not prev:
        sys.exit(f"need a board before and after {date} — have "
                 f"{'no later board' if not now else 'no earlier board'}")

    cur = {r["name"]: r for r in db.execute(
        "SELECT name, fantasy_team, current, current_rank, projected, projected_rank "
        "FROM rankings WHERE asof=?", (now,))}
    old = {r["name"]: r for r in db.execute(
        "SELECT name, current, current_rank FROM rankings WHERE asof=?", (prev,))}
    grades = {r["player"]: r for r in db.execute(
        "SELECT player, min, fpts, usg FROM game_grades WHERE date=?", (date,))}
    # Season-average USAGE per player, so the usage column can be coloured against HIS
    # OWN baseline exactly as fantasy points are. A league-wide 20.0 would mark every
    # high-usage guard green and every Kessler-type red every single night, which says
    # nothing about whether anything actually changed for him.
    usg_avg = {r["player"]: r["u"] for r in db.execute(
        "SELECT player, AVG(usg) u FROM game_grades WHERE usg IS NOT NULL GROUP BY player")}

    lines, career = {}, {}
    with open(LOG) as fh:
        for r in csv.DictReader(fh):
            if r["date"] == date:
                lines[r["player"]] = r
            # Running season totals per player, for the per-category baselines below.
            # ⚠ game-log.csv only holds games played while a player was rostered in THIS
            # league (rule 27's mid-season-pickup hole), so a late add's average rests on
            # a subset. Fears is 0.63 covered and Aaron Gordon was 0.46. The colour is a
            # POINTER, not a verdict, so a slightly soft baseline is acceptable — but do
            # not quote these averages as season figures.
            acc = career.setdefault(r["player"], {c: 0.0 for c in
                ("n", "fgm", "fga", "pts", "reb", "ast", "stl", "blk", "tov")})
            acc["n"] += 1
            for c in ("fgm", "fga", "pts", "reb", "ast", "stl", "blk", "tov"):
                try:
                    acc[c] += float(r[c] or 0)
                except ValueError:
                    pass
    if not lines:
        sys.exit(f"no game-log rows for {date}")

    # ⚠ WINDOWS ARE THE USER'S, 2 Jan 2027, and each is measured against the PLAYER'S OWN
    # average — "if its bad that means 5 percentage points below and within 5 percentage
    # points is normal". He specified fg/pts/ast/stl/blk/tov; REB he did not, so 2 is my
    # choice (assists scale) and is flagged as such rather than presented as his.
    # ⚠⚠ TURNOVERS ARE INVERTED: more than usual is BAD. Every other category reads the
    # other way, and wiring tov like the rest would paint a sloppy night green.
    WINDOW = {"fg": 5.0, "pts": 3.0, "reb": 2.0, "ast": 2.0, "stl": 1.0, "blk": 1.0,
              "tov": 2.0}
    INVERTED = {"tov"}

    def band(key, actual, avg):
        if actual is None or avg is None:
            return "mid"
        d = actual - avg
        if key in INVERTED:
            d = -d
        w = WINDOW[key]
        return "good" if d >= w else ("bad" if d <= -w else "mid")

    rows = []
    for name, ln in lines.items():
        c, o = cur.get(name), old.get(name)
        if not c:
            continue                      # played but not on the board (unrostered)
        if a.mine and MINE not in (c["fantasy_team"] or ""):
            continue
        g = grades.get(name)
        # per-category baseline and band for this player
        tot = career.get(name) or {"n": 0}
        n = tot.get("n", 0) or 0
        avgs, bands = {}, {}
        if n:
            avgs["fg"] = round(100.0 * tot["fgm"] / tot["fga"], 1) if tot["fga"] else None
            for cat in ("pts", "reb", "ast", "stl", "blk", "tov"):
                avgs[cat] = round(tot[cat] / n, 1)
            fga_now = int(ln["fga"] or 0)
            now_fg = round(100.0 * int(ln["fgm"] or 0) / fga_now, 1) if fga_now else None
            bands["fg"] = band("fg", now_fg, avgs["fg"])
            for cat in ("pts", "reb", "ast", "stl", "blk", "tov"):
                bands[cat] = band(cat, float(ln[cat] or 0), avgs[cat])
        # Positive = moved UP the board (rank 80 -> 65 is +15).
        delta = (o["current_rank"] - c["current_rank"]) if o and o["current_rank"] else None
        rows.append({
            "name": name, "team": (c["fantasy_team"] or "—"),
            "pro": ln["pro_team"], "opp": ln["opp"],
            "min": int(ln["min"]), "fpts": float(ln["fpts"]),
            "pts": ln["pts"], "reb": ln["reb"], "ast": ln["ast"],
            "stl": ln["stl"], "blk": ln["blk"], "tov": ln["tov"],
            "fg": f'{ln["fgm"]}-{ln["fga"]}',
            "usg": (g["usg"] if g and g["usg"] is not None else None),
            "rank": c["current_rank"], "was": (o["current_rank"] if o else None),
            "delta": delta,
            "val": c["current"], "dval": (c["current"] - o["current"]) if o else None,
            # HIS OWN season average, and the night measured against it. The page colours
            # on this, not on a league-wide number: 30 points is a good night for
            # Murray-Boyles and a bad one for Giannis (CLAUDE.md rule 27's whole premise).
            # `was` is the rank BEFORE this slate, so `val` here is the post-slate average,
            # which already contains tonight — close enough at 25+ games, and it is the
            # number the user sees on the board.
            "avg": round(c["current"], 1),
            "vsAvg": round(float(ln["fpts"]) - c["current"], 1),
            "avgUsg": (round(usg_avg[name], 1) if usg_avg.get(name) is not None else None),
            "b": bands, "a": avgs,
            "usgVsAvg": (round(g["usg"] - usg_avg[name], 1)
                         if g and g["usg"] is not None and usg_avg.get(name) is not None
                         else None),
        })

    rows.sort(key=lambda r: (-(r["delta"] or 0), -r["fpts"]))

    # The site gets EVERY player who played, movers flagged, so the page can filter
    # client-side without another request. Printing keeps the movers-only default.
    if a.json:
        import json as _json
        payload = {
            "slate": date, "from": prev, "to": now,
            "played": len(lines),
            "moved": sum(1 for r in rows if r["delta"]),
            "players": [
                {k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items()}
                for r in rows
            ],
        }
        with open(a.json, "w") as fh:
            _json.dump(payload, fh, separators=(",", ":"))
        print(f"wrote {a.json}  ({len(rows)} players, {payload['moved']} moved, slate {date})")
        return

    if not a.all:
        rows = [r for r in rows if r["delta"] not in (0, None)]

    scope = "MY ROSTER" if a.mine else "ALL ROSTERED PLAYERS"
    print(f"\nBOARD MOVEMENT — slate of {date}   ({scope})")
    print(f"boards compared: {prev} -> {now}   ·   "
          f"{'movers only' if not a.all else 'everyone who played'}")
    print("positive = moved UP.  usage: 20.0 is league average.  ⚠ a rank move is a "
          "leaderboard fact,\nnot a verdict — read the points and usage beside it.\n")
    head = (f"  {'PLAYER':<24}{'MIN':>4}{'FG':>7}{'PTS':>5}{'REB':>4}{'AST':>4}"
            f"{'ST':>3}{'BK':>3}{'TO':>3}{'FPTS':>7}{'USG':>6}{'RANK':>6}{'MOVE':>7}  TEAM")
    print(head)
    print("  " + "-" * (len(head) - 2))
    for r in rows[: a.top]:
        mv = "—" if not r["delta"] else f"{r['delta']:+d}"
        arrow = "" if not r["delta"] else (" ▲" if r["delta"] > 0 else " ▼")
        was = f"{r['was']}→{r['rank']}" if r["was"] else str(r["rank"])
        usg = f"{r['usg']:.1f}" if r["usg"] is not None else "—"
        print(f"  {r['name']:<24}{r['min']:>4}{r['fg']:>7}{r['pts']:>5}{r['reb']:>4}"
              f"{r['ast']:>4}{r['stl']:>3}{r['blk']:>3}{r['tov']:>3}{r['fpts']:>7.1f}"
              f"{usg:>6}{was:>8}{mv:>6}{arrow}  {r['team'][:18]}")

    moved = [r for r in rows if r["delta"]]
    if moved:
        up = sum(1 for r in moved if r["delta"] > 0)
        print(f"\n  {len(lines)} played · {len(moved)} moved · {up} up · {len(moved)-up} down")
    if not a.all and not moved:
        print("  (nobody moved — run with --all to see everyone who played)")
    print()


if __name__ == "__main__":
    main()
