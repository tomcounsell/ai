# A misheard "hey" ended a call (task bbb3d3b7)

**Case (observed).** Meet xfy-eevp-fgp, call 6e20beed4f17, the Cowboy,
2026-12-09 04:52 UTC. Record #204031-#204088: Tom joined, said one line,
transcribed "Hey, bye."; Valor said "Ok.", the mind wrote "Goodbye Tom." and
called `leave` with `why` "asked" (meet.log 04:52:49, turn b904493866fa); the
call ended "Valor was asked to leave". Nothing else had been said.

**Cause.** Leaving is decided by the call's mind alone: the `leave` tool
(`core/call.py` `TOOLS`) and its rule in `INSTRUCTIONS` ("Call `leave` only
when anyone in the call asks you to leave ... or everyone has wrapped up and
said goodbye"). Nothing in the rule or tool says a greeting, a word or two, or
"bye" with nothing yet discussed is no goodbye, or that a short line may be
Valor's name misheard; the model read "bye" as being sent off. The name is
misheard in the first place because the transcriber gets no hint of it:
`Gemini.hear` sets only `language_codes`, though the SDK's
`AudioTranscriptionConfig` takes `custom_vocabulary` (probed 2026-12-09: the
live transcriber `gemini-3.5-transcribe-live` opens with it accepted).

## What will be built

1. **The leave rule, reworded** (`INSTRUCTIONS` and the `leave` tool's
   description, one rule in both), by timing, not length: leave when someone
   plainly asks you to go ("Valor, you can drop off"), or says goodbye after
   the call has talked: then a short "Bye." or "Bye Valor." is a goodbye. A
   greeting, or a "bye" as someone arrives or before anything has been
   discussed, is no goodbye and may be your name misheard ("Hey, bye" for
   "Hey, Valor"): answer it as a greeting, or say you did not catch it.
   Wording only, no new branch in code.
2. **The name as a transcriber hint**: `Gemini.hear` passes
   `custom_vocabulary` with Valor's name (`settings` name already used for
   `named`) and "Yudame"; one line in the config.
3. **Docs**: one sentence in `docs/bridges/meet.md`'s goodbye paragraph
   (lines 268-272, "Valor, leave" from Tom / the mind's leave) says the same;
   the cut-off goodbye at 180-182 stays.

## Out of scope

No code gate on `leave` (a minimum call length, a confirm step): that would
be a new check. The `LEAVE` regex for "Valor, leave" from Tom, the
everyone-left and deaf leaves, and the misheard-name family `MISHEARD` stay
as they are ("bye" is a real word and does not join the name family).

## Tests

- `tests/test_live_call_voice.py` (live, `VALOR_LIVE=1`), replaying the case
  on the mind: one-to-one, Tom's first line "Hey, bye." after Valor's join
  line → no `leave` call, and a spoken reply that is not a goodbye. Same for
  a bare "Bye." as his first line. The rule's other side, so it is not
  made deaf to real goodbyes: after a short exchange, "Okay that's all for
  today, thanks, bye." → `leave` ("wrapped up"); a bare "Bye." and
  "Bye Valor." → `leave` ("wrapped up"), so short real goodbyes still end
  it; "Valor, you can drop off now." → `leave` ("asked"). Each run three
  times in the build to see it holds, not once.
- `tests/test_call.py` (offline): `Gemini.hear` builds the real
  `google.genai` `types.LiveConnectConfig` (only `live.connect` is stubbed),
  and its `input_audio_transcription.custom_vocabulary` holds the name, so a
  renamed or missing field fails the suite.
- `tests/test_live_ears.py` (live): "Hey, Valor" spoken by the call's own
  voice model and streamed to the transcriber with the hint comes back with
  "Valor" (or a `MISHEARD` form), so the hint is shown to be honoured, not
  just accepted. If the transcriber ignores it, say so in the delivery and
  keep the config line only if it does no harm.
- Full suite under 5 minutes; existing `leave` tests in `test_call.py` and
  `test_live_meet.py` unchanged and passing.

## Rollout

Merge, then `core update --wait` on the four Macs; report each Mac's head.
