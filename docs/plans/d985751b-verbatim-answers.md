# Answers are the words read and the words given, verbatim

## Request and grant

Tom, Slack DM thread 1798619625.579599, 2026-12-30, 08:44, 08:45 and 08:47 UTC (quoted in task d985751b59c7). 08:47: "What is sent back as an answer is Instead, the exact words in and out of the human that decided at the time. And only what a human read and said can be entered in the decision log. So, when a situation happens like this, the gap is identified and it does not count as an approval, and so a new question needs to be raised or a new item will be sent to someone is desk".

Incident: Tom's Desk card on the first client slice's read grants, Approve tapped 2026-12-29; recorded "Approved: <the recommendation>"; the session started task c1e44ed9e87d as "Build the grader first slice, as proposed and now granted", a build the card never named.

**Governance.** Item 1 and 2 change what is recorded and passed on (a fix, no check). Two parts are new instances, each granted by the 08:47 message above, term **permanent** (they protect every person who decides on a desk or in a chat, clients and outsiders included), serving the constraint **Bounded authority, metered spending** (docs/mission.md), incident as above, seeded in `core/guards.py`:
- `answer.verbatim`: a person's answer to a task, or a `decision` fact, is taken only from the record of what they read and gave; a session's own wording for it is refused.
- `answer.reach`: work started or steered from an answer goes no further than its words; a gap is not an approval and is asked again.

## Build

1. **One record of an answer** (`core/ledger.py`): `said(shown, gave, by, at, via, link)` and `heard(said) -> str`, rendered as `Shown to <by> (<via>, <at>):` + the shown words verbatim, `<by> gave:` + the words or choice verbatim, then one line: "Only these words are decided; anything more is not approved: ask again." Every path below builds it and nothing else; `question.answered` and `desk.answered` carry the `said` dict, their `text` is `heard`.
2. **Desk, Slack tap** (`core/desk_answer.py`, `bridges/slack/cards.py`): the card's words come from one function `cards.text(item)` that `blocks` renders, and the bridge passes them as `shown`. `gave` is the button's label ("Approve", "No") or the typed words. The card's line reads "You answered: Approve". The Items row write is unchanged; dedup between this path and the Sheet's keeps today's identity (`desk.answer_words`), used only as a key, never delivered.
3. **Desk Sheet and canvas, anyone's desk** (`core/desk.py` `answer`, `deliver`, `_close`, `pass_on`): `shown` = `desk.shown(row)` (Question, Context, "Valor recommends: " Proposed, Options, as the canvas shows them), `gave` = the Answer, Note and Hand to cells as written, `by` the desk's person, `at` Answered at. `deliver` sends `heard` (no more `On "...", Tom decided: Approved: ...`); a held question's decision fact claim is `heard`.
4. **Chat reply and reaction** (`tools/valor_record.py`, `tools/chat_tasks.py`): `act answer TASK --from RECORD [--asked-post TS]`. The kernel takes the reply or reaction from its message record (words or emoji, sender, sent time) and the shown words from Valor's sent post it is on (its `reply_to`, else `--asked-post`) out of the send's ledger row. `--text` stays for `--by valor` only. A missing record or post is a refusal naming it. `act steer` to a waiting task likewise needs `--from` when not `--by valor`.
5. **Calls** (`core/call.py`): a decision's pair is Valor's transcript line(s) before the decider's line, and that line, verbatim from `self.lines` (marked "as transcribed"). `_decisions` writes that pair as the fact, not the read-back; `_settle` gives the pair per question, and `TaskAnswer` takes it from the call's record for `--via "* call"`. Summary-only decisions (Gemini's list with no recorded line) go in the report as "not recorded: ask again if it matters".
6. **Decision facts by a session** (`tools/valor_record.py`, `core/memory.py`): `fact add --kind decision --about NAME --from RECORD [--asked-post TS]`; the claim is `heard`, no CLAIM text.
7. **The rule in words, once each:** `persona/conduct.md` "Reading the answer" (the sentence "An answer that picks one of the options ... build all of it" is replaced: an answer covers what its words state; the rest of an approach is covered only where they state it; work needing more is named as a gap, not approved, and asked again plainly to that person or put on their desk); `skills/sdlc/converse.md` (act answer/steer/start from an answer: `--from`; a start's instruction quotes the pair verbatim and names no more; reactions, calls, desk reports as pairs); `skills/valor/skills/toms-desk/SKILL.md` "Reading his answer" and "Their answer" (the report format, the gap rule, one decision per card so one tap answers one thing).

## Out of scope

The grader's removal (in flight elsewhere). Rewriting answers or facts already recorded. Any open Desk item. A semantic checker of whether work exceeds words (the session judges; item 7). The card's 600-character cut (shown records what the card showed).

## Tests (documented behaviour)

- `heard`/`said`: both texts verbatim, multi-line kept, who and when present.
- Slack tap Approve, No, words: `desk.answered.said` holds the card's text and the button label; the task's `question.answered` text is that pair; the same tap read back from the Sheet is not delivered twice; changed card still raises `Changed`.
- Sheet answer on Tom's and on a person's desk: Approve, an option, Other with Note, Not yet, Hand to; the held question's decision fact claim is the pair; a client board's report is the pair.
- The incident card replayed: the delivered text contains the card's words and "Approve" and no "Approved: ".
- `act answer --from` on a thread reply and on a 👍: pair from records; `--text` with `--by tom` refused; unknown record refused; `--by valor --text` still works.
- Call: a "Decided: #n" decision's fact is Valor's line and line n verbatim, not the read-back; `settle` answers carry the pair.
- `fact add --kind decision` with `--from` writes the pair; with a claim and no `--from` refused; other kinds unchanged.
- Guards: both seeded once, permanent, no expiry. Persona/skill text: the replaced sentence is gone, the new rule present (existing persona render tests).

## Rollout

Kernel merge; each of the four Macs takes it by its update job. Confirm the tip on each and the two guard rows on the main Mac.

Stakes: every answer by every path and the decision log change shape, and two permanent guards land; a revert undoes it, with no stored data rewritten.
