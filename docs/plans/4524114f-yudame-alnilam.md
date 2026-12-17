# Yudame said as "Udemy" in Alnilam: respell as "Yoodah May"

**Defect (observed 2026-12-17, cuttlefish's Alnilam respelling round).** Gemini's
Alnilam voice says "Yoo-dah-may" as "Udemy" in 4 of 9 mentions. "Yoodah May"
was measured over 6 takes (18 mentions) with no "mee" and no "my", and it is live on
yudame/cuttlefish 5ed69614. Two places send the bad spelling: Valor's calls
(`core/call.py` `SAYS`, here) and voice notes and decks (yudame/skills
`plugins/yudame/skills/present/tts.py` `GEMINI_SAYS`). Both already respell only the
text sent to the voice.

**Built (Tom, 2026-12-17: both, the present skill by PR from valorengels).**
1. Here: `core/call.py` changes `SAYS = {"yudame": "Yoodah May"}` and the comment's
   date. In `tests/test_call.py` the parametrized rows near line 1784 change to
   "Yoodah May". The existing test already asserts that only the sent text changes.
2. yudame/skills: a branch from `main`, `GEMINI_SAYS = {"yudame": "Yoodah May"}`,
   and the three rows in `tests/check_tts_engine.py:182-184`. Add one assertion that a
   Gemini render's returned JSON text and scenes `manifest.json` still say "Yudame",
   with the HTTP call stubbed. Open a PR as valorengels; the render evidence below goes
   in its body. The PR link goes in the delivery. It is never copied here.

**Out of scope.** The Kokoro LEXICON phonemes, any other name, any other kernel or skill
change, and sending any voice note.

**Verification.**
- `uv run pytest tests/test_call.py -q`, then the full suite (`-n auto`), and
  yudame/skills' `tests/check_tts_engine.py`.
- Renders: phones2.py anchors on "Staff ... Podcast", so the line is "This is Valor
  from Yudame Staff Podcast." It is rendered 3 times through each path:
  `Gemini.speak` (call voice and model from settings, the production key from
  `python -m core google-key`), and `tts.py --voice Alnilam` from the PR branch. Each
  take is run through `phones2.py` (wav2vec2 phones, whisper word timestamps), and the
  last vowel is reported per take. A pass is eɪ; e/ɛ is "meh" and is reported as close,
  not as a pass; i/iː/aɪ is a fail. The whisper transcript is not the measure. Audio and
  results stay in `~/Desktop/Valor/projects/valor/yudame-alnilam/`.

**If renders fail.** If any take comes back i/iː/aɪ, the result is reported as is and
the spelling is not swapped on my own say-so: "Yoodah May" is the measured best.

**Stakes.** Valor's own company name is heard as a competitor's on every call, voice note
and narrated deck; both changes are one-value reverts.
