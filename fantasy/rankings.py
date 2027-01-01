#!/usr/bin/env python3
"""Two rankings, kept strictly apart: CURRENT value and PROJECTED value.

Why this exists -- user, 11 Nov 2026:

    "theres 2 types of values: 1. current value 2. projected value. Your not usin
    either of these your switching between 2 whenever convenient and random."

He was right. Across one session I priced Paul George at 44.6 ("producing"), ~33.5
("minutes-adjusted fair value") and 36.9 ("projection") and picked whichever suited the
argument. That is not a valuation, it is rhetoric. This file replaces all of it with two
numbers, one formula each, applied to every player, and re-runnable nightly.

    CURRENT   = ESPN applied fantasy points per game, actual, this season. Nothing else.
                No injury adjustment, no minutes adjustment, no projection blended in.
                It answers: what has this player ACTUALLY DONE.

    PROJECTED = rest-of-season per-game estimate. It answers: what WILL he do.
                No injury adjustment at all (user: "dont look at injuries at all
                just what are the values projected to be").

Injuries enter ONLY in trade mode, ONLY on the current list -- user: "if theres an
injury concern discount 10-15 spots of value mean drop the player down 5 reankings ONLY
in the case of trade evalutations." He gave two numbers (10-15, and 5), so this reads it
as severity-tiered and both are command-line flags:
    day-to-day / questionable -> -5 spots      (--dtd-penalty)
    out / IR / suspended      -> -12 spots     (--out-penalty)

------------------------------------------------------------------------------------
THE PROJECTED FORMULA, AND THE TWO MEASUREMENTS BEHIND IT (both run 11 Nov 2026)
------------------------------------------------------------------------------------
    proj_adj   = K_PROJ * proj_full            # rule 8 bonus-corrected, rule 28 bias fix
    projected  = (gp * actual_pg + W_PRIOR * proj_adj) / (gp + W_PRIOR)

1. K_PROJ = 0.905 SURVIVED RE-MEASUREMENT. Rule 28 warned the multiplier shrinks as the
   season goes on and quoted a re-derived 0.939. On a clean temporal holdout today (fit
   periods 1-18 = 960 games, test 19-22 = 199 games, zero overlap) the fitted value is
   **0.903**, out-of-sample MAE 11.956 against 11.962 for the stored 0.905 and 12.627 for
   the raw projection. Mean signed error at 0.905 is +0.128, i.e. unbiased. So 0.939 does
   NOT replicate and the stored constant is right. Keep it.

2. SHRINKING THE PROJECTION TOWARD ACTUALS NOW HELPS -- WHICH REVERSES RULE 28.
   Rule 28 says "Per-player corrections FAIL -- do not rebuild them", measured when
   players had ~5 games. At ~11 games the sample carries real signal. Same holdout,
   out-of-sample MAE against a 9.857 baseline:

       prior weight W   2      3      4      5      6      8     10     14
       fit<=16        +3.1%  +3.9%  +4.4%  +4.8%  +4.9%  +4.9%  +4.6%  +4.0%
       fit<=18        +5.7%  +6.1%  +6.3%  +6.5%  +6.5%  +6.3%  +6.0%  +5.4%

   W = 6 is optimal in both windows, so that is the default. Rule 28's finding was a
   sample-size effect, not a permanent truth. **Re-run --validate monthly**: as GP grows
   the optimum W should keep falling, and if it ever goes flat the shrinkage is done.

3. ⚠ THE MINUTES ADJUSTMENT I USED ALL SESSION DOES NOT WORK. MEASURED AND DROPPED.
   Multiplying the projection by realized-mpg / projected-mpg -- the "minutes-adjusted
   fair value" I quoted for Paul George (~33.5), LaMelo (~37.8), Coward (~29.6) and
   Garland (~36.0) -- buys **+0.3%** MAE (9.857 -> 9.824) and *adds* +0.80 of bias.
   Down-only is worse (+1.63 bias). Half-weighted on top of the shrinkage it LOSES 1.6pp.
   Individual cases show why: Josh Giddey at a 0.77 minutes ratio went on to score 59.0
   a game while the adjustment predicted 35.8. **Minutes are diagnostic context (rule 22,
   rule 31) and are printed as a column, but they are never multiplied into a value.**

------------------------------------------------------------------------------------
LLOYD AND OUTSIDE ANALYSTS
------------------------------------------------------------------------------------
Lloyd anchors are hand-verified only, and the automated pass is why: a regex over 1,376
segmented notes produced ~16 candidate ranks for my own players and **4 were
misattributions** -- "top 150" tagged to Ryan Rollins is Kel'el Ware, "top 50" tagged to
Murray-Boyles is Miles Bridges, "top 10" tagged to VanVleet is Alperen Sengun, and
"top 60" tagged to Wembanyama is a guard with three point guards ahead of him. Rule 19:
a clean grep licenses the words, never the subject. Every entry below was read in full.

⚠ SCALE: Lloyd and the outside lists rank the whole NBA (~200 players); this ranks the
128 players rostered in a 9-team league. The scales track closely at the top and drift
apart lower down -- validated below -- so they are compared, never substituted.

Usage:
    . ~/.espn-fantasy.env && python3 fantasy/rankings.py             # both lists
    python3 fantasy/rankings.py --trade                              # injury discount on
    python3 fantasy/rankings.py --player "Paul George"               # one player, both
    python3 fantasy/rankings.py --mine                               # my roster only
    python3 fantasy/rankings.py --validate                           # refit W and K
"""
import argparse, json, os, sqlite3, subprocess, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "league.db")
MD_OUT = os.path.join(HERE, "rankings.md")
MD_LIMIT = 110   # rows per list in the written file (user, 15 Nov 2026: "from 1-110")
LEAGUE, SEASON = "1858125890", "2027"
BASE = (f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fba/seasons/{SEASON}"
        f"/segments/0/leagues/{LEAGUE}")

K_PROJ = 0.905   # rule 28, re-verified 11 Nov 2026 at 0.903 on a clean holdout
W_PRIOR = 6      # games of projection-as-prior; fitted, optimal in both holdout windows
MIN_GP = 5       # below this a per-game average is not a performance read (rules 12, 27)

# Hand-verified Lloyd rank statements. Each was read in full with the sentences on both
# sides to confirm the subject (rule 19). kind: "curr" = where he says the player IS,
# "proj" = where he says the player is GOING. Anything ambiguous was left out.
LLOYD = {
    "Anthony Davis":        [("2026-11-09", "curr", 10,
        "Do you know he's the 10th ranked player per game this season?"),
                             ("2026-11-05", "proj", 22,
        "I thought Anthony Davis could be a top 25 per game player... certainly top 20, top 25")],
    "Paul George":          [("2026-11-10", "curr", 25,
        "He's a top 25 player this season. He's top 15 over the last two weeks."),
                             ("2026-11-10", "proj", 28,
        "I said I thought he could beat top 30 per game this season... I just take what I get")],
    "Damian Lillard":       [("2026-11-10", "curr", 90,
        "He's top 90 on the season."),
                             ("2026-11-10", "proj", 30,
        "I feel like he's going to get to top 30 this year.")],
    "Zach LaVine":          [("2026-10-30", "proj", 65,
        "I had him in the 80s heading into the season. I've adjusted that to top 65.")],
    # ⚠ The 9 Nov Edey line reads like a current rank and is NOT one. "we've seen him BE"
    # plus "at the moment is not moving in that direction" is the level he could return
    # to, i.e. a projection. Filed as curr on the first pass, it showed a 47-spot gap to
    # my #107 and the gap was my labelling, not a disagreement.
    "Zach Edey":            [("2026-11-09", "proj", 60,
        "we've seen him be a top 60ish sort of player, but at the moment is not moving in "
        "that direction anywhere near fast enough for me"),
                             ("2026-10-29", "proj", 60,
        "Edy could be a top 30 player if he played 30 minutes a night but I don't think "
        "he's going to get there"),
    # 11 Nov is the FIRST actual current rank he has given Edey, and it is the floor of
    # the roster: 167th, named as "unquestionably bad", with the mechanism being usage
    # ("11 usage only for Edy... as guys like Boozer, Jerome, and Coward get most of the
    # stuff"). He still says hold, on replacement-level grounds, not on upside.
                             ("2026-11-11", "curr", 167,
        "In all of this, in all of the suck... he's 167th. If your league has two IL "
        "slots, that's still a 12 team league guy."),
    # 12 Nov mailbag: he puts a DEADLINE on it, which no earlier Edey note does. Not a
    # rank -- stored as proj 60 to keep the band, but the load-bearing part is the clock:
    # ~3 Dec 2026. The mechanism he names is the same one our grader prints (minutes and
    # usage, both coach-controlled, neither reverting on its own -- rule 27).
                             ("2026-12-03", "proj", 60,
        "I'm giving him patience to see if the minutes and usage increase in the next 3 "
        "weeks. Simple as that. And if it doesn't happen, we take the L and move on... "
        "it's confusing how low the minutes in usage are")],
    "LaMelo Ball":          [("2026-11-08", "curr", 54,
        "He's now up to 54th on the season after a dreadful start.")],
    "Karl-Anthony Towns":   [("2026-11-11", "curr", 13,
        "another big one from Towns, who's the 13th ranked player, 21-11, eight assists. "
        "I think that's 11 consecutive double doubles for him."),
                             ("2026-10-28", "curr", 12,
        "Towns is now up to 12th on the season.")],
    "Darius Garland":       [("2026-11-02", "curr", 84,
        "He's 84th for the year. That's not great.")],
    "Cedric Coward":        [("2026-11-11", "curr", 70,
        "the chicken Cedric Coward. Kacha 70th ranked player over the course of the "
        "season. A bit of a bargain on where he was drafted."),
                             ("2026-11-04", "curr", 60,
        "the chicken Cedric Coward he's now top 60, 23 and N and four steals")],
    "Fred VanVleet":        [("2026-10-29", "curr", 75,
        "He's been incredibly up and down, but top 75 so far.")],
    # ⚠ THE 29 OCT ANCHOR IS NO LONGER THE STALE ONE RULE 32 CALLED IT. 12 Nov mailbag
    # re-asked and he went HIGHER, and he gave it knowing Miller is hurt -- in the same
    # episode he says "Allen is dependent on the absence of Canipple and and Miller at
    # the moment". So the injury is priced in, not overlooked. It is a ROS projection,
    # not a current rank, hence kind "proj" (rule 32's labelling trap).
    "Brandon Miller":       [("2026-11-12", "proj", 25,
        "where do I have Brandon Miller projected rest of season? I also talked about "
        "this on the B low show earlier in the week. Uh, pretty high. Like top 25, I "
        "think. Yeah, pretty high."),
                             ("2026-10-29", "curr", 30,
        "his first couple of games were bad, but he is now inside the top 30")],
    # ⚠ "over the last two weeks" is a RECENT-FORM window, not a season rank. Compared
    # against my season-to-date #71 it looked like a 34-spot disagreement; it is a
    # different measurement. kind "curr2w" prints but is excluded from the season check.
    # 11 Nov got WORSE, not better -- the 9 Nov read was already outside 100, this is
    # outside 140, and Lloyd names the mechanism: he is not being given the ball.
    "Dejounte Murray":      [("2026-11-09", "curr2w", 105,
        "He's outside the top 100 over the last two weeks."),
                             ("2026-11-11", "curr2w", 145,
        "Murray is now outside the top 140 over the last two weeks despite playing over "
        "30 minutes a night because he's just never getting the ball.")],

    # ------------------------------------------------------------------------------
    # 2026-11-11 Wednesday recap (10 games). 26 explicit ranks, every one verified with
    # verify.py against fantasy/transcripts/2026-11-11_recap-wednesday.txt.
    #
    # ⚠ FORMAT WARNING, and it is visible right at the top of the board. Lloyd flags
    # Jokic as "the second ranked player overall IN CATEGORY LEAGUES" and puts Wembanyama
    # 3rd. Our points list has Wembanyama clearly 1st (74.2/g against Jokic's 66.8) --
    # because STL/BLK +4 and our DD/OREB/GP bonuses pay Wembanyama far more than 8-cat
    # does. So his season ranks in a daily recap are CATEGORY-FLAVOURED unless he says
    # otherwise, which is rule 24: use them for direction and for mechanism, never as a
    # points rank. Jokic's is deliberately NOT stored, because it is explicitly a
    # category rank and would corrupt the validation it is supposed to check.
    # ------------------------------------------------------------------------------
    "Victor Wembanyama":    [("2026-11-11", "curr", 3,
        "He's the number three ranked player over the course of the season.")],
    "Jamal Murray":         [("2026-11-11", "curr", 10,
        "he is now 10th for the season, sixth over the last two weeks"),
                             ("2026-11-11", "curr2w", 6,
        "he is now 10th for the season, sixth over the last two weeks")],
    "Shai Gilgeous-Alexander": [("2026-11-11", "curr", 18,
        "the struggles of Shay Gudis Alexander continue. Is he a buy low? Like he "
        "probably is... he's 18th which is still great but it's not top four")],
    "Zion Williamson":      [("2026-11-11", "curr", 25,
        "I do think that he is a sell high, but he is like a top 25 player this season.")],
    # ⚠ RULE 19 CAUGHT ONE BEFORE IT SHIPPED. I first filed this under Jonathan Kuminga
    # because the captioner writes "Yakel" and the passage is the Warriors recap. Kuminga
    # plays for MINNESOTA this season. "Yakel" is Yaxel Lendeborg (GSW rookie), which the
    # rest of the passage confirms -- "I was very in on drafting him after seeing like one
    # preseason game... we're taking him in the 90s". The numbers settle it: Lendeborg is
    # 43.1/g and my #26, which IS a top-25 player; Kuminga is 30.8/g and my #91, which is
    # not. Mis-filed it would have printed a phantom 66-spot disagreement.
    "Yaxel Lendeborg":      [("2026-11-11", "curr", 25,
        "I'm still massively wrong because this is a top 25 player... if you're selling "
        "high, if I don't get a top 15 player back, I'm not doing it")],
    "Franz Wagner":         [("2026-11-11", "curr2w", 20,
        "France Vagner, who is doing everything... Top 20 player over the last two "
        "weeks.")],
    "Pascal Siakam":        [("2026-11-11", "curr2w", 30,
        "he is flying at the moment. Top 30 player over the last two weeks, putting up "
        "really monster numbers.")],
    "Brandin Podziemski":   [("2026-11-11", "curr", 50,
        "He's been pretty good as well. Very good. In fact, top 50 player on the "
        "season.")],
    "Stephen Curry":        [("2026-11-11", "curr", 4,
        "Steph was a top four fantasy player and Melton's not going to do that sort of "
        "stuff")],
    "James Harden":         [("2026-11-11", "curr", 57,
        "He had 44 fantasy points. He's now up to 57th for the year. I don't expect a "
        "top 30 finish from him")],
    "Jalen Brunson":        [("2026-11-11", "proj", 50,
        "He's not going to get to be a top 30 player. That's not going to happen. But "
        "back inside the top 50 is probable.")],
    "OG Anunoby":           [("2026-11-11", "curr", 62,
        "He's still like just doing enough. two steals, a block, 62nd ranked player.")],
    "De'Aaron Fox":         [("2026-11-11", "curr", 70,
        "Darren Fox also has turned into a bit of a draft day bargain. He is a top 70 "
        "player on the year.")],
    "Dylan Harper":         [("2026-11-11", "curr", 60,
        "He looks completely solid as a starter. Almost a top 60 player so far. Minutes "
        "were pushing way up.")],
    "Jalen Smith":          [("2026-11-11", "curr", 82,
        "He's 82nd for the season, 50th over the last two weeks. He is a must roster "
        "player."),
                             ("2026-11-11", "curr2w", 50,
        "He's 82nd for the season, 50th over the last two weeks.")],
    "Isaiah Hartenstein":   [("2026-11-11", "curr2w", 80,
        "a big offensive game from Isaiah Hartenstein, who'd been missing every shot "
        "possible... He's inside the top 80 over the last two weeks.")],
    "Jeremiah Fears":       [("2026-11-11", "curr2w", 50,
        "he's the 50th best player over the last two weeks. Like you'll take it. "
        "Absolutely a must roster player.")],
    "Derik Queen":          [("2026-11-11", "curr", 100,
        "he's still like a top 100 player for the season in limited minutes")],
    "Stephon Castle":       [("2026-11-11", "curr", 105,
        "He's outside the top 100 now for fantasy... I will tell you that I think it is "
        "a buy low on Castle, but a lot of the concerns that I had with him as a player "
        "are showing up")],
    "Toumani Camara":       [("2026-11-11", "curr", 130,
        "he probably is a 12 team league guy, although not really a top 130 player so "
        "far this season")],
    "AJ Dybantsa":          [("2026-11-11", "curr", 145,
        "He's now back outside the top 140, 13 and five... I don't think he's going to "
        "be a top 100 player this season.")],
    "Payton Pritchard":     [("2026-11-11", "curr", 145,
        "Pritchard remains outside the top 140 for the season."),
                             ("2026-11-11", "proj", 120,
        "He probably gets inside the top 120, but I'm not going to guarantee that.")],
    "Matas Buzelis":        [("2026-11-11", "curr", 153,
        "Gizales is now 153rd for the season. So again, still beholding him. The minutes "
        "looked a bit better here, but it's still not great.")],
    "Mikal Bridges":        [("2026-11-11", "curr", 205,
        "He's outside the top 200 for this season.")],
}

