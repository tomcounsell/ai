# An editor pass on every message, against a general writing guide

Tom, valor team chat, 2026-11-28 15:22 UTC: "Let's make an editor pass for
yourself for every message ... talk yourself through all that might be said,
then edit it down into only what need be said." He then asked for a general
guide with an addendum per channel (15:34), reviewed the final Google Doc
(file 1iyRpGsWxWfo5r2Z0q_IYhxsQehs_VXKS3FqnbkJ4NT0, two comments written in,
2026-11-30) and said go (2026-12-01): build exactly what the Doc says.

Done when Tom has read messages from Valor written this way on real work.

## What is built

The source text is the Doc as exported to `~/Desktop/Valor/projects/valor/editor-pass/gdoc/final.md`
(sha256 d3654414…49b7; export again with `gws drive files export` if it is
gone). Wording is taken from it unchanged, apart from markdown cleanup.

**yudame/skills** (PR from valorengels, merged by valorengels as PR #10 was;
follow its `plans/` and `tests/check_*.py` practice):
1. New skill `plugins/yudame/skills/writing/`: `SKILL.md` holds the Doc's
   "The editor pass" as its steps (draft everything, ask "is this a progress
   report I should not send yet?", edit down against the general guide plus
   the channel's addendum, send only the edit; calls out; a reaction-only
   answer has nothing to edit). `references/writing-that-works.md` (general
   guide plus "Other channels"), `references/email.md`,
   `references/chat.md` (the two addenda).
2. `email/SKILL.md` Drafting: its draft-then-edit steps point to the writing
   skill with the email addendum; its email-only parts stay (at least one
   pass, two or more on high stakes, then de-slop). The old
   `email/references/writing-emails-that-work.md` is removed, its text now
   living in the general guide and the email addendum. One set of steps.
3. `tests/check_email.py` updated; `tests/check_writing.py` asserts the
   documented text: Tom's two comment sentences, checklist items 1–12, the
   editor pass steps, and that email points to the writing skill.

**tomcounsell/ai** (this repo, merged by the kernel after the skills PR is
merged, so `yudame:writing` exists when the wording names it):
4. `skills/sdlc/converse.md` 436–438 and `skills/sdlc/channel.md` 18–21:
   the email-only sentence becomes: every message you send (chat reply,
   thread post, email), drafted for someone or sent, follows the writing
   skill (`yudame:writing`) with its chat or email addendum; email keeps
   its extra passes and de-slop. Calls (`call.md`) unchanged.
5. `persona/voice.md`, under **Concise**: one sentence that every message is
   drafted in full, then edited down to what needs saying, per
   `yudame:writing`.
6. Kept as Tom confirmed: `persona/conduct.md` "No surprises" and the chat
   session's one line that a task or call has started get a clause saying
   they are news the reader needs now or an answer to their ask, not a
   progress report.
7. `tests/test_kernel.py`
   `test_an_email_is_drafted_in_full_then_edited_against_the_guide` moves to
   the new sentence and asserts it renders for the chat session and every
   task stage; a persona assertion for the voice.md sentence and for both
   kept rules.

## Out of scope

No hook, check or pass that rewrites sends (Tom approved wording only; no
governance added, so no grant needed). Calls. De-slop for chat. Any wording
change to the guide beyond the Doc. No client names (both repos public).

## Tests that show it works

Skills: `check_writing.py`, `check_email.py` pass; the guide holds every
Doc sentence (diff against `final.md`). Here: the updated kernel test, the
persona test, full suite under 5 minutes. After both merge: one real chat
reply in the valor room, its transcript showing a full draft, then the
edited send; report sends the sentences as they now read.
