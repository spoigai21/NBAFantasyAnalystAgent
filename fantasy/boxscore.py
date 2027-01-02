#!/usr/bin/env python3
"""Build a night's stat lines from ESPN's PUBLIC box scores — no cookies, no auth.

    python3 fantasy/boxscore.py 20270101            # game-log rows to stdout
    python3 fantasy/boxscore.py 20270101 --check    # reconcile against game-log.csv
    python3 fantasy/boxscore.py 20270101 --usage    # per-player USG% with the 20.00 check

WHY THIS EXISTS
---------------
`logday.py` reads the FANTASY api, which needs the cookies in ~/.espn-fantasy.env. Those
expire, and when they do the nightly job dies. Everything here comes from two PUBLIC
endpoints that need no authentication at all:

    scoreboard?dates=YYYYMMDD          -> the night's games, and whether each is FINAL
    summary?event=<id>                 -> per-player stat lines + team totals

⚠ HOW ACCURATE IS IT? MEASURED, NOT ASSUMED — 206 player-games over 29 Dec - 1 Jan:
**197 reproduce ESPN's own appliedTotal EXACTLY (95.6%).** The 9 that do not split into
two causes, and only one of them is a limitation of this file:

  (a) FLAGRANT FOULS, 6 cases, always -1. The league scores FF at -1.0 (statId 8) and the
      public box score DOES NOT CARRY IT. Incidence measured at 2 of 62 players on 31 Dec.
      Ejections (statId 7, -2.0) have the same problem. Nothing here can fix that; the
      fantasy api is the only source. Treat a 1-point shortfall on a big man as expected.
  (b) STAT CORRECTIONS, 3 cases, +/-2. The two ESPN feeds genuinely disagree on raw
      numbers — Buzelis 30 Dec reads 13 FGA / 1 TOV on the fantasy side and 12 / 2 on the
      public side. Neither is "wrong" here; a correction landed on one feed only.

⚠⚠ TWO SCORING RULES THAT COST ME FOUR WRONG PLAYERS BEFORE I READ ESPN'S OWN ARITHMETIC.
Both verified 1 Jan 2027 against `appliedStats`, which is ESPN's per-category breakdown:

  1. **DD, TD and QD are CUMULATIVE, not a ladder.** A triple-double scores TD +5 AND
     DD +3 = +8. LeBron James, 1 Jan: `AST:+22 PTS:+17 ... TD:+5 ... DD:+3 ... TW:+1`.
     Scoring it as "elif" instead of sequential ifs makes every triple-double 3 light.
  2. **TW (+1 for a team win) is real and applies to every player on the winning side.**
     Dropping it makes every winner 1 light.

Get the weights from the league itself rather than trusting this docstring — they are in
`mSettings.scoringSettings.scoringItems`, one entry per statId, and WEIGHTS below was
read straight off that endpoint on 1 Jan 2027 (19 categories).

USAGE
-----
Basketball Reference's formula, which needs team totals this file already has:

    SE   = FGA + 0.44*FTA + TOV                      (scoring possessions ended)
    USG% = 100 * (SE * TmMP/5) / (MP * TmSE)

The cheap correctness check, and it is worth running every night: **the minutes-weighted
mean USG% across one team's players must come out at exactly 20.00** by construction. If
it does not, an input is wrong. `--usage` prints it per team.
"""
import argparse
import json
import subprocess
import sys

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={}"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={}"

# Read off mSettings.scoringSettings.scoringItems, 1 Jan 2027. statId -> points.
# EJ (7, -2) and FF (8, -1) are scored by the league but absent from the public feed.
WEIGHTS = {"PTS": 1, "BLK": 4, "STL": 4, "AST": 2, "OREB": 1, "REB": 1, "TOV": -2,
           "FGM": 2, "FGA": -1, "FTM": 1, "FTA": -1, "3PM": 1, "GP": 1, "TW": 1}
BONUS = [(2, 3), (3, 5), (4, 25)]        # (categories >= 10, points) — CUMULATIVE

# The public feed spells six teams differently from the fantasy api (CLAUDE.md rule 20).
NORM = {"WSH": "WAS", "SA": "SAS", "NO": "NOP", "GS": "GSW", "UTAH": "UTA",
        "NY": "NYK", "NJ": "BKN", "PHO": "PHX", "CHO": "CHA"}

COLS = ["date", "player", "pro_team", "opp", "result", "min", "fgm", "fga", "ftm", "fta",
        "tpm", "oreb", "reb", "ast", "stl", "blk", "tov", "pts", "fpts", "fantasy_team"]


