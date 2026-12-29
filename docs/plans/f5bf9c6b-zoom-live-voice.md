# Zoom on the Live call voice, before a client call (task f5bf9c6b)

Tom, 2026-12-29 (call qoz-gbrp-mvq): "we need to test doing this on Zoom because we have a
client call tomorrow on Zoom". The Live voice (f2ed4737b, task f65b0b74) was proven live on Meet
only; its report listed Zoom as not verified.

## What is known (observed 2026-12-29 16:30 UTC)

- Tomorrow's one client call on Valor's calendar starts 2026-12-30 13:30 UTC. Its invite carries a
  Meet link (`hangoutLink`), no Zoom link; none is in Valor's mail or Slack. The project's spec puts
  its calls on Valor the Captain, whose head is 27828b848 (main, holds f2ed4737b).
- `routines/invites/runner.py` `_link` returns the `hangoutLink` whenever there is one, so a Zoom
  link added to that event's location or description is never joined: the chat is woken with the
  Meet link, once per uid and start (`calendar.woke`, `WAKE` 12 min before start), and an edit
  after the wake is never picked up. A bug.
- `tests/test_live_zoom.py` was not touched by f2ed4737b, which rewrote `tests/test_live_meet.py` for
  Live (and 66ffe3e79 added its cut checks). The Zoom test asserts only that some reply was cut.
- Zoom asks for an emailed code on a sign-in from a new device; Valor reads his own mail with `gws`.

## What will be built and done

1. **Bug fix, invites:** `_link` takes a Zoom meeting link in the event's location, description or
   conference data over the `hangoutLink` Google adds to every event; Meet stays the link when no
   Zoom link is there. Tests in `tests/test_invites.py`: Zoom in the description beats the
   `hangoutLink`; Zoom in the location; Meet alone unchanged.
2. **The live Zoom test on the Captain**, with Live as the voice, brought in line with the Meet live
   test: its helpers and the rows Live writes; eight named questions for a first-sound median and
   p90, printed; the deliberate cut-in cut and the talked-over words not (the same `over_at` check),
   those words reaching Live (`call.heard`), and who the overlap was put under, asserted or printed.
   Same steps otherwise: join line, typed line both ways, a decision `settle`d, goodbye, the leave.
   The host is a Chrome profile on the Captain signed in to Valor's Zoom account (1Password m-valor
   "Zoom valor@yuda.me"); the call runs on the Captain's own call profile, as the kernel runs it.
3. **A second device:** reading chosen and named in the delivery: the guests are Chrome profiles
   speaking Kokoro voices (the existing test's devices). In addition, one short run from the Cowboy
   as a real second Mac: a Zoom meeting Valor hosts, its link posted to the Captain's call chat as
   the morning fallback would be, a guest on the Cowboy asking one named question, then leaving; the
   join, the answer heard on the Cowboy and the leave recorded. No client is contacted.
4. **Fix what breaks**, each a bug-fix commit with a fake-page test in `tests/test_zoom.py` or
   `tests/test_call.py`; the fix in the code, never a guard. The live test runs again after.
5. **Merge, then roll out** to the Captain through its own update job; confirm its head equals the
   merge commit and the call service restarted. The other Macs take it on their nightly update.
6. **Morning steps** in `docs/bridges/zoom.md`, on the Captain, in order, each with its command:
   head and service; the event's link as `_link` reads it (`gws calendar events get` through
   `_link`) and its wake at 13:18 UTC; a one-minute test Zoom (join line, one named question, leave);
   the call profile's Google sign-in. If the link is still Meet at wake, or Zoom arrives after the
   wake (chat or mail): post the Zoom link in the project's call chat, which joins it (`meet.join`),
   and leave the empty Meet. "Measured" and "not verified" updated with this run.

## Out of scope

Separating two people at once on Zoom (one mixed stream, known since 2026-12-02); a paid Zoom
route; the slow link pickup in chat; the other Macs' timing; the voice model.

## Tests that show it works

The three invite tests; each fix's fake-page test; the live run's printed delays, chat, `settle`,
cut and overlap; the Cowboy run's join, answer and leave; the full suite under 5 minutes. Beyond the
obvious: a bot-refused join retried; the waiting room; a Live reconnect mid-call; a typed line while
Valor speaks.

## Stakes

A failure is Valor silent, deaf, in the wrong room or answering the wrong person on tomorrow's
client call; every change is reversible by a revert and a Captain update. One review round.
