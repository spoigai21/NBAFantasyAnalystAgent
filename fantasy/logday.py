#!/usr/bin/env python3
"""Emit game-log.csv rows for one scoring period.

    . ~/.espn-fantasy.env && python3 fantasy/logday.py <SP> <YYYYMMDD> >> fantasy/game-log.csv

⚠ THIS SCRIPT USED TO LIVE ONLY IN A SESSION SCRATCHPAD AND WAS LOST TWICE.
CLAUDE.md's "Errors and fixes" records a session that went looking for it in
`fantasy/` and did not find it. It is in the repo now. Do not move it back.

Two things it gets right that a hand-rolled version will not:

1. `fetch(..., scoring_period=SP)` is REQUIRED. Without it ESPN serves only the
   current period's splits and an older period comes back EMPTY — indistinguishable
   from "nobody played". See the warning in espn_api.fetch().
2. The fantasy_team tag is keyed on ESPN **TEAM ID**, never on `abbrev`. Teams 6
   and 7 both carry abbrev `SST`, which silently mixed 112 rows of two managers'
   players together before it was caught on 25 Dec 2026.

Stat ids are build_stats.py's CAT map, verified against ESPN's own per-unit weights.
`fpts` is ESPN's `appliedTotal` — authoritative, not hand-computed.

Rows with 0 minutes are NOT emitted (a DNP is not a game line); they are listed on
stderr so the count can be eyeballed against the slate.
"""
import json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from espn_api import fetch

# ESPN fantasy team id -> the tag used in game-log.csv. Keyed on ID, never abbrev.
TAG = {1: "SLL", 2: "WSS", 3: "IQ", 4: "YHT", 5: "TTT",
       6: "FreakyAlien", 7: "SPA", 8: "TBC", 9: "TopG"}

PRO = {1: "ATL", 2: "BOS", 3: "NOP", 4: "CHI", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET",
       9: "GSW", 10: "HOU", 11: "IND", 12: "LAC", 13: "LAL", 14: "MIA", 15: "MIL",
       16: "MIN", 17: "BKN", 18: "NYK", 19: "ORL", 20: "PHI", 21: "PHX", 22: "POR",
       23: "SAC", 24: "SAS", 25: "OKC", 26: "UTA", 27: "WAS", 28: "TOR", 29: "MEM",
       30: "CHA"}

# The public scoreboard spells six teams differently from the fantasy API. A mismatch
# here silently drops players out of "who played today" (CLAUDE.md rule 20).
NORM = {"WSH": "WAS", "SA": "SAS", "NO": "NOP", "GS": "GSW", "UTAH": "UTA",
        "NY": "NYK", "NJ": "BKN", "PHO": "PHX", "CHO": "CHA"}

CAT = {0: "pts", 1: "blk", 2: "stl", 3: "ast", 4: "oreb", 6: "reb", 11: "tov",
       13: "fgm", 14: "fga", 15: "ftm", 16: "fta", 17: "tpm", 40: "min"}

COLS = ["date", "player", "pro_team", "opp", "result", "min", "fgm", "fga", "ftm",
        "fta", "tpm", "oreb", "reb", "ast", "stl", "blk", "tov", "pts", "fpts",
        "fantasy_team"]


def scoreboard(yyyymmdd):
    """pro_team abbrev -> (opp string with @ prefix for away, 'W 110-107')."""
    url = ("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
           f"?dates={yyyymmdd}")
    out = subprocess.run(["curl", "-s", url, "--max-time", "25"],
                         capture_output=True, text=True).stdout
    data = json.loads(out)
    ctx, ngames = {}, 0
    for ev in data.get("events", []):
        comp = ev["competitions"][0]
        if not comp.get("status", {}).get("type", {}).get("completed"):
            continue
        ngames += 1
        sides = {}
        for c in comp["competitors"]:
            ab = c["team"]["abbreviation"].upper()
            sides[c["homeAway"]] = (NORM.get(ab, ab), int(c["score"]))
        (ha, hs), (aa, as_) = sides["home"], sides["away"]
        ctx[ha] = (aa, f"{'W' if hs > as_ else 'L'} {hs}-{as_}")
        ctx[aa] = ("@" + ha, f"{'W' if as_ > hs else 'L'} {as_}-{hs}")
    return ctx, ngames


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sp, date_s = int(sys.argv[1]), sys.argv[2]
    iso = f"{date_s[:4]}-{date_s[4:6]}-{date_s[6:]}"

    ctx, ngames = scoreboard(date_s)
    data = fetch("mRoster", "mTeam", scoring_period=sp)

    played, dnp, unknown = [], [], 0
    for t in data.get("teams", []):
        tag = TAG.get(t["id"], t.get("abbrev") or str(t["id"]))
        for e in t.get("roster", {}).get("entries", []):
            p = e["playerPoolEntry"]["player"]
            line = None
            for s in p.get("stats", []):
                if s.get("scoringPeriodId") == sp and s.get("statSourceId") == 0:
                    line = s
                    break
            if line is None:
                continue
            raw = line.get("stats") or {}
            g = lambda k: raw.get(str(k), 0) or 0
            mins = int(round(g(40)))
            name = p["fullName"]
            if mins <= 0:
                dnp.append(f"{name} [{tag}]")
                continue
            pro = PRO.get(p.get("proTeamId"), str(p.get("proTeamId")))
            opp, result = ctx.get(pro, ("", ""))
            if not opp:
                unknown += 1
            played.append([
                iso, name, pro, opp, result, mins,
                int(g(13)), int(g(14)), int(g(15)), int(g(16)), int(g(17)),
                int(g(4)), int(g(6)), int(g(3)), int(g(2)), int(g(1)), int(g(11)),
                int(g(0)), f"{line.get('appliedTotal', 0.0):.1f}", tag,
            ])

    played.sort(key=lambda r: (r[19], -float(r[18])))
    for r in played:
        print(",".join(str(x) for x in r))

    print(f"# {iso} SP{sp}: NBA games={ngames} played rows={len(played)} "
          f"dnp(0 min)={len(dnp)} unknown-opp={unknown}", file=sys.stderr)
    if dnp:
        print("#   DNP: " + "; ".join(dnp), file=sys.stderr)
    assert COLS  # column order documented above; game-log.csv header must match


if __name__ == "__main__":
    main()
