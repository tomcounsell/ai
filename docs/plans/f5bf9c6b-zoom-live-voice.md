# Zoom on the Live call voice, before a client call (task f5bf9c6b)

Tom, 2026-12-29 (call qoz-gbrp-mvq): "we need to test doing this on Zoom because we have a
client call tomorrow on Zoom". The Live voice (f2ed4737b, task f65b0b74) was proven live on Meet
only; its report listed Zoom as not verified.

## What is known (observed 2026-12-29 16:30 UTC)

- Tomorrow's one client call on Valor's calendar starts 2026-12-30 13:30 UTC. Its invite carries a
  Meet link, not Zoom; no Zoom link for it is in Valor's mail or Slack. The Zoom link may come on the
  day. The plan proves Zoom either way; the morning steps cover both.
- The project's spec puts its calls on Valor the Captain. The Captain's head is 27828b848 (main),
  which holds f2ed4737b.
- `tests/test_live_zoom.py` (the live Zoom test: Valor's Zoom account hosts, two guest devices speak
  Kokoro voices) was not touched by f2ed4737b, which rewrote `tests/test_live_meet.py` for the Live
  voice. It may no longer run against the shared helpers, and it reads rows (`call.heard`, a spoken
  result with `cut`) that may have changed.
- Zoom asks for an emailed code on a sign-in from a new device (mail of 2026-12-15); Valor reads his
  own mail with `gws`.

## What will be built and done

1. **Run the live Zoom test on the Captain**, with Live as the voice. Bring `tests/test_live_zoom.py`
   in line with what `tests/test_live_meet.py` now does for Live: the same helpers, the rows Live
   writes, and enough named questions (eight) to give a first-sound median and p90, printed.
   Same steps as today: join line, named question aloud, typed line answered in chat and a post
   asked for, a decision recorded (`settle`), a cut-in, two people at once, goodbye, and the leave
   once everyone has gone. The host profile is a Chrome profile on the Captain signed in to Valor's
   Zoom account (1Password m-valor "Zoom valor@yuda.me"), made once; the call runs on the Captain's
   own call profile, as the kernel runs it. A meeting Valor hosts, with Valor's own devices. No client
   is contacted.
2. **Fix what breaks**, each as a bug-fix commit with a test under `tests/test_zoom.py` or
   `tests/test_call.py` against the fake Zoom page: the fix in the code, never a guard. Run the
   live test again after the fixes.
3. **Merge, then roll out** to the Captain through its own update job (`update`); confirm its head
   equals the merge commit and that its call service restarted. The other three Macs take it through
   their nightly update.
4. **Morning steps** in `docs/bridges/zoom.md`: on the Captain, in order: head and service up; a
   one-minute test Zoom Valor hosts with one guest device (join line, one named question answered,
   leave); the call profile's Google sign-in still there (for a Meet link); which link the call has
   (Zoom or Meet) and that it reaches the Captain's call.
5. Update `docs/bridges/zoom.md`'s "measured" and "not verified" sections with this run.

## Out of scope

Separating two people talking at once on Zoom (one mixed stream; known since 2026-12-02); a paid
Zoom route; the slow link pickup in chat; the other three Macs' rollout timing; any change to the
voice model.

## Tests that show it works

- The live test on the Captain passes, with its printed delays (median, p90 over 8+ replies), chat
  both ways, the decision's `settle` row, the cut, the overlap result (who it was put under), and
  the leave reason "everyone else had left".
- Each fix has a fake-page test of the documented behaviour; the full suite passes in under 5 minutes.
- Beyond the obvious case: a Zoom-refused-as-bot join retried; the waiting room (the host's default
  on the free account); the Live session reconnecting mid-call keeps the Zoom page's audio; a typed
  line while Valor is speaking.

## Stakes

A failure is Valor silent, deaf or answering the wrong person on tomorrow's client call; every
change is reversible by a revert and a Captain update.
