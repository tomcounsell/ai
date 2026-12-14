# At the office: one Sheet of what needs Tom at a Mac

Tom, 2026-12-14 (DM): "I need an in office to do list because when I'm on
the go and I read this message there's nothing I can do and it's marked read
and I will completely forget about it at the office"; then "let's use a google
sheet that my claude can read and help me through, and link tasks to the Slack
thread that contains the context" (DM message 1797227843.030909, 05:57 UTC,
relayed in this task's prompt; it replaces the Brief's Doc). Mission: rule 2 (capability on Tom's ask).
No check, gate or guard is added; this moves where an existing notice lands.

## What is built

1. **The Sheet** "At the office", created as valor@yuda.me, shared with
   tom@yuda.me as writer with no notification email. One row per item:
   `Mac | Step | Why | Status | Added | Done | Context | Key`. Step is the
   exact command or System Settings path; Status is `to do` or `done`; Context
   is a Slack permalink where a chat raised the item, blank for the watch's
   (its Why is the whole context, no chat message exists). Key is `host:need`
   for the watch's rows, `hand:<n>` for rows a session adds. Done rows are
   kept with their date, so Tom's Claude can confirm what was done; it reads
   `to do` rows. The Sheet's id is a constant in `core/office.py`, as the
   event id is in `core/restart.py`.
2. **`core/office.py`**: `reconcile({host: needs})` reads the Sheet once,
   adds a row for each need with no open row of its key, marks done each
   open watch row of a passed host whose need is gone (hosts not passed are
   untouched), and writes only when something changed; then `publish()`
   patches event `restart.EVENT`'s description (`sendUpdates: none`) with
   the Sheet's link and the open rows grouped by Mac, whenever that text
   differs from the event's current description, so CLI rows and Tom's own
   edits reach it too. A need splits at its first `: ` into Why and Step
   (dropping `at the Mac, `); every `needs` item is written `<why>: <step>`,
   so the restart items get real steps: failed → "restart it from the Apple
   menu"; done without the update → "System Settings > General > Software
   Update, install it"; password missing → "add it to 1Password as <ref>".
   One gws helper, `core/gws.py`, naming the service, replaces the two
   calendar copies in `routines/hours` and `routines/invites`.
3. **The watch** (`routines/watch/runner.py`): `_needs` stops calling
   `notices.request`. On the main Mac only (`operator_chat()` set, no
   session started), after the per-target loop (holds, `--fix`, repairs
   done first), one `reconcile` per run with the needs of every Mac read:
   one Sheet read, at most one write, one publish. A Mac not read
   (unreachable) is left out, so its open rows stand. Every run reconciles,
   so the first run after rollout seeds from live health and a deleted row
   whose need stands comes back. `watch.needs` rows are written after the
   Sheet write, so a gws failure fails the run only after the watch's own
   work, and the next run retries. Disk, unreachable and
   broken reports stay in chat: they do not need Tom at a Mac.
4. **Health** (`core/health.py`): `needs` gains the sudoers line itself while
   `sudo -n -l` refuses the restart's `fdesetup` argv (the check
   `routines/weekly_restart` already runs), with the step `sudo visudo -f
   /etc/sudoers.d/valor-restart` and `restart.SUDOERS`; the restart's own
   `not set up` item is then left out, so it is one row. Today the line shows
   only after a failed Thursday try.
5. **Chat sessions**: `python -m core office add --mac --step --why --link`
   and `office done KEY`, each then publishing; one bullet in `persona/conduct.md`: a step that
   needs Tom at a Mac goes on the Sheet with the thread's permalink, and the
   chat says only that it is on the list. This is the path Tom's complaint
   came through.
6. **Seed and docs**: after rollout, the first watch run seeds the watch's
   items; the builder checks each Mac live (sudo, Pirate's Full Disk Access,
   Cowboy's staged 27.2.1, anything else needing an admin there) and adds by
   hand, with the restart thread's permalink, what health does not see. The
   staged update is a row only if it needs a person beyond the Thursday slot.
   `docs/machine.md` and `docs/rollout.md` name the Sheet.

## Out of scope

No new channel beside the Sheet for these items; no reordering or deleting
of done rows; no change to the restart routine's schedule or to who is told
of disk, unreachable or broken Macs; nothing sent to anyone.

## Tests

- needs: each kind (login, Tailscale, app, grant, restart failed, restart
  without update, password missing, Claude behind, sudoers) splits into a
  Why and an actionable Step. Sudo refused gives the sudoers row with `restart.SUDOERS` byte for
  byte and drops the duplicate restart item; sudo allowed gives neither.
- reconcile: a new need adds a `to do` row with Mac, Step, Why, Added, Key;
  unchanged needs write nothing; a cleared need is marked done with its date;
  a changed need text closes the old row and adds the new; another Mac's
  rows and `hand:` rows are never closed; a deleted row whose need stands is
  re-added.
- publish: the description holds the link and only open rows, grouped by
  Mac, patched with `sendUpdates: none`; not patched when it already matches.
- watch: no `notices.request` for needs; one reconcile per run with every
  read Mac; an unreachable Mac is not passed (never as an empty list) and
  its open rows stay; a failing Sheet write still leaves holds, fix and
  repair done and no `watch.needs` row; a Mac with no operator chat writes
  nothing.
- CLI: `add` appends a `hand:` row with the link and it appears in the
  event description; `done` marks it and it leaves the description.
- hours and invites tests pass on the shared gws helper.
