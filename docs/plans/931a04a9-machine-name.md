# A Mac's one name, with VALOR_MACHINE unset (task 931a04a9)

A bug fix: a fix and a test. No new check or gate.

## The defect (observed 2026-12-31, read-only survey of all four Macs)

`settings.machine` is `VALOR_MACHINE` or, unset, `_host()`
(`core/settings.py:56`): `socket.gethostname()` up to its first dot. The
launchd jobs set `VALOR_MACHINE` to the Mac's computer name; an ssh shell
or any process started outside a job does not, and gets the network
hostname, which macOS sets from the network or from the LocalHostName and
which changes over time. So `ledger_name` (`core/memory.py:115`), and every
lock key, route and desk file named by `settings.machine`, can come out
three ways:

| Mac | computer name (= jobs' VALOR_MACHINE) | `hostname` now | stray ledger names in memory |
|---|---|---|---|
| Cowboy | Valor the Cowboy | `Mac.local` | `Mac/…` 3,940 records, 2,270 rows taken; `Valor-the-Cowboy/…` 1,851 records, 973 rows taken |
| Bald | Valor the Bald | `Valor-the-Bald.local` | `Valor-the-Bald/…` 6 rows taken, 6 facts, 6 links |
| Captain | Valor the Captain | `Valor-the-Captain.local` | none |
| Pirate | Valor the Pirate | `Valor-the-Pirate.local` | none |

The hyphenated spelling is the LocalHostName (`scutil --get LocalHostName`),
which `gethostname` returns when no other hostname is assigned; the Cowboy
returned it before its network started naming it `Mac`.

**The premise of the case does not hold, and the survey shows it.** Every
stray record, taken row, fact and link has a twin under its Mac's right
ledger name (same project and key: 0 without one on either Mac). An ingest
under a wrong name takes the same kernel rows again; the kernel's own
ingest has taken them all under the right name. Recall misses nothing; the
strays are inert duplicates no read sees.

## What will be built

1. `_host()` gives the Mac's computer name, `scutil --get ComputerName`
   (the name the jobs' `VALOR_MACHINE` already holds on all four Macs),
   and `gethostname()` only where `scutil` is absent (not macOS). One
   change at the cause: `machine` and `default_machine` both use it.
2. Docs: `docs/machine.md` (a Mac's name is its jobs' `VALOR_MACHINE`, by
   default its computer name), and `docs/memory.md`'s `facts apply`
   sentence, which no longer needs "in the kernel job's environment" for
   the ledger name.

## The stray records

Nothing to bring over: the right ledger already holds each one, so no
supersede or rewrite would add a record recall can see, and nothing is
deleted (the brief). The duplicates are left in place and named in the
report. Counts are re-taken on the Cowboy and the Bald after rollout, to
show no new stray name appears (an ssh `python -m core` run then names the
right ledger).

## Out of scope

Removing the duplicate rows (a delete); changing any Mac's computer name or
hostname; the shared store.

## Tests

- `tests/test_settings.py` (or the nearest settings test): with
  `VALOR_MACHINE` unset and `gethostname` returning `Mac.local`,
  `Settings().machine` is the computer name `scutil` gives; with
  `VALOR_MACHINE` set, that value; `default_machine` follows the same.
- Memory, in the documented path: with `VALOR_MACHINE` unset, a task's
  instruction ingested by `memory.ingest` is stored under
  `<computer name>/<db>`, and `memory.search` run with `VALOR_MACHINE` set
  to that computer name (the kernel job's environment) finds it.
- The full suite, under 5 minutes.

## Rollout

After the kernel merges to main: each Mac's update job
(`launchctl kickstart gui/$(id -u)/com.valor.routine.update` over ssh), then
check each Mac's `python -m core health` commit, and an ssh
`python -c 'from core.settings import settings; print(settings.machine)'`
printing its computer name.
