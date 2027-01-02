// Rankings site — frontend only. Reads the static rankings.json written by
// fantasy/build_site_data.py. No API, no build step, no framework.

const el = (id) => document.getElementById(id);
const rowsEl = el("rows");
const capEl = el("cap");
const countEl = el("count");
const emptyEl = el("empty");
const qEl = el("q");
const mineEl = el("mine");
const btnProj = el("btn-proj");
const btnCur = el("btn-cur");
const btnSeason = el("btn-season");
const btn14 = el("btn-14d");
const winToggle = el("window-toggle");

let DATA = null;
// "current" | "projected" — two LISTS, and only two.
// ⚠ The last-14-days number is a COLUMN, never a third list (CLAUDE.md rule 32). It is
// the second WINDOW on current value, so it belongs BESIDE the season average inside the
// same row rather than becoming a ranking of its own. A third toggle quietly invited the
// mixing the rule forbids — "he is 12th" meaning two different things on two screens.
let mode = "current";
/* THE WINDOW on current value. false = season to date, true = last 14 days.
   ⚠ This is deliberately NOT a third mode. CLAUDE.md rule 32: "Current value has two
   WINDOWS - season-to-date and last 14 days - and both answer 'what has he done'. Projected
   value stays the one forward number." So the window re-ranks the CURRENT list only, and is
   locked off on the projected list rather than silently ignored there - a greyed control
   says "a projection has no window", a live one that does nothing says the code is broken.
   The comment above about a third toggle still stands: what was refused was a third VALUE
   sharing the same selector as current and projected. A window switch inside current is the
   thing rule 32 actually asks for. */
let win14 = false;
let selected = null;    // name of the clicked player

const fmt1 = (n) => (n === null || n === undefined ? "—" : n.toFixed(1));

/* The window the SIGNAL is read off: 7 days, which is what rankings.md bands on and the
   only width every persistence rate in CLAUDE.md rule 32 was fitted against. The 14-day
   column is a separate number and deliberately does not move the label — one signal per
   player, so the left rail and the trade flags can never disagree with each other. */
function win(p) {
  return p.form7 || null;
}
function sigOf(p) {
  const w = win(p);
  return (w && w.signal) || p.signal || "—";
}
function sigWhyOf(p) {
  const w = win(p);
  return (w && w.sigWhy) || null;
}

function signed(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const s = n >= 0 ? "+" : "−";
  return s + Math.abs(n).toFixed(1);
}

function injuryTag(status, rested) {
  // A rested player carries ESPN's OUT flag but is not hurt — showing the chip would
  // contradict the panel, which says the opposite.
  if (rested) return "";
  if (!status || status === "ACTIVE") return "";
  const label =
    status === "DAY_TO_DAY" ? "DTD" :
    status === "INJURY_RESERVE" ? "IR" :
    status === "OUT" ? "OUT" : status;
  return ` <span class="tag">${label}</span>`;
}

