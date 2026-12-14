# Plan: Tom's rule on audio channels (task 57ea54cb)

Tom, #valor-product, 2026-12-14 06:01 UTC: "the channels for audio are Google
meet and if we need to support phones, we can build a real number integration
with something like Twilio".

## What will be built

1. **The rule, once,** as one bullet in `persona/conduct.md` "In a call",
   dated (Tom, 2026-12-14). That section is rendered into every turn and into
   a live call's instruction (`core/persona.py`, `persona.section`), so any
   session asked about calls or phones answers from it. Content: live audio
   is Google Meet (and Zoom links Valor is invited to, as today); WhatsApp,
   iMessage, Telegram and Slack carry voice notes, not calls; an incoming
   WhatsApp or other call is not answered; if phone calls are ever needed,
   the way is a real number through a telephony provider such as Twilio,
   built as its own item, never the unofficial WhatsApp call add-ons.
2. **Pointers, no second copy:** `docs/bridges/whatsapp.md` (a line under
   Status: calls are not carried or answered; see the persona rule) and
   `docs/bridges/meet.md` (one line naming the rule's home).
3. **A test of the documented text** in `tests/test_kernel.py`, beside the
   existing conduct-text assertions: the rule's key phrases are in the
   rendered "In a call" section (`persona.section`), and whatsapp.md points
   to it.

The WhatsApp bridge already ignores incoming calls (no call handling in
`bridges/whatsapp/`), so no code changes.

## Out of scope

Any telephony build; declining calls in the bridge; any new check or gate.

## Tests

- Rule phrases present in `persona/conduct.md` and in `persona.section("In a call")`.
- whatsapp.md and meet.md name where the rule lives; neither restates it.
- Full suite stays green (`pytest -q`).
