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
   wording uses), with a 20 s timeout. It is cached at
   `<state>/pages/<ledger>/<project-hash>/<entity key>.md`, with the digest
   of those facts on its first line. The cached file is read while the
   digest holds and rewritten when it changes. If the call fails or times
   out, the facts' `entry` lines are the page, and the file is not written,
   so the next read tries again. `ask`, `owed`, `decision`, `question` and
   `delivered` facts never reach it.
3. **Addressed, not mentioned** (`core/session.py` `next_prompt`). For each
   sender of a `message.steered` row in this prompt's `chat_prompt` span
   (heard-only or not-addressed messages bring nothing), the person is
   matched by exact alias, `<channel>:<sender_id>` first (an email address
   for email), then `sender_name`. Each person once, their page goes in the
   prompt after the chat lines: `<confidential>` (for internal use only;
   never quoted, shown or mentioned to anyone) … `</confidential>`, then one
   line: record anything new you learned about how to work with them
   (`fact add --kind culture|hours|style|rules|trust`). A sender with no
   match gets one line instead: no page on them yet; look them up
   (`valor-record person`), and if they are there, `entity alias` them
   `<channel>:<sender_id>`; only if not, `entity add` with that alias.
   Memory off or unreachable: that line, and the prompt goes on. Words in a
   message's text are never matched.
4. **Calls** (`core/call.py`). On a `call.participant` row, the joiner's
   page (exact name or alias) is written in a background task, never
   awaited in the participant loop, and kept on the call. `_context` adds
   each page present inside the same tag, and `_show` sends it once it
   changes.
5. **The move.** A new command, `python -m core people loops [--hand]`,
   reads only facts whose `ledger` is this Mac's (`ledger_name`), so the
   shared store's other Macs' facts are neither counted nor handed. It
   prints per project the count of live `owed` and `ask` facts, and the
   count of those closed by a `moved`, `delivered` or `decision` fact. With
   `--hand`, each project that has some steers one session: the open chat
   session of the spec's first listed chat whose role is ops
   (`intake.role`), else the operator chat's. The steer lists the facts
   still live (so a re-run after a partial one hands only what is left)
   and the project's senders of the last 30 days that match no person, by
   `<channel>:<sender_id>` and name. That session follows
   `skills/sdlc/roles/ops.md`. It aliases each sender to the person they
   are, if one exists. Each item that is done is superseded by `delivered`
   or `decision` with its evidence. Every other item becomes a wait (a
   named wake with its date and who it is on) or a task (`act start`), and
   its fact is superseded by `moved` naming the wake or task. Run with
   `--hand` once on each of the four Macs after rollout, then plain for
   the after count.
6. **Text.** These are rewritten: the persona's "Know the people"
   (`persona/conduct.md` and its `docs/persona.md` mirror: record culture,
   hours, style, rules and trust; alias a sender's `<channel>:<sender_id>`
   to the person they are; what is owed or asked is a task or wait); ops.md's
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
  cache file is named by entity key and read with no call while facts are
  unchanged, and is rewritten after a supersede of a page kind but not
  after a new `question`; a failed or timed-out call gives the plain
  entries and writes no file; another project's person never pages.
- The existing no-dossier test, rewritten: a steered message from Rowan
  whose display name is "Ro" (matched only by alias `telegram:7`) gives
  the prompt Rowan's page in `<confidential>` with the reminder line. The same message naming Kim in
  its text brings nothing of Kim's. In a group, a heard-only sender brings
  nothing. A sender with no person gets the one line, naming the lookup
  and `entity alias` step before `entity add`. Memory off still
  gives a prompt.
- A call: a participant joining puts their page in the context; an unknown
  name adds nothing; a page call that hangs does not hold the participant
  loop (the leave-when-alone check still fires).
- `people loops`: two ledgers in the store, and the counts and hand-off
  cover only this Mac's; a superseded fact moves from live to closed;
  `--hand` steers the first listed ops chat's session (the operator chat's
  when it has none) with the live ids and the unmatched senders; a second
  `--hand` after one fact is closed hands only the rest.
- The ops.md wording test in `tests/test_kernel.py` changes with the text.

## Done means (Tom's bars, unchanged)

A reply to a person is written with their page in context, on all four
Macs. Naming someone else brings in nothing about them. Every live `owed`
and `ask` fact has a task or wait in its place (or is closed as done),
with the counts before and after, per Mac, reported to #valor-dev.