function render() {
  const q = qEl.value.trim().toLowerCase();
  const mineOnly = mineEl.checked;
  const isProj = mode === "projected";

  // The window applies to the current list only; on the projected list it is forced off.
  const w14on = !isProj && win14;
  const f14 = (p) => p.form14 || null;

  const rankOf = (p) => isProj ? p.projectedRank
    : w14on ? ((f14(p) || {}).rank ?? null) : p.currentRank;
  const mainOf = (p) => isProj ? p.projected
    : w14on ? ((f14(p) || {}).avg ?? null) : p.current;
  const otherOf = (p) => isProj ? p.current : p.projected;
  // ⚠ Over expected is the gap on the WINDOW THAT IS SHOWING, and the whole row moves with
  // it — games and minutes become the window's games and minutes too. The alternative, a
  // 14-day average sitting in a row of season numbers, is the mixing rule 32 forbids: the
  // reader has no way to tell which number the column beside it belongs to.
  const overOf = (p) => w14on ? ((f14(p) || {}).vsProj ?? null) : (p.current - p.projected);
  // The spare window column always shows the window you are NOT ranked on, so both are
  // on screen at once and switching never hides a number.
  const spareOf = (p) => w14on ? p.current : ((f14(p) || {}).avg ?? null);
  const spareGames = (p) => w14on ? p.gp : ((f14(p) || {}).games ?? 0);
  const gamesOf = (p) => w14on ? ((f14(p) || {}).games ?? null) : p.gp;
  const minsOf  = (p) => w14on ? ((f14(p) || {}).mpg ?? null) : p.mpg;

  // Plain words, not abbreviations: the main column is whichever list is showing.
  el("th-main").textContent = isProj ? "Projected" : w14on ? "Last 14 days" : "Average";
  el("th-other").textContent = isProj ? "Average" : "Projected";
  el("th-form14").textContent = w14on ? "Season" : "14 days";
  el("th-form14").title = w14on
    ? "Season-to-date average — the other window on current value. Hover a number for the games behind it."
    : "Fantasy points per game over the last 14 days — the other window on current value. Hover a number for the games behind it.";
  el("th-over").title = w14on
    ? "Fantasy points over expected — the last-14-days average minus the projection. Positive means he is outperforming it right now."
    : "Fantasy points over expected — season average minus projection. Positive means he is outperforming the projection.";
  el("th-games").textContent = w14on ? "Games (14d)" : "Games";
  el("th-mins").textContent = w14on ? "Minutes (14d)" : "Minutes";

  capEl.innerHTML = isProj
    ? `Projected value<span>Rest of season, fantasy points per game. Ranked best to worst.</span>`
    : w14on
    ? `Current value &middot; last 14 days<span>Fantasy points per game over the last 14 days, re-ranked on that window. Still what he HAS done — the shorter window, not a forecast.</span>`
    : `Current value<span>Season to date, actual fantasy points per game. Ranked best to worst.</span>`;

  // A player with fewer than 2 games in the window has no readable average, so he is
  // absent from this list rather than shown as a blank row.
  let list = DATA.players.filter((p) => rankOf(p));
  if (mineOnly) list = list.filter((p) => p.mine);
  if (q) {
    list = list.filter(
      (p) => p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)
    );
  }
  list.sort((a, b) => rankOf(a) - rankOf(b));

  rowsEl.innerHTML = list
    .map((p) => {
      // FANTASY POINTS OVER EXPECTED: season average minus projection, i.e. how far
      // he is running ABOVE the number projected for him. Positive = outperforming.
      // ⚠ This is the opposite sign to the old "Change" column, which was projected
      // minus average. The name sets the direction: "over expected" has to mean actual
      // above expectation, or the label lies about the sign.
      const move = overOf(p);
      const moveCls = move > 0.05 ? "up" : move < -0.05 ? "down" : "";
      // The spare-window column. Too few games in the window means there is no readable
      // average, and a dash is the honest answer there — not a zero, and not his season
      // number wearing a 14-day label. The games behind it ride along in the tooltip,
      // because an average over two games and one over six are not the same claim.
      const spare = spareOf(p);
      const hasSpare = spare !== null && spare !== undefined;
      const spareTxt = hasSpare ? fmt1(spare) : "—";
      const sg = spareGames(p);
      const spareTip = hasSpare
        ? `${sg} game${sg === 1 ? "" : "s"}` + (w14on ? " this season" : " in the last 14 days")
        : "Not enough games in the last 14 days to read an average";
      const sel = p.name === selected ? ' class="is-selected"' : "";
      return `<tr${sel} data-id="${p.id}" data-name="${p.name}">
        <td class="l rank">${rankOf(p)}</td>
        <td class="l"><span class="player">${p.name}</span>${injuryTag(p.injury, p.rested)}</td>
        <td class="l owner hide-sm" title="${p.team}"><span>${p.team}</span></td>
        <td class="val">${fmt1(mainOf(p))}</td>
        <td class="sub">${fmt1(otherOf(p))}</td>
        <td class="sub hide-sm" title="${spareTip}">${spareTxt}</td>
        <td class="sub hide-sm ${moveCls}">${signed(move)}</td>
        <td class="sub hide-sm">${gamesOf(p) ?? "—"}</td>
        <td class="sub hide-sm">${fmt1(minsOf(p))}</td>
      </tr>`;
    })
    .join("");

  emptyEl.hidden = list.length > 0;
  const mineCount = list.filter((p) => p.mine).length;
  countEl.textContent =
    `${list.length} player${list.length === 1 ? "" : "s"}` +
    (mineOnly ? "" : ` · ${mineCount} mine`);
}

function setMode(next) {
  mode = next;
  // The panel shows the rank of whichever list is active, so refresh it on a toggle.
  if (selected && DATA) {
    const p = DATA.players.find((x) => x.name === selected);
    if (p) setTimeout(() => showPlayer(p), 0);
  }
  btnProj.setAttribute("aria-pressed", String(next === "projected"));
  btnCur.setAttribute("aria-pressed", String(next === "current"));
  syncWindow();
  render();
}

/* The window control is live on the current list and dead on the projected one. The
   pressed state still reflects win14 so the choice is remembered across a trip to the
   projected list and back. */
function syncWindow() {
  const off = mode === "projected";
  winToggle.classList.toggle("is-disabled", off);
  winToggle.title = off
    ? "A projection has no window — it is the one forward number for the rest of the season."
    : "Which window the current list is averaged over";
  for (const b of [btnSeason, btn14]) b.disabled = off;
  btnSeason.setAttribute("aria-pressed", String(!win14));
  btn14.setAttribute("aria-pressed", String(win14));
}

