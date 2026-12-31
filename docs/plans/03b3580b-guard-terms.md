# Guard terms: permanent or trial, Valor decides, Tom's Desk undoes

Superseded in part by docs/plans/c7053358-model-change-review.md (2026-12-31): guards are termed by stakes (permanent when they protect clients or outsiders, a trial otherwise), none expires by the calendar, and items 2 and 4 (the ninety-day fold and the per-guard notices) are replaced by one model-change review.

## Grant

Tom, #valor-dev thread 1798041512.183639, 2026-12-30 05:54 UTC, message
1798610083.188839, answering the governance options document:

> "I like options 3, 4, 7, 8 if they can be combined. and asking me is done by sending to my desk for me to decide on anytime later. If i never act, the default is let you decide (option 7) with my answering later undo-ing your action if needed.
> Do not get stuck on timezones. Obviously, a day or two here or there around the boundaries do not matter.
> Some of the gaps sound pretty obvious. What the solution is, and you can go ahead and fix what you see.
> Ask me situational questions so that I can understand the gaps you still want my call on."

This is the grant for this change. It changes how guards live and end; it adds no guard.

## The rule (new paragraph, every place the old one sits)

In the governance paragraph, the sentence "Every guard is ledgered … deleted unless he keeps it." becomes:

> Every guard is ledgered with the incident it prevents, the mission item it serves, and its term: permanent when it protects clients or outsiders, a ninety-day trial when it checks the quality of Valor's own work; Tom's grant may set either, and Valor picks for one in between. A trial guard that fires renews; a quiet one at its end is kept or removed on Valor's call and put on Tom's Desk, and an answer the other way, whenever it comes, undoes it.

Everything else in the paragraph is unchanged. Replaced verbatim in `CLAUDE.md`, `persona/governance.md`, every directory README's Not-here section, and the docs quoting it (`docs/{architecture,business,mission,README,judgement-layer,persona}.md`); `site/old/rules.html` is the archived old site and stays. Also: `routines/expiry/routine.toml` `need`/`purpose`, `routines/README.md` line 10, `docs/routines.md` "Routines that are checks", the `core/guards.py` docstring.

## Build

1. **Terms in `core/guards.py`.** Each `SEEDED` entry gets `"term": "permanent" | "trial"`:
   permanent: `send.sessions_only`, `mail.sessions_only`, `mail.listed_senders`, `web.agent_only`, and `update.room` (Valor's pick: it keeps a stranger from restarting the kernel and cancelling people's running work);
   trial: `judge`, `breadth`, `critique`, `review`, `restated`, and `nightly.hold` (Valor's pick: it protects Valor's own Macs, and its holds are countable, item 3).
   `seed()` writes one `guard.amended` row per guard carrying its term (`at` 2026-12-30, this plan as `via`), through the existing once-per-guard-and-date amended path. A new seed of a permanent guard carries no `expires`.
2. **`routines.due` skips permanent guards** (term read from the checkout, before `expires` is parsed). Trial guards keep today's fold (option 4: a firing in ninety days renews). Dates stay day-granular UTC as now; no new boundary logic.
3. **The Homebrew hold's catches count.** `watch.held` rows are added to the firing fold as `nightly.hold` firings (exempt from the background filter, since the watch is a routine). With item 1 this leaves no trial guard that cannot show a catch.
4. **The list reaches Tom's Desk through the existing path.** `expiry_runner` sends each due guard through `notices.request` as its own `expiry` notice to the `valor` chat's session (the session `review_report` already resolves), about key `expiry:guard:<id>@<expires>#<n>`, `n` = whole ninety-day periods since expiry: so a guard is sent once per period whatever else joins or leaves the list, and a kept one comes back the next period. Routine review items keep their one notice as now. The guard notice's head tells that session: decide keep or remove on the evidence; put it on Tom's Desk (`Important: no`) with the decision as the recommendation and what his other answer would do; carry the decision out without waiting (remove: start a task deleting the guard and its `SEEDED` entry; keep: nothing); if he later answers the other way, undo it. `core/session.py` `_reporter`'s expiry label becomes "The expiry routine, on guards past their trial and routines past their review date"; the `expiry_runner` and `review_report` docstrings say what goes.
5. **Correction 1 retired.** `db.migrate` stops seeding it (`_seed_correction_one`, `corrections.governance_paragraph`, `GOVERNANCE_SOURCE` deleted) and writes one `correction.withdrawn` for number 1 when the ledger's correction 1 was seeded by migrate (its `via` ends "seeded by migrate": the live rows read "CLAUDE.md, seeded by migrate", newer ones "persona/governance.md, seeded by migrate") and is not yet withdrawn; `by` tom, `via` "Tom, 2026-12-30, message 1798610083.188839". Docstrings that describe the seed are updated.

Commit subjects name "Tom, 2026-12-30, message 1798610083.188839". No client names.

## Out of scope

The situational questions (delivered as text, not built), including the ~350 checks with no ledger entry or term (checks export, task 59f3a784) and the diff-governance check now living only in the review skill: one question, nothing built. No change to how a grant is written (Tom's yes in the plan stays). No new desk mechanism, row type, routine, or timezone logic. No guard deleted in this change.

## Tests (documented behaviour)

- The paragraph is identical in `CLAUDE.md`, the rendered persona, and every directory README (existing test, new text).
- Every `SEEDED` guard has a term; the five permanent and six trial ids are as listed.
- `due`: a permanent guard years past `expires`, never fired, is not listed; a quiet trial guard past `expires` is; a trial guard fired 10 days ago is not; `nightly.hold` with a `watch.held` row 10 days ago is not, and with one 100 days ago is.
- `expiry_runner`: a quiet trial guard reaches the `valor` session as one `expiry` notice carrying the guard head; a second run in the same period makes no second notice, including when another guard or a routine review has joined the list (that one gets its own notice); a run 91 days later makes one.
- `migrate`: a correction 1 with `via` "CLAUDE.md, seeded by migrate" (the live form), and one with "persona/governance.md, seeded by migrate", is each withdrawn once (a second migrate writes nothing) and is gone from `in_force`; a correction 1 not seeded by migrate is untouched; a fresh ledger gets no correction 1.
- `seed`: writes each term row once.

## Rollout

The kernel merges; each of the four Macs takes it through its own update job (which runs `migrate`). Confirm on each Mac the branch tip and, on the main Mac, the withdrawn row and the term rows. First desk item: the first expiry sweep after rollout (04:00, 31 Dec or 1 Jan), the test-breadth check, if still quiet; the other three pipeline checks have fired recently and renew.

Stakes: every turn's rules text and a one-time ledger write change; all of it is undone by a revert and one more ledger row.
