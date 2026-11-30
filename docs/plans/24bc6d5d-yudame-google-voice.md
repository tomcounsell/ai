# Yudame in the Google voice (defect, task 24bc6d5d)

Tom, #valor-product, 2026-11-30 02:12 UTC: "Yudame was wrong. it should sound
like the spanish ayudame just without the first a". Target: YOO-dah-meh, three
syllables, stress on the first, final e as in "meh". Engels is not touched.

## What is wrong (observed 2026-11-30, this Mac)

`gemini-3.8-flash-tts`, Alnilam, "This is Valor from Yudame." rendered twice;
a Gemini listener transcribed both as "Udemy", /ˈjuːdəmi/: the middle vowel
reduced and the final e said "ee". Alone ("Yudame.") it was heard as
/juˈdɑːmɛ/, stress on the second syllable. Either way not YOO-dah-meh.
The Kokoro lexicon in `tts.py` does not reach the Google engine, and
`core/call.py` `Gemini.speak` sends the text as written.

What the engine allows (tried 2026-11-30):
- `systemInstruction`: refused, 400 "Developer instruction is not enabled for
  this model".
- A pronunciation note in the text: read aloud (a 2 s line became 12 s).
- So the one mechanism is **a respelling of the text sent to the Google voice
  only**. Every written copy (chat, transcript, `t.reply.text`, captions,
  manifest, the record) keeps "Yudame".

## Build

1. **Choose the respelling.** Render Alnilam candidates in the test sentence
   ("Yoo-dah-meh", "Yoodahmeh", "Yoo-dah-meh" with "Yudame Tools"…, "Yúdame",
   others as found) and a reference "yúdame" from macOS `say -v Paulina` and
   `-v Mónica`. Judge each by an A/B listen against the reference (Gemini as
   listener, asked to compare, not to transcribe, since it maps any of these to
   "Udemy"; Parakeet as a second ear) over at least two renders each. Pick
   the one closest on stress, three syllables and final "eh". Record what each
   produced in the delivery.
2. **yudame/skills, `skills/present/tts.py`** (PR from Valor's account, merged
   by Valor as with #12): `Gemini.wav` sends `respell(text)`, one table of
   whole-word, case-insensitive replacements (`yudame` → the chosen spelling;
   a possessive and "Yudame Tools/Research" match as a word). Kokoro keeps
   its lexicon; `say` is unchanged.
3. **ai, `core/call.py`**: `Gemini.speak` sends the same respelling, defined
   once in `core/call.py`, so the acks and every sentence go through it and
   `t.reply.text`, the transcript and `meet.say` records keep "Yudame".
4. **Sample**: the chosen voice says "This is Valor from Yudame. Yudame Tools
   and Yudame Research are ours." as mp3, through the merged `tts.py`, left
   at `~/Desktop/Valor/yudame-voice/yudame-sample.mp3` and copied to
   `.valor/`; its sha256 in the delivery.
5. **Roll out**: the kernel merges ai; confirm on each of the four Macs over
   ssh that its live checkout has the commit (a call's process starts per
   call, so the next call uses it). Update the yudame plugin on each Mac
   (`claude plugin marketplace update yudame`, then the plugin update) and
   confirm its cached `tts.py` has the respelling.

## Out of scope

Engels; "yuda.me" (Tom named only Yudame); the Kokoro lexicon; the voice and
model; any new check or guard.

## Tests

- yudame/skills `tests/check_tts_engine.py`: the Gemini request body carries
  the respelling for "Yudame", "yudame", "YUDAME", "Yudame's", "Yudame Tools",
  "Yudame Research"; a word containing it is not changed
  (e.g. "Yudamesque" stays); text without it is sent unchanged; Kokoro and
  the manifest/captions keep "Yudame".
- ai `tests/test_call.py`: `Gemini.speak` with a fake client sends the
  respelling as `contents`, while the turn's reply text and the recorded
  transcript keep "Yudame".
- Full ai suite and the plugin's checks; live render of the sample.

Not verifiable by machine: whether it sounds right. Tom's ear on the sample
settles it.

Loops: 0 critique, 0 review (a defect: fix and test, reversible).