function setWindow(next) {
  if (mode === "projected") return;
  win14 = next;
  if (selected && DATA) {
    const p = DATA.players.find((x) => x.name === selected);
    if (p) setTimeout(() => showPlayer(p), 0);
  }
  syncWindow();
  render();
}

btnProj.addEventListener("click", () => setMode("projected"));
btnCur.addEventListener("click", () => setMode("current"));
btnSeason.addEventListener("click", () => setWindow(false));
btn14.addEventListener("click", () => setWindow(true));
syncWindow();
qEl.addEventListener("input", render);
mineEl.addEventListener("change", render);

fetch("rankings.json", { cache: "no-cache" })
  .then((r) => {
    if (!r.ok) throw new Error(`rankings.json: HTTP ${r.status}`);
    return r.json();
  })
  .then((d) => {
    DATA = d;
    el("meta").textContent =
      `${d.players.length} rostered players with ${d.minGp}+ games played · ` +
      `data as of ${d.asof}. ` +
      `Built from the ESPN API; rebuilt after each slate goes final.`;
    render();
  })
  .catch((err) => {
    emptyEl.hidden = false;
    emptyEl.textContent = `Could not load rankings data (${err.message}).`;
    console.error(err);
  });

/* ── Clicked player → left rail ──────────────────────────────────────────────────────
   ESPN's CDN serves a headshot per athlete id, and the fantasy API's player id IS that
   athlete id, so this costs one <img> and no server — it works as a static file on
   Vercel exactly as it does locally. Verified 15 Nov 2026: all 116 rostered players
   return 200. The onerror still hides the IMAGE (not the card), because a player traded
   in later could arrive without one and a broken-image glyph is worse than a gap. */
const dEmpty = el("detail-empty");
const dCard = el("detail-card");
const dImg = el("d-img");

dImg.addEventListener("error", () => { dImg.style.visibility = "hidden"; });

/* The form screen. Each label carries a MEASURED persistence rate from a
   1,104-player-week backtest — that number is the whole point of the label, so it is
   shown rather than just the verdict. Rates and definitions: CLAUDE.md rule 32. */
const SIGNALS = {
  "BUY LOW": ["buy", "Under projection with minutes and touches intact — this shape reverses."],
  "RIDE": ["good", "Beating projection on minutes that are holding. ~67% stayed real."],
  "SELL HIGH": ["warn", "Beating projection on FEWER minutes. Only ~52% survived."],
  "FADE (usage)": ["bad", "The touches went, not just the shots. 90% persisted — the strongest signal."],
  "FADE (minutes)": ["bad", "Minutes cut. ~65% persisted, and coach decisions do not revert."],
  "FADE (washed)": ["bad", "35+, under projection, touches unchanged. Age-driven decline does not revert."],
  "SLUMP (no edge)": ["warn", "Well under projection with role intact. Roughly a coin flip."],
  "HOLD": ["neutral", "Tracking his projection. Nothing to act on."],
  "INJURED (void)": ["void", "Out or on IR — no role to read, so no claim made."],
  "MISSING GAMES (void)": ["void", "Missing games despite reading active. The window shows an absence, not a role."],
  "THIN DATA (void)": ["void", "Too few graded games — usually a recent pickup. Withholding."],
};

