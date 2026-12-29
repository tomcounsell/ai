# Tom's Desk one tap: review, merge, roll out

Tom, 2026-12-29 (#valor-dev, relayed): "have Valor complete SDLC and merge"
the pull request built to [desk-one-tap.md](desk-one-tap.md). This branch
starts at its head, e3c209f56. That plan stays the spec. This page covers
only what is left.

## What will be done

1. **Review against desk-one-tap.md.** Read the whole diff
   (`core/desk_answer.py`, `bridges/slack/cards.py`, `wire.py`, `bridge.py`,
   `core/desk.py`, the watch, health, docs). Check every built item 1-8 is
   there and does what it says. Look closely at five things:
   - the ten-second undo and `settle`;
   - the lock the watch's rewrite and an answer's Decision write share
     (`desk_answer.TAB`);
   - the Sheet moving to the Hold column without shifting any row;
   - a tap from anyone other than Tom's own ids being ignored;
   - the down-over-30-minutes notice being posted once.
2. **Fix findings on this branch.** Each defect gets a commit with a test.
   Docs follow the code (`docs/bridges/slack.md`, `docs/data.md`,
   `docs/machine.md`, the toms-desk skill). If a finding would change what
   Tom sees or does, it goes as a question first, with nothing built.
3. **Suite.** Run the full suite here, under 5 minutes, `test_bloat`
   included. A failure that also happens on main is reported as such.
4. **Merge** by the kernel's predicate.
5. **After the merge**, run `core update --wait` on all four Macs together.
   Then confirm each Slack bridge logs "connected to" again. Confirm the first
   real card is in Tom's DM. Mark each current tax item's note with
   `Hold: tax`. Once Tom answers, report the "recorded N s after the tap"
   line from the main Mac's slack.log.

## Out of scope

- Steps at Valor's Macs on cards. That is a later pull request, as
  desk-one-tap.md says.
- Any new check, gate or limit. The cards, the one notice, the Hold column
  and the tax words as a logged fallback are Tom's asks of 2026-12-29, not
  governance.
- Reminding Tom about the tax items.
- Rewriting desk-one-tap.md's done line. It stays met only once Tom answers a
  real item from his phone.

## Tests that show it works

- The branch's own tests, `tests/test_desk_answer.py` and `test_desk.py`,
  pass. Also add a test for each finding.
- Boundary cases checked in the existing tests, with any missing one added:
  - the same choice twice;
  - an undo inside ten seconds;
  - Later writes nothing and wakes nothing;
  - another Mac's item when ssh fails;
  - a tap from someone who is not Tom;
  - a row on hold and a tax row with no hold, which is logged;
  - an old Sheet without the Hold header;
  - a row moved by the watch between the tap and the settle.
- Live: "connected to" on four Macs after the update, and a card in Tom's
  DM.
