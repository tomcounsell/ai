# Reactions on time-sensitive messages (bug fix, task bbebc4fb)

A bug fix, so a commit with tests; this file goes when the fix lands.

## The case (observed, 2026-12-15, #valor-dev, a practice Zoom call)

Five messages from Tom, their picks and the classifier's probabilities (judgement rows on task 8218ec044080):

| Message | Handling | Done |
|---|---|---|
| link + "Join here" | 🙈 oops (0.48; the Gemini leg picked 🫡) | ✅ |
| "I can't join. You have to join mine." | 👌 | 🧐 lookup (0.34) |
| "Get ready and I'll send you another link" | 👌 | 🧐 lookup |
| "Join" + link | 🙈 oops (0.24) | 🙈 oops |
| "What's taking so long?" | ⏳ working (0.18) | 🙈 oops (0.58) |

## Causes, from the inputs and the instruction

1. **The thread is read as the message.** `reactions.inputs` gives `thread` as the whole Slack thread's text, one line each, with no author. Here its last line was Valor's own "Sorry this is later than morning, my reminder didn't fire": an owned-up slip, which the classifier reacted to (🙈) instead of to "Join here". The bridges know who wrote each line and drop it.
2. **Joining a call is no activity.** Both turns that joined requested `meet.join` (effects `zoom-join.json`, `zoom-join2.json`, done), but `EFFECTS` has no `meet.join`, so `did` was empty. The done had nothing to say "call joined" with.
3. **An incidental lookup is taken as the outcome.** The rule "an activity emoji fits only when `did` names it" lets 🧐 on a message that asked for no lookup, because the turn that read it also looked something up.
4. **The instruction has no rule for a request to act now or a complaint.** "Pick for its mood. Make it fun and fitting." "What's taking so long?" got ⏳ (reads as sarcasm), then 🙈.

## The fix

1. **Authors in the thread.** The Slack bridge (`bridges/slack/inbound.py` `thread`) and the Telegram one (`bridges/telegram/inbound.py` `thread`) mark each thread entry Valor wrote (`"valor": true`, from `m["user"] == wire.user_id` and `found.out`). `reactions.inputs` writes those lines `Valor: ...` and others `them: ...`; `_MESSAGE["thread"]` says so. Old rows without the flag read as before.
2. **A `call` activity.** `PALETTE["call"]` 📞 (`telephone_receiver`, "joining a call, {_DID}"), `EFFECTS["meet.join"] = "call"`, `"call"` in `ORDER`. On Telegram it goes as a Premium custom emoji like the others off the standard list (the comment's list updated).
3. **Both questions' text** (`core/judgement_tasks.py` HANDLING, COMPLETED), in a sentence each:
   - React to `message` itself; `thread` is context, and a line marked `Valor:` is his own, never the mood to react to.
   - A request to act now (a link to join, "join", "get ready", "do it now"): on it 🫡 or the activity it asks for (📞) while handling; when done, the activity `did` names or ✅.
   - A complaint, impatience or criticism: no playful, joking, doubtful or waiting emoji; 🫡 when it asks for action, else 👌.
   - Done: an activity emoji fits only when `did` names it and the message asked for that work.
4. **The 🙈 choice text** narrows to "a light slip the sender owns up to in this message".

No new check, gate or guard: the picks stay the classifier's, from the same palette.

## Tests

- `tests/test_reactions.py`: `meet.join` → `call` in `effect_did`, and a collected turn whose effect was `meet.join` owes a done with `did=["call"]`; `inputs` renders `Valor:`/`them:` lines from flagged entries and plain lines from old ones; the palette test covers 📞 on both platforms.
- Bridge tests (existing Slack/Telegram inbound tests): Valor's own thread entry carries `valor: true`, another's `false`.
- `tests/test_live_reactions.py` (`VALOR_LIVE=1`, like `test_live_addressed_rule.py`): the five messages replayed, made-up links, the thread as it was (Valor's apology last, marked), through HANDLING and COMPLETED with the `did`/`replied` each turn had (with `call` where `meet.join` ran). Asserted:
  - the two join links and "I can't join…": handling in {🫡, 📞, ⏳}; done in {📞, ✅, 🫡};
  - "Get ready…": handling and done in {🫡, 👌, 👍, ✅};
  - "What's taking so long?": handling in {🫡, 👌, 📞}; done in {📞, ✅, 🫡, 👌};
  - none of the five ever 🙈, 🧐, 😁, 🤣, 🤨, 🗿, 🥱, 😇, 🤔 or 🤷.
  Run three times in the build; each run's picks in the delivery.
- Full suite under 5 minutes.

## Out of scope

- The ~4-minute pickup of the second link (message 15:54, turn 15:58 Bangkok): a separate cause, named in the delivery.
- Palette changes beyond 📞 and 🙈's text; calibration records (both tasks are `calibrated=None`).

## Rollout

Merge; each Mac's own update job (`launchctl kickstart gui/$(id -u)/com.valor.routine.update`, over ssh for the other three), each head confirmed. Report in two plain lines for thread 1797232698.767079.