function showPlayer(p) {
  const isProj = mode === "projected";
  const w14on = !isProj && win14;
  const w = win(p);
  const pf14 = p.form14 || {};
  // Rank comes from whichever list AND whichever window is on screen, so the panel never
  // contradicts the table.
  el("d-rank-label").textContent = isProj ? "Projected rank"
    : w14on ? "Current rank · 14 days" : "Current rank";
  const rk = isProj ? p.projectedRank : w14on ? pf14.rank : p.currentRank;
  el("d-rank").textContent = rk ? "#" + rk : "—";

  // Over/under matches the table's Over Expected column, window for window.
  const over = w14on
    ? (pf14.vsProj === null || pf14.vsProj === undefined ? null : pf14.vsProj)
    : (p.current - p.projected);
  const word = (over === null ? "" : over >= 0 ? "Overperforming by" : "Underperforming by")
    + (w14on && over !== null ? " · 14d" : "");
  el("d-perf-word").textContent = over === null ? "No reading over" : word;
  el("d-perf-num").textContent = over === null || over === undefined
    ? "—" : Math.abs(over).toFixed(1);
  el("d-perf").className = "detail-perf "
    + (over === null ? "is-under" : over >= 0 ? "is-over" : "is-under");

  el("d-name").textContent = p.name;
  el("d-team").textContent = p.team + (!p.rested && p.injury && p.injury !== "ACTIVE"
    ? " · " + (p.injury === "DAY_TO_DAY" ? "DTD" : p.injury === "INJURY_RESERVE" ? "IR" : p.injury)
    : "");
  const label = sigOf(p);
  const why = sigWhyOf(p);
  const sig = SIGNALS[label];
  const sigBox = el("d-signal");
  if (sig) {
    el("d-sig-badge").textContent = label.replace(" (void)", "");
    el("d-sig-badge").className = "sig-badge is-" + sig[0];
    // A hand-set signal shows ONLY the reason it was overridden. Printing the override
    // reason AND the generic blurb made the card taller than the viewport.
    el("d-sig-note").textContent =
      (why ? "Set by hand: " + why : sig[1])
      + (w && w.avg !== null ? ` Last 7 days: ${fmt1(w.avg)} over ${w.games}.` : "");
    sigBox.hidden = false;
  } else {
    sigBox.hidden = true;
  }

  el("d-proj").textContent = fmt1(p.projected);
  el("d-avg").textContent = fmt1(p.current);
  el("d-gp").textContent = p.gp + (p.smallSample ? " ⚠" : "");
  el("d-mpg").textContent = fmt1(p.mpg);
  // The 14-day window on its own line, with the games behind it stated rather than
  // implied — same reason the table's tooltip carries them.
  // The line flips to whichever window is NOT the one being ranked on, so both are always
  // visible and switching the toggle never makes a number disappear.
  el("d-other-win-label").textContent = w14on ? "Season" : "Last 14 days";
  // ⚠ "22.0 over 3" read as a fraction or a ratio -- user, 31 Dec 2026: "what is last 14
  // days 22 over 3 what does that even mena ?" It meant 22.0 fantasy points per game
  // across 3 games. Say the unit instead of implying it.
  // AND THE COUNT ITSELF CAN BE WRONG, which is the worse half: grade.py only grades
  // games played while a player sat on a roster in THIS league, so a mid-season pickup's
  // window is built on a SUBSET of the games he played. Fears showed "3" on a fortnight
  // in which he played SEVEN, and the four missing ones included a 6-steal, 52-point
  // night -- the card read 22.0 where the true figure was 28.6. `coverage` is graded
  // games over his real season GP, so anything under ~0.85 gets a visible warning
  // rather than a confident wrong number. Remove this once grade.py backfills
  // pre-roster games (the open defect in CLAUDE.md rule 27).
  const thinCover = p.coverage !== null && p.coverage !== undefined && p.coverage < 0.85;
  el("d-form14").textContent = w14on
    ? `${fmt1(p.current)} fpts · ${p.gp} games`
    : (pf14.avg !== null && pf14.avg !== undefined
        ? `${fmt1(pf14.avg)} fpts · ${pf14.games} games${thinCover ? " ⚠" : ""}`
        : "—");
  el("d-form14").title = thinCover
    ? `⚠ Only ${Math.round(p.coverage * 100)}% of his games are graded — he was not on a `
      + `roster in this league for the rest, so this window is built on a subset and `
      + `reads low. Check the public game log before trusting it.`
    : "Fantasy points per game, and the number of games behind it.";
  // ⚠ USAGE IS ALWAYS THE 14-DAY LEVEL, on both windows, and that is deliberate.
  // Asked for 28 Dec 2026. There is no season-long usage figure stored -- `usg` is
  // averaged out of game_grades over the form window -- so the season view shows the
  // same 14-day number rather than a blank or, worse, a differently-defined one.
  // 20.0 is league average BY DEFINITION (CLAUDE.md rule 27), so read it as a level:
  // how big a slice of his team he is. It is NOT the usage RATIO the FADE (usage)
  // signal bands on, which asks whether that slice has moved against his own baseline.
  // A low level with an intact ratio is a small role he has always had; a normal level
  // on a collapsed ratio is a big role shrinking. Do not conflate them.
  const usg = pf14.usg;
  el("d-usg").textContent = (usg !== null && usg !== undefined) ? `${fmt1(usg)}%` : "—";
  el("d-age").textContent = p.age ?? "—";
  el("d-missed").textContent = p.missed ?? "—";

  // A hand-set projection can put a player on the board below the games-played floor,
  // so his CURRENT rank rests on a tiny sample. Say so rather than let it pass.
  const sample = p.smallSample
    ? `Only ${p.gp} games played — his current average and rank are a small sample. `
    : "";

  const prone = el("d-prone");
  if (sample || p.rested || p.prone) {
    prone.textContent = (sample ? "⚠ " + sample : "")
      + (p.rested ? (sample ? "" : "⚠ ") + p.rested + " " : "")
      + (p.prone ? (sample || p.rested ? "Injury prone — " : "⚠ Injury prone — ") + p.prone : "");
    prone.hidden = false;
  } else {
    prone.hidden = true;
  }


  if (p.id) {
    dImg.style.visibility = "";
    dImg.src = `https://a.espncdn.com/i/headshots/nba/players/full/${p.id}.png`;
  } else {
    dImg.style.visibility = "hidden";
  }

  dEmpty.hidden = true;
  dCard.hidden = false;
}

