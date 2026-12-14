# Plan: Tom's rule on audio channels (task 57ea54cb)

Tom, #valor-product, 2026-12-14 06:01 UTC: "the channels for audio are Google
meet and if we need to support phones, we can build a real number integration
with something like Twilio".

## What will be built

1. **The rule, once,** as one bullet in `persona/conduct.md` "In a call".
   That section is rendered into every chat turn and is the live call's
   standing instruction (`core/call.py` `call.system`, via
   `persona.section`), so chat and call sessions read one copy. Draft, about
   55 words:

   > **Audio is Meet** (Tom, 2026-12-14): live calls are Google Meet, and
   > Zoom links you are invited to. WhatsApp, iMessage, Telegram and Slack
   > carry voice notes, not calls; an incoming call there is not answered.
   > Phones, if ever needed, mean a real number through a provider such as
   > Twilio, built as its own item, never an unofficial WhatsApp call add-on.

2. **Room for it under the call instruction's cap.** `call.system` must stay
   under 2000 words (`tests/test_call.py`, the product-decision test; 1999 at
   4666cf608). The cap is not raised. The builder tightens existing "In a
   call" prose by at least the bullet's length, cutting only repetition
   (e.g. "Lead a 1:1" restating "as the project's ops lead", which the first
   bullet already says), never a rule, and never a phrase any test asserts
   (grep `tests/` for each phrase before cutting it). If the cut cannot be
   made without losing a rule, the bullet shrinks toward the "Not in a call"
   style rather than the cap moving.
3. **Pointers, no second copy:** one line each in `docs/bridges/whatsapp.md`
   (under Status: calls are not carried or answered), `docs/bridges/meet.md`
   and `docs/bridges/zoom.md`, each naming `persona/conduct.md` "In a call"
   as where the rule lives, without restating it.
4. **Tests** in `tests/test_call.py` beside the cap test:
   - the rule's key phrases ("Tom, 2026-12-14", "Google Meet", "voice notes,
     not calls", "not answered", "Twilio", "own item") are in
     `persona.section(settings.persona_dir, "In a call")` and in
     `call.system(...)`, so both chat and call carry it;
   - each of whatsapp.md, meet.md and zoom.md contains `persona/conduct.md`
     and does not contain "Twilio" (a pointer, not a copy);
   - the existing `< 2000` word assertion passes unchanged.

No code change: the WhatsApp bridge has no call handling, so incoming calls
already go unanswered. No new check or gate.

## Merge and rollout

After merge, each of the four Macs updates to main (the `update` skill);
the persona is read at every turn and call start, so no restart beyond
what update does. The report names which Macs are on the merged commit.

## Out of scope

Any telephony build; declining calls in the bridge; raising the word cap.

## Tests run

The new tests, `tests/test_call.py` and `tests/test_kernel.py` in full, then
the full suite (`pytest -q`).
