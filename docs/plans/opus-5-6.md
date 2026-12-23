# Opus 5.6 on the frontier, chat and reviewer seats (task 690874b3)

Tom, #valor-dev, 2026-12-23: "Review the release notes on opus and sonnet
5.6 and decide which skills and tools should be updated." Review: task
b5d2641ecf97. Decided (Valor, on Tom's "decide"): its items 1, 2, 3 and 6,
in that order. Not now: Sonnet 5.6 for routines, the yudame-dev plugin
leftovers. No new check or gate; this plan adds no governance.

## 1. Settings (`core/settings.py`)

Checked 2026-12-23 against platform.claude.com/docs/en/about-claude/pricing
(input, 5m write, 1h write, cache read, output; reads are 0.05x input; no
long-context surcharge) and the models overview (1M window, 128K output):

- `PRICES["claude-opus-5-6"] = Price(4.00, 20.00, 5.00, 8.00, 0.20, date(2026, 12, 23))`
- `PRICES["claude-sonnet-5-6"] = Price(2.00, 10.00, 2.50, 4.00, 0.10, date(2026, 12, 23))`
- Item 6: `claude-sonnet-5-5` cache read 0.20 -> 0.10, checked 2026-12-23.
- `WINDOWS`: both 5.6 ids at 1_000_000 (same reminders and forced compaction as Opus 5.5).
- `MODEL_EFFORT`: add `"claude-opus-5-6": "medium"`; keep the 5.5 entry,
  since a task started before the switch keeps its frozen `Brief.model`.

## 2. Resume test on Opus 5.6, before any seat moves

5.6 rejects a resumed conversation whose earlier context changed ("bound
to a different conversation"). Our turns pass `--system-prompt-snapshot
off` and re-render `--append-system-prompt` on every `--resume`
(`harnesses/claude_code.py:214-234`). Two real runs, argv built by
`claude_code.workspace_turn` with `model="claude-opus-5-6"`, through the
turn's metered gateway, in a throwaway clone:

- **Chat-shaped, same model:** turn 1 `--session-id`, turn 2 `--resume`
  with the same frozen Brief and a new prompt, turn 3 whose Brief differs
  by a line (news, a re-rendered date; Claude Code's own prompt re-renders
  too), then a `/compact` turn (as `core/session.py` sends it) and a turn
  resumed after it, since compaction rewrites earlier context.
- **Chat-shaped, across models:** `tasks.turn_model` (`core/tasks.py:334`)
  runs every chat turn on the `chat` seat whatever its Brief says, so after
  the move each live chat session on all four Macs resumes a transcript
  begun on 5.5 with `--model claude-opus-5-6`. Turn 1 on `claude-opus-5-5`,
  turn 2 `--resume` on `claude-opus-5-6`. And the reverse (begun on 5.6,
  resumed on 5.5), which is what a rollback does.
- **Multi-stage task:** plan-stage Brief, then `--resume` with the
  build-stage Brief (the stage section differs), each turn using tools.

Record each turn's exit, any 400 and its text, and cache read/write.
If any resume 400s: fix the harness at the cause, with a test, before
step 3; the builder confirms the cause from the captured request first.
Likely fixes: a changed system prompt, keep it byte-identical across a
conversation's resumes and carry what changed in the turn's prompt; a
model change, a chat session keeps the model its conversation began on
until it next starts a fresh conversation (record the model with the
session). If the reverse resume fails and is not fixed, the report says
rollback needs a fresh conversation per chat, not one line.
Either way the result is written up.

## 3. Replays, then the seat move

As on 2026-11-17 (`docs/research/effort-levels.md`): one `claude -p
--model M --effort medium` run per arm, fresh clone at the original's
base, throwaway bare origin, no chat/record/steer variables, cost from
token usage at `PRICES`, a blind judge scoring fidelity/correctness/
simplicity 0-5. Arms: Opus 5.5 medium (re-run, same Claude Code version)
and Opus 5.6 medium. Tasks:

1. Bug fix: flaky memory-bench test (base 0727d0d01).
2. Feature with a plan: acknowledge a call request at once (base 6cb7449ee).
3. Security review touching cryptography: a review-stage prompt over a
   past commit in `core/credentials.py` or `core/backup.py` (hashing,
   encryption, tokens); record any refusal or hedged non-answer.

Budget $15 metered. "No worse" = suite and acceptance match, each score
within 1, no refusal, cost within +20%. If so: `SEATS` frontier, chat and
reviewer -> `claude-opus-5-6` (medium via `MODEL_EFFORT`), comment cites
the replays. `light`, `reviewer_openai`, the call's Gemini mind,
judgement legs and the GPT advisor stay. If not, the seats stay on 5.5
and the report says which arm fell short. Results go in
`docs/research/opus-5-6.md`.

## Tests

- 5.6 prices, the corrected Sonnet 5.5 read, both 5.6 windows, Opus 5.6
  effort medium, as documented above (extend `tests/test_frozen_brief.py`,
  `tests/test_compaction.py`).
- Every Opus seat runs at medium: `tests/test_effort.py:166` keyed on the
  seat's model in `MODEL_EFFORT`, not a pinned id.
- Assertions that follow the move to the documented seats:
  `tests/test_frozen_brief.py:114` (stored Brief model = frontier's),
  `:116` (default task model), `:118` (frontier), `:122` (Fable compacts
  like the chat model), `:126` (chat and reviewer); written against
  `resolve_model` or the new id, not left on 5.5.
- A task already on 5.5 still passes `--effort medium`.
- If step 2 needs a harness fix, a test of that fix: a resumed turn's
  system prompt equals the first turn's while the changed text reaches the
  prompt; or a chat session begun on one model resumes on that model after
  the seat moves, and its next fresh conversation takes the new one.
- Full suite under 5 minutes, ruff clean.

## Out of scope

Sonnet 5.6 on any seat or routine; the yudame-dev plugin; effort changes
on other seats; the persona.

## Rollout and report

The kernel merges; each Mac's own update job pulls it. Afterwards, confirm
each of the four Macs' checkout head is the merge commit (`docs/rollout.md`).
Report for thread 1798036739.287789 in two or three plain lines: what
moved to 5.6, the replay numbers, the resume result.