function clearPlayer() {
  selected = null;
  dCard.hidden = true;
  dEmpty.hidden = false;
  render();
}

rowsEl.addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (!tr || !tr.dataset.name) return;
  // With the trade panel open, a row click builds the trade instead of pinning a card.
  if (!el("trade").hidden) {
    const p = DATA.players.find((x) => x.name === tr.dataset.name);
    if (p) addToTrade(p);
    return;
  }
  // Clicking the already-selected row toggles it back off.
  if (tr.dataset.name === selected) {
    clearPlayer();
    return;
  }
  const p = DATA.players.find((x) => x.name === tr.dataset.name);
  if (!p) return;
  selected = p.name;
  render();
  showPlayer(p);
});

// Escape also clears, since the panel is pinned and a stale player is easy to forget.
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && selected) clearPlayer();
});

/* ── Trade compare ────────────────────────────────────────────────────────────────────
   Compares two sets of players on PROJECTED value — a trade is a forward question, so
   the rest-of-season number is the one that matters, not what they have already banked.

   ⚠ THE UNEVEN-SIDES CORRECTION. Trading 3 players for 1 does not mean "three totals vs
   one total": the side receiving fewer bodies also frees two roster spots, and those
   spots get filled off the waiver wire rather than left empty. So each missing body on
   the short side is worth a WAIVER_FILL, not zero. Without it, every 3-for-1 looks like
   a landslide for whoever receives three — which is the single most common way a trade
   gets misjudged.  */
const WAIVER_FILL = 29.0;          // user's figure for a wire replacement, per game

const tradeEl = el("trade");
const chipsEl = { a: el("chips-a"), b: el("chips-b") };
const sides = { a: [], b: [] };
let activeSide = "a";

function fmtSigned(n) {
  return (n >= 0 ? "+" : "−") + Math.abs(n).toFixed(1);
}

/* The flags worth stopping a trade over: a role that is shrinking, a body that does not
   stay on the floor, and a value that is about to move. */
function playerFlags(p) {
  const out = [];
  // Lead with the SIGNAL LABEL, not just the prose — "BUY LOW" is the thing you act on,
  // and the sentence after it is the reason.
  const S = {
    "FADE (usage)": ["bad", "FADE", "losing touches — role shrinking"],
    "FADE (minutes)": ["bad", "FADE", "losing minutes — role shrinking"],
    "FADE (washed)": ["bad", "FADE", "age-driven decline, role intact"],
    "SELL HIGH": ["warn", "SELL HIGH", "value may not hold"],
    "BUY LOW": ["buy", "BUY LOW", "shortfall should revert"],
    "RIDE": ["good", "RIDE", "beating projection on real minutes"],
    "SLUMP (no edge)": ["warn", "SLUMP", "under projection, role intact — no edge"],
    "INJURED (void)": ["warn", "INJURED", "no role to read"],
    "MISSING GAMES (void)": ["warn", "MISSING GAMES", "not playing despite reading active"],
    "THIN DATA (void)": ["warn", "THIN DATA", "too few games to read"],
  };
  const sig = S[sigOf(p)];
  if (sig) out.push([sig[0], sig[1], sigWhyOf(p) || sig[2]]);

  if (p.prone) {
    // The generic hand-flag says nothing beyond "injury prone", so do not repeat it.
    const generic = p.prone.startsWith("User-flagged");
    out.push(["warn", "INJURY PRONE", generic ? "" : p.prone]);
  }
  if (p.rested) out.push(["warn", "NOT INJURED", p.rested]);
  if (p.smallSample) out.push(["warn", "SMALL SAMPLE", `only ${p.gp} games played`]);
  return out;
}

function sideTotal(side) {
  const own = sides[side].reduce((t, p) => t + p.projected, 0);
  const other = side === "a" ? "b" : "a";
  const missing = Math.max(0, sides[other].length - sides[side].length);
  return { own, missing, fill: missing * WAIVER_FILL, total: own + missing * WAIVER_FILL };
}

