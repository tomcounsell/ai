# Every routine states its purpose and a review date, and is looked at on that date

**Ask.** Tom, #valor-product, 2026-12-28 (thread 1798464597.212289, item 18):
"Go through the routines you already run. Write down each one's purpose and a
review date, cancel your own that no longer serve it, and ask the owner about
the rest." Mission item 7 (added by the sibling task in the same thread): "each
one Valor sets up states its purpose and a review date, and is cancelled if it
no longer serves that purpose." Nothing here checks, gates or refuses: no
governance added.

**Premise (observed 2026-12-28, all four Macs' ledgers and LaunchAgents).**
- 16 routines in `routines/` run on every Mac. Each toml has `need` (who asked)
  but no purpose sentence and no review date. Every one traces to Tom's ask or
  his mission/business docs; none was set up by Valor for itself alone.
- All 16 show recent use except: `conditions` (69 runs per Mac since October,
  never one met condition), `expiry` (77 runs, never listed anything: nothing
  is 90 days old until 2027-01-10), `weekly_restart` (no restart since
  2026-12-17; three Macs report "not set up: sudo asks for a password").
- Leftover objectives with no toml and no launchd job: `invoices` (all four
  Macs; Tom had the invoicing skill removed; the Cowboy's run 48e5ad8c24c6 still
  "started" since 2026-11-02) and `emulator` (Cowboy, already stopped).
- Launchd jobs outside `routines/`: `com.valor.backup` (03:00, `core backup`),
  `com.valor.brew-nightly` (04:00, the Valor folder's `brew/`),
  `me.yuda.vault-sync` (every 5 min, the work vault's `.sync/`),
  `me.yuda.brew-status` (04:00, Yudame Tools' own job, Disk Cleanup only).
  `com.valor.caffeinate` is a keep-awake at load, not scheduled: listed, not a
  routine.
- Scheduled by wake, not launchd: the morning brief and end-of-day sweep in
  the two rhythm rooms the private specs name. One room's lead has answered
  none of nine briefs (12-11 to 12-23).
- Cloud routines: not readable from a task (the OAuth token is a setup token).
- `routines.due` lists routines only by the 90-day use rule; its list goes to
  the record and wakes no one, so a review date written today would be read by
  nobody.

## Build

1. **Two keys in `routine.toml`:** `purpose` (one sentence: what it is for, in
   Tom's terms) and `review` (a date). `core/routines.load` reads both into
   `Routine`, optional like `need` (shown, never enforced); `python -m core
   routines` prints `review <date>` on each line. Every toml in `routines/`
   gets both, dates from the table below.
2. **Expiry lists what is past its review date.** `routines.due` adds, beside
   the 90-day items, each routine whose `review` is past (kind `review`, with
   its `purpose` and `need`). Its dedupe key is `("review", "<name>@<review
   date>")`, apart from the 90-day key `("routine", name)`, so neither listing
   hides the other, and a moved date is listed when it passes, however soon.
   The review listing covers every routine, `expiry` too (the 90-day rule
   still skips it). When review items are due, the expiry run on the Mac the
   `valor` project is placed on writes one `review` report
   (`notices.request`, about key `expiry:<date>`) to the valor project's chat
   session, which decides each: stops a routine of Valor's own that no longer
   serves its purpose (`core stop <objective>` on each Mac, through
   `core/remote`), asks the requester about any other, or commits a new
   review date. The 90-day items keep going to the record as now. One
   mechanism: the expiry routine already owns routine lifecycle.
3. **Purpose and review written where the rest are defined:** the backup's
   section of `docs/machine.md`; the top of `brew/SETUP.md` in the Valor
   folder; the work vault's `.sync/` README (or install.sh header); each
   rhythm room's line in its private spec (one line, no client name in the
   repo). Yudame Tools' job is Tom's product: listed, not edited. The expiry
   report reads only `routines/*.toml`, so these six dates have no reader on
   the day: the delivery names this as open, with the earliest of them
   (2027-01-12, the unanswered rhythm room) put to the session now as a
   drafted question rather than left to a date.
4. **Cancel:** stop the `invoices` objectives on all four Macs (`python -m
   core stop`), reason "invoicing removed at Tom's word; no toml, no job". No
   routine of Valor's own fails its purpose, so nothing else is stopped.
5. **Docs:** `docs/routines.md`'s key table gains `purpose` and `review`;
   Expiry says what is listed at a review date and who hears it. Rebase on the
   sibling task's edit of the same paragraph; keep its sentence as written.

**Review dates.** Well-used routines: 2027-03-29 (90 days). `conditions`
2027-01-12, `weekly_restart` 2027-01-12, `memory-bench` 2027-01-05 (after its
January run), `expiry` 2027-01-12 (first 90-day items fall 01-10).

## Out of scope

Deleting any file or plist (Tom sees the list first); changing what any
routine does; the 90-day use rule (sibling task); cloud routines (not
readable; named in the report); asking owners (drafted as text for the
session, never sent).

## Tests

- `load` reads `purpose` and `review`; a toml without them still loads; a
  `review` that is not a date is refused like `created`.
- Every routine in `routines/` has a `purpose` and a `review` that is a date
  (presence and type only, so the suite never turns red as dates pass).
- `due`: a routine past its review date is listed once with its purpose; one
  before it is not; the `expiry` routine is listed at its own review date but
  never by the 90-day rule; a date moved and passed again is listed again,
  even within 90 days; a review listing and a 90-day listing of the same
  routine do not suppress each other.
- `expiry_runner`: a past-review item writes one `review` report to the valor
  session on the valor project's Mac, none on another Mac, none twice the same
  day; with only 90-day items, no report (record only, as now).

## Delivery

The inventory table (routine, Macs, requested by, purpose, evidence, review
date, action), the stops made with reasons, and the drafted questions to
Tom with a recommendation each: `conditions` (never fired), `weekly_restart`
(stalled; sudoers lines for the Macs desk), the rhythm room whose lead does
not answer. Named open: the review dates of the four launchd jobs and two
rhythm rooms have no reader on the day; cloud routines not read.
