# P-061: daily check for known-exploited vulnerabilities between audit days

Approved in the product room 2026-12-25 after its readiness review (task
2ee6fbc0e1bb). Mission item: Tom's ask (rule 2), the weekly dependency review
(P-058), whose instruction says a KEV-listed vulnerability is "acted on at once".
Case (observed, 2026-12-22): a Vite alert on CISA's KEV list opened on a client
repository the day after a Wednesday review and sat 5 days with no task. No
governance: it starts ordinary fix tasks through `findings.start_fix`, blocks no
merge, and adds no check, gate or store.

## What is built

1. **`findings.fix_parent(conn, spec, when, objective)`**: the parent the `now`
   and `week` lines already get, factored out of `harvest_note`: the dev room's
   session (`dev_room`), else the operator session for `now`, else `objective`.
   `harvest_note` calls it. No change in behaviour.
2. **`GitHub.alerts(repo)`**: `gh api --paginate --slurp
   repos/<r>/dependabot/alerts?state=open&per_page=100`, flattened. `_api`
   takes extra args. **`kev()`**: CISA's feed by `urllib` (as `core/health.py`
   reads a URL), returning `{cveID: dateAdded}`; any failure raises `Unread`.
   `runner(kev=...)` injects it, as `github=` is injected now.
3. **The daily step in `run`**, `dependencies` only, from `START_UTC`, every
   UTC day including audit days, after harvest and before the reviews start:
   - Skipped (nothing read) when an `audit.kev` row on the objective has
     today's `day`.
   - Repos: the same first-spec-by-name `owners` map, placed here, `audit_day`
     not `off` (not filtered by today's day or by reviews started).
   - Read KEV once. On failure, name `not read: CISA KEV feed: ...` in the
     summary, write no row, start nothing; the next firing (15 minutes) retries.
   - Per repo, read its open alerts; on `Unread`, name `not read: <repo>:
     dependabot alerts: ...` once. Each alert whose
     `security_advisory.cve_id` is in KEV is a `Finding`: keys
     `dependencies:<repo>:vuln:<CVE>` and `...:vuln:<GHSA>`; text `FIX_GOAL` +
     `NOW`; evidence: package (ecosystem/name), manifest, scope, severity,
     alert opened, KEV dateAdded, first patched version, alert URL.
   - First response only: if any key has a `task.started` row in any state
     (`findings._started`, made public as `started_with`), start nothing for
     it. Otherwise `start_fix` on the spec's project with `fix_parent(...,
     "now", ...)`.
   - Write one `audit.kev` row on the objective: `{day, started, held,
     unread}`.
   - Summary gains `kev fixes started N, held M`; with no review started, an
     outcome of `finished` when a kev fix started, else as today.
4. **Docs**: `docs/routines.md`'s audit section and the runner's docstring say
   it in a paragraph each.

## Out of scope (no-gos)

A full daily review (KEV only); any post beyond the fix task's own first turn;
anything that blocks a merge; a new store or dashboard; a change to the
Wednesday cadence; the `security` routine; client details in the repo (the tests
use made-up `acme/*` repositories).

## Tests (`tests/test_audit_routine.py`, fake GitHub with `alerts`, fake KEV)

1. A KEV-listed open alert starts one fix, child of the dev room's session,
   both vuln keys, the `NOW` goal, the evidence: on a Tuesday and on a Wednesday
   (alongside that day's review).
2. A non-KEV CVE, and an alert with no CVE, start nothing.
3. An alert opened months before its KEV listing starts one (the Starlette
   case); one opened after starts one (the Vite case).
4. A second firing the same day starts nothing and calls neither `alerts` nor
   KEV; the next day starts nothing with the task running, ended, stopped or
   merged.
5. A Wednesday note with `FIX ...:vuln:<GHSA> now`, and with `...:vuln:<CVE>
   now`, is held, not started.
6. An unreadable repo is named once in the summary and starts nothing, others
   still start; a KEV failure starts nothing, writes no row, and the next firing
   starts the fix.
7. A repo owned by a spec on another Mac, or `off`, is not read.
8. No dev room: the fix is a child of the operator session.
9. `security` reads no alerts and starts no daily fix; existing tests unchanged
   apart from the fakes gaining `alerts`/KEV; the full suite stays under 5
   minutes.

Live check after merge: `kev()` against the real feed and `alerts()` on Valor's
own repository, once, with Valor's `gh` login.
