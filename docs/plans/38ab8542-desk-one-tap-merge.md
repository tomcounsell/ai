# Tom's Desk one tap: review, test live, merge, roll out

Tom, 2026-12-29 (#valor-dev, relayed): "have Valor complete SDLC and merge"
the pull request built to [desk-one-tap.md](desk-one-tap.md), which stays
the spec. This branch starts at its head, e3c209f56. Then, 03:32 UTC: test
it end to end in real Slack before the merge, because the first real card
posts to Tom's DM by itself once the main Mac runs it.

## 1. Review and fix

- Read the whole diff against items 1-8 of desk-one-tap.md. Look hardest at:
  - the undo and `settle`;
  - the `desk_answer.TAB` lock shared by the watch and an answer;
  - Hold, the new column;
  - taps from anyone but Tom being ignored;
  - the one notice when the cards are down.
- Each defect gets a commit with a test, and the docs follow the code. If a
  finding would change what Tom sees or does, it goes as a question first.
- Hold column: Tom's live tab has exactly the old ten-column header
  (checked 2026-12-29). So the in-place path applies: only K1 is written,
  and no row moves.

## 2. End-to-end test in real Slack, before the merge

- **A separate test app.** Valor makes "Valor Desk Test" at api.slack.com
  in the browser, signed in as Valor, from `python -m bridges.slack
  manifest`.
  - It has Socket Mode and Interactivity on, is installed on Valor's own
    account, and gets its own app-level token.
  - The tokens live in a 0600 file outside the repo and are never committed.
  - The app is deleted after the test.
  - Count the workspace's apps first; the free plan allows 10.
  - The main Mac's live app is never connected twice.
- **Everything else is a stand-in:**
  - Valor's own Slack id as the operator, and Valor's DM with itself as the
    operator chat;
  - a scratch database (`db.migrate` on a fresh name);
  - a made-up machine name;
  - a scratch asks folder;
  - a new Sheet with the "At Tom's laptop" header, set by the harness in
    place of `desk.SHEET`;
  - made-up items only: a waiting test task with an open question, a post
    wait, a fact, a held row, and an unmarked tax row.
- **Who runs it.** The branch's bridge runs from a harness script outside
  the repo, and the watch's reconcile and deliver steps run against the same
  scratch state. Valor taps in the Slack web page, signed in as Valor. No
  tap or answer is made as Tom, and none uses his items.
- **What it covers.** Each step is checked on the card, the Sheet and the
  ledger:
  - Approve, No, Later and Answer in words, with the next card posting by
    itself;
  - Undo inside ten seconds, and the same tap twice;
  - the Decision cell filled, and the test task's question answered on its
    ledger (its fold leaves waiting);
  - the held and tax rows getting no card, and the tax row logged as
    `desk.hidden`;
  - the bridge stopped and started: the open card is asked again, and down
    over 30 minutes (a real 31-minute stop) is said once;
  - the seconds from tap to recorded, taken from the log.
- **What this cannot cover, and is said so:**
  - the watching Mac telling Tom while the main Mac is down (one Mac stands
    in, so only the "when it is back" path runs live);
  - another Mac's item over ssh (unit tests only);
  - a real turn resuming on the answer (the ledger shows it is answered).
- Anything found is fixed on the branch with a test, and the affected step
  is run again.

## 3. Merge and roll out

- Run the full suite, under 5 minutes, `test_bloat` included. A failure that
  also happens on main is reported as such. The kernel merges.
- Run `core update --wait` on all four Macs together, then check slack.log
  shows "connected to" on each. Check the first real card is in Tom's DM.
  Once he answers, report its "recorded N s after the tap" line.

## 4. Tax items

On 2026-12-29 neither tab of Tom's Desk, nor any Mac's asks file, has a tax
item. The tax questions (59-63) are in a document, not on the desk, and Tom
put them on hold on 12-28. So nothing is marked now.

Re-check after the rollout. If one has appeared:
- a hand row gets `tax` typed in its Hold cell; the reconcile keeps a hand
  row's cells;
- a `q:`, `post:` or `fact:` row is named to the reporting session for its
  owning session to add `Hold: tax`. Setting a wake or a fact again here
  would give it a new wait.

Until then the word match keeps any such row off the cards, and logs it.
Tom gets no reminder.

## Tests

The branch's tests pass. Added:
- a tap from a user who is not Tom is ignored (none exists yet);
- a test for each finding.

Already covered, and confirmed in review:
- the same choice twice;
- Later writes and wakes nothing;
- ssh failing for another Mac's item;
- the old header gaining Hold in place;
- a row moved between the tap and the settle.

## Out of scope

- Steps at Valor's Macs on cards; that is a later pull request.
- Any new check, gate or limit. The cards, the one notice, Hold, and the
  tax words as a logged fallback are Tom's asks of 2026-12-29.
- Rewriting desk-one-tap.md's done line. It stays open until Tom answers a
  real item from his phone.