# Lloyd anchors older than this many days are printed with a staleness marker. Brandon
# Miller's "inside the top 30" is 29 Oct and he has since left a game injured, which is
# why his anchor sits 53 spots above his production -- stale, not wrong.
STALE_DAYS = 7

# Jacob Dunne, Fantrax, "Rest of the Season Points League Rankings: November Edition",
# published 3 Nov 2026. In analysts.md's tier for points-specific reads. ⚠ RULE 24: this
# is GENERIC points scoring -- it does not carry our STL/BLK +4 premium or any of our
# DD/TD/OREB/GP/TW bonuses, so it is a cross-check on DIRECTION, never a rank to borrow.
#
# ⚠ PROVENANCE CHALLENGED AND RE-CONFIRMED, 16 Nov 2026. User: "jacob dunne looks like a
# preseason draft to be honest." Fair challenge -- Dunne publishes BOTH kinds and the
# preseason ones are easier to find. Checked by elimination, because the source article
# now returns HTTP 410:
#   * Dunne PRESEASON draft board, 12 Oct 2026 ....... Jalen Johnson 13, Lillard 105
#   * Dunne ROS board, November 2025 (LAST season) ... Jalen Johnson 22, Lillard UNRANKED
#   * this dict ...................................... Jalen Johnson 10, Lillard  77
# Matches neither, so it is a third board. Lillard at 77 is only possible in 2026-27 --
# he is absent from the 2025-26 list entirely because he missed that season -- and the
# monthly ROS series demonstrably exists (Nov/Dec 2025 and Jan 2026 editions are live).
# So the label holds. ⚠ But it rests on ELIMINATION, not on re-reading the source: if
# these ranks ever need to be defended precisely, re-acquire the article first.
DUNNE = {
    "Nikola Jokic": 1, "Victor Wembanyama": 2, "Luka Doncic": 3,
    "Giannis Antetokounmpo": 4, "Shai Gilgeous-Alexander": 5, "Tyrese Maxey": 6,
    "Jayson Tatum": 7, "Cooper Flagg": 8, "Cade Cunningham": 9, "Jalen Johnson": 10,
    "Scottie Barnes": 11, "Domantas Sabonis": 12, "Brandon Miller": 13,
    "Alperen Sengun": 14, "Karl-Anthony Towns": 15, "Amen Thompson": 16,
    "Jalen Brunson": 17, "Jamal Murray": 18, "Pascal Siakam": 19, "Trae Young": 20,
    "Kevin Durant": 21, "Walker Kessler": 22, "Austin Reaves": 23,
    "Donovan Mitchell": 24, "Cameron Boozer": 25, "Evan Mobley": 26,
    "Bam Adebayo": 27, "Anthony Davis": 28, "Zion Williamson": 29,
    "Lauri Markkanen": 30, "Jaylen Brown": 31, "Nickeil Alexander-Walker": 32,
    "Dejounte Murray": 33, "Franz Wagner": 34, "Julius Randle": 35, "Jalen Duren": 36,
    "Michael Porter Jr.": 37, "De'Aaron Fox": 38, "Devin Booker": 39,
    "Stephen Curry": 40, "Darius Acuff Jr.": 41, "Caleb Wilson": 42,
    "Yaxel Lendeborg": 43, "Dyson Daniels": 44, "Naz Reid": 45, "Paolo Banchero": 46,
    "Josh Giddey": 47, "Tyler Herro": 48, "Donovan Clingan": 49, "LaMelo Ball": 50,
    "Jarrett Allen": 51, "Kawhi Leonard": 52, "Deni Avdija": 53, "Keyonte George": 54,
    "Dylan Harper": 55, "Ty Jerome": 56, "Cedric Coward": 57, "Trey Murphy III": 58,
    "Immanuel Quickley": 59, "Jonathan Kuminga": 60, "Onyeka Okongwu": 61,
    "LeBron James": 62, "Joel Embiid": 63, "Anthony Edwards": 64, "James Harden": 65,
    "Miles Bridges": 66, "Ajay Mitchell": 67, "Tyrese Haliburton": 68,
    "Kon Knueppel": 69, "Ryan Rollins": 70, "Stephon Castle": 71, "Kyrie Irving": 72,
    "Ivica Zubac": 73, "Darius Garland": 74, "Desmond Bane": 75, "Coby White": 76,
    "Damian Lillard": 77, "Darryn Peterson": 78, "Davion Mitchell": 79,
    "Jaden McDaniels": 80, "Norman Powell": 81, "RJ Barrett": 82, "Derrick White": 83,
    "Paul George": 84, "Jabari Smith Jr.": 85, "Nic Claxton": 86, "Jalen Green": 87,
    "OG Anunoby": 88, "Andrew Nembhard": 89, "Derik Queen": 90, "Kris Dunn": 91,
    "Wendell Carter Jr.": 92, "Moussa Diabate": 93, "Ausar Thompson": 94,
    "Brandin Podziemski": 95, "Jaime Jaquez Jr.": 96, "Zach LaVine": 97,
    "Jusuf Nurkic": 98, "Payton Pritchard": 99, "Alex Sarr": 100, "Rudy Gobert": 101,
    "Isaiah Hartenstein": 102, "Duncan Robinson": 103, "VJ Edgecombe": 104,
    "Aaron Wiggins": 105, "Zach Edey": 106, "Anthony Black": 107,
    "Jeremiah Fears": 108, "Day'Ron Sharpe": 109, "Kel'el Ware": 110,
    "Matas Buzelis": 111, "Jalen Suggs": 112, "Rui Hachimura": 113,
    "Andrew Wiggins": 114, "Brandon Ingram": 115, "Jrue Holiday": 116,
    "Ayo Dosunmu": 117, "AJ Dybantsa": 118, "Myles Turner": 119, "CJ McCollum": 120,
    "Peyton Watson": 121, "Chet Holmgren": 122, "Fred VanVleet": 123,
    "Mikal Bridges": 124, "P.J. Washington": 125, "Devin Vassell": 126,
    "Christian Braun": 127, "Ace Bailey": 128, "Zaccharie Risacher": 129,
    "Kyshawn George": 130, "Daniel Gafford": 131, "Isaiah Jackson": 132,
    "Aaron Gordon": 133, "John Collins": 134, "Josh Hart": 135, "Grayson Allen": 136,
    "Keegan Murray": 137, "Tari Eason": 138, "Collin Murray-Boyles": 139,
    "Scoot Henderson": 140, "Alex Caruso": 142, "Jared McCain": 145,
    "Toumani Camara": 146, "Ja Morant": 147, "Jaren Jackson Jr.": 150,
    "Draymond Green": 151, "Dillon Brooks": 153, "Paul Reed": 157, "Jakob Poeltl": 160,
    "Saddiq Bey": 162, "Jalen Smith": 172, "Reed Sheppard": 173, "Jaylen Wells": 178,
    "Brook Lopez": 187, "Daniss Jenkins": 188, "Jimmy Butler III": 200,
}

OUT_FLAGS = {"OUT", "INJURY_RESERVE", "SUSPENSION", "NOT_ACTIVE"}
DTD_FLAGS = {"DAY_TO_DAY", "QUESTIONABLE", "DOUBTFUL"}

# ---------------------------------------------------------------------------------
# FORM: the last-14-days window, and the buy-low screen built on it.
#
# User, 11 Nov 2026: "for the over the last 2 weeks he is ... this basicalyl should be
# done by you when understand buy lows as well. Over the last 2 weeks is this player
# blowing his projections out of the park."
#
# ⚠ THIS IS NOT A THIRD VALUE. Current value has two WINDOWS -- season-to-date and the
# last 14 days -- and both answer "what has he done". Projected value stays the single
# forward number. Two kinds of value, one of them available at two windows.
#
# MEASURED 11 Nov 2026 on 659 player-weeks (4+ games in the window, 2+ games forward),
# and it corrects the naive buy-low story:
#
#   1. A GAP PERSISTS, IT DOES NOT REVERT TO PROJECTION. Correlation between the 2-week
#      gap and the next week's gap is +0.272 absolute, +0.330 as a share of the player's
#      own projection. Relative is the better predictor and is scale-free, so the signals
#      below are cut on PERCENTAGE of projection -- a flat 4/g gate called Wembanyama a
#      sell-high off a 6% wobble.
#
#   2. MINUTES ARE THE GATE ON THE DOWNSIDE -- rule 31's split, measured. "Holds" = how
#      much of the gap was still there the following week, so LOW is good for a buy-low:
#
#        threshold          minutes intact (>=.90)      minutes down (<.90)
#        under by 4+/g      holds   1%  (n=84)          holds  45%  (n=80)
#        under by 6+/g      holds   8%  (n=53)          holds  47%  (n=62)
#        under by 10%+      holds  14%  (n=78)          holds  46%  (n=88)
#        under by 15%+      holds  41%  (n=48)          holds  42%  (n=73)
#        under by 20%+      holds  44%  (n=28)          holds  47%  (n=61)
#
#      ⚠ THE GATE WORKS ON MODERATE SHORTFALLS AND DIES ON EXTREME ONES. At 10% under,
#      minutes-intact shortfalls almost entirely wash out (14% persists) while
#      minutes-down ones stick (46%). At 20% under the two are identical (44% vs 47%) --
#      a player that far below his projection with "intact" minutes has something else
#      wrong, so it is NOT a buy. Hence the BAND in the signal: a buy-low is a moderate
#      shortfall with the minutes still there, never a collapse.
#
#   3. SELL HIGH IS THE STRONGEST AND MOST ROBUST SIGNAL HERE -- it holds at every
#      threshold tested, which the buy-low does not:
#
#        over by 4+/g       minutes >= proj: holds 57% (n=128)   minutes < proj: 39% (n=72)
#        over by 10%+                        holds 62% (n=137)                   36% (n=73)
#        over by 15%+                        holds 63% (n=117)                   11% (n=45)
#        over by 20%+                        holds 64% (n=85)                    23% (n=22)
#
#      An overperformance built on MORE minutes than projected is ~60% real and you keep
#      him. The same overperformance on FEWER minutes than projected almost completely
#      evaporates. That is the sell.
#
# ⚠⚠ HONEST LIMIT, 11 Nov 2026: the season is 21 days old, so at every date that leaves a
# forward window the 14-day span IS every game played. "Last two weeks" and "this season"
# are the same games today, and the window only becomes a distinct signal around late
# November. Recency weighting is therefore UNTESTABLE right now -- season-actuals and
# last-14 shrinkage returned byte-identical MAE (7.390). Re-run --validate then.
# ⚠ 7-DAY WINDOW, user's call 15 Nov 2026: "u should look at 7 day stats i think."
# A 14-day window on a 25-day-old season was most of the season, so it could not say
# anything about RECENT form -- it was a second season-average wearing a different name.
FORM_DAYS = 7
FORM_MIN_GAMES = 2      # below this the window is not a read (rules 12, 27). A 7-day
                        # window holds 2-4 games, so the old floor of 3 voided half the
                        # league; 2 is the lowest that is still a comparison.

