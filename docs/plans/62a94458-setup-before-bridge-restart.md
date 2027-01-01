# Setup before the bridges restart on a rollout (closes #3698)

A defect fix (hard rule 9): one commit, a fix and a test.

**Defect.** Sentry VALOR-QF, 2026-12-31 on the Cowboy, the `ws` bump
(250efe01d): `core.serve.recover`, ending a rollout, calls
`restart_bridges` (kicking `com.valor.kernel.whatsapp` onto the new code)
and only then `_setup(setup)`, whose `permissions.whatsapp` runs
`python -m bridges.whatsapp install` (`npm ci`). `npm ci` deletes and
rewrites `bridges/whatsapp/child/node_modules` while the new child loads:
`MODULE_NOT_FOUND` (eventemitter3), then `bridges.rpc.Gone`. Observed in
whatsapp.log and the Sentry event; every lockfile change races the same way.

**Fix.** In `recover`'s `ending` block, run `_setup(setup)` first, then
`restart_bridges`, then `bridge_states`; the merged `rollout.ended`
payload is unchanged (`setup`, `restarted`, `restart_failed`, `bridges`).
`acting` is still taken before both, so `bridge_states` waits on what
either did. No new check or guard: an ordering change.

**Out of scope.** When the lockfile changed, `permissions.whatsapp`
already reloads the WhatsApp job after `npm ci`; `restart_bridges` may
then kick it a second time if the old process still holds its lock. Both
restarts land on complete modules, so it is harmless and left as is.

**Tests** (`tests/test_rollout.py`):
- A rollout start whose diff changes
  `bridges/whatsapp/child/package-lock.json`, a WhatsApp bridge holding
  its lock stamped with the old commit, and a `setup` that records its
  install in the same list `kick` appends to: the install comes before
  `com.valor.kernel.whatsapp`, which comes before the dashboard's kick;
  `rollout.ended` names the whatsapp restart and the setup result.
- The existing rollout tests (no setup change recorded, setup on a
  rollout that rolls nothing, bridge states waiting on an installed
  bridge) still pass unchanged.
