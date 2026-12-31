# Guards by stakes, none expiring, one review per model change

Reworks docs/plans/03b3580b-guard-terms.md in place (one mechanism: the expiry routine).

## Grant

Tom, #valor-dev thread 1798041512.183639, 2026-12-30:

> 10:53 UTC, message 1798628019.735069: "Browsing through the list, they all look legitimate for the most part. I would only trust them to expire naturally if we know for sure they're not needed because Claud opus has gotten so good. It doesn't need the reminder. If the 90 day is going to expire a large number of them soon, then we might need to rethink this cause I'd hate for the system to regress because we weren't properly tracking how useful these are"

> 10:55 UTC, message 1798628105.642979: "My gut says that a large number of them should be considered permanent and reviewed only on model changes (eg opus 6 release next year) Because if they're all gonna land on my desk as decisions, that's averaging 3-5 per day"

> 11:20 UTC, message 1798629613.801209: "good so keep the counts on all regardless. don't make new ones permanent by default unless the it's high stakes. a model change needs a process that causes some migration of everything that goes into agent contexts"

> Correction, 2026-12-31 04:34 UTC, message 1798691661.477149: "I didn't say that every check today is permanent. what I did say is that while quickly browsing the list in the sheet I didn't see any that were obviously wrong or need to be expired."

These messages are the grant. Answers on the open points, relayed by the valor session on 2026-12-31: a new check's trial ends at the next model-change review (1a), and catch counts are row-kind counts in the notice, with no new recording (2). This change removes a calendar expiry and adds no guard.

## The rule (replaces the two term sentences, everywhere the paragraph sits)

> Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal.

The rest of the paragraph is unchanged. It goes in the same places as before: `CLAUDE.md`, `persona/governance.md`, each directory README's Not-here section, and `docs/{architecture,business,mission,README,judgement-layer,persona}.md`. `site/old/` stays. The test that checks the paragraph is word for word the same everywhere covers it.

## Build

1. **`core/guards.py`.** Each seeded guard has its term by the paragraph's rule. That is Valor's labelling, not Tom's decision.
   - **Permanent:** the guards that protect clients or outsiders: `send.sessions_only`, `mail.sessions_only`, `mail.listed_senders`, `web.agent_only` and `update.room`. Also permanent: the two answer guards, whose term Tom's grant set, and `send.check`, permanent by its own plan (docs/plans/e54b8f2a-send-check.md).
   - **Trial:** the four pipeline checks, `restated`, and `nightly.hold`, which protects Valor's own Macs.
   - **No expiry:** no entry carries `expires`, and `seeded_payload` never sets one.
   - **Term rows:** each is dated `term_at`, else `TERMS_AT` = 2026-12-31, with `by` valor. Seed writes one per guard, date and term, so a ledger that took the first build's permanent rows gets a trial row beside each.
   - `REVIEWED_MODELS = ("claude-opus-5-5",)`.
2. **`routines.due` lists no guards.** The ninety-day fold is gone, and routine and review-date items are unchanged.
3. **`routines.model_review` replaces `guard_reports`.**
   - It runs inside the existing nightly expiry run, at 04:00.
   - When `SEATS["frontier"]` is not in `REVIEWED_MODELS`, it sends one `expiry` notice to the valor session, `expiry:model:<id>`, once per model.
   - The notice opens with `MODEL_HEAD`, which says what to review (persona, stage and role texts, skills, corrections, guards) and what to do. It carries the catch table (`catches`) since the previous model's notice:
     - each seeded guard's verdict rows, counting only work that is not background;
     - for the Homebrew hold, its `watch.held` rows;
     - "can't show a catch: writes nothing" where there is no firing record;
     - a count per event type.
   - The session decides each item, starts one task that carries the decisions out and adds the model to `REVIEWED_MODELS` (a promotion sets `term` and `term_at`), and puts one item on Tom's Desk.
4. **Docs.** `routines/expiry/routine.toml`, `routines/README.md`, `docs/{routines,mission,data,judgement-layer,sdlc-state-machine,harnesses}.md`, and a superseded note on the 03b3580b plan.
5. **The checks Sheet** (Valor's own). Each row gets its term by what it protects; where that can't be told, trial. The catch column says which rows count it. Done with gws, not committed.

Commit subjects name "Tom, 2026-12-30, messages 1798628019.735069 and 1798628105.642979", plus "and 11:20 message 1798629613.801209", and from this round on "his correction, 2026-12-31, message 1798691661.477149". None says Tom made every check permanent.

## Out of scope

No new recording, no per-check ledgering of the ~352 Sheet rows, no change to review dates, no guard removed, no new desk path or row type. No review of 5.5, which is the baseline.

## On 1 Jan: the deadline is 2026-12-31 21:00 UTC

The run at 04:00 UTC+7 (21:00 UTC) is the first one past the old trials' 2026-12-30 expiry, so on main's code it would send the test-breadth notice, plus any quiet judge, critique or review notices. The change must be live on the main Mac before then. If it isn't, the valor session closes those `expiry:guard:` notices off Tom's Desk. Once it is live, the run lists no guard and sends no model notice.

## Tests (documented behaviour)

- The paragraph is word for word the same everywhere it appears (existing tests).
- Each seeded guard's term is as listed, none has `expires` (a made-up trial guard neither), and its term row is Valor's and cites the correction. A ledger holding a permanent row from the first build gets the trial row once. A promoted guard's term row carries its `term_at`. Each term row is seeded once.
- `due` lists no guard, tonight or years on, including the withdrawn grader guards' old trial rows.
- `expiry_runner`, on the baseline model tonight, sends nothing. On a new model it sends one notice with the head and the catch table: a chat task's critique verdict is counted and a routine's is not, `watch.held` counts for the Homebrew hold, and the web agent reads "writes nothing". The same model again sends nothing. A third model sends one more notice, counted only since the previous one.
- `test_orchestration`'s seeded-guard test: no guard has `expires`.

## Reading to name in the delivery

"Unless it's high stakes" is read as "protects clients or outsiders". That is Valor's reading.

## Rollout

The kernel merges, then each Mac's update job runs and its head is confirmed. Seeding on the main Mac writes the 2026-12-31 term rows.

Stakes: every turn's rules text, and which guard notices the nightly routine sends. A revert and one more term row undo it.
