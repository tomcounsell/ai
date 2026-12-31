# Guards permanent, new ones on trial, one review per model change

Reworks docs/plans/03b3580b-guard-terms.md in place (one mechanism: the expiry routine).

## Grant

Tom, #valor-dev thread 1798041512.183639, 2026-12-30:

> 10:53 UTC, message 1798628019.735069: "Browsing through the list, they all look legitimate for the most part. I would only trust them to expire naturally if we know for sure they're not needed because Claud opus has gotten so good. It doesn't need the reminder. If the 90 day is going to expire a large number of them soon, then we might need to rethink this cause I'd hate for the system to regress because we weren't properly tracking how useful these are"

> 10:55 UTC, message 1798628105.642979: "My gut says that a large number of them should be considered permanent and reviewed only on model changes (eg opus 6 release next year) Because if they're all gonna land on my desk as decisions, that's averaging 3-5 per day"

> 11:20 UTC, message 1798629613.801209: "good so keep the counts on all regardless. don't make new ones permanent by default unless the it's high stakes. a model change needs a process that causes some migration of everything that goes into agent contexts"

These messages are the grant. Answers on the open points, relayed by the valor session on 2026-12-31: a new check's trial ends at the next model-change review (1a), and catch counts are row-kind counts in the notice, with no new recording (2). This change removes a calendar expiry and adds no guard.

## The rule (replaces the two term sentences, everywhere the paragraph sits)

> Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal.

The rest of the paragraph is unchanged. It goes in the same places as before: `CLAUDE.md`, `persona/governance.md`, each directory README's Not-here section, and `docs/{architecture,business,mission,README,judgement-layer,persona}.md`. `site/old/` stays. The test that checks the paragraph is word for word the same everywhere covers it.

## Build

1. **`core/guards.py`: every entry permanent, none expiring.**
   - The six trial entries (`judge`, `breadth`, `critique`, `review`, `restated`, `nightly.hold`) become `PERMANENT`, joining the seven already permanent (including `answer.verbatim` and `answer.reach`, now on main).
   - Every `expires` key goes, `EXPIRES` goes, and `seeded_payload` never sets `expires`, trial or not, so a later trial guard has none.
   - `TERMS[TRIAL]` becomes "trial: until the next model-change review; kept if it caught something". `TERMS_AT = "2026-12-31"`, and `TERMS_VIA`/`TERMS_NOTE` cite this plan and the three messages.
   - `amendments()` yields the guard's own changes, then the current term row (12-31). Existing ledgers keep their 12-30 rows as history; a fresh ledger gets only the 12-31 one.
   - `TRIAL` stays for a guard added later. The docstring states the rule.
   - New: `REVIEWED_MODELS = ("claude-opus-5-5",)`, the main models whose review is done.
2. **`routines.due` lists no guards.** The guard loop and its 90-day fold are removed. Routine items and review-date items are unchanged.
3. **The model-change review replaces `guard_reports`.**
   - **Trigger:** the expiry routine's existing nightly run (04:00).
   - **How it knows:** `settings.SEATS["frontier"][1]` is the main model. When that model is not in `guards.REVIEWED_MODELS`, the run sends one `expiry` notice to the `valor` session through `notices.request`, with about key `expiry:model:<id>`, so each model is put once.
   - **The notice:** `MODEL_HEAD` names what to review: `persona/`, `skills/sdlc/` (stage and role texts), `skills/valor/`, corrections in force, and the guards. It also carries the catch table: per seeded guard, the count and last date of its verdict rows (`machine.VERDICT_ROWS`), counting only non-background tasks as the current fold does (`routines.due`); for `nightly.hold`, its `watch.held` rows. A guard with `firing_record: False` reads "can't show a catch: writes nothing". Then a count and last date per event type, for the checks outside the ledger. Everything is counted since the last `expiry:model:` notice, or ever if there was none.
   - **What the session does:** it decides each item, starts one task carrying out the removals and adding the model to `REVIEWED_MODELS`, and puts one item on Tom's Desk with the toms-desk skill. His answer undoes any removal.
   - `GUARD_HEAD`, `guard_reports` and the per-guard key go. `_reporter`'s expiry label becomes "The expiry routine, on a change of main model and routines past their review date".
4. **Docs.** Updates go to `routines/expiry/routine.toml` `instruction`/`need`/`purpose` (its `instruction` heads the report), `docs/mission.md` 165-178 (the guard paragraph after the governance one), `routines/README.md`, `docs/routines.md` (Routines that are checks, line ~693), `docs/data.md` lines 144-145 (`expires`, term rows), and a note at the head of the 03b3580b plan saying this plan supersedes its items 2 and 4.
5. **The checks Sheet** (task 59f3a784, Valor's own, shared with Tom). The "Times it fired" column becomes "Catch count: which record rows count it". Ledgered guards name their row kind. Rows that write nothing read "can't show a catch: writes nothing". The Expiry column reads "none (permanent)". This is edited with gws, not committed.

Commit subjects name "Tom, 2026-12-30, messages 1798628019.735069 and 1798628105.642979", plus "and 11:20 message 1798629613.801209". No client names.

## Out of scope

- Adding recording to checks that write nothing.
- Ledgering the ~352 unledgered checks one by one; their Sheet row is their entry.
- Changing routine review dates.
- Removing any guard.
- Any new desk path, row type or routine.
- Running the review for 5.5. It is the baseline.

## On 1 Jan: the deadline is 2026-12-31 21:00 UTC

The routine runs at 04:00 UTC+7, which is 21:00 UTC on 31 Dec. `_day()` reads that as 12-31, the first day past the trial guards' 12-30 expiry. On main's code, that run sends `breadth`, plus any quiet `judge`/`critique`/`review`, as one notice each. (The 30 Dec run sent nothing, because the day equalled the expiry date.) So the change is merged, rolled out and seeded on the main Mac before then. If that is missed, the delivery tells the valor session to close those `expiry:guard:` notices off Tom's Desk; no code is written for it. Once the change is live, the run lists no guard and no model notice (5.5 is reviewed). Routine review dates list as before. Nothing about guards reaches Tom's desk.

## Tests (documented behaviour)

- The paragraph check passes with the new text: the existing test, the persona test (`test_kernel.py`), and every README.
- Every `SEEDED` guard is permanent with no `expires`, and a made-up trial entry gets none from `seeded_payload`. `seed` writes the 2026-12-31 term row once per guard, a second seed writes nothing, and a fresh ledger has no 2026-12-30 term row.
- `tests/test_orchestration.py:155` (every guard's `expires` equals `EXPIRES`) becomes "no seeded guard has `expires`".
- `due` lists no guard, even a ledgered row years past an old `expires` that has never fired. Routine and review items are still listed.
- With `SEATS["frontier"]` set to the baseline, `expiry_runner` makes no model notice. Set to `claude-opus-6`, it makes exactly one notice to the valor session, with `MODEL_HEAD`, the guard table, and "can't show a catch: writes nothing" for `web.agent_only`. A critique verdict on a background task is not counted; one on a chat task is. A second run makes none. A run for a third model makes one more, and its counts are only the rows since the previous notice.
- The grader-withdrawal and correction-1 tests stay green.

## Reading to name in the delivery

Tom said "unless it's high stakes"; the rule reads that as "protects clients or outsiders", which is option 8's line. This is Valor's reading, and the delivery names it among the decisions he may want to change.

## Rollout

The kernel merges. Each Mac's update job takes the change, and the heads are confirmed against main. On the main Mac, a seed writes the 2026-12-31 term rows.

Stakes: every turn's rules text, plus which guard notices the nightly routine sends. A revert and one more term row undo it.