function renderTrade() {
  for (const side of ["a", "b"]) {
    chipsEl[side].innerHTML = sides[side]
      .map((p) => `<li><button type="button" data-side="${side}" data-name="${p.name}"
          title="Remove ${p.name}">
        <span class="chip-name">${p.name}</span>
        <span class="chip-val">${fmt1(p.projected)}</span>
        <span class="chip-x" aria-hidden="true">×</span>
        <span class="sr">Remove</span></button></li>`)
      .join("");
    const t = sideTotal(side);
    el("total-" + side).innerHTML = sides[side].length === 0 && t.missing === 0
      ? "—"
      : `<strong>${t.total.toFixed(1)}</strong>` +
        (t.missing
          ? `<span class="fill-note"> incl. ${t.missing} waiver fill
             &times; ${WAIVER_FILL.toFixed(0)} = ${t.fill.toFixed(0)}</span>`
          : "");
  }

  const A = sideTotal("a"), B = sideTotal("b");
  const v = el("trade-verdict");
  if (!sides.a.length && !sides.b.length) {
    v.hidden = true;
    el("trade-flags").innerHTML = "";
    return;
  }
  const diff = B.total - A.total;
  const word = Math.abs(diff) < 1.5 ? "Close to even" : diff > 0 ? "You gain" : "You lose";
  v.hidden = false;
  v.className = "trade-verdict " + (Math.abs(diff) < 1.5 ? "is-even" : diff > 0 ? "is-good" : "is-bad");
  v.innerHTML = `<span class="verdict-word">${word}</span>
    <span class="verdict-num">${fmtSigned(diff)}</span>
    <span class="verdict-unit">projected fantasy points per game</span>`;

  const flags = [];
  for (const side of ["a", "b"]) {
    for (const p of sides[side]) {
      for (const [kind, label, text] of playerFlags(p)) {
        flags.push(`<li class="flag is-${kind}">
          <span class="flag-side">${side === "a" ? "give" : "get"}</span>
          <strong>${p.name}</strong>
          <span class="flag-tag">${label}</span>
          ${text ? `<span class="flag-why">${text}</span>` : ""}</li>`);
      }
    }
  }
  el("trade-flags").innerHTML = flags.length
    ? flags.join("")
    : `<li class="flag is-none">No flags — nobody in this trade is injury prone, fading,
       or carrying a buy-low or sell-high signal.</li>`;
}

function addToTrade(p) {
  const other = activeSide === "a" ? "b" : "a";
  if (sides[other].some((x) => x.name === p.name)) return;   // never on both sides
  if (sides[activeSide].some((x) => x.name === p.name)) return;
  sides[activeSide].push(p);
  renderTrade();
}

el("trade-toggle").addEventListener("click", (e) => {
  const open = tradeEl.hidden;
  tradeEl.hidden = !open;
  e.currentTarget.setAttribute("aria-pressed", String(open));
  document.body.classList.toggle("trade-open", open);
});

function setSide(side) {
  activeSide = side;
  document.querySelectorAll(".side-tab").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.side === activeSide)));
  document.querySelectorAll(".trade-side").forEach((d) =>
    d.classList.toggle("is-active", d.dataset.side === activeSide));
}

// The whole side box is the target, not just the little heading — that heading read as
// a label rather than a control, so switching to "You get" looked broken.
document.querySelectorAll(".trade-side").forEach((box) => {
  box.addEventListener("click", (e) => {
    if (e.target.closest(".chips button")) return;   // chip clicks remove, not switch
    setSide(box.dataset.side);
  });
});
setSide("a");

[chipsEl.a, chipsEl.b].forEach((ul) => {
  ul.addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    sides[btn.dataset.side] = sides[btn.dataset.side].filter((p) => p.name !== btn.dataset.name);
    renderTrade();
  });
});

el("trade-clear").addEventListener("click", () => {
  sides.a = []; sides.b = [];
  renderTrade();
});


/* ---- "Update rankings" ----------------------------------------------------------
   The site is static, so this button cannot run the pipeline itself. It asks
   /api/update (a Vercel function that holds the GitHub token server-side) to dispatch
   the Actions workflow; that runs the real pipeline, commits site/rankings.json, and
   Vercel redeploys. The whole round trip is ~12 minutes, nearly all of it grade.py.

   The control stays HIDDEN unless the endpoint reports itself configured — better no
   button than a button that 503s. */
