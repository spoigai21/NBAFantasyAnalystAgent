// Vercel serverless function — the bridge between a button on the site and the pipeline.
//
// WHY A FUNCTION AND NOT JUST A BUTTON. The site is static: three files on a CDN, no
// server. A button in the browser cannot run Python, cannot write to league.db, and cannot
// take the ~12 minutes grade.py needs. So the button does the only thing it can — it asks
// GitHub to run the workflow — and GitHub does the work.
//
//   button  ->  THIS function  ->  GitHub Actions (update-rankings.yml)
//           ->  pipeline runs   ->  commits site/rankings.json  ->  Vercel redeploys
//
// ⚠ THE WHOLE REASON THIS FILE EXISTS IS THE TOKEN. Dispatching a workflow needs a GitHub
// token with actions:write. A static page cannot hold one — anything shipped to the browser
// is public, and this repo is public. The token lives in Vercel's env vars, is read here on
// the server, and is never sent to the client.
//
// SETUP (you do this; do not paste these values into a chat):
//   1. GitHub > Settings > Developer settings > Personal access tokens > Fine-grained
//      Repository: spoigai21/NBAFantasyAnalystAgent   Permission: Actions = Read and write
//   2. Vercel > Project > Settings > Environment Variables:
//        GH_TOKEN           the token from step 1
//        UPDATE_PASSPHRASE  any phrase you choose — this is what stops the internet
//                           from triggering your pipeline, so make it non-obvious
//   3. Push .github/workflows/update-rankings.yml and set the ESPN secrets on GitHub.
//
// If GH_TOKEN is unset the endpoint stays disabled and says so, rather than failing oddly.

const OWNER = "spoigai21";
const REPO = "NBAFantasyAnalystAgent";
const WORKFLOW = "update-rankings.yml";
const API = `https://api.github.com/repos/${OWNER}/${REPO}`;

const gh = (path, init = {}) =>
  fetch(`${API}${path}`, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${process.env.GH_TOKEN}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "rankings-site",
      ...(init.headers || {}),
    },
  });

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");

  if (!process.env.GH_TOKEN) {
    return res.status(503).json({
      ok: false,
      disabled: true,
      error: "Not configured — set GH_TOKEN and UPDATE_PASSPHRASE in Vercel.",
    });
  }

  // GET = status. Read-only and safe to leave open: the repo is public, so a run's
  // status is public information already.
  if (req.method === "GET") {
    try {
      const r = await gh(`/actions/workflows/${WORKFLOW}/runs?per_page=1`);
      if (!r.ok) return res.status(502).json({ ok: false, error: `GitHub ${r.status}` });
      const run = (await r.json()).workflow_runs?.[0];
      return res.status(200).json({
        ok: true,
        configured: true,
        run: run
          ? {
              status: run.status, // queued | in_progress | completed
              conclusion: run.conclusion, // success | failure | cancelled | null
              startedAt: run.run_started_at,
              url: run.html_url,
            }
          : null,
      });
    } catch (e) {
      return res.status(502).json({ ok: false, error: String(e.message || e) });
    }
  }

  if (req.method !== "POST") {
    res.setHeader("Allow", "GET, POST");
    return res.status(405).json({ ok: false, error: "Method not allowed" });
  }

  // The passphrase is the only thing standing between this endpoint and the open internet.
  // Compared in constant time so the response time cannot be used to guess it character
  // by character.
  const body = typeof req.body === "string" ? safeParse(req.body) : req.body || {};
  const given = String(body.passphrase || "");
  const want = String(process.env.UPDATE_PASSPHRASE || "");
  if (!want || !constantTimeEqual(given, want)) {
    return res.status(401).json({ ok: false, error: "Wrong passphrase." });
  }

  // Never queue a second run on top of a live one — two jobs writing league.db at the same
  // time is how you get a corrupt board. The workflow has a concurrency group too; this is
  // the friendlier half, so the user gets told instead of silently waiting.
  try {
    const live = await gh(`/actions/workflows/${WORKFLOW}/runs?per_page=5`);
    if (live.ok) {
      const runs = (await live.json()).workflow_runs || [];
      const busy = runs.find((r) => r.status === "queued" || r.status === "in_progress");
      if (busy) {
        return res.status(409).json({
          ok: false,
          error: "A run is already going.",
          url: busy.html_url,
        });
      }
    }

    const date = String(body.date || "").trim();
    if (date && !/^(\d{8}|catchup)$/.test(date)) {
      return res.status(400).json({ ok: false, error: "Date must be YYYYMMDD or 'catchup'." });
    }

    const r = await gh(`/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST",
      body: JSON.stringify({ ref: "main", inputs: date ? { date } : {} }),
    });
    if (r.status !== 204) {
      const detail = await r.text();
      return res.status(502).json({ ok: false, error: `GitHub ${r.status}`, detail: detail.slice(0, 300) });
    }
    return res.status(202).json({
      ok: true,
      message: "Started. Takes about 12 minutes, mostly grading.",
      url: `https://github.com/${OWNER}/${REPO}/actions/workflows/${WORKFLOW}`,
    });
  } catch (e) {
    return res.status(502).json({ ok: false, error: String(e.message || e) });
  }
}

function safeParse(s) {
  try {
    return JSON.parse(s);
  } catch {
    return {};
  }
}

function constantTimeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