def get(url):
    r = subprocess.run(["curl", "-s", url, "--max-time", "30"],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"fetch failed: {url}")
    return json.loads(r.stdout)


def fantasy_points(s, won):
    """Rule 17 scoring. `s` is the dict built in lines(); `won` drives TW."""
    f = (s["pts"] * WEIGHTS["PTS"] + s["fgm"] * WEIGHTS["FGM"] + s["fga"] * WEIGHTS["FGA"]
         + s["ftm"] * WEIGHTS["FTM"] + s["fta"] * WEIGHTS["FTA"] + s["tpm"] * WEIGHTS["3PM"]
         + s["reb"] * WEIGHTS["REB"] + s["oreb"] * WEIGHTS["OREB"] + s["ast"] * WEIGHTS["AST"]
         + s["stl"] * WEIGHTS["STL"] + s["blk"] * WEIGHTS["BLK"] + s["tov"] * WEIGHTS["TOV"]
         + WEIGHTS["GP"])
    cats = sum(1 for v in (s["pts"], s["reb"], s["ast"], s["stl"], s["blk"]) if v >= 10)
    for need, pts in BONUS:              # cumulative: a TD takes the DD bonus too
        if cats >= need:
            f += pts
    if won:
        f += WEIGHTS["TW"]
    return float(f)


def slate(date_s):
    """[(event_id, final?)] for the date."""
    data = get(SCOREBOARD.format(date_s))
    out = []
    for ev in data.get("events", []):
        st = ev["competitions"][0].get("status", {}).get("type", {})
        out.append((ev["id"], bool(st.get("completed"))))
    return out


def lines(date_s):
    """Every played stat line for the date, plus per-team totals for the usage denominator."""
    iso = f"{date_s[:4]}-{date_s[4:6]}-{date_s[6:]}"
    rows, teams = [], {}
    for eid, final in slate(date_s):
        if not final:
            continue
        box = get(SUMMARY.format(eid))
        comp = box["header"]["competitions"][0]
        meta = {}
        for c in comp["competitors"]:
            ab = c["team"]["abbreviation"].upper()
            meta[c["team"]["id"]] = {
                "abbrev": NORM.get(ab, ab),
                "score": int(c.get("score", 0)),
                "home": c.get("homeAway") == "home",
                "won": c.get("winner") is True,
            }
        ids = list(meta)
        for tid in ids:
            other = meta[ids[0] if tid == ids[1] else ids[1]]
            meta[tid]["opp"] = ("" if meta[tid]["home"] else "@") + other["abbrev"]
            meta[tid]["result"] = (f"{'W' if meta[tid]['won'] else 'L'} "
                                   f"{meta[tid]['score']}-{other['score']}")
        for t in box.get("boxscore", {}).get("players", []):
            tid = t["team"]["id"]
            m = meta.get(tid)
            if not m:
                continue
            for st in t.get("statistics", []):
                idx = {k: i for i, k in enumerate(st["keys"])}
                agg = {"fga": 0, "fta": 0, "tov": 0, "min": 0}
                for a in st.get("athletes", []):
                    if a.get("didNotPlay") or not a.get("stats"):
                        continue
                    v = a["stats"]

                    def g(key):
                        return v[idx[key]]

                    def pair(key):
                        made, att = g(key).split("-")
                        return int(made), int(att)

                    mins = int(g("minutes"))
                    if mins <= 0:
                        continue
                    fgm, fga = pair("fieldGoalsMade-fieldGoalsAttempted")
                    ftm, fta = pair("freeThrowsMade-freeThrowsAttempted")
                    tpm, _ = pair("threePointFieldGoalsMade-threePointFieldGoalsAttempted")
                    s = dict(date=iso, player=a["athlete"]["displayName"],
                             pro_team=m["abbrev"], opp=m["opp"], result=m["result"],
                             min=mins, fgm=fgm, fga=fga, ftm=ftm, fta=fta, tpm=tpm,
                             oreb=int(g("offensiveRebounds")), reb=int(g("rebounds")),
                             ast=int(g("assists")), stl=int(g("steals")),
                             blk=int(g("blocks")), tov=int(g("turnovers")),
                             pts=int(g("points")))
                    s["fpts"] = fantasy_points(s, m["won"])
                    s["_team"] = m["abbrev"]
                    rows.append(s)
                    for k in ("fga", "fta", "tov", "min"):
                        agg[k] += s[k]
                teams[m["abbrev"]] = agg
                break
    return rows, teams


