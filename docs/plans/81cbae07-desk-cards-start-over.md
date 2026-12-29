# Tom's Desk cards: start over in the new style (task 81cbae07)

Tom, Slack DM 2026-12-29 07:15 UTC: "let's start over with the new improved
card style for desk items". The cards in his DM (posted 03:11-05:52 UTC) are
in the style from before ccf4e86d; the open one keeps its old face until he
taps it, and earlier cards for items still waiting on him sit above it.

## What is there (observed 2026-12-29)

- This Mac's Slack bridge records Tom's taps (`slack.log`, "answer to ...
  recorded" at 12:50-12:52 local), so it is the card Mac. `~/src/ai` is at
  043b9ee13, which contains 625ac534f..1f736ed64, and the bridge reconnected
  at 13:44:43 local (06:44 UTC), after 1f736ed64 (06:41 UTC). Build confirms
  the running process started after that commit (`launchctl`/process start
  time) and restarts the bridge only if not.
- There is no way to reset the cards. `Cards.tick` re-posts the open card
  only after an outage (with `AGAIN`), and `_show` gives a heading only when
  the project differs from the last posted card, so a re-post of the same
  project would come without one.
- The bridge already takes requests from the ledger: `desk.outage`/`desk.told`
  in `core/desk_answer.py`. The reset uses the same shape.

## What gets built

1. `python -m core desk restart` appends `desk.restart` to the desk stream
   (`core/desk_answer.py`: `restart(conn)`, `restarts(conn)` returning the
   newest restart not yet followed by `desk.restarted {"restart": id}`,
   via `_has`). Help line in `core/__main__.py`.
2. `Cards.tick`, under its lock and after `settle`, when a restart is
   pending (checked every tick, not only every `LOOK_S`):
   - **Retire**: every card posted before the restart whose item is still in
     `open_items` (open, or closed but its item still waits on Tom: re-asked,
     "Later", undone) is updated in place to one line, "Replaced by a new card
     below.", no buttons, and recorded closed with `carded(..., False)`.
     Cards for answered or gone items are left as they are. Nothing calls
     `record_desk_answer`, `undo` or the Sheet.
   - **Start again**: `_show` posts `open_items[0]` with its project heading
     always (a `fresh` flag), then the run continues as usual: later cards
     get a heading when the project changes.
   - Appends `desk.restarted`. With no open item it retires and posts nothing.
3. A retired card has no buttons; a stale tap already in flight on it hits
   `_known`/`record_desk_answer` as today (no new handling).
4. `docs/bridges/slack.md`: one sentence on `desk restart`.

## Rollout and the live run

Merge, roll out to the four Macs (`update`), confirm the card Mac's bridge
restarted on the new commit, then run `desk restart` once on it in the
kernel's environment. (Unknown: this task's shell reaches a database that
does not exist, `valor_rebuild` on :5445; build finds how `desk add`/`desk
answered` reach the kernel's database and runs it the same way.) Check in
Tom's DM, read-only: the old cards say "Replaced by a new card below.", one
new card with its project heading is at the bottom, Decision cells and the
open-item list unchanged (compare `open_items` keys before and after).

## Out of scope

Deleting messages; changing which items are open, their order, wording or
Decision cells; person desks; the canvas; any new check or guard.

## Tests (tests/test_desk_answer.py, fakes as there)

- restart with an open old-style card: it is updated to the one line with no
  buttons and recorded closed; a new card is posted for the top item with its
  project heading even when the last card was the same project.
- closed card whose item is still open (re-asked) is retired; closed card for
  an answered item and for a gone item is untouched.
- no answer recorded, no Sheet write, `open_items` keys unchanged.
- restart handled once: the next tick posts nothing new; a second
  `desk restart` runs again.
- no open items: old cards retired, nothing posted, restart marked done.
- a card answered within the undo window (item no longer open) keeps its Undo.
- the CLI appends exactly one `desk.restart`.

Suite stays under 5 minutes.