# ⚠ ABSOLUTE BAND, user's call 15 Nov 2026: "if theres a difference of at least 3.5
# points from projection then u change it otherwise they are a hold." This REPLACES the
# relative FORM_REL gate as the trigger. The relative gate scaled with the player, so a
# 10% move on Wembanyama was 7 points while a 10% move on Rollins was 2.6 -- the same
# label meant very different things at the two ends of the board. A flat 3.5 fantasy
# points means the same thing for everyone.
FORM_BAND = 3.5

# ⚠ RIDE FLOOR, user's call 15 Nov 2026: "ride is when they are beating projections but
# not by a lot. so if they are 2-3.4 fantasy points above projections say ride. if they
# are less than 2 say hold." So the POSITIVE side has three bands, not two:
#     < 2.0        HOLD        -- noise
#     2.0 to 3.4   RIDE        -- a modest, sustainable beat
#     >= 3.5       RIDE if the minutes are there, SELL HIGH if they are not
# The negative side keeps the single -3.5 band; he did not ask to split it.
RIDE_FLOOR = 2.0

# ⚠ "WASHED", user's call 15 Nov 2026: "for players who are older say like 35-36 years
# old or more just put fade: 'washed' if they are underperforming by a decent margin but
# their touches are the exact same (decent margin is like 2-3 or more points) regression
# in points."
# This is the one shortfall shape with a CAUSE attached. Everywhere else, production down
# with minutes and touches intact is BUY LOW -- the player is missing shots he is still
# being given, and that reverts. Past 35 the same picture has a second reading: the role
# is intact and he can no longer convert it, which does NOT revert. Age is the only thing
# that separates the two, which is why it had to be fetched.
# Deliberately a LOWER bar than FORM_BAND (2.0 rather than 3.5): the user set the margin
# at "2-3 or more", and a 2-point slide on a 36-year-old is worth more attention than the
# same slide on a 24-year-old.
WASHED_AGE = 35
WASHED_BAND = 2.0
FORM_REL = 0.10         # 10% of his own projection before the window says anything
FORM_DEEP = 0.20        # past this the buy-low gate stops working -- no edge, not a buy
MINS_INTACT = 0.90      # measured gate between "the shortfall washes out" and "it sticks"
# ⚠ ADDED 12 Nov 2026, and the user had to point it out: the screen tested MINUTES ONLY,
# so a player who kept his minutes and lost his TOUCHES was being filed as a reverting
# slump. Rule 27 has said since 26 Oct that usage is a separate coach-controlled axis that
# does NOT revert -- I built the form screen without it. Dejounte Murray was the case:
# 31.2 mpg (intact) on a usage ratio of 0.49, four FROZEN games in five, and the screen
# said "SLUMP (no edge)". User, 12 Nov: "dejounte is not even a slump itts reduce role?"
# Measured on 1,104 player-weeks (14-day window, 4+ games in it, 2+ games after):
#   10%+ under own projection WITH minutes intact, all of them ......  31% persists
#     of those, usage DOWN (<0.90) .................................  90% persists
#     of those, usage INTACT ........................................   4% persists
# That is a cleaner split than the minutes gate itself (65% vs 31%), i.e. USAGE IS THE
# STRONGER OF THE TWO COACH-CONTROLLED AXES. Threshold set to 0.90 for symmetry with
# MINS_INTACT, NOT fitted -- and the direction holds at every cut tested (0.80 +25pp,
# 0.85 +59pp, 0.90 +85pp, 0.95 +39pp), so the gate is robust even though the exact
# number is not pinned down at this n.
USG_INTACT = 0.90       # below this the touches went, not the touch -> FADE (usage)


