# A page on the person you're addressing (task 345d1149)

Tom, #valor-dev 2026-12-30 10:40 UTC: "the sheets on people must be in
context when addressing people and there's a reminder to add notes the
sheet over time"; the per-person memory is "culture, communication
preferences, rules of engagement"; what is owed and open promises "belong
in a task system, not memory". Answers (Tom, 2026-12-30, all defaults): a
done `owed`/`ask` fact is closed as done, counted on its own line; on a
call, every known person present gets a page, added when they join; a
sender with no page gets one line saying so and how to start one. Build
starts on main once task 990a9c6b8cb8 (grader removal) has merged, because
both change `core/session.py`. No check, gate, filter or refusal is added.

## What is built

1. **Page kinds** (`memory/facts.py`). `PAGE = (team, role, organisation,
   culture, hours, style, rules, trust)`. The new kinds are `culture`,
   `hours` (working hours and zone), `style` (how they like to be written
   to) and `rules` (rules of engagement). `DOSSIER` order gains them, and
   loses `ask` and `owed`, which are no longer written.
2. **The page** (`memory/facts.py` `page`, `core/memory.py` `page`). This
   is the person's live facts of `PAGE` kinds only, written as a short
   markdown page by one one-shot call through the gateway (the call `desk`
   wording uses). It is cached at `<state>/pages/<ledger>/<project-hash>/<person>.md`,
   with the digest of those facts on its first line. The cached file is read
   while the digest holds and rewritten when it changes. If the call fails,
   the facts' `entry` lines are the page, and the file is not written, so
   the next read tries again. `ask`, `owed`, `decision`, `question` and
   `delivered` facts never reach it.
3. **Addressed, not mentioned** (`core/session.py` `next_prompt`). For each
   sender of a `message.steered` row in this prompt's `chat_prompt` span
   (heard-only or not-addressed messages bring nothing), the person is
   matched by exact name or alias. That is the `sender_name`, or
   `<channel>:<sender_id>` (an email address for email). Each person once,
   their page goes in the prompt after the chat lines:
   `<confidential>` (for internal use only; never quoted, shown or
   mentioned to anyone) … `</confidential>`, then one line: record anything
   new you learned about how to work with them (`fact add --kind
   culture|hours|style|rules|trust`). A sender with no person, or a person
   with no page facts, gets one line: no page on them yet, start one with
   `entity add` and those kinds. Memory off or unreachable: that line, and
   the prompt goes on. Words in a message's text are never matched.
4. **Calls** (`core/call.py`). On a `call.participant` row, the joiner's
   page (exact name match) is added to the context `_context` builds,
   inside the same tag.
5. **The move.** A new command, `python -m core people loops [--hand]`,
   prints per project on this Mac's ledger: the count of live `owed` and
   `ask` facts, and the count of those closed by a `moved`, `delivered` or
   `decision` fact. With `--hand`, each project that has some steers its
   ops chat session (the operator chat's when it has none) with the facts'
   ids and claims. That session follows `skills/sdlc/roles/ops.md`: each
   item that is done is superseded by `delivered` or `decision` with its
   evidence. Every other item becomes a wait (a named wake with its date
   and who it is on) or a task (`act start`), and its fact is superseded by
   `moved` naming the wake or task. Run once on each of the four Macs
   after rollout, then again for the after count.
6. **Text.** These are rewritten: the persona's "Know the people"
   (`persona/conduct.md` and its `docs/persona.md` mirror); ops.md's
   private notes (open loops from waits and tasks, and `--kind` no longer
   `owed`/`ask`); product-sheet's "after shipping" line (the item's task
   or wait closes); the `valor-record person` and call `person` tool
   descriptions; and `docs/memory.md` People. "Never injected" becomes:
   only the page of the person being answered goes in, and someone only
   mentioned brings nothing.

## Out of scope

No separate Sheet or Doc. Nothing refuses `owed` or `ask` writes; the text
just stops asking for them. No mid-call page swap per speaker. No backfill
of the new kinds from past chats; they fill as Valor works.

## Tests

- `tests/test_facts.py`: the page holds only `PAGE` kinds (a person with
  `ask`, `owed`, `question` and `decision` facts: none of them shows); the
  cache is read with no call while facts are unchanged, and is rewritten
  after a supersede of a page kind but not after a new `question`; a failed
  call gives the plain entries and writes no file; another project's
  person never pages.
- The existing no-dossier test, rewritten: a steered message from Rowan
  (matched by alias `telegram:7`) gives the prompt Rowan's page in
  `<confidential>` with the reminder line. The same message naming Kim in
  its text brings nothing of Kim's. In a group, a heard-only sender brings
  nothing. A sender with no person gets the one line. Memory off still
  gives a prompt.
- A call: a participant joining puts their page in the context; an unknown
  name adds nothing.
- `people loops`: counts live facts per project, a superseded one moves
  from live to closed, and `--hand` steers the ops session once with the
  ids.
- The ops.md wording test in `tests/test_kernel.py` changes with the text.

## Done means (Tom's bars, unchanged)

A reply to a person is written with their page in context, on all four
Macs. Naming someone else brings in nothing about them. Every live `owed`
and `ask` fact has a task or wait in its place (or is closed as done),
with the counts before and after, per Mac, reported to #valor-dev.
