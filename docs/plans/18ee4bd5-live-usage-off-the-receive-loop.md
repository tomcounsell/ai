# Live's usage written off the receive loop (task 18ee4bd5)

A bug fix (hard rule 9). This file exists because the plan stage needs one;
the fix commit deletes it, so the merge is the fix and its test.

## The red

`tests.test_call::test_an_answer_that_comes_while_a_reply_is_under_way_is_still_said_at_the_next_pause`
failed at main b74f3167c under `-n auto`, at line 1184: "It is 0.4 percent." was never said.

## Cause (observed)

`Call._receive` awaits `_meter` (two Postgres writes: `_open`, `_charge`) on each
message with `usage_metadata`, which the turn-complete message carries. While
it waits, Live's next messages sit unread. In the test, `said("I'm still
waiting")` is pushed while the "I'll check." turn's usage is being written. The
gate then opens and the worker's answer goes into `say_next`, and Live is told
it (`_show`, so `say_told` is updated). Only then is the reply read in `_begin`,
so `Reply.say` holds the answer and the reply is taken as giving it
(`given` in `_content`). This is the bug the test covers (the live Meet test,
2026-12-29), reopened by a slow database.

Reproduced: a random delay of up to 0.1 s at the top of `Call._connect` fails
the test every time (6 of 6, delays from 0.1 s to 0.6 s). The debug log shows
the reply begun after "quiet wait", with `say=[answer]`. With `_meter` spawned
instead of awaited, the test passes 3 of 3 with a delay of up to 0.3 s. It
passed 14 of 14 unslowed, including under 14 CPU burners.

## Fix (`core/call.py`)

1. `_receive` no longer waits on the usage write. Each `_meter` runs as its
   own task in a new `self.metering` set. At call end the order is: cancel and
   gather the lanes (`live()` among them, so no usage message is read after
   this); then await `self.metering`, so a usage write still running is kept
   and lands before `end()`; then cancel and gather `self.jobs`. A `_meter`
   that fails (its `_connect` past `DB_WAIT_S`) is logged, as other lost
   writes in `call.py` are.
2. `_begin` takes `say=list(self.say_told)` before it awaits `_close_stretch`
   (whose `_heard` writes to the database). The reply began with that first
   message, so an answer Live is told during that write was not before it.
   This is the same bug at a second await.
3. `_connect`'s docstring: the receive loop no longer stalls on a usage
   write, only on writing what was heard (`_heard`, in the same lane), and
   a database down past `DB_WAIT_S` still ends the call through that write.
   A usage write is the exception: it waits alone, and a failed one is logged
   and lost. `docs/bridges/meet.md`'s database-restart paragraph (line ~224)
   gets the same sentence; no other doc repeats the stall.

No new check, gate or limit: no governance.

## Tests (`tests/test_call.py`)

- The red test, made deterministic: `Call._meter` is monkeypatched to wait on
  an event before writing. The test sets that event before `finish(c)`, since
  call end awaits the metering tasks. Without the fix, `_receive` blocks on
  the event, the answer is never said, and `until(... spoken, 6)` returns
  False, so the test fails on its assert without hanging the run.
- Usage that comes as the call leaves is still charged: `_meter` slowed by
  0.3 s; `leave()` is called, then a `done()` with usage is pushed while
  `live()` is still receiving (during the posts join and page leave). The
  `gateway.charged` row for it is there after `finish(c)`, and no task is
  left pending.
- `_begin` with a slow `_heard` (monkeypatched sleep), an answer arriving
  during it: the reply's `say` is empty and the answer is said at the next
  pause.
- `tests/test_call.py` with `-n auto` three times, and the full suite once,
  plus the reproduction delay run against the fix.

## Out of scope

Other awaits in `_tools` (`worker_ready`, lookups) run inside a turn already
begun, so they do not misattribute a reply. Database connection pooling is out
of scope too.