(function updater() {
  // RELATIVE, not "/api/update". Vercel's Root Directory for this project may be the
  // repo root or site/; a relative path resolves correctly under either, because the
  // page and the function are siblings in both layouts. An absolute path silently 404s
  // under one of them and the button would just look broken.
  const API_UPDATE = "api/update";
  const wrap = el("updater"), btn = el("update-btn"), msg = el("update-msg");
  if (!wrap || !btn) return;
  const say = (t, cls) => { msg.innerHTML = t; msg.className = "updater-msg" + (cls ? " " + cls : ""); };
  let timer = null;

  const paint = (run) => {
    if (!run) { say("Never run from here."); btn.disabled = false; return; }
    const link = `<a href="${run.url}" target="_blank" rel="noopener">view log</a>`;
    if (run.status === "queued" || run.status === "in_progress") {
      say(`Running… about 12 minutes. ${link}`); btn.disabled = true;
      if (!timer) timer = setInterval(poll, 20000);
      return;
    }
    btn.disabled = false;
    if (timer) { clearInterval(timer); timer = null; }
    const when = run.startedAt ? new Date(run.startedAt).toLocaleString() : "";
    if (run.conclusion === "success") say(`Last run succeeded ${when}. Reload to see it. ${link}`, "is-ok");
    else say(`Last run ${run.conclusion || "ended"} ${when}. ${link}`, "is-err");
  };

  const poll = () =>
    fetch(API_UPDATE).then((r) => r.json()).then((d) => {
      if (!d.ok) return;
      btn.hidden = false;          // the ROW is always present; only this button is gated
      paint(d.run);
    }).catch(() => {});

  /* Remember the passphrase PER DEVICE so it is typed once, not once per click.
     Saved only after the server has ACCEPTED it (202), so a typo is never stored.
     A 401 means it was changed in Vercel or mis-saved -> forget it and ask again, which
     makes the thing self-healing instead of permanently broken.
     ⚠ It sits in localStorage in plaintext, readable by anyone with this browser. That is
     an acceptable trade for a gate whose only job is to stop drive-by triggering — it must
     NOT be a passphrase reused anywhere that matters. */
  const KEY = "rankings.updatePass";
  const remembered = () => { try { return localStorage.getItem(KEY) || ""; } catch { return ""; } };
  const remember = (v) => { try { localStorage.setItem(KEY, v); } catch {} };
  const forget = () => { try { localStorage.removeItem(KEY); } catch {} };

  const send = (pass, saveOnSuccess) => {
    btn.disabled = true; say("Starting…");
    fetch(API_UPDATE, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ passphrase: pass }),
    })
      .then((r) => r.json().then((d) => ({ code: r.status, d })))
      .then(({ code, d }) => {
        if (code === 202) {
          if (saveOnSuccess) remember(pass);
          say(d.message); setTimeout(poll, 4000);
          if (!timer) timer = setInterval(poll, 20000);
          return;
        }
        btn.disabled = false;
        if (code === 401) {
          forget();
          say("Passphrase rejected — forgotten. Click again to re-enter it.", "is-err");
          return;
        }
        say(d.error || `Failed (${code}).`, "is-err");
      })
      .catch((e) => { btn.disabled = false; say(String(e.message || e), "is-err"); });
  };

  btn.addEventListener("click", () => {
    const saved = remembered();
    if (saved) { send(saved, false); return; }
    const pass = window.prompt("Passphrase (this device will remember it)");
    if (pass === null || pass === "") return;
    send(pass, true);
  });

  /* Shift-click to forget it on this device — for a shared or borrowed browser. */
  btn.addEventListener("click", (ev) => {
    if (!ev.shiftKey) return;
    ev.stopImmediatePropagation(); forget();
    say("Passphrase forgotten on this device.");
  }, true);

  poll();   // reveals the control only if the endpoint is live
})();


/* ---- Ranking changes -------------------------------------------------------------
   A separate VIEW, asked for 2 Jan 2027: "a button that allows you to use ranking changes
   to go and look at that slate and then a back to rankings button."

   The "Ranking changes" button only appears if movement.json loaded AND it actually
   describes a slate — no button is better than a button onto an empty table, the same
   rule the Update control follows.

   COLOUR IS AGAINST THE PLAYER'S OWN AVERAGE. 5+ over = good, within 5 = neutral,
   5+ under = bad. A league-wide threshold would paint every Giannis night green and
   every bench night red, which says nothing. */
