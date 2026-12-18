// Pages that no longer exist, sent to the page that now covers them (2026-12-18:
// a profile home and six one-figure pages). Keys have no ".html", so /rules and
// /rules.html both redirect. The site as it was before is kept at /old/.
const MOVED = {
  "/rules": "/judgement.html",
  "/philosophy": "/judgement.html",
  "/reflections": "/judgement.html",
  "/memory": "/judgement.html",
  "/alignment": "/trust.html",
  "/pipeline": "/engineering.html",
  "/codebase": "/engineering.html",
  "/work": "/product.html",
  "/runtime": "/durability.html",
  "/vs/firstmate": "/comparisons.html#firstmate",
  "/vs/openclaw": "/comparisons.html#openclaw",
  "/vs/meta-muse": "/comparisons.html#muse",
  "/vs/openai-dots": "/comparisons.html#dots",
  "/vs/grok-bot": "/comparisons.html#grok-bot",
  "/research": "/",
  "/research/valor-vs-paperclip": "/",
  "/research/valor-vs-managed-agents": "/",
  "/research/managed-agents-vs-perplexity-computer": "/",
  "/research/openhuman-vs-hermes": "/",
};

// /activity.svg: Valor's commits by day over the last 26 weeks, read from GitHub
// at request time and cached for an hour. A commit counts when Valor authored it
// on a repository's default branch, public or private, on its UTC committed day.
const WEEKS = 26;
const DAY_MS = 86400000;
const RAMP = ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"];
const SANS = `-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif`;
const MONO = "ui-monospace, Menlo, monospace";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// valorengels' GitHub node id: history() filters by author id, not login.
const AUTHOR = "U_kgDOCbbC8g";
// One call lists every repository Valor has committed to, with up to 100 of his
// commits since the grid's start: that finishes every repository with 100 or fewer.
const REPOS = `query($since: GitTimestamp!) {
  viewer { repositoriesContributedTo(first: 100, contributionTypes: [COMMIT], includeUserRepositories: true) {
    nodes { owner { login } name isPrivate defaultBranchRef { target { ... on Commit {
      history(first: 100, author: { id: "${AUTHOR}" }, since: $since) { totalCount nodes { committedDate url } }
    } } } }
  } }
}`;

const isoDate = (ms) => new Date(ms).toISOString().slice(0, 10);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// The grid's first day: the Monday WEEKS - 1 weeks before the Monday of asOf's week.
function gridStart(asOf) {
  const t = Date.parse(asOf + "T00:00:00Z");
  const sinceMonday = (new Date(t).getUTCDay() + 6) % 7;
  return t - (sinceMonday + 7 * (WEEKS - 1)) * DAY_MS;
}

// days: { "YYYY-MM-DD": { count, url } } where url is one of the day's public commits or null.
// totals: { commits, repos, public } over the last 30 days. days null draws the unavailable state.
function renderActivity(days, totals, asOf) {
  const out = [
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 150" width="760" height="150" role="img" aria-label="Commits by day, last 26 weeks">`,
    `<rect width="760" height="150" fill="#ffffff"/>`,
  ];
  const text = (x, y, size, fill, body, extra = "") =>
    `<text x="${x}" y="${y}" font-family='${MONO}' font-size="${size}" fill="${fill}"${extra}>${body}</text>`;
  if (!days) {
    out.push(text(0, 16, 12, "#1f2328", "Activity is read from GitHub; it is not available right now."), "</svg>");
    return out.join("");
  }
  const n = (v) => `<tspan fill="#0969da">${v}</tspan>`;
  out.push(
    text(0, 16, 12, "#1f2328",
      `Last 30 days: ${n(totals.commits)} commits · ${n(totals.repos)} repositories · ${n(totals.public)} public`),
    text(760, 16, 11, "#818b98", `as of ${esc(asOf)}`, ` text-anchor="end"`),
  );
  const max = Math.max(0, ...Object.values(days).map((d) => d.count));
  const x0 = 30, y0 = 50, step = 13;
  for (const [row, label] of [[0, "Mon"], [2, "Wed"], [4, "Fri"]]) {
    out.push(text(0, y0 + row * step + 9, 9, "#818b98", label));
  }
  const start = gridStart(asOf);
  for (let col = 0; col < WEEKS; col++) {
    const x = x0 + col * step;
    for (let row = 0; row < 7; row++) {
      const t = start + (col * 7 + row) * DAY_MS;
      const date = isoDate(t);
      if (date.endsWith("-01")) out.push(text(x, y0 - 8, 10, "#818b98", MONTHS[new Date(t).getUTCMonth()]));
      const y = y0 + row * step;
      if (date > asOf) {
        out.push(`<rect x="${x}" y="${y}" width="10" height="10" rx="2" fill="none" stroke="#e4e8ec"/>`);
        continue;
      }
      const day = days[date] || { count: 0, url: null };
      const level = day.count ? Math.max(1, Math.ceil((4 * day.count) / max)) : 0;
      const cell = `<rect x="${x}" y="${y}" width="10" height="10" rx="2" fill="${RAMP[level]}"><title>${date}: ${day.count} commit${day.count === 1 ? "" : "s"}</title></rect>`;
      out.push(day.url ? `<a href="${esc(day.url)}" target="_top">${cell}</a>` : cell);
    }
  }
  out.push(
    `<text x="${x0 + WEEKS * step + 30}" y="${y0 + 16}" font-family='${SANS}' font-size="18" font-weight="600" fill="#1f2328">Commits, by day</text>`,
    text(x0 + WEEKS * step + 30, y0 + 36, 11, "#59636e", "github.com/valorengels · last 26 weeks"),
    text(x0 + WEEKS * step + 30, y0 + 54, 11, "#59636e", "a day links to one of its public commits"),
  );
  let lx = 760 - 5 * step - 34;
  out.push(text(lx - 6, 146, 10, "#818b98", "fewer", ` text-anchor="end"`));
  for (const fill of RAMP) {
    out.push(`<rect x="${lx}" y="137" width="10" height="10" rx="2" fill="${fill}"/>`);
    lx += step;
  }
  out.push(text(lx + 3, 146, 10, "#818b98", "more"), "</svg>");
  return out.join("");
}

