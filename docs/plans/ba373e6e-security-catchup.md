# P-057 security catch-up, 2026-12-08

Approved in Valor's product room (Tom, 2026-12-08). Clear the open vulnerability-alert
backlogs once, KEV-listed first, so the weekly reviews (P-058) start from new findings.
This repo is public: client repos are named here only by role. The repo-by-repo map
(slug, spec, dev room, alert counts, admin) is written at build time to the private
`~/Desktop/Valor/projects/valor/plans/p057-catchup.md`.

## In this repo: Valor's own 65 alerts (observed today, `gh api .../dependabot/alerts`)

All 65 are runtime, in `uv.lock`, from three packages, each a minor or patch bump:

| Package | Locked | Fix | Alerts |
|---|---|---|---|
| filelock | 4.2.0 | 4.3.0 (covers 4.2.1, 4.2.12) | 49 (1 high) |
| aiohttp | 3.14.3 | 3.14.4 | 17 (11 high) |
| pyasn1 | 0.6.4 | 0.6.5 | 4 (4 high) |

One commit: `uv lock --upgrade-package filelock --upgrade-package aiohttp --upgrade-package pyasn1`,
no `pyproject.toml` change unless a lower bound blocks the fix. Goes first: it is the cheap
check that grouped upgrades land clean.

## Ops, through ordinary tasks (no code here)

1. **KEV fix first.** `valor-record act start --project <quiet app spec> --in <its board> --key catchup:<repo>`:
   Starlette >= 1.0.1 in `src/server/uv.lock` and `requirements.txt` (CVE-2026-48710, KEV since
   2026-09-02), suite or install + import + start smoke test, delivered as that repo delivers;
   the room is told the app looks dormant (no push since 2026-06-30).
2. **One catch-up task per remaining repo** (four client repos, popoto and the company site), same
   command and key form. Each instruction carries the recipe: list open alerts, check CVEs against
   the KEV feed, group by package to the lowest fixing version (uv / pnpm / npm / cargo; pin in
   `requirements.txt` where there is no lock), critical and high first, medium/low only where the
   same bump covers them, suite green (or smoke test), deliver; a major bump that breaks the suite
   becomes its own task; leftovers listed by name for P-058. Order: active repos by critical count,
   then quiet ones. Room: spec `board`, else engineer-role chat, else operator chat.
3. **Settings where Valor has admin** (re-read `permissions.admin` per spec repo):
   `gh api -X PUT repos/<r>/vulnerability-alerts`; PATCH `security_and_analysis.secret_scanning`
   to enabled. A paid-plan refusal is recorded, not worked around.
4. **trufflehog** (`brew install trufflehog`), `trufflehog git file://<checkout> --only-verified`
   over full history, once per active repo, run on the Mac holding its checkout. A verified live
   key goes as a rotate ask to that repo's dev room through its catch-up task; results recorded
   in the private map.
5. **One list for Tom**: repos where Valor lacks admin, each with the setting it needs (alerts,
   secret scanning). Goes in the delivery; not chased.

## Out of scope (no-gos)

Required checks, push protection, rulesets, or anything that blocks a merge (each a gate needing
Tom's grant). Paid GitHub add-ons. Dependabot config files in client repos. Lockfile migrations
or majors beyond a fix. Posts beyond each task's own delivery. No Valor code change beyond `uv.lock`.

## Verification

- This repo: full suite green on the bumped lock; after merge, `gh api` open alerts = 0.
- Unknown first: whether `act start --project` reaches specs outside this task's own project; the
  build tries the KEV task first and, if refused, asks the reporting session to start them.
- KEV task delivered first and its two alerts closed (`state=fixed`).
- Each active repo: 0 open critical/high with a fix version, or each named with why; quiet repos
  the same for critical. Read from `gh api` after each child task lands.
- `gh api repos/<r>/vulnerability-alerts` returns 204 on the admin client monorepo; secret
  scanning `enabled` or the refusal text recorded.
- A verified-only trufflehog result per active repo, including "none found".
- Edge cases: a repo with no suite (smoke test), no lock (pin), an alert with no patched version
  (listed, not forced), a dormant repo (fixed anyway, room told), a child task that stalls (named
  in the delivery with its state).

## Stakes and loops

Stakes: upgrades in live client apps could break them, but each lands through its own task's
suite and merge settings and is revertible; Valor's change is a lock bump under the full suite.
Critique 1, review 0.
