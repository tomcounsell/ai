# valorengels.com activity graphic: commits by day, not merged pull requests

**Ask.** Tom, #valor-dev, 2026-12-17 09:09 UTC: "because we are getting away
from PRs, I think the graphic on this page should be about commits if we keep
the github style graphic" (valorengels.com/engineering).

**Premise, checked.** `/activity.svg` is drawn by the Worker in `src/index.js`
(`readActivity` searches merged PRs by `author:valorengels`, `renderActivity`
draws a 26-week grid, cached an hour) with `GITHUB_TOKEN`, the `gh auth token`
that `scripts/deploy-site.sh` sets. The repo is public.

## Route, and why (probed 2026-12-17 with that token)

- **Contributions calendar** (`contributionsCollection`): its per-day commit
  counts list public repos only; private work shows as one
  `restrictedContributionsCount` (4,326 over 26 weeks) with no days, and
  `contributionCalendar` mixes commits with PRs, issues and reviews. Rejected.
- **Commit search** (REST `search/commits`): counts private repos, default
  branches, but returns at most 1,000 results a query at 30 calls a minute;
  26 weeks is about 10,000 commits. Rejected for the grid.
- **Chosen: per-repo commit history.** One GraphQL call lists the repos
  Valor committed to (`viewer.repositoriesContributedTo(contributionTypes:
  COMMIT, includeUserRepositories: true)`, 33 today, 20 private), each with
  up to 100 of his default-branch commits since the grid's start (by his
  user id); that completes every repo with 100 or fewer (19 of 27 active).
  Each heavier repo (8 today) is asked day by day, `history(first: 1,
  since: day, until: day + 1) { totalCount nodes { url } }` aliases, in
  calls of at most 61 days, all in parallel: 25 subrequests a cold load,
  under the Workers free plan's 50. Live on 2026-12-17 one 182-day call
  per repo hit GitHub's 10 s limit (502) on 3 of ~8 cold loads; 61 days
  takes ~2 s. Packing several repos into one call was slower still. Counts
  commits Valor authored on each repo's default branch, public and private,
  in UTC days. Live run: last 30 days = 1,674, the same as commit search
  for that window; 8-12 s cold, then served from the hour cache.
- **Errors.** Any failed call draws the unavailable state, uncached, as the
  PR version did: a partial count would show a wrong number with no sign.

## What is built

1. `src/index.js`: `readActivity` replaced as above; `days[date] = {count,
   url}`, `url` the newest commit of that day in a public repo, else null.
   Totals over the last 30 days: commits, repositories with a commit,
   public ones among them. Header comment and the existing hour cache and
   unavailable state unchanged.
2. `renderActivity`: same grid, colours and layout. Text: aria-label
   "Commits by day, last 26 weeks"; headline "Last 30 days: N commits · N
   repositories · N public"; cell title "DATE: N commits"; side title
   "Commits, by day"; "a day links to one of its public commits".
3. Wording: `site/engineering.html` meta and og descriptions, lede, the
   figure's aria-label and fallback text; `site/index.html` directory row;
   the comment in `scripts/deploy-site.sh`. Nothing in `docs/` describes the
   graphic except merged plans (e.g. `landscape-tour.md`), left as history.
4. Merge, run `scripts/deploy-site.sh`, fetch the live `/activity.svg` and
   check it says commits and the numbers look like the probe.

## Out of scope

Commits on non-default branches (GitHub's own calendar skips them too);
other contribution kinds; the rest of the engineering page; a stale-while-
revalidate cache (the first load each hour takes a few seconds, as now).
No new check, gate or guard; the deploy script's activity curl still only
reports.

## Tests (`tests/test_site.py`, node, mocked `fetch` answering by query)

Replaces the PR test. Fixture: a light public repo, a private repo over
100 commits, and a third with a zero 26-week count. Asserts: SVG content
type; 182 cells (titled "N commits" or future-blank); a day with commits in
both repos links the public commit and counts both; a private-only day is
counted with no link; the private owner and repo name appear nowhere; only
the heavy repo gets per-day calls, at most 61 days each, covering the grid; headline totals (commits, 2 repositories, 1 public),
with a commit older than 30 days in the grid but not the headline; a GitHub
error draws the unavailable state with no-store. Existing
`test_nothing_private_is_published` covers the page wording. Full suite
stays green.

## Debt

None added.
