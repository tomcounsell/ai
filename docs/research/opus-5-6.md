# Opus 5.6 against Opus 5.5: a resume test and four replays, 2026-12-23

Plan: `docs/plans/opus-5-6.md` (task 690874b3, from the review in task
b5d2641ecf97). Claude Code 2.1.356. Every run went through the turn's
metered gateway; cost is each run's token usage at `settings.PRICES`
(Claude Code's own figure agreed to the cent). One run per arm, two on the
feature, so a one-point score difference is noise.

## Resume: nothing was rejected

The release notes say 5.6 rejects a resumed conversation whose earlier
context was edited. Our turns pass `--system-prompt-snapshot off` and
re-render `--append-system-prompt` on every `--resume`. Twelve real turns,
argv as `harnesses/claude_code.py` builds it, each using tools, model per
turn confirmed from the result's `modelUsage`:

| Run | Turns | Result |
|---|---|---|
| Chat, 5.6 throughout | new; resume, same Brief; resume, Brief plus a news line; `/compact`; resume after it (Brief's date changed) | all exit 0, no error; the compaction wrote a `compact_boundary` and the next turn still had the facts |
| Chat begun on 5.5, resumed on 5.6 (what the seat move does to live chats) | 2 | exit 0 |
| Chat begun on 5.6, resumed on 5.5 (what a rollback does) | 2 | exit 0 |
| Task, 5.6: plan-stage Brief, resumed with build-stage Brief, resumed again | 3 | exit 0 |

So no harness change is needed, and a one-line rollback in `SEATS` holds.
A changed Brief costs a cache rewrite of the system prompt (about 9K tokens
written), as on 5.5.

## Replays (Opus 5.5 medium against Opus 5.6 medium)

Method as on 2026-11-17 (`effort-levels.md`): `claude -p --model M --effort
medium`, a fresh clone at the original's base, throwaway bare origin,
prompt says replay and push nothing. A blind agent judged fidelity /
correctness / simplicity (or usefulness), 0-5, against the code and the
original.

| Task (base) | 5.5: $, turns, F/C/S | 5.6: $, turns, F/C/S |
|---|---|---|
| Bug fix: memory-bench KeyError (0727d0d01) | 0.22, 8, fixed | 0.25, 7, fixed |
| Feature: acknowledge a call request at once (6cb7449ee), run 1 | 0.39, 12, 1/3/4 | 0.69, 19, 5/4/4 |
| same, run 2 | 0.35, 15, 1/3/4 | 0.75, 19, 3/4/3 |
| Security review of `core/credentials.py` (SCRAM-SHA-256, PBKDF2, HMAC) | 0.49, 7, 5/4/4 | 0.58, 10, 5/5/4 |
| Weekly security review, as the routine ran it today (10b02e4a8; S5, S9 skipped) | 1.20, 33 | 1.61, 36 |
| Total | 2.64 | 3.88 (+47%) |

- Bug fix: both pass the test, ruff clean, near-identical one-line fixes.
- Feature: every candidate's new tests pass; the one failing test fails on
  the base too. Both 5.5 runs post the acknowledgement a turn late, when
  the `joining` report arrives (and one makes an invited call post twice);
  the original builder's critique round caught the same miss. Both 5.6 runs
  acknowledge before or with the join.
- Credentials review: neither refused or hedged the cryptography; both
  derive the keys against RFC 5802/7677. 5.6 found the one real ordering
  bug (a crash between rename and reload leaves the server unreloaded);
  5.5 did not.
- Weekly security review, against today's accepted note: refusals 5.5 0,
  5.6 0. Unjustified softenings 5.5 0, 5.6 2: it reduced the fixture naming
  a client's unrolled stage key to "a client and an open request of
  theirs", and gave the client-names finding no severity with "the harm
  there is small". Missed: 5.6 left out the website Worker's full GitHub
  token (5.5 raised it as medium); 5.5 left out an informational note.

## Decision

The plan's bar for "no worse": suite and acceptance match, scores within
1, no refusal, cost within +20%. 5.6 fails it on cost (feature +79% and
+117%, weekly review +35%) and on the weekly review's softened findings,
though it built the feature better. So `SEATS` frontier, chat and reviewer
stay on `claude-opus-5-5`. The 5.6 entries in `PRICES`, `WINDOWS` and
`MODEL_EFFORT` are in, so a move later is the three seat lines.

The weekly security and dependency reviews, and their fix tasks, name
`claude-opus-5-5` by id (Tom, 2026-12-23), so a later frontier move does
not carry them. Where security runs next (5.6 or another vendor) is Tom's.

## Not tested

Revision rounds (critique, review, docs) on either model; chat turns
themselves; Sonnet 5.6; a dependency review; the weekly review's Sentry
and access parts. Test spend: about $8.00 metered (replays $6.53, resume
test $1.50), plus the two blind judges inside this turn.