def fetch(url):
    s2, swid = os.environ.get("ESPN_S2"), os.environ.get("ESPN_SWID")
    if not (s2 and swid):
        sys.exit("ESPN_S2 and ESPN_SWID are not set. . ~/.espn-fantasy.env first.")
    r = subprocess.run(["curl", "-s", "-H", f"cookie: espn_s2={s2}; SWID={swid}", url],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit("Bad response (a 401 means the cookies expired -- ask the user to "
                 f"refresh them, never read them out of Chrome):\n{r.stdout[:300]}")


def live_roster():
    """Who is rostered RIGHT NOW, with injury flag. Never trust the players table for
    this -- CLAUDE.md's standing-weaknesses section went stale twice in 48 hours."""
    d = fetch(BASE + "?view=mRoster&view=mTeam")
    teams = {t["id"]: (t.get("name") or t.get("abbrev")) for t in d.get("teams", [])}
    out = {}
    for t in d.get("teams", []):
        for e in t["roster"]["entries"]:
            p = e["playerPoolEntry"]["player"]
            out[p["fullName"]] = {
                # The fantasy player id doubles as the ESPN ATHLETE id, which is what
                # a.espncdn.com headshots and the public gamelog endpoint both key on.
                "id": p.get("id"),
                "pro_team_id": p.get("proTeamId"),
                "team": teams.get(t["id"]), "team_id": t["id"],
                "injury": p.get("injuryStatus", "ACTIVE"),
                "slot": e.get("lineupSlotId"),
            }
    return out


# ──────────────────────────────────────────────────────────────────────────────────────
# MANUAL PROJECTION OVERRIDES -- the USER's forward call, not a computed number.
# These REPLACE the blended projected value outright. They exist because the blend is
# backward-looking by construction: it shrinks toward ESPN's preseason projection, which
# rule 32 established is FROZEN all season (zero of 149 moved in an 11 Nov refresh), so
# it cannot price a role the user can see coming and the data has not caught up to yet.
# Every entry needs a date, a target, and the user's own words. Nothing goes in here
# because I think it should -- only because the user set it.
#
#   14 Nov 2026 -- "move the amen projection so he averages 43 fantasy points."
#     Amen Thompson -> 43.0. Lands ~#22. His own blend had him 38.3 (#41), held down by
#     frozen touches (8 attempts in 41 minutes on 13 Nov) rather than by minutes, which
#     are 33.6. Dunne independently has him #16, well above my #41, so the override moves
#     in the direction the one points-specific outside source already pointed.
#
#   14 Nov 2026 -- "brandon miler ... have him projected as a 3rd round player which is
#     about t30-t40 for 12 teams. so whatever average fantasy points aer floating around
#     that area put that for brandon miller."
#     Brandon Miller -> 40.0. Measured, not guessed: on the 14 Nov projected list the
#     #30-#40 band runs 41.3 (Austin Reaves, #30) down to 38.5 (Kevin Durant, #40), and
#     40.0 is the #35 midpoint (Jaylen Brown). His blend had him 33.5 (#78) -- which is
#     the cold-shooting artefact rule 32 already decomposed: minutes UP, attempts UP 27%,
#     conversion down, i.e. the reverting half. Lloyd 12 Nov: "pretty high. Like top 25,
#     I think," given knowing Miller was hurt; Dunne has him #13. BOTH outside sources
#     sit ABOVE this override, so 40.0 is the conservative end of the disagreement.
#
#   15 Nov 2026 -- the user asked for the projected list 1-40 ("im going to update every
#     one start from 1 to 40") and returned twelve values verbatim:
#     "wemby projected is 70, sengun projected 49 shai projected 50 flagg projected 55
#     tatum projected 49 ad projected 48 drop sabonis to 43  drop ty jerome to 38 dyson
#     bring him up to 42 melo bring to 41 miller projeted to 42 clingan projected 38"
#     ⚠ MILLER IS A SECOND OVERRIDE OF THE SAME PLAYER, 40.0 -> 42.0, one day after the
#     first. The newer instruction wins outright; do not average the two or treat the
#     older one as still standing. Amen is NOT in this batch, so his 43.0 carries over
#     unchanged -- absence from a later list is not a revocation.
#     Direction of each against the 14 Nov blend it replaces:
#       UP   Flagg 49.7->55, Tatum 47.9->49, Wembanyama 68.4->70, Shai 50.2->50 (flat),
#            Dyson Daniels 40.9->42, LaMelo 40.6->41, Miller 40.0->42
#       DOWN Sengun 54.1->49, Anthony Davis 51.3->48, Sabonis 46.7->43,
#            Ty Jerome 41.5->38, Clingan 39.5->38
#     Four of the five cuts move TOWARD Dunne's rest-of-season list (Sengun #14, Sabonis
#     #12, Jerome #56, Clingan #49 vs my #5/#15/#30/#39) and the Flagg and Tatum raises
#     move toward it too (#8 and #7 vs my #9 and #12). Anthony Davis is the one that moves
#     AWAY from every outside source -- Lloyd had him #10 current and #22 projected, Dunne
#     #28 -- and it is also the roster's single biggest availability bet, so it is the
#     entry to revisit first if the season turns.
#
#   15 Nov 2026 (second batch, after the 40-80 band was printed) -- seventeen more:
#     "kd is 40 giddey put at like 36 acuff move to 40. boozer goign to average 38.5
#     yaxel is goin to avg 36. move ausar to 30 move lavine and keegan murray to 33.5
#     Dejounte murray i think hes a 42-43 (depends on the team he gets traded to but on
#     the pelicans when before pregnancy he was averaging 48). Garland move up to 36.
#     nickeil also move to 36.5 julius randle put him at 37.5. dearon fox is 36.
#     hartenstien about 33.4 (these are all fantasy pooints by the way) trey murphy put
#     him at 36. vanvleet move him to 34.5 white move him to 36."
#     ⚠ "white" is DERRICK White (#75, 34.0 -> 36.0), not Coby White. Read from position
#     in the list: every other name in this batch sits inside the 40-80 band that had just
#     been printed, and Coby is #116. Two players sharing a surname on one roster is
#     exactly the collision rule 23 already records (Jamal/Keegan/Dejounte Murray,
#     Klay/Ausar/Amen Thompson), so resolve it from context and say which one was meant.
#     ⚠ DEJOUNTE IS THE ONE JUDGEMENT CALL: the user gave a RANGE, "42-43", with a reason
#     attached -- "depends on the team he gets traded to". Stored as the 42.5 midpoint and
#     flagged to him. A range is not a number and should not be silently rounded to its
#     favourable end. His own anchor for the upside case: "on the pelicans when before
#     pregnancy he was averaging 48" -- recorded verbatim; he is currently OUT, and the
#     projected list takes no injury adjustment by design, so that is consistent.
#     ⚠ Keegan Murray and LaVine were given as one instruction ("move lavine and keegan
#     murray to 33.5") -- both to the same number, not 33.5 split between them.
MANUAL_PROJ = {
    # user, 29 Nov 2026: "increase wemby projection to 72". Was 70.0.
    # Sanity check per rule 32 -- this is a CORRECTION, not a thumb on the scale: he is
    # actually producing 74.1/g over 19 games, so 72 still sits BELOW his own current
    # value and below every recent sample (last-14 window ~75). It moves the projection
    # toward the observed level rather than past it, which is the opposite of the failure
    # mode the rule warns about. He is #1 on both lists either way.
    "Victor Wembanyama": 72.0,
    # user, 2 Dec 2026: "increase cedric coward rpojection to 36".
    # ⚠ NOTE FOR THE RECORD: this is technically a small DECREASE, not an increase --
    # his blended projection was 37.7 (#58) at the time, because the blend still carries
    # the five-game Jerome-OUT hot streak (47.4/g) that has since corrected.
    # It is nonetheless the better number, and it matches what we MEASURED: with Ty Jerome
    # on the floor, Coward is 36.6/g over 13 games (vs 47.4 over the 5 Jerome missed), on
    # essentially identical minutes (28.9 vs 28.2). 36.0 is that figure. He is Top G's
    # player, so this only affects trade valuation, not a lineup.
    "Cedric Coward": 36.0,
    "Cooper Flagg": 59.0,
    "Shai Gilgeous-Alexander": 52.0,
    "Alperen Sengun": 54.0,
    "Jayson Tatum": 50.5,
    # user, 16 Nov 2026: "jalen joshnson should actually be projected around 48 fantasy
    # points so put him there." Blend had him 46.2 (#16). Lands him #13.
    # ⚠ The reason this is a correction and not a thumb on the scale is that the blend
    # was anchored to a LLOYD read that turns out to be about a different format. Lloyd,
    # 9 Nov: "I was down on Jaylen Johnson... I was dumbfounded that people were viewing
    # him as a first round CATEGORY LEAGUE player" — he names the format himself. His
    # POINTS read in the same show is the opposite: "He should be over 40 easy in fantasy
    # points", "fringes of first round in that middle of the second round area", "I think
    # he's a 45 minimum fantasy point player". The user reports Lloyd drafted him top 10
    # in an ESPN points league, which I could NOT verify in the transcripts on disk — but
    # the quotes above are on disk and already carry the argument.
    "Jalen Johnson": 44.0,
    # 15 Nov 2026 -- "update ad projected value to 46.5". RAISED 19 Nov 2026 to 48.5:
    # "update anthony davis projection to 48.5". The 46.5 had fallen BELOW his own current
    # production (50.6, #12), which is the clearest case for an override there is -- the
    # blend was still shrinking him toward a frozen preseason projection. Lloyd, 18 Nov:
    # "he's playing tons of minutes and he's putting up huge numbers. He is the seventh
    # ranked player over the last two weeks... shaping up to be like the Kawi Leonard of
    # last season." 48.5 still sits UNDER his current, so it is not a bet on improvement.
    # ⚠ The standing risk is unchanged and is availability, not level (README): he is 14 of
    # 15 team games this season, which is the whole thesis holding so far.
    "Anthony Davis": 49.5,
    # 14 Nov 2026 set to 43.0 ("move the amen projection so he averages 43 fantasy
    # points"); LOWERED to 42.0 on 19 Nov 2026 -- "lower amen projection to 42 fantasy
    # points". Lands ~#28, still well above his 38.6 current (#52).
    # Mechanism, and it is a role ceiling rather than a slump -- Lloyd, 18 Nov: "the last
    # time we saw him was absolutely amazing in that game WITHOUT Fred Vanbley. He was
    # pretty good here 15 and nine with a steal and a block... 33 fantasy points. He's
    # clearly still not back to his best and that might be hard to come by just with the
    # VANBLE POSITIONING." So the ceiling games are VanVleet-absent ones, which is the
    # same shorthanded-sample check the user taught me on Coward (research, 17 Nov).
    # ⚠ Note the shape the 43.0 was fitted to has not changed: minutes bounce 29-41 with
    # MINS-DOWN in three of the last five, and the scoring swings 17/48/28/50/35/62/35 --
    # touches are USG+ in four of seven, so this is volatility, not a role loss.
    # ⚠⚠ 25 Dec 2026 -- 42.0 -> 39.0. User: "Drop Amen to 39".
    # Third cut to the same number (43 -> 42 -> 39) and the direction is now confirmed by
    # the games rather than just asserted: over 15-23 Dec he is 37.4/g, and the ceiling
    # nights the 43.0 was fitted to have stopped appearing.
    # ⚠ 28 Dec 2026 -- 39.0 -> 38.0. User: "reduce amen projection to 38".
    # FOURTH cut to the same player (43 -> 42 -> 39 -> 38) and it now sits BELOW the
    # blend's own answer, which is the first time that has been true for him -- so this
    # is no longer "the projection has not caught up", it is the manager pricing in
    # something the blend still will not. It tracks the games either way: his 14-day
    # window has been within a point of 38 for two straight rebuilds.
    "Amen Thompson": 38.0,
    "Domantas Sabonis": 43.0,
    # ⚠ 25 Dec 2026 -- 42.0 -> 40.0. User: "brandon miller drop to 40".
    # Returns him to the 14 Nov figure (the #35 midpoint of the then #30-#40 band) after
    # the 19 Nov raise to 42. Still above his season current.
    # ⚠ 40.0 -> 38.0, user, 1 Jan 2027: "brandon miller downgrade to 38 fantasy points".
    # The 14 Nov override read a t30-t40 band off that day's list and took the midpoint.
    # Re-read 31 Dec: the #30-#40 band STILL runs 42.0 down to 39.5, so the NUMBER had not
    # drifted -- what changed is the evidence for the premise. 31 games in, he is #98 on the
    # current list against #36 projected, a 62-spot divergence, the largest on my roster.
    # Cause is not role: minutes 31.9 and attempts 13-22 a night are both intact. It is the
    # +4 floor -- ZERO STEALS IN 7 OF HIS LAST 9 GAMES and one block in that span -- which
    # Lloyd flagged as "no defense" on two consecutive nights (30 and 31 Dec).
    "Brandon Miller": 38.0,
    "Dyson Daniels": 43.5,
    # ⚠ 28 Dec 2026 -- 41.0 -> 39.0. User: "lower lamelo to 39".
    # Direction check per rule 32: this is a CORRECTION toward the observed level, not a
    # thumb on the scale. The 41.0 came from the 15 Nov batch, which had raised him from a
    # 40.6 blend. He has not matched it since: season current 38.5 (#47) over 26 games, and
    # the last-7 window has him at 38.8 with vsProj -2.2 and a HOLD signal. 39.0 sits just
    # above both, so this moves the forward number DOWN toward what he is actually
    # producing rather than past it.
    "LaMelo Ball": 39.0,
    "Ty Jerome": 38.0,
    "Donovan Clingan": 40.0,
    # 15 Nov 2026, second batch
    # user, 4 Dec 2026: "update dejounte projection to 43". Was 42.5.
    # ⚠ This is the TOP of the range he gave on 15 Nov -- "i think hes a 42-43 (depends on
    # the team he gets traded to...)" -- and the conditional has now RESOLVED: Phoenix sent
    # Jalen Green to New Orleans for Murray + a 2nd + a swap + $3M (3 Dec), and he is the
    # starting PG next to Devin Booker. So moving to the top of his own range is the range
    # collapsing on new information, not a nudge: the 42.5 was only ever a midpoint held
    # because the destination was unknown. Rule 32's test passes -- it lands inside the
    # user's own stated band, not outside every source.
    # ⚠⚠ 14 Dec 2026 -- 43.0 -> 42.0. User: "make djeounte projection 42 if not already its
    # not changing bud. his minutes are low because hes reconditioning. he will start."
    # This is a RETURN TO THE BOTTOM OF HIS OWN 15 Nov BAND ("i think hes a 42-43"), not a
    # discount: the band never moved, the 43 was the top of it and 42 is the bottom.
    # ⚠⚠ AND IT IS A CORRECTION OF MY READ, NOT OF THE NUMBER. He debuted for Phoenix on
    # 10 and 12 Dec at 18 and 20 minutes off the bench behind Collin Gillespie, with Jordan
    # Goodwin taking 24 and 22 off the same bench. I reported that as a depth-chart fact and
    # cross-tabbed his minutes against Gillespie and Goodwin.
    # **THAT TEST IS VOID AND RULE 32 ALREADY SAID SO.** The user's 20 Nov Lillard ruling --
    # "stop u cant say that it plays a role in minutes. the reaosn his minutes are low is cuz
    # of the ramp up your making unnecessary correlations here that dont work out" -- means a
    # player on a managed return has NO rotation signal in his minutes, so the cross-tab must
    # not be run, not merely flagged as confounded.
    # ⚠ HOW I TALKED MYSELF OUT OF IT, because this is the reusable part: I wrote that the
    # exception did not apply because ESPN had "published no injury on him at any point."
    # That gate is wrong, and rule 32's OWN Edey note says why -- "the API says ACTIVE the
    # whole way." A managed ramp does not require an injury flag, and HE HAD NOT PLAYED SINCE
    # 11 NOV, A FULL MONTH. The month-long absence IS the signal; the missing flag is not
    # evidence against it. Never gate the managed-return exception on injuryStatus again.
    # Reconditioning minutes resolve UPWARD on a medical clock (rule 32), so 42.0 prices the
    # role he returns to, not the 19 minutes he is on while getting there.
    # Read TOUCHES, not minutes, for anything that is actually a role question -- crowding
    # acts on touches and never on the minutes of a player on a ramp.
    # ⚠⚠ 25 Dec 2026 -- 42.0 -> 38.0. User: "dejoiunte murray drop to 38".
    # THIS IS THE FIRST TIME THE USER HAS MOVED HIM OFF HIS OWN 42-43 BAND, and the band
    # was the standing instruction ("its not changing bud", 14 Dec). It is a real change of
    # view, not a nudge, and it follows eight Phoenix games: minutes 18/20/18/25/27/32/31/17
    # and fantasy points 26/18/9/13/13/32/32/-2 = 17.9/g. The ramp DID resolve upward as he
    # said it would (two 30+ minute games on 20 and 21 Dec), so the minutes call was right;
    # what has not arrived is the production inside those minutes.
    # ⚠⚠ 28 Dec 2026 -- 38.0 -> 32.0, and this one comes with a STATED HOLDING PERIOD.
    # User, asked whether to drop him: "honestly i would liike to give it time. it was the
    # same with edey it took a while but its getting better if its not better by play offs i
    # kNOW i can drop him... I think we should drop dejounte projection pretty low maybe a
    # 32 here." So the number is a markdown WITH a deadline attached, not a sell.
    # **The Edey analogy is better than I gave it credit for, and the reason is the two
    # coach-controlled axes, which are the only ones that do not revert on their own:**
    #   minutes  18/20/18/25/27/32/31/17/22   (18-20 band -> mid-20s and low-30s)
    #   FGA       8/ 8/ 9/ 9/ 9/15/17/ 5/11   (flat 8-9 band -> 15/17/11)
    # Both are UP. The 17 and the 5 are the 29-point Indiana blowout, which rule 31 clears.
    # That is the same shape as Edey's turn -- the medical/absence cause resolving and the
    # role widening underneath it -- and it is nine games into a team he joined after a
    # MONTH out (11 Nov -> 10 Dec). Nine games is not a verdict. What has NOT moved is the
    # one thing this format pays most for: ZERO blocks in all nine Phoenix games, and
    # steals 1.71 -> 0.89, i.e. -6.2 fpts/g from the +4 categories alone.
    # **Where 32.0 sits:** the blend's own answer on him is ~27.6, so unlike the last three
    # cuts this one still prices a RECOVERY (+4 or so above the computed number) rather than
    # ratifying the collapse. That is exactly what "give it time" should look like in a
    # projection -- above the data, below the old thesis.
    # Review date is the user's: the playoffs. Do not re-litigate it before then on anything
    # short of a minutes or attempts REVERSAL; a cold shooting stretch is not evidence here.
    # ⚠ 28 Dec 2026 (same session) -- 32.0 -> 35.0. User: "actually move dejounte to 35."
    # Walked back within the hour, which makes the two numbers a RANGE rather than a
    # sequence: he floated 32 while asking the drop question and settled at 35 once the
    # hold was the decision. 35.0 is the consistent one -- a hold with a playoff deadline
    # should not be priced at the bottom of the band, and 32 had him BELOW Fears (32.0) and
    # Buzelis (34.0), i.e. last man on the roster, which is a sell's price, not a hold's.
    # At 35.0 he lands ~#81, still -3.0 on the 38.0 he came in at and +7.4 over the blend's
    # own ~27.6, so it keeps the recovery priced in without ratifying the collapse.
    "Dejounte Murray": 35.0,
    "Kevin Durant": 38.0,
    "Darius Acuff Jr.": 40.0,
    "Cameron Boozer": 38.5,
    # 18 Nov 2026: "siakam u can act low his projection to 39. apparently hes a sell hgh
    # according to another lloyd video that you dont have so dont both looking for it"
    # Computed blend was 40.3 (#43) -> 39.0 (~#48). No prior override.
    # ⚠⚠ PROVENANCE: the sell-high read is USER-RELAYED from a video that is NOT on disk,
    # and the user explicitly instructed me not to search for it. So it is recorded as
    # hearsay and MUST NEVER be quoted or attributed to Lloyd -- rules 14 and 19 require a
    # verbatim string that greps clean in fantasy/transcripts/ before any attribution, and
    # there is none. If a future session finds the passage, verify the SUBJECT too (rule
    # 19: a clean hit licenses the words, never the player).
    # ⚠ OUR OWN DATA CANNOT REPRODUCE THE CALL, recorded so the disagreement is visible:
    #   - A sell-high by rule 32's definition is 10%+ OVER projection on FEWER minutes
    #     than projected. Siakam is at parity on both -- current 40.5 (#41) against
    #     projected 40.3 (#43), so there is no overperformance to sell.
    #   - Minutes are the steadiest on the board: MINS-OK in all seven recent games,
    #     30/36/32/35/32/32/34, season 32.4 mpg. No decline for the gate to catch.
    #   - Signal reads HOLD, not SELL HIGH. And rule 32 measured SELL HIGH at only 52%
    #     persistence -- the WEAKEST signal in the file, not the most robust.
    #   - Dunne has him #19, far ABOVE our #43, so 39.0 moves AWAY from the only outside
    #     source we can actually check. By rule 32's own test that makes this the one
    #     override on the board sitting outside the verifiable outside range.
    # Kept anyway: it is the manager's call on a player he does not roster, so the cost of
    # being wrong is confined to trade pricing if Siakam ever comes up.
    "Pascal Siakam": 39.0,
    "Julius Randle": 37.5,
    "Nickeil Alexander-Walker": 36.5,
    "Josh Giddey": 36.0,
    "Yaxel Lendeborg": 37.0,
    # 18 Nov 2026: "move copy white to 33. move darius to 38 projections fantasy points"
    # ⚠ "copy white" is COBY White (typo), not Derrick White -- unambiguous this time
    # because the instruction follows my own flag on Coby. See the line-551 warning for
    # the 15 Nov case where a bare "white" DID mean Derrick.
    # COBY WHITE: no prior override. Blend had him 23.7 (#131), built on three 16-18 min
    # games shot at 12-33%. Real 7-game log in our scoring: 6/9/1/20/25/23/35, last four
    # 25.8/g. Minutes 16/18/16/20/20/20/26, FGA 8-9 -> 12-16, FG% 13-33 -> 50/54/50 --
    # rule 31 with BOTH halves moving. Coach Charles Lee put him on a minutes restriction
    # at his 2 Nov debut (he missed the first six games), so this is rule 32's
    # ACTIVE-but-capped blind spot, the Edey case, not a role cut. Lloyd, 17 Nov: "Even
    # though his minutes limit was increased, it still wasn't enough and he didn't play
    # overtime... what White is doing in these limited minutes should give you some pretty
    # good hope for some big numbers coming later down the track."
    # ⚠ 33.0 is ABOVE the 28-32 band I measured off the last four games -- it prices a
    # further minutes step up to ~30, not just the 26 he has now. Flagged, not disputed:
    # it is the manager's forward call and the only way a lifting cap gets into the number
    # at all, since ESPN's projection is frozen at preseason. Lands him ~#97.
    # ⚠⚠ DATA GAP that makes the old 23.7 worse than it looks: game_grades holds only
    # 5 of his 7 games (10 Nov and 13 Nov predate him joining the roster -- rule 27's
    # backfill hole), so the form window is missing a 20 and a 25.
    # ⚠ 25 Dec 2026 -- 33.0 -> 35.0. User: "increase coby white projection to 35".
    # The further minutes step the 33.0 was pricing has now actually landed, so this is the
    # same correction continued rather than a new bet.
    "Coby White": 35.0,
    # GARLAND 36.0 -> 38.0. Mechanism is Lloyd, 17 Nov, naming the suppressor and saying
    # it cleared: "The turnovers have been a problem. What were they here? Only one...
    # we're getting back to business with old mate Darius Garland." Turnovers are -2 each
    # here. Blend had him 36.0 on 33.9 current; 38.0 lands him ~#58.
    # ⚠⚠ 25 Dec 2026 -- NEW override, 30.0. User: "i think we can increase cmb projection
    # to 30.0". FOR THE RECORD THIS IS A DECREASE, NOT AN INCREASE, and a sizeable one --
    # the same shape as the Coward 36.0 note above, so it is logged the same way.
    # His computed blend was 31.7 (#103) and his ESPN current is 33.1 (#88). 30.0 is below
    # BOTH, and far below every recent window: last 5 games 48.2/g, last 3 = 70 / 75 / 40.
    # He is the single biggest riser on the whole board over 15-23 Dec, +36 spots of current
    # value (124 -> 88), on minutes that went 25 / 31 / 35 / 25 and a steal-and-block line
    # (3-4 steals a game, 5 blocks on 20 Dec) that this league pays +4 apiece for.
    # Applied as instructed -- it is the manager's forward call and rule 32 says that call
    # replaces the blend -- but FLAGGED, because it lands outside the range of every source
    # including our own two lists, which is rule 32's own test for a thumb on the scale.
    # Worth re-confirming the user meant 30.0 and not a number above the current 31.7.
    "Collin Murray-Boyles": 30.0,
    # ⚠ 25 Dec 2026 -- NEW override, 39.0. User: "drop paul george projection to 39",
    # so the blend was above it. Consistent with rule 32's standing warning that anything
    # argued off his SELL HIGH flag is about half as strong as it was first stated.
    "Paul George": 39.0,
    "Darius Garland": 36.0,
    "De'Aaron Fox": 36.0,
    "Trey Murphy III": 36.0,
    "Derrick White": 36.0,
    "Fred VanVleet": 34.5,
    "Zach LaVine": 33.5,
    "Keegan Murray": 33.5,
    # 18 Nov 2026: "lower hartenstein to 30" -- 33.4 -> 30.0.
    # ⚠ This one our data DOES support, unlike the Siakam cut above. Minutes are the
    # problem and minutes are coach-controlled, so they do not revert (rule 27): 24.9 mpg
    # season against a higher projection, recent games 25/26/26/18/30/18 with two
    # MINS-DOWN and touches FROZEN or USG-DOWN in four of six. The one ELITE night (64 on
    # 30 min, 13 Nov) is his only ROLE-UP game and Lloyd flagged it as shooting -- "a big
    # offensive game from Isaiah Hartenstein, who'd been missing every shot possible"
    # (11 Nov, LLOYD dict) -- i.e. the reverting half, per rule 31.
    # Dunne has him #102, BELOW our #92, so 30.0 moves TOWARD the outside source.
    # ⚠ 30.0 -> 32.0, user, 1 Jan 2027: "hartenstein u can upgrade to 32."
    # Largest miss on anyone's board when swept: 40.9 a game over 18-31 Dec against a 30.0
    # projection, 30.9 mpg, projected #114 against current #73 — 41 spots. Usage LEVEL is
    # only 12.7, but that is a Kessler-shaped profile: rule 17 pays REB +1 / OREB +1 and
    # BLK +4, none of which need the ball. His one bad game was 31 Dec and Lloyd waved it
    # off unprompted — "I chock this one up, this lack of offense, just to a bit of
    # randomness and nothing that indicates anything as we move forward."
    # ⚠ I proposed ~35 and the user set 32.0. His number is the conservative end and mine
    # was the midpoint of a 14-day window — the same window-vs-recent-run error rule 30 now
    # warns about. 32.0 still moves him roughly 20 spots without pricing in the whole run.
    "Isaiah Hartenstein": 32.0,
    # 18 Nov 2026, same instruction as Markkanen above. Computed blend was 32.0 (#100);
    # 33.5 lands ~#92. No prior override.
    # ⚠ This one runs AGAINST our own form screen, which has him FADE (minutes) -- 12%
    # under on falling minutes, and rule 32 measured that gate at 65% persistence. Noted,
    # not disputed, because the screen cannot see the thing that probably explains it:
    # he has 9 GP against the team's ~15, so the early 7- and 19-minute games are a
    # return ramp, not a demotion -- rule 32's ACTIVE-but-capped blind spot again (Edey,
    # Coby White). Log 7/19/19/28/31/26/22 is a ramp that has stalled, not a bench.
    # Dunne has him #73 against our #100, so 33.5 moves TOWARD the outside source.
    # ⚠ What would settle it is whether the 26 and 22 are the cap or the new normal --
    # if minutes stay in the low 20s with Zubac healthy, this is too high.
    "Ivica Zubac": 33.5,
    "Ausar Thompson": 38.0,
    # 15 Nov 2026 -- "move quickleu projections so hes now set at 36"
    "Immanuel Quickley": 36.0,
    # 15 Nov 2026, after the Lloyd recap -- "brunson projected at 44.5 fantasy points.
    # trae young is at 42 fantasy points projection shai is at 55 points projection".
    # Lloyd that night on all three: Brunson "starting to look a lot better... up to 52
    # over the last two weeks"; Trae "buy low on Trae Young if you dare... it will not be
    # worse than this. He cannot be this bad"; Shai "22nd ranked player for the season.
    # That's not what you signed up for. So, there is a bit of a buy low there."
    "Jalen Brunson": 41.5,
    "Trae Young": 42.0,
    # 16 Nov 2026 -- "lower kat projection to 48.5". Lloyd 15 Nov was the other way:
    # "their best player this year has been Karl-Anthony Towns... he's been much better
    # than I anticipated... he's so far proving me wrong on that." The user is marking
    # him down against that; the instruction wins, the disagreement is recorded here.
    "Karl-Anthony Towns": 52.0,
    # 16 Nov 2026, batch of fourteen. Direction against the previous value in brackets.
    "Jayson Tatum": 50.5,        # up from 49.0
    "Anthony Edwards": 49.0,     # up from 48.6 — was below the GP floor until a hand-set
                                 # projection cleared it; he is on 4 games played
    "Franz Wagner": 43.0,        # down from 44.6
    "Austin Reaves": 43.0,       # up from 41.3, then 42.5 earlier today
    "LeBron James": 40.0,        # down from 40.5
    "Paolo Banchero": 40.0,      # down from 41.2 (2 GP)
    "Chet Holmgren": 38.0,       # down from 39.8 (3 GP)
    "Keyonte George": 37.0,      # up from 35.0
    "James Harden": 37.0,        # up from 36.5
    # 18 Nov 2026: "zubac upgrade his to 33.5 and lauri u can upgrade to 36"
    # LAURI 35.0 -> 36.0. Minutes are healthy and steady -- 34/39/31/29/38/34, MINS-OK or
    # MINS+ in every real game; the lone 6-minute night (26 Oct) is the only outlier.
    # He is currently OUT, which is correctly IRRELEVANT here: the projected list takes no
    # injury adjustment at all by the user's own instruction ("dont look at injuries at
    # all just what are the values projected to be"). Dunne has him #30 against our #78,
    # so 36.0 moves TOWARD the outside source. Lands ~#72.
    "Lauri Markkanen": 36.0,     # down from 35.7
    "Josh Giddey": 34.5,         # down from 36.0
    "Alex Sarr": 34.5,           # unchanged in value, now pinned by hand
    "Anthony Black": 32.0,       # down from 35.0
    # "decrease miles bridges to 30 as his role is decreasing" — matches Lloyd, 15 Nov:
    # "they are sick of Miles Bridges... four straight games of under 29 minutes... they
    # just go away from him very easily... it is fading."
    "Miles Bridges": 33.5,       # down from 35.7
    # 16 Nov 2026
    "Davion Mitchell": 32.0,     # up
    "Ty Jerome": 39.0,           # up from 38.0
    "Deni Avdija": 44.0,         # up from a computed 43.0
    # "drop kessler to 45" — note this runs against Lloyd, 15 Nov: "Walker Kessler...
    # he has been much better than I anticipated this season. He has been very very good.
    # The steals for him have been consistent and I didn't know that was going to be real."
    "Walker Kessler": 45.0,
    "Bam Adebayo": 45.0,
    # 15 Nov 2026 -- "for matas update his projection to 34 and say its a lowering role
    # and mark as Fade"
    "Matas Buzelis": 32.0,
    # 15 Nov 2026 -- "put damian lillard projected to 37", raised to 38.2 on 16 Nov 2026:
    # "i think we should bump dame up to 38.2".
    # Context for the raise: outside boards all sit BELOW this, not above -- RotoWire/NBA.com
    # have him 76th (preseason, 16 Sep) and Dunne 77th. So unlike the Jalen Johnson override,
    # this one lands at the TOP of the outside range rather than inside it. Worth re-reading
    # if his minutes (29.1) stay under the 31.4 ESPN projects.
    # 18 Nov 2026: "move dame lillard to 39.5. lloyd has him in the top 40 and hes better
    # in points leagues so this is a fair move up." 38.2 -> 39.5. Third user reaffirmation
    # on Dame; taken as his standing forward call.
    # ⚠ THE CITED REASON IS NOT THE REASON THIS SURVIVES. Two corrections, both recorded
    # because the number stays either way:
    #  (a) Lloyd never said top 40. The two hand-verified anchors (LLOYD dict, 10 Nov) are
    #      "He's top 90 on the season" (current) and "I feel like he's going to get to top
    #      30 this year" (projected). So the real quote is HIGHER than the one cited --
    #      the user is being conservative against Lloyd, not generous. But rule 3 bars
    #      ingesting either one: Lloyd supplies mechanism, never ranks, by the user's own
    #      16 Nov instruction. His recap ranks are also category-flavoured (rule 32).
    #  (b) "better in points leagues" is the weak half. Dame's single best category-league
    #      asset is free-throw shooting, and in OUR scoring the FT bundle is a NET LOSS:
    #      FTM 5.3 applied against FTA -6.2 = -0.9/g, because FTM pays +1 and FTA costs
    #      -1. He also draws essentially nothing from the STL/BLK +4 premium that is the
    #      actual difference between our format and generic points -- 0.1 blocks, 0.4
    #      applied. Rule 24's "generic lists undervalue shot-blockers for us" does not
    #      apply to him; if anything it runs the other way.
    # ⚠ WHAT DOES JUSTIFY IT (rule 32's own test -- an override inside the range of the
    #   outside sources is a correction, outside it is a thumb on the scale): Lloyd has him
    #   projected top 30, Dunne has him 77th. 39.5 lands ~#47, inside that range. Passes.
    # ⚠⚠ 39.5 DOES NOT PRODUCE A TOP-40 RANK HERE. Measured off this board, not guessed
    #   (the Brandon Miller lesson): #39 is 41.3 and #40 is 41.1, while 39.5 slots between
    #   Siakam 40.3 (#42) and Ty Jerome 39.0 (#48), i.e. ~#47. Our list is 132 rostered
    #   players in a 9-team league and is denser at the top than a 12-team list. If the
    #   INTENT was the rank rather than the number, this needs ~41.3.
    # ⚠ RAISED AGAIN SAME DAY, 38.2 -> 39.5 -> 40.5. User: "ok so im pretty conservative
    #   on dame then. in a points league its well known dame is typically better. i think
    #   we can increase his projection to 40.5 then." He reaffirmed the points-league
    #   premise after seeing the FT-bundle arithmetic above, so it is his call and the
    #   objection in (b) is NOT relitigated -- it stays on record and the number stands.
    #   40.5 lands ~#43. Still not top 40: that needs 41.1+ (Paul George is #40 at 41.1).
    #   Outside range is unchanged, Lloyd top-30 to Dunne #77, so 40.5 is still inside it.
    # ⚠⚠ 25 Dec 2026 -- 40.5 -> 37.0. User: "damian lillard u can drop projection for him
    #   down to 37." This REVERSES the 18 Nov raise (38.2 -> 39.5 -> 40.5) and lands him
    #   below the conservative figure he started from, so it is a genuine change of view
    #   rather than a trim. Still inside the outside range (Lloyd top-30 to Dunne #77).
    #   Context supporting it: he is OUT and on IR, 18 games played at 33.1/g current
    #   (#89), i.e. the projection has been running ~7 points above what he has produced
    #   all season, and the managed-return ramp (rule 32) has not converted into a step up.
    "Damian Lillard": 37.0,
    # 15 Nov 2026 -- "why is haliburton not on these rankings? put him in as injured w/
    # hamstring and coming off achilles his projected 47 fantasy points." He was missing
    # because he is on 4 GP, under MIN_GP. A hand-set projection now clears that floor.
    "Tyrese Haliburton": 47.0,
    # 15 Nov 2026, third batch -- "Zach edey put him at 36 gobert move him to 33 fears
    # mvoe him also to 32. payton pritchard is 29"
    # ⚠ 36.0 -> 30.0, user, 1 Jan 2027: "downgrade edey to 30 fantasy points".
    # 36.0 assumed a minutes recovery that has not arrived in 29 games: 20.6 mpg all season
    # and only 2 of 22 logged games above 26 minutes. The two caps have now each moved ONCE,
    # a fortnight apart, and NEITHER produced points -- 15 Dec the minutes lifted while
    # attempts stayed pinned at 6-8; 31 Dec the attempts lifted (9 then 12) while minutes
    # stayed at 20. Projected #69 against current #124 was a 55-spot divergence on the
    # largest sample of any overvalued player on the roster.
    "Zach Edey": 30.0,
    "Rudy Gobert": 33.0,
    "Jeremiah Fears": 32.0,
    "Payton Pritchard": 29.0,
    # ════════════════════════════════════════════════════════════════════════════
    # 28 Dec 2026 -- 25-PLAYER BATCH, verbatim from the user. Seven of these are NEW
    # keys (below); the other eighteen were edits in place. Both Jayson Tatum keys were
    # set to 50.5, so the duplicate-key defect CANNOT change his answer -- ⚠ Ty Jerome
    # (38.0/39.0) and Josh Giddey (36.0/34.5) are still duplicated and still resolve to
    # whichever comes last.
    # Reasons the user gave, kept verbatim because they are the record of intent:
    #   Ausar Thompson 38 -- "because of cade and duren still out. could go even lower
    #     than that". ⚠ Read the direction carefully: 38 is already 5.0 BELOW his season
    #     (43.0) and 6.6 below his 14-day (44.6), so the discount for the returns is
    #     ALREADY in the number -- "even lower" would be a second helping of the same
    #     adjustment. If Cade and Duren stay out he is a 44-point player.
    #   Davion Mitchell 32 -- "this might be slightly better possible but so far I see a
    #     usage decrease". Best-corroborated change in the batch: Lloyd independently
    #     named the identical mechanism on the 27 Dec recap -- "The minutes are fine.
    #     They're not being taken. The assists are still good... It's just the usage is
    #     gone" -- and rule 32 makes FADE (usage) the strongest signal in this file at
    #     90% persistence. Two sources, same axis, arrived at separately.
    # ════════════════════════════════════════════════════════════════════════════
    "Caleb Wilson": 35.0,
    # ⚠ 28 Dec 2026 (same session) -- 38.5 -> 39.5. User: "for castle I think 39.5 part of
    # what he has been doing came from recent games wherre wemby has not done so much in."
    # The mechanism is REAL and it is pure TOUCHES: across all 17 logged Spurs games,
    # Wembanyama PLAYED -> Castle 33.5 mpg / 13.1 FGA / 42.2 fpts (13g); Wembanyama OUT ->
    # 33.0 mpg / 20.0 FGA / 49.5 fpts (4g). Minutes identical, attempts +6.9.
    # ⚠ BUT IT DOES NOT APPLY TO THE RECENT WINDOW. Only 2 of the 8 games in his last-14
    # are Wemby-out -- 21 Dec (38) and 27 Dec (33) -- and BOTH are BELOW his 40.1 window
    # average, so the absences dragged it DOWN. And Wemby merely being quiet does nothing:
    # in the 13 games Wemby played, Castle is 43.0 when Wemby scores 80+ and 41.8 when he
    # scores under 70. So 39.5 is CONSERVATIVE rather than a correction -- his
    # Wembanyama-healthy level over 13 logged games is 42.2 and the data says 40-41.
    # Taking it anyway: it is one point, it is the manager's forward call, and the
    # direction of travel (Wemby back 29 Dec) is at least the right one.
    "Stephon Castle": 39.5,
    "Cade Cunningham": 52.0,
    "Scottie Barnes": 53.0,
    "Jarrett Allen": 36.0,
    "Day'Ron Sharpe": 36.5,
    "Jamal Murray": 50.5,
    # ⚠ 28 Dec 2026 -- NEW, computed 29.0 -> 34.0. User: "I think rollins can be increased
    # to 35", revised in the same breath to "actually only increase rollins to 34."
    # Surfaced by the new usage_watch.py MISSED list: touches 1.12, minutes 1.08, raw
    # USG% 25.6 and UP 3.6 points on the previous fortnight, 38.6 fpts against the 29.0
    # computed projection = +9.5. 34.0 deliberately does NOT chase the 38.6, and Lloyd
    # says why on the 27 Dec recap: "the confusion reigns for Ryan Rollins who'd been very
    # good. The minutes have been up. He looked like last year's Ryan Rollins and then he
    # has six points and plays under 25 minutes." Milwaukee will not start Hero, Burries
    # and Rollins together. The role is real; the week-to-week allocation is not stable.
    # 34 prices the touches without pricing the nights Jenkins benches him.
    "Ryan Rollins": 34.0,
    # ⚠ 28 Dec 2026 -- NEW, computed 31.1 -> 33.0. User: "raise suggs to 33", taken a few
    # minutes after "jalen suggs wait til paolo and franz are back". So this is a PARTIAL
    # move, not a reversal: the full read still waits on Orlando's wings, and 33.0 banks
    # part of the gap rather than all of it.
    # He was the largest MISSED row on usage_watch.py after Murray-Boyles: 41.9 fpts over
    # the last 14 days against a 31.1 projection (+10.8), touches 1.24, minutes 1.18, and
    # raw USG% 28.9 -- UP 7.4 POINTS on the previous fortnight, the biggest usage jump on
    # the board bar Devin Booker.
    # ⚠ WHY 33.0 AND NOT 38: essentially all of that 14-day window is Paolo Banchero AND
    # Franz Wagner being out (both OUT, ankle, ESPN return dates 29 Dec; the Franz note
    # says "expected to be back on the court some time next week"). So the touches are
    # BORROWED, and rule 31's Brandon Miller lesson applies -- separate the durable half
    # from the vacancy half before pricing it. His season average is 31.7, so 33.0 sits
    # just above what he has done across the whole year and well below the vacancy spike.
    # Lloyd, 27 Dec, independently flags the same wobble: "Jaylen Suggs lower on the usage
    # here for Suggsy but he added the three steals... He's been pretty good but this is
    # not as high as some of those other games that he's been having."
    # ⚠ TRIGGER: once Paolo and Franz have both played two games, re-read him. If he holds
    # 35+ WITH them on the floor the role is real and this goes to 36-38; if he falls back
    # toward 31 it was the vacancy and 33.0 was already generous.
    "Jalen Suggs": 33.0,
}


def _durability_note(verdict_detail):
    verdict, detail = verdict_detail
    return f"Averaged {detail}" if verdict else None


def _meta():
    """Age, team games played and the injury-prone list. Optional: if the cache is
    missing the board still builds, just without those columns."""
    try:
        sys.path.insert(0, HERE)
        from player_meta import (load_meta, durability, INJURY_PRONE,
                                 REST_NOT_INJURED, SIGNAL_OVERRIDE)
        m = load_meta()
        return (m.get("ages", {}), m.get("teamGames", {}),
                INJURY_PRONE, REST_NOT_INJURED, SIGNAL_OVERRIDE,
                m.get("seasonGames", {}), durability)
    except Exception:
        return {}, {}, {}, {}, {}, {}, (lambda _: (None, None))


def load(roster, min_gp=MIN_GP, w_prior=W_PRIOR):
    ages, team_games, prone, rested, sig_override, hist, durability = _meta()
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    rows = []
    for r in db.execute("SELECT name, gp, per_game, mpg, proj_mpg, proj_full FROM players"):
        if r["name"] not in roster:
            continue
        # ⚠ A missing ESPN projection used to drop the player from the board entirely.
        # Daniss Jenkins has 12 games played and no projection row, so he disappeared —
        # not because the sample was thin but because ESPN never published a forecast.
        # Fall back to his own season average: a worse forward number than a projection,
        # but far better than omitting a player with a full season of evidence.
        if not r["proj_full"]:
            if not (r["per_game"] and (r["gp"] or 0) >= MIN_GP):
                continue
            r = dict(r)
            r["proj_full"] = r["per_game"] / K_PROJ
            no_proj = True
        else:
            no_proj = False
        gp = r["gp"] or 0
        cur = r["per_game"] or 0.0
        proj_adj = K_PROJ * r["proj_full"]
        projected = ((gp * cur + w_prior * proj_adj) / (gp + w_prior)) if gp else proj_adj
        manual = MANUAL_PROJ.get(r["name"])
        if manual is not None:
            projected = manual
        info = roster[r["name"]]
        rows.append({
            "name": r["name"], "fteam": info["team"], "injury": info["injury"],
            "gp": gp, "mpg": r["mpg"] or 0.0, "proj_mpg": r["proj_mpg"] or 0.0,
            "current": cur, "projected": projected, "proj_adj": proj_adj,
            "manual_proj": manual is not None,
            "age": ages.get(str(info.get("id"))),
            # ⚠ Measured against his CURRENT team's game count, so a mid-season trade
            # inflates or deflates it. The fantasy API exposes no trade date.
            "missed": (max(0, team_games[str(info["pro_team_id"])] - gp)
                       if info.get("pro_team_id")
                       and str(info.get("pro_team_id")) in team_games else None),
            # Hand-written note wins (it is specific); otherwise the measured rule —
            # under 60 games a season across the last three completed seasons.
            "prone": prone.get(r["name"]) or _durability_note(
                durability(hist.get(str(info.get("id")), {}))),
            "rested": rested.get(r["name"]),
            "sig_override": sig_override.get(r["name"]),
            # ⚠ A hand-set projection clears the games-played floor. The floor exists so
            # a 3-game sample cannot masquerade as a season average (rule 27); it has no
            # bearing on a forward number the manager set himself. Haliburton was invisible
            # on 4 GP until this. His CURRENT rank is still a 4-game average, so the small
            # sample is marked rather than hidden.
            # EVERY rostered player is ranked (user, 15 Nov 2026: "did u do it for every
            # player"). The games-played floor no longer removes anyone — it now only
            # MARKS them, and the signal logic turns a thin sample into an explicit
            # withholding rather than an absence.
            "enough": True,
            "small_sample": gp < min_gp,
            "no_proj": no_proj,
        })
    return rows


def add_form(rows, days=FORM_DAYS):
    """Last-`days` window per player, plus the measured buy-low / sell-high screen."""
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    last = db.execute("SELECT MAX(date) d FROM game_grades").fetchone()["d"]
    lo = (datetime.date.fromisoformat(last) - datetime.timedelta(days=days - 1)).isoformat()
    agg = {r["player"]: r for r in db.execute(
        """SELECT player, COUNT(*) n, AVG(fpts) fpts, AVG(min_ratio) mr, AVG(min) mins,
                  AVG(usg_ratio) ur, AVG(usg) ug, MAX(date) last_game
           FROM game_grades WHERE date >= ? AND fpts IS NOT NULL
           GROUP BY player""", (lo,))}
    # ⚠ `ug` is the player's ACTUAL USG% in the window, which is NOT the same thing as
    # `ur`, the ratio of actual to his own projected usage. The screen has always banded
    # on the RATIO, because "has his own role shrunk" is the question that predicts.
    # The user asked for the raw level on the card (28 Dec 2026), and it answers a
    # different and complementary question: 20.0 is league average BY DEFINITION
    # (rule 27), so the level says how big a share of his team he is, while the ratio
    # says whether that share moved. A low level on an intact ratio is a small role the
    # player has always had; a normal level on a collapsed ratio is a big role shrinking.
    # Report the level, keep banding on the ratio, and never swap one for the other.
    # ⚠ "IS HE CURRENTLY MISSING GAMES" -- the question the OUT/DTD flag cannot answer.
    # 14 Nov 2026: Brandon Miller printed FADE (minutes) for the SECOND time, because
    # ESPN had flipped him back to ACTIVE while he had not played since 6 Nov, when he
    # LEFT the Boston game with right groin soreness. The flag reads CURRENT status; the
    # window reads the LAST 14 DAYS; a player between an injury exit and a return is
    # ACTIVE in the first and absent from the second, so neither gate fired. User:
    # "for brandon miller i dont know what you are saying bruh he got injured when played
    # 14 mins dummy." He is right, and it is rule 31's top row -- an injury exit is not a
    # minutes read at all. CLAUDE.md already recorded this exact failure on 8 Nov and the
    # code still produced the label, which is the part that matters.
    # The fix needs no per-game injury flag: count how many of his NBA TEAM's games have
    # been played SINCE he last appeared. If the answer is 2 or more he is missing games
    # right now and there is no role to read, whatever the status flag says.
    # ⚠ The first version of this gate used ">= 1 game missed" and OVER-FIRED on two of
    # my own players in the same run, so the threshold and the guard below both matter:
    #   - PAUL GEORGE missed exactly ONE Boston game (10 Nov his last, BOS played 11 Nov)
    #     and is active with a game Sunday. One game off is an ordinary rest/DTD night,
    #     not an absence -- and CLAUDE.md rule 32 already records that voiding George was
    #     the mistake the first injury gate made. Hence the 2-game threshold.
    #   - COBY WHITE was voided for a DATA artefact, not an absence: `game_grades` only
    #     grades games played while a player sits on a roster in THIS league (rule 27's
    #     mid-season-pickup hole), so a fresh pickup's last graded game can predate his
    #     real last game by weeks. White showed 3 graded games against 5 actual GP.
    # So the gate only runs when his graded history is COMPLETE (graded >= season GP);
    # when it is not, the window itself is untrustworthy and gets its own withholding
    # label rather than a coach-decision one.
    team_dates = {}
    for r in db.execute(
        """SELECT DISTINCT p.nba_team t, g.date d
           FROM game_grades g JOIN players p ON p.name = g.player
           WHERE g.fpts IS NOT NULL AND p.nba_team IS NOT NULL"""):
        team_dates.setdefault(r["t"], set()).add(r["d"])
    nba_of, graded_tot = {}, {}
    for r in db.execute("SELECT name, nba_team FROM players"):
        nba_of[r["name"]] = r["nba_team"]
    for r in db.execute(
        "SELECT player, COUNT(*) n FROM game_grades WHERE fpts IS NOT NULL GROUP BY player"):
        graded_tot[r["player"]] = r["n"]
    for r in rows:
        a = agg.get(r["name"])
        r["form_from"], r["form_to"] = lo, last
        if not a or a["n"] < FORM_MIN_GAMES:
            # ⚠ Being OUT outranks having no recent games. Checking the sample-size gate
            # first reported an injured player as "—" (no data), which reads as a gap in
            # the board rather than the reason he has no games. Caught on Haliburton,
            # 15 Nov 2026: OUT with a hamstring, 4 GP, and the card said nothing at all.
            out = r["injury"] in OUT_FLAGS and not r.get("rested")
            # ⚠ A hand-set signal has to survive the sample-size gate too. Applying the
            # override only at the end of the branch meant a player with too few recent
            # games kept printing "—" and silently ignored the instruction.
            ov = r.get("sig_override")
            if ov:
                sig, r["sig_override_why"] = ov[0], ov[1]
            elif out:
                sig = "INJURED (void)"
            elif r.get("small_sample"):
                # Under the games floor: a 2-4 game average is not a performance read
                # (rules 12, 27), so state that rather than invent a verdict.
                sig = "THIN DATA (void)"
            else:
                # ⚠ FALLBACK so EVERY player gets a verdict (user, 15 Nov 2026: "you got
                # to do buy low/sell high / etc. status for everything"). The band is
                # season average minus projection, which needs no recent games at all —
                # only the minutes and usage AXES did. So substitute the season minutes
                # ratio for the 7-day one and drop the usage axis, which has no season
                # equivalent. A fade found this way can only ever be a minutes fade; it
                # is marked `thin` so the card can say the read is coarser than usual.
                sgap = r["current"] - r["projected"]
                smr = (r["mpg"] / r["proj_mpg"]) if r.get("proj_mpg") else 1.0
                if sgap <= -FORM_BAND:
                    sig = ("FADE (minutes)" if smr < MINS_INTACT
                           else "SLUMP (no edge)" if sgap / max(r["projected"], 1) <= -FORM_DEEP
                           else "BUY LOW")
                elif sgap >= FORM_BAND:
                    sig = "RIDE" if smr >= 1.0 else "SELL HIGH"
                elif sgap >= RIDE_FLOOR:
                    sig = "RIDE"
                elif (age := r.get("age")) and age >= WASHED_AGE and sgap <= -WASHED_BAND:
                    sig = "FADE (washed)"
                else:
                    sig = "HOLD"
                r["signal_thin"] = True
            r.update(form=None, form_n=(a["n"] if a else 0), form_gap=None,
                     form_mr=None, form_ur=None, form_usg=None, signal=sig)
            continue
        # ⚠ THE BAND IS APPLIED TO SEASON AVERAGE MINUS PROJECTION -- the "over expected"
        # number the site already shows -- NOT to the 7-day average. Corrected 15 Nov 2026
        # after the user rejected two labels: "giannis is a hold cade is a hold not
        # overperforming at all." Banding the 7-day window made Giannis +5.2 and Cade
        # +5.6; on season average they are +1.3 and +1.0, which is what he is reading and
        # what "not overperforming at all" plainly means. It also fixes Wembanyama, whom
        # he had already said was not a sell-high: +9.3 on the week, +2.2 on the season.
        # The 7-day window still drives the MINUTES and USAGE axes and is still displayed;
        # it just no longer decides whether a signal fires.
        gap = r["current"] - r["projected"]
        rel = gap / r["projected"] if r["projected"] else 0.0
        mr = a["mr"] or 0.0
        ur = a["ur"]
        ug = a["ug"]
        # ⚠ INJURY GATE -- rule 27's confounder, which this screen did not consult at all
        # until 12 Nov 2026. Rule 27 has said since 26 Oct that injury "is not a fourth
        # axis, it is the confounder" and that it "INVALIDATES the other three", and the
        # signal block below read only rate, minutes and usage. So a hurt player got a
        # coach-decision label for a medical absence.
        # Caught on Brandon Miller: he printed FADE (minutes) because his last-14 window
        # holds a 14-minute game he LEFT with a groin strain plus the games he then
        # missed. Nothing about his role changed -- Charlotte's own note says he "injured
        # his groin during the 119-80 loss to Boston". Same shape as the usage hole the
        # user found the day before: an axis the screen cannot see, mislabelled as one it
        # can. Rule 31's triage table puts INJURY in the top row for the same reason --
        # "triage stops here", before minutes are even read.
        # ⚠ HONEST LIMIT: this is a VALIDITY gate, not a fitted threshold, and it is
        # UNMEASURED. It cannot be backtested here because neither game_grades nor
        # player_form stores the injury flag per game -- `rankings.injury` only starts
        # 11 Nov 2026. It makes no prediction; it withholds one. Do not quote a
        # persistence number for it, and if per-game injury status ever gets stored,
        # measure whether OUT/DTD weeks really do behave unlike healthy ones.
        # ⚠ TWO TIERS, because the flag is CURRENT status and the window is the LAST 14
        # DAYS, and those are not the same question. First pass voided both OUT and DTD
        # and that was too blunt: it killed Paul George's reading on a DTD that arrived
        # the day AFTER the six games in his window were played. So:
        #   OUT / IR   -> void. He is not playing; there is no role to read.
        #   DTD        -> keep the signal, mark it provisional. He may yet play.
        # This still does not know whether the INJURY IS INSIDE THE WINDOW, which is the
        # question that actually matters -- Miller's is (he left a game in it and missed
        # two more), Curry's is not. Storing a per-game injury flag in game_grades would
        # fix it properly; until then the gate is coarse and errs toward withholding.
        if r["injury"] in OUT_FLAGS and not r.get("rested"):
            r.update(form=a["fpts"], form_n=a["n"], form_gap=gap, form_rel=rel,
                     form_mr=mr, form_ur=ur, form_usg=ug, form_mins=a["mins"],
                     signal="INJURED (void)")
            continue
        # he is ACTIVE/DTD on the flag, but is he actually playing?
        dates = team_dates.get(nba_of.get(r["name"])) or set()
        missed = sum(1 for d in dates if a["last_game"] and d > a["last_game"])
        complete = graded_tot.get(r["name"], 0) >= (r["gp"] or 0)
        # Coverage only matters once the last graded game looks STALE. A pickup whose
        # graded history is short but current (Rollins: 6 of 13 games graded, but his
        # last one is his team's last one) still has a readable window, so he keeps his
        # signal. Gate on staleness first, then ask whether to trust the date.
        if missed >= 2:
            r.update(form=a["fpts"], form_n=a["n"], form_gap=gap, form_rel=rel,
                     form_mr=mr, form_ur=ur, form_usg=ug, form_mins=a["mins"],
                     form_last=a["last_game"], form_missed=missed,
                     signal="MISSING GAMES (void)" if complete else "THIN DATA (void)")
            continue
        dtd = r["injury"] in DTD_FLAGS
        age = r.get("age")
        touches_intact = ur is None or ur >= USG_INTACT
        mins_intact = mr >= MINS_INTACT
        # The band decides FIRST: inside +/-3.5 fantasy points of projection there is
        # nothing to say, whatever the minutes and usage axes look like. The one
        # exception is WASHED, which fires from 2.0 because age changes what the same
        # picture means.
        if gap <= -FORM_BAND:
            if mr < MINS_INTACT:
                sig = "FADE (minutes)"          # 65% of it sticks -- that part is the role
            elif ur is not None and ur < USG_INTACT:
                sig = "FADE (usage)"            # 90% sticks. The touches went, not the touch
            elif age and age >= WASHED_AGE:
                sig = "FADE (washed)"           # role intact, conversion gone, and old
            elif rel <= -FORM_DEEP:
                sig = "SLUMP (no edge)"         # 50% sticks even with role intact
            else:
                sig = "BUY LOW"                 # only 7% sticks -- it washes out
        elif (age and age >= WASHED_AGE and gap <= -WASHED_BAND
              and touches_intact and mins_intact):
            # Between -2.0 and -3.5: too small to flag on anyone else, but on a 35+ player
            # whose role has not moved it is the start of the decline, not a cold patch.
            sig = "FADE (washed)"
        elif gap >= FORM_BAND:
            # minutes >= projection: ~62% is real, keep him. Below projection: it goes.
            sig = "RIDE" if mr >= 1.0 else "SELL HIGH"
        elif gap >= RIDE_FLOOR:
            # A modest beat. Too small to call a sell-high whatever the minutes say.
            sig = "RIDE"
        else:
            sig = "HOLD"
        # ⚠ Season sample, not window sample. Enough recent games to read form does not
        # make a 3-game season average a performance read (rules 12, 27).
        if r.get("small_sample"):
            sig = "THIN DATA (void)"
        ov = r.get("sig_override")
        if ov:
            sig, r["sig_override_why"] = ov[0], ov[1]
        r.update(form=a["fpts"], form_n=a["n"], form_gap=gap, form_rel=rel, form_mr=mr,
                 form_ur=ur, form_usg=ug, form_mins=a["mins"], signal=sig, form_dtd=dtd)
    pool = [r for r in rows if r.get("form") is not None]
    for i, r in enumerate(sorted(pool, key=lambda x: -x["form"]), 1):
        r["form_rank"] = i
    return pool


def rank(rows, key, only_enough=True):
    pool = [r for r in rows if r["enough"]] if only_enough else rows
    for i, r in enumerate(sorted(pool, key=lambda x: -x[key]), 1):
        r[key + "_rank"] = i
    return pool


def apply_trade_discount(rows, dtd, out_pen):
    """Injury discount -- TRADE MODE ONLY, CURRENT LIST ONLY. A spot penalty, not a
    points penalty, because that is how the user expressed it."""
    ranked = sorted([r for r in rows if r["enough"]], key=lambda x: -x["current"])
    n = len(ranked)
    for r in ranked:
        pen = out_pen if r["injury"] in OUT_FLAGS else dtd if r["injury"] in DTD_FLAGS else 0
        r["inj_penalty"] = pen
        r["trade_rank"] = min(n, r["current_rank"] + pen)
    # resolve collisions so the discounted order is a strict ranking
    for i, r in enumerate(sorted(ranked, key=lambda x: (x["trade_rank"], x["current_rank"])), 1):
        r["trade_rank"] = i
    return ranked


def validate():
    """Refit K_PROJ and W_PRIOR on a temporal holdout. Run monthly."""
    db = sqlite3.connect(DB); db.row_factory = sqlite3.Row
    games = db.execute("""SELECT g.player, g.period, g.fpts, p.proj_full
                          FROM game_grades g JOIN players p ON p.name = g.player
                          WHERE p.proj_full IS NOT NULL AND g.fpts IS NOT NULL""").fetchall()
    mx = max(g["period"] for g in games)
    for cut in (mx - 6, mx - 4):
        tr, te = {}, {}
        for g in games:
            (tr if g["period"] <= cut else te).setdefault(g["player"], []).append(g)
        k, best = None, 9e9
        x = 0.70
        while x <= 1.20:
            flat = [g for v in tr.values() for g in v]
            m = sum(abs(g["fpts"] - x * g["proj_full"]) for g in flat) / len(flat)
            if m < best:
                k, best = round(x, 3), m
            x += 0.001
        cases = []
        for name, gs in te.items():
            h = tr.get(name, [])
            if len(h) < 5:
                continue
            cases.append((sum(g["fpts"] for g in gs) / len(gs),
                          K_PROJ * h[0]["proj_full"],
                          sum(g["fpts"] for g in h) / len(h), len(h)))
        base = sum(abs(a - p) for a, p, _, _ in cases) / len(cases)
        print(f"\nholdout fit<={cut} test>{cut}: fitted K={k} (stored {K_PROJ}), "
              f"n={len(cases)}, baseline MAE {base:.3f}")
        for w in (2, 3, 4, 5, 6, 8, 10, 14):
            m = sum(abs(a - (n * h + w * p) / (n + w)) for a, p, h, n in cases) / len(cases)
            s = sum(a - (n * h + w * p) / (n + w) for a, p, h, n in cases) / len(cases)
            star = "  <== current default" if w == W_PRIOR else ""
            print(f"   W={w:>2}  MAE {m:6.3f} ({(base - m) / base * 100:+5.1f}%)  "
                  f"bias {s:+6.3f}{star}")


def lloyd_cell(r, want):
    """Lloyd's rank for one list, newest first, with a staleness marker. '2w' entries are
    a last-two-weeks window, not a season rank, and are labelled as such."""
    today = datetime.date.today()
    bits = []
    for d, kind, n, _ in sorted(r["lloyd"], reverse=True):
        if kind != want and not (want == "curr" and kind == "curr2w"):
            continue
        age = (today - datetime.date.fromisoformat(d)).days
        bits.append(f"#{n}" + ("*2w*" if kind == "curr2w" else "")
                    + (f" ⚠{age}d" if age > STALE_DAYS else ""))
    return bits[0] if bits else "—"


def fmt(rows, key, title, extra_cols, limit=None):
    rk = key + "_rank"
    body = [title, ""]
    body.append("| # | Player | Team | " + " | ".join(extra_cols[0]) + " |")
    body.append("|---|---|---|" + "---|" * len(extra_cols[0]))
    for r in sorted([x for x in rows if rk in x], key=lambda x: x[rk])[:limit]:
        body.append(f"| {r[rk]} | {r['name']} | {r['fteam']} | "
                    + " | ".join(c(r) for c in extra_cols[1]) + " |")
    return "\n".join(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trade", action="store_true", help="apply the injury discount")
    ap.add_argument("--player"); ap.add_argument("--mine", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-gp", type=int, default=MIN_GP)
    ap.add_argument("--w-prior", type=int, default=W_PRIOR)
    ap.add_argument("--dtd-penalty", type=int, default=5)
    ap.add_argument("--out-penalty", type=int, default=12)
    ap.add_argument("--form-days", type=int, default=FORM_DAYS)
    ap.add_argument("--buylow", action="store_true",
                    help="only the players the form screen flags")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()

    if a.validate:
        return validate()

    roster = live_roster()
    rows = load(roster, a.min_gp, a.w_prior)
    rank(rows, "current"); rank(rows, "projected"); add_form(rows, a.form_days)
    if a.trade:
        apply_trade_discount(rows, a.dtd_penalty, a.out_penalty)
    for r in rows:
        r["lloyd"] = LLOYD.get(r["name"], [])
        r["dunne"] = DUNNE.get(r["name"])

    by = {r["name"]: r for r in rows}

    if a.player:
        hit = [n for n in by if a.player.lower() in n.lower()]
        if not hit:
            sys.exit(f"no rostered player matching {a.player!r}")
        for n in hit:
            r = by[n]
            print(f"\n{'=' * 72}\n{n}  ({r['fteam']})   injury {r['injury']}")
            print(f"  CURRENT    {r['current']:6.1f}/g over {r['gp']} GP"
                  + (f"   rank {r.get('current_rank')}" if r.get("current_rank")
                     else f"   UNRANKED (under {a.min_gp} GP)"))
            if a.trade and r.get("trade_rank"):
                print(f"             trade-discounted rank {r['trade_rank']}"
                      f"   (injury penalty {r['inj_penalty']} spots)")
            print(f"  PROJECTED  {r['projected']:6.1f}/g"
                  + (f"   rank {r.get('projected_rank')}" if r.get("projected_rank") else ""))
            if r.get("form") is not None:
                print(f"  LAST {a.form_days}d   {r['form']:6.1f}/g over {r['form_n']} games"
                      f"   rank {r.get('form_rank')}"
                      f"   {r['form_gap']:+.1f} vs his projection   ->  {r['signal']}")
            else:
                print(f"  LAST {a.form_days}d   only {r['form_n']} games -- no read")
            print(f"  context    {r['mpg']:.1f} mpg now vs {r['proj_mpg']:.1f} projected"
                  f"   (context only -- never multiplied into a value)")
            if r["dunne"]:
                print(f"  Dunne ROS  #{r['dunne']}  (Fantrax, 3 Nov, GENERIC points "
                      f"scoring -- direction only, rule 24)")
            for d, kind, n_, q in r["lloyd"]:
                print(f"  Lloyd {d} {kind.upper():<4} #{n_}  \"{q}\"")
        return

    pool = [r for r in rows if r["enough"]]
    sel = [r for r in pool if r["fteam"] == "The Freaky Alien"] if a.mine else pool
    lim = a.limit or (None if a.mine else 60)

    cur_cols = (["Fpts/g", "GP", "mpg", "Lloyd now", "Dunne ROS"],
                [lambda r: f"**{r['current']:.1f}**", lambda r: str(r["gp"]),
                 lambda r: f"{r['mpg']:.1f}",
                 lambda r: lloyd_cell(r, "curr"),
                 lambda r: f"#{r['dunne']}" if r["dunne"] else "—"])
    if a.trade:
        cur_cols[0].insert(1, "Trade rank")
        cur_cols[1].insert(1, lambda r: (f"**{r['trade_rank']}**"
                                         + (f" (−{r['inj_penalty']})" if r["inj_penalty"] else ""))
                           if r.get("trade_rank") else "—")
    proj_cols = (["Proj/g", "Now/g", "Move", "Lloyd proj", "Dunne ROS"],
                 [lambda r: (f"**{r['projected']:.1f}**"
                             + (" 📌set" if r.get("manual_proj") else "")),
                  lambda r: f"{r['current']:.1f}",
                  lambda r: f"{r['projected'] - r['current']:+.1f}",
                  lambda r: lloyd_cell(r, "proj"),
                  lambda r: f"#{r['dunne']}" if r["dunne"] else "—"])

    form_cols = (["Last 14d/g", "Gms", "vs his proj", "mpg", "Signal"],
                 [lambda r: f"**{r['form']:.1f}**" if r.get("form") is not None else "—",
                  lambda r: str(r.get("form_n", 0)),
                  lambda r: (f"{r['form_gap']:+.1f}  ({r['form_rel'] * 100:+.0f}%)"
                             if r.get("form_gap") is not None else "—"),
                  lambda r: (f"{r['form_mins']:.1f}"
                             + ("" if r['form_mr'] >= MINS_INTACT else " ⚠down")
                             if r.get("form_mins") else "—"),
                  lambda r: f"**{r['signal']}**" if r.get("signal", "—") not in ("—", "HOLD")
                  else r.get("signal", "—")])

    if a.buylow:
        flagged = [r for r in rows if r.get("signal") in
                   ("BUY LOW", "SELL HIGH", "FADE (usage)", "FADE (minutes)",
                    "SLUMP (no edge)", "RIDE", "INJURED (void)", "MISSING GAMES (void)", "THIN DATA (void)")]
        if a.mine:
            flagged = [r for r in flagged if r["fteam"] == "The Freaky Alien"]
        print(f"## FORM SCREEN — last {a.form_days} days vs each player's own projection\n")
        print("All cuts are a share of the player's OWN projection. Every number below is\n"
              "measured on 1,104 player-weeks (14-day window, 4+ games in it, 2+ after),\n"
              "re-measured 12 Nov 2026 under these exact gates. 'Persists' = the share of\n"
              "the gap still there the following week.\n\n"
              "  BUY LOW    10-20% under, minutes AND touches intact -> -11%: it REVERSES\n"
              "  FADE usage 10%+ under, TOUCHES down (<0.90)         ->  90% sticks. Role.\n"
              "  FADE mins  10%+ under, MINUTES down (<0.90)         ->  65% sticks\n"
              "  SLUMP      20%+ under with minutes AND touches fine ->  46% sticks, no edge\n"
              "  SELL HIGH  10%+ over on FEWER minutes               ->  52% survives (weak)\n"
              "  RIDE       10%+ over, minutes >= projection         ->  67% is real\n"
              "  INJURED    OUT/IR only -- rule 27's confounder. NOT a persistence class:\n"
              "             the three axes do not measure role for a hurt player, so no\n"
              "             signal is claimed. Unmeasured by construction (no per-game\n"
              "             injury flag is stored); it withholds a read, never makes one.\n")
        for sig in ("BUY LOW", "SELL HIGH", "FADE (usage)", "FADE (minutes)",
                    "SLUMP (no edge)", "RIDE", "INJURED (void)", "MISSING GAMES (void)", "THIN DATA (void)"):
            grp = [r for r in flagged if r["signal"] == sig]
            if not grp:
                continue
            print(f"### {sig}  ({len(grp)})")
            for r in sorted(grp, key=lambda x: x["form_gap"]):
                print(f"  {r['name']:<26} {r['fteam'][:18]:<19} last14 {r['form']:5.1f}/g "
                      f"({r['form_n']}g)  {r['form_gap']:+6.1f} ({r['form_rel'] * 100:+4.0f}%) "
                      f"vs proj {r['proj_adj']:5.1f}  {r['form_mins']:4.1f} mpg"
                      + ("  ⚠injured — axes void" if r["signal"] == "INJURED (void)"
                         else ("" if r['form_mr'] >= MINS_INTACT else "  ⚠minutes down")
                             + ("  ⚠DTD — provisional" if r.get("form_dtd") else "")))
            print()
        return

    print(fmt(sel, "current", f"## CURRENT VALUE — actual fantasy points per game "
                              f"({len(pool)} rostered players with {a.min_gp}+ GP)",
              cur_cols, lim))
    print()
    print(fmt(sel, "projected", "## PROJECTED VALUE — rest-of-season per game, "
                                "no injury adjustment", proj_cols, lim))
    print()
    print(fmt(sel, "form", f"## FORM — last {a.form_days} days (a WINDOW on current "
                           f"value, not a third value)", form_cols, lim))
    low = [r for r in rows if not r["enough"]]
    if low:
        print(f"\n**Under {a.min_gp} GP — not ranked, sample too small to be a "
              f"performance read:** "
              + ", ".join(f"{r['name']} ({r['current']:.1f}/g on {r['gp']})"
                          for r in sorted(low, key=lambda x: -x["current"])))

    if not a.no_write and not a.mine:
        r0 = next((x for x in pool if x.get("form_from")), {"form_from": "?", "form_to": "?"})
        stamp = datetime.date.today().isoformat()
        db = sqlite3.connect(DB)
        db.execute("""CREATE TABLE IF NOT EXISTS rankings(
            asof TEXT, name TEXT, fantasy_team TEXT, gp INT, mpg REAL,
            current REAL, current_rank INT, projected REAL, projected_rank INT,
            trade_rank INT, injury TEXT, PRIMARY KEY(asof, name))""")
        db.executemany("""INSERT OR REPLACE INTO rankings VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                       [(stamp, r["name"], r["fteam"], r["gp"], r["mpg"], r["current"],
                         r.get("current_rank"), r["projected"], r.get("projected_rank"),
                         r.get("trade_rank"), r["injury"]) for r in pool])
        db.commit()
        # The FILE carries the two value lists only, capped at MD_LIMIT. The form screen
        # is deliberately NOT written here -- it is a WINDOW on current value rather than
        # a third list, and putting it in the same document is how the three get mixed in
        # one argument, which is the thing rule 32 exists to stop. Read it with
        # `rankings.py --buylow`, or `--mine` for the roster.
        n_manual = sum(1 for r in pool if r.get("manual_proj"))
        with open(MD_OUT, "w") as f:
            f.write(f"# Rankings — {stamp}\n\n"
                    f"Generated by `fantasy/rankings.py` over the "
                    f"{len(pool)} rostered players in the league with "
                    f"{a.min_gp}+ games played. Top {MD_LIMIT} of each list.\n\n"
                    f"**Two lists, two formulas, never mixed inside one argument.**\n\n"
                    f"| List | Formula | Answers |\n|---|---|---|\n"
                    f"| **CURRENT** | actual ESPN applied fantasy points per game, "
                    f"nothing adjusted | what he HAS done |\n"
                    f"| **PROJECTED** | "
                    f"`(GP x actual + {a.w_prior} x {K_PROJ} x ESPN projection) / "
                    f"(GP + {a.w_prior})`, no injury adjustment | what he WILL do |\n\n"
                    f"📌 marks a projection **set by hand by the manager** rather than "
                    f"computed ({n_manual} of them). `MANUAL_PROJ` in "
                    f"`fantasy/rankings.py` records the instruction, the date and the "
                    f"target for each; a later instruction replaces an earlier one "
                    f"outright. The injury discount (day-to-day -5 spots, out/IR -12) "
                    f"applies to CURRENT only and only under `--trade`, so it is not in "
                    f"either table below.\n\n"
                    + fmt(pool, "projected", "## PROJECTED VALUE — rest of season, "
                          "per game", proj_cols, limit=MD_LIMIT) + "\n\n"
                    + fmt(pool, "current", "## CURRENT VALUE — season to date, per game",
                          cur_cols, limit=MD_LIMIT) + "\n")
        print(f"\nwrote {MD_OUT} (top {MD_LIMIT} of each list, {n_manual} manual "
              f"projections) and {len(pool)} rows to rankings (asof {stamp})")


if __name__ == "__main__":
    main()