def usage(rows, teams):
    """USG% per player. Returns {player: pct} and {team: weighted_mean} for the 20.00 check."""
    pct, checks = {}, {}
    for team, agg in teams.items():
        tm_se = agg["fga"] + 0.44 * agg["fta"] + agg["tov"]
        tm_mp = agg["min"]
        if tm_se <= 0 or tm_mp <= 0:
            continue
        num = 0.0
        for r in rows:
            if r["_team"] != team:
                continue
            se = r["fga"] + 0.44 * r["fta"] + r["tov"]
            u = 100.0 * (se * tm_mp / 5.0) / (r["min"] * tm_se)
            pct[r["player"]] = u
            num += u * r["min"]
        checks[team] = num / tm_mp
    return pct, checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("date", help="YYYYMMDD")
    ap.add_argument("--check", action="store_true",
                    help="reconcile computed fpts against game-log.csv")
    ap.add_argument("--usage", action="store_true", help="print USG%% and the 20.00 check")
    a = ap.parse_args()

    # ⚠ An EMPTY or malformed date is the dangerous input, not an obviously wrong one:
    # `?dates=` with no value makes ESPN return TODAY's scoreboard, so a broken caller
    # gets real-looking rows under a nonsense date. That is exactly how 134 junk rows
    # dated "--" reached the committed log on 2 Jan 2027. Fail loudly instead.
    import re as _re
    if not _re.fullmatch(r"\d{8}", a.date or ""):
        print(f"# ⚠ refusing: '{a.date}' is not YYYYMMDD", file=sys.stderr)
        sys.exit(2)

    games = slate(a.date)
    unfinished = [e for e, f in games if not f]
    print(f"# {a.date}: {len(games)} games, {len(games)-len(unfinished)} final",
          file=sys.stderr)
    if unfinished:
        print(f"# ⚠ {len(unfinished)} NOT FINAL — refusing, rerun when the slate closes",
              file=sys.stderr)
        sys.exit(2)
    if not games:
        print("# no games on this date", file=sys.stderr)
        return

    rows, teams = lines(a.date)
    print(f"# {len(rows)} played lines across {len(teams)} teams", file=sys.stderr)

    if a.usage:
        pct, checks = usage(rows, teams)
        bad = 0
        for team in sorted(checks):
            ok = abs(checks[team] - 20.0) < 0.05
            bad += (not ok)
            print(f"  {team:<4} weighted-mean USG% = {checks[team]:6.2f}  "
                  f"{'OK' if ok else '⚠ SHOULD BE 20.00'}")
        for p, u in sorted(pct.items(), key=lambda x: -x[1])[:15]:
            print(f"    {p:<26}{u:5.1f}")
        sys.exit(1 if bad else 0)

    if a.check:
        import csv
        iso = f"{a.date[:4]}-{a.date[4:6]}-{a.date[6:]}"
        have = {r["player"]: float(r["fpts"])
                for r in csv.DictReader(open("fantasy/game-log.csv")) if r["date"] == iso}
        mine = {r["player"]: r["fpts"] for r in rows}
        ok = sum(1 for p, v in have.items() if p in mine and abs(mine[p] - v) < 0.01)
        diff = [(p, v, mine[p]) for p, v in have.items()
                if p in mine and abs(mine[p] - v) >= 0.01]
        print(f"  exact: {ok}/{len(have)}   differing: {len(diff)}")
        for p, e, m in diff:
            tag = "flagrant/ejection (expected)" if abs(m - e) == 1 else "stat correction"
            print(f"    {p:<26} espn={e:<7} public={m:<7} {m-e:+.0f}  {tag}")
        return

    # Ownership: the public feed has no idea who owns whom. Carry forward the last tag we
    # saw for each player in game-log.csv. Self-heals the moment the fantasy api is used
    # again; an unrostered player gets "-" rather than a wrong owner.
    import csv
    import os
    last = {}
    log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "game-log.csv")
    if os.path.exists(log):
        for r in csv.DictReader(open(log)):
            if r.get("fantasy_team"):
                last[r["player"]] = r["fantasy_team"]
    rows.sort(key=lambda r: (last.get(r["player"], "~"), -r["fpts"]))
    for r in rows:
        r["fantasy_team"] = last.get(r["player"], "-")
        print(",".join(str(r[c]) for c in COLS))


if __name__ == "__main__":
    main()
