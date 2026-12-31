# Plan: ws 8.23.1 -> 8.23.4 in the WhatsApp child (task 434384d2)

**Found.** The weekly dependencies review (2026-12-30) flagged `ws` 8.23.1 in
`bridges/whatsapp/child/package-lock.json` under two high-severity
denial-of-service advisories, GHSA-rx28-c24h-x234 and GHSA-w7p6-25gg-jppr
(fixed in 8.23.2). `ws` comes in only through Baileys (`"ws": "^8.13.0"`),
the bridge's live connection to WhatsApp.

**How it lands.** The project's practice: fixes are commits on the task branch
that the kernel merges to `main` (no pull requests), and every Mac's update
runs `npm ci` from the lockfile (`core/permissions.py`), so the lockfile commit
is the rollout. This is a dependency bump, a fix by rule 9: one commit.

**Build.**
- In `bridges/whatsapp/child`: `npm update ws`, which moves the lock to 8.23.4,
  the latest in Baileys' range (published 2026-12-18, past a 3-day cooldown).
  `package.json` does not change.
- `npm audit` in the child shows neither advisory; `npm ls ws` shows one copy
  at 8.23.4 and no other package moved in the lockfile diff.

**Out of scope.** Baileys itself, the `protobufjs` override, Dependabot or CI
config (the repo has none), `rsa` via Telethon (watched, nothing to fix).

**Tests.** No new test: the bump changes no behaviour of ours.
- `npm ci` in a clean copy of the child succeeds from the new lockfile (the
  path every Mac's update takes).
- `node wa.mjs` loads its imports (Baileys requires `ws`) without error.
- `tests/test_whatsapp.py` passes (the bridge on its fake child), and the full
  suite stays green.

**Governance.** None added.