async function github(token, query, variables) {
  const res = await fetch("https://api.github.com/graphql", {
    method: "POST",
    headers: { Authorization: `bearer ${token}`, "User-Agent": "valorengels-site", "Content-Type": "application/json" },
    body: JSON.stringify({ query, variables }),
  });
  if (!res.ok) throw new Error(`GitHub answered ${res.status}`);
  const body = await res.json();
  if (body.errors || !body.data) throw new Error("GitHub returned errors");
  return body.data;
}

// A repository with more than 100 commits in the window is asked each day's count
// and newest commit, CHUNK days a call, all in parallel. A 182-day call on
// tomcounsell/ai took 6 s and at times hit GitHub's 10 s limit (502, 2026-12-17);
// 61 days takes about 2 s. Three calls a heavy repo keeps a load near 25 subrequests.
const CHUNK = 61;
async function commitsByDay(token, repo, start, asOf) {
  const dates = [];
  for (let t = start; isoDate(t) <= asOf; t += DAY_MS) dates.push(isoDate(t));
  const chunks = [];
  for (let i = 0; i < dates.length; i += CHUNK) chunks.push(dates.slice(i, i + CHUNK));
  const results = await Promise.all(chunks.map(async (chunk) => {
    const parts = chunk.map((date, i) =>
      `d${i}: history(first: 1, author: { id: "${AUTHOR}" }, since: "${date}T00:00:00Z", ` +
      `until: "${isoDate(Date.parse(date) + DAY_MS)}T00:00:00Z") { totalCount nodes { url } }`);
    const query = `query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {
      defaultBranchRef { target { ... on Commit { ${parts.join(" ")} } } } } }`;
    const data = await github(token, query, { owner: repo.owner.login, name: repo.name });
    const target = data.repository.defaultBranchRef.target;
    return chunk.map((date, i) => ({ date, count: target[`d${i}`].totalCount, url: target[`d${i}`].nodes[0]?.url }));
  }));
  return results.flat();
}

async function readActivity(token, asOf) {
  const start = gridStart(asOf);
  const data = await github(token, REPOS, { since: `${isoDate(start)}T00:00:00Z` });
  const repos = data.viewer.repositoriesContributedTo.nodes.filter((r) => r.defaultBranchRef?.target?.history?.totalCount);
  const perRepo = await Promise.all(repos.map((repo) => {
    const history = repo.defaultBranchRef.target.history;
    if (history.totalCount <= history.nodes.length) {
      return history.nodes.map((c) => ({ date: c.committedDate.slice(0, 10), count: 1, url: c.url }));
    }
    return commitsByDay(token, repo, start, asOf);
  }));
  const days = {};
  const recent = { commits: 0, repos: new Set(), public: new Set() };
  const since30 = isoDate(Date.parse(asOf + "T00:00:00Z") - 29 * DAY_MS);
  perRepo.forEach((entries, i) => {
    const repo = repos[i];
    const key = `${repo.owner.login}/${repo.name}`;
    for (const { date, count, url } of entries) {
      if (!count || date > asOf) continue;
      const day = (days[date] ||= { count: 0, url: null });
      day.count += count;
      if (!repo.isPrivate && !day.url && url) day.url = url;
      if (date >= since30) {
        recent.commits += count;
        recent.repos.add(key);
        if (!repo.isPrivate) recent.public.add(key);
      }
    }
  });
  return { days, totals: { commits: recent.commits, repos: recent.repos.size, public: recent.public.size } };
}

async function activity(request, env, ctx) {
  const key = new Request(request.url);
  const cached = await caches.default.match(key);
  if (cached) return cached;
  const asOf = isoDate(Date.now());
  try {
    if (!env.GITHUB_TOKEN) throw new Error("no GITHUB_TOKEN");
    const { days, totals } = await readActivity(env.GITHUB_TOKEN, asOf);
    const res = new Response(renderActivity(days, totals, asOf), {
      headers: { "Content-Type": "image/svg+xml; charset=utf-8", "Cache-Control": "public, max-age=3600" },
    });
    ctx.waitUntil(caches.default.put(key, res.clone()));
    return res;
  } catch (err) {
    console.log(`activity.svg: ${err.message}`);
    return new Response(renderActivity(null, null, asOf), {
      headers: { "Content-Type": "image/svg+xml; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.hostname === "www.valorengels.com") {
      url.hostname = "valorengels.com";
      return Response.redirect(url.toString(), 301);
    }
    if (url.pathname === "/activity.svg" && request.method === "GET") {
      return activity(request, env, ctx);
    }
    const moved = MOVED[url.pathname.replace(/\/$/, "").replace(/\.html$/, "")];
    if (moved) {
      return Response.redirect(new URL(moved, url.origin).toString(), 301);
    }
    if (url.pathname.startsWith("/old/")) {
      // The site as it was before 2026-12-18, kept to compare in a browser, not for search.
      const asset = await env.ASSETS.fetch(request);
      const res = new Response(asset.body, asset);
      res.headers.set("X-Robots-Tag", "noindex");
      return res;
    }
    return env.ASSETS.fetch(request);
  },
};