(function movement() {
  const view = el("movement"), body = el("mv-body"), sub = el("mv-sub");
  const mineBox = el("mv-mine"), allBox = el("mv-all");
  const openBtn = el("mv-open"), backBtn = el("mv-back");
  if (!view || !body) return;
  let MV = null;

  const BAND = 5;                       // fantasy points either side of his own average
  const USG_BAND = 3;                   // percentage points either side of his own usage
  const num = (v) => (v === null || v === undefined ? "—" : v);
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  /* Everything that is NOT the movement view, so switching hides the board, the trade
     panel and the detail rail together instead of leaving them stacked underneath. */
  const board = () => el("board-main");          // the table + detail rail
  const trade = () => el("trade");

  function show(on) {
    // Remember whether the trade panel was open so going Back restores the page as it
    // was, rather than silently closing something the user had up.
    if (on && trade()) view.dataset.tradeWasOpen = trade().hidden ? "0" : "1";
    view.hidden = !on;
    if (board()) board().hidden = on;
    if (trade()) trade().hidden = on ? true : view.dataset.tradeWasOpen !== "1";
    if (openBtn) openBtn.setAttribute("aria-pressed", String(on));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function draw() {
    if (!MV) return;
    const onlyMine = mineBox && mineBox.checked;
    const showAll = allBox && allBox.checked;
    let rows = MV.players;
    if (onlyMine) rows = rows.filter((r) => (r.team || "").includes("Freaky"));
    if (!showAll) rows = rows.filter((r) => r.delta);

    sub.textContent = `Slate of ${MV.slate} · ${MV.played} played, ${MV.moved} moved · ` +
      `board ${MV.from} → ${MV.to}`;

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="13" class="mv-flat">Nobody matches — try the ' +
        "checkboxes above.</td></tr>";
      return;
    }
    body.innerHTML = rows.map((r) => {
      const v = r.vsAvg;
      const band = v === null || v === undefined ? "mv-mid"
        : v >= BAND ? "mv-good" : v <= -BAND ? "mv-bad" : "mv-mid";
      // MOVE column dropped at the user's request, 2 Jan 2027 — it duplicated RANK, which
      // already reads "83→65". The direction it carried is kept by COLOURING the rank
      // cell and keeping the delta in the tooltip, so nothing is lost but the width.
      const mvCls = r.delta > 0 ? "mv-up" : r.delta < 0 ? "mv-down" : "mv-rank";
      const rank = r.was
        ? `${r.was}<span class="mv-arrow">${r.delta > 0 ? "▲" : r.delta < 0 ? "▼" : "→"}</span>${r.rank}`
        : num(r.rank);
      const rankTip = r.delta
        ? ` title="${r.delta > 0 ? "up" : "down"} ${Math.abs(r.delta)} ${Math.abs(r.delta) === 1 ? "spot" : "spots"}"`
        : ' title="no change"';
      const mine = (r.team || "").includes("Freaky") ? " is-mine" : "";
      const tip = v === null || v === undefined ? ""
        : ` title="${v >= 0 ? "+" : ""}${v.toFixed(1)} vs his own average"`;
      // Usage gets its OWN colour on its own cell, independent of the points band —
      // the two genuinely come apart, and that is the whole point of showing both.
      // Amen on 1 Jan: 48 fantasy points (green) on 15.5% usage against a 19.1% average
      // (red). A row coloured once would hide exactly the thing worth seeing.
      const u = r.usgVsAvg;
      const usgCls = u === null || u === undefined ? "mv-avg"
        : u >= USG_BAND ? "usg-good" : u <= -USG_BAND ? "usg-bad" : "usg-mid";
      const usgTip = u === null || u === undefined ? ""
        : ` title="${u >= 0 ? "+" : ""}${u.toFixed(1)} usage vs his own average of ${r.avgUsg}"`;
      /* EVERY box column is coloured against the player's OWN average, on its own window
         (user, 2 Jan 2027). Windows live in movement.py so the rule has one home; the
         page just paints what it is told. Minutes are deliberately uncoloured — they are
         a coach's decision, not a performance. */
      const B = r.b || {}, A = r.a || {};
      const cell = (key, val, label, suffix) => {
        const b2 = B[key];
        if (!b2) return `<td>${num(val)}</td>`;
        const avg = A[key];
        const t = avg === null || avg === undefined ? ""
          : ` title="${label}: ${val}${suffix || ""} vs his average of ${avg}${suffix || ""}"`;
        return `<td class="cat-${b2}"${t}>${num(val)}</td>`;
      };
      return `<tr class="${band}${mine}"${tip}>` +
        `<td>${esc(r.name)}</td><td>${num(r.min)}</td>` +
        cell("fg", r.fg, "FG%", "") +
        cell("pts", r.pts, "Points") + cell("reb", r.reb, "Rebounds") +
        cell("ast", r.ast, "Assists") + cell("stl", r.stl, "Steals") +
        cell("blk", r.blk, "Blocks") + cell("tov", r.tov, "Turnovers") +
        `<td class="mv-fpts">${r.fpts.toFixed(1)}</td>` +
        `<td class="mv-avg">${r.avg === undefined || r.avg === null ? "—" : r.avg.toFixed(1)}</td>` +
        `<td class="${usgCls}"${usgTip}>${r.usg === null || r.usg === undefined ? "—" : r.usg.toFixed(1)}</td>` +
        `<td class="${mvCls}"${rankTip}>${rank}</td></tr>`;
    }).join("");
  }

  [mineBox, allBox].forEach((b) => b && b.addEventListener("change", draw));
  if (openBtn) openBtn.addEventListener("click", () => show(true));
  if (backBtn) backBtn.addEventListener("click", () => show(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !view.hidden) show(false);
  });

  fetch("movement.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((d) => {
      if (!d || !d.players || !d.players.length) return;
      MV = d; draw();
      if (openBtn) openBtn.hidden = false;      // only now is there something to show
    })
    .catch(() => { /* no movement.json here — the button stays hidden */ });
})();
