# Persona by kind of turn: call rules to calls, chat rules to chats

Task bd6f7c51. Tom, #valor-dev 1798041512.183639, 2026-12-28 ("2 and 3 are
approved"), item 2 of the guide review (task 8c7e67d09f7e).

## Problem

`persona.render` puts all of `voice.md` and `conduct.md` in every turn.
Task turns, fresh sessions (critique, review, docs, advice) and a call's
worker carry sections written for rooms they are not in: "In a call"
(1,029 words), "In a team chat" (188), "Writing in a team chat or a DM"
(360). Every turn's persona today: 6,113 words.

Premise corrected: the 2,000-word cap is not on `conduct.md`, which has
3,943 words and no cap. It is on the live call's instruction
(`tests/test_call.py:4161`, `call.system`: INSTRUCTIONS + "In a call" +
"How product decisions are made", 1,998 words). This change leaves that
instruction's words as they are, so the cap still bites as before and the
change frees no room under it. The report says so.

## Build

One mechanism, extended: `core/persona.py`.

- `render(directory, turn="task")`, `turn` one of `task`, `chat`, `call`.
  A table `ONLY = {"In a call": "call", "In a team chat": "chat",
  "Writing in a team chat or a DM": "chat"}` names the sections that
  belong to one kind of turn. `render` drops each listed section whose
  kind is not `turn`, cutting at the same bounds `section` reads
  (factor the start/end search into one helper both use). No text is
  copied; `section` still returns any section whole.
- `tasks.dispatch` picks the kind: a chat session's working turn
  (`b.chat and not fresh`) → `chat`; a call's worker (`fresh == "call"`)
  → `call`; everything else (task turns, critique, review, docs,
  advice) → `task`. `persona_sha256`/`persona_bytes` record the rendered
  text the turn got, as now.
- The live call's mind (`call.system`) keeps reading its sections by name,
  unchanged. Subagents keep `persona.worker`, unchanged.
- "Live audio is Google Meet" (Tom, 2026-12-14) was put in "In a call"
  so that every turn and the call read it; chat sessions are where a call
  is asked for. It moves out of "In a call" into its own `### Live audio`
  section in `conduct.md`, rendered into every turn, and `call.system`
  reads it by name next to "In a call", so the mind still hears it. The
  instruction stays under 2,000 words: the builder trims words the move
  adds (the heading) from INSTRUCTIONS' own prose, without touching
  phrases `core/call.py` or tests quote. The bridge docs' pointer
  (`docs/bridges/{meet,zoom,whatsapp}.md`) names the new section.
- `skills/sdlc/converse.md:243` "(**In a call**)" names a section the chat
  session no longer has: reword to plain "as the project's manager".
- Docs: `persona/README.md`, `docs/persona.md` ("What the kernel
  renders", "Subagents", "In a call"), `core/persona.py` and
  `tasks.dispatch` docstrings, ONTOLOGIES.md's persona/top-agent entries
  if they say every turn gets the whole persona.

## What each kind of turn gets (expected, words of persona)

| Turn | Before | After |
|---|---|---|
| Task, critique, review, docs, advice | 6,113 | ~4,540 (no call, no chat sections) |
| Chat session | 6,113 | ~5,090 (chat sections, no call) |
| Call's worker | 6,113 | ~5,570 (call section, no chat) |
| Call's mind (instruction) | 1,998 | ≤1,999 (unchanged content) |
| Subagent (worker's cut) | 822 + head | unchanged |

The builder measures the real numbers after the change and the report uses them.

## Out of scope

The call instruction's word cap and its content; item 3 (web agent);
`delivery.md` and `voice.md`'s one-line pointers to the chat section
(they name a rule; they are not the rule); any new check or gate.

## Tests (documented behaviour)

1. `render(task)` has none of the three `ONLY` headings nor their text;
   has every other `###` section of voice and conduct, "Live audio" included.
2. `render(chat)` holds both chat sections (equal to `section(...)`) and
   not "In a call"; `render(call)` holds "In a call" and neither chat
   section. Each kind's text minus its own sections equals `render(task)`
   (no drift, no second copy).
3. `dispatch`: a task's turn text has no call or chat section; a chat
   session's working turn has the chat sections and no call section; a
   call worker's (`fresh="call"`) has "In a call" and no chat section; a
   critique (`fresh`) turn has neither. The subagent cut is unchanged.
4. `call.system` still carries "In a call", "Live audio" and the process
   section, under 2,000 words (existing test, updated for the move).
5. Existing tests that read chat or call text out of `render()` with no
   kind (`tests/test_kernel.py`, `tests/test_own_posts.py`,
   `tests/test_call.py:1728-1732`) pass the kind they mean.

Full suite under 5 minutes. Then merge; roll out through each Mac's update
job (`core update --wait` in each kernel job's launchctl environment, the
Cowboy via ssh localhost) and confirm each Mac's head is the merged commit.
