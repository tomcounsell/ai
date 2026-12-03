# Writing addenda: channel-only lines, and chat means every non-email message

Tom, #valor-dev, 2026-12-03 07:25 UTC (ts 1796282704.595079), three comments in the
"Writing That Works" Doc (file 1iyRpGsWxWfo5r2Z0q_IYhxsQehs_VXKS3FqnbkJ4NT0):
1. on the chat addendum's "Read with “Writing That Works”", and 2. on the email
addendum's opening: "if there's instruction to read it, we don't need a summary below";
3. on "chat reply or a thread post": "typically applies to all except email, right?
Slack, Telegram, iMessage, etc". Answer to 3 (the brief): yes.

## What changes

Each addendum keeps only lines specific to its channel. Lines (or halves) that restate
the general guide go:

**email.md** (yudame/skills `plugins/yudame/skills/writing/references/`, and the Doc)
- Sign-off: "End on your last useful sentence, then your name." (first half is Rule 6)
  → "Sign-off: your name, and nothing else."
- Attachments: "attach or link the detail, and say in one line what it is. Check it is
  attached before you send." (first half is the guide's Length line)
  → "Attachments: say in one line what each one is, and check it is attached before you send."
- Opening, Openings to delete, Greeting, Subject line, Reply-all, Length: unchanged
  (all email-only).

**chat.md** (same place, and the Doc)
- Opening → "Read with "Writing That Works" when you are writing any message that is not
  an email: a chat reply or a thread post on Slack, Telegram, iMessage or any other chat.
  Only what differs for chat is here."
- Tone: drop "When a client is in the chat, the general guide's calm tone holds." (the
  guide's own rule) → "Tone: in a team chat, warm and short, like a teammate."
- Doc only: drop "Each line comes from my existing voice and chat rules, not from
  anything new." (already gone from the repo file at the 12-01 merge).
- Length, Match the chat, No greeting, Threads, Reaction, Files: unchanged (chat-only).

**SKILL.md**: "[chat.md] for a chat reply or a thread post (Telegram, Slack). Any other
channel uses the general guide alone." → "for every message that is not an email: a
chat reply or a thread post on Slack, Telegram, iMessage or any other chat. Documents,
reports, and GitHub issues and pull requests use the general guide alone." (matches the
guide's "Other channels", which stays as is.)

**This repo**: `skills/sdlc/converse.md` and `skills/sdlc/channel.md`, "(`references/chat.md`
for a chat reply or thread post, ..." → "(`references/chat.md` for any message that is
not an email: a chat reply or thread post on Slack, Telegram, iMessage or any other chat;
`references/email.md` for an email)". `docs/persona.md:93` lists messages, names no
addendum: unchanged. No persona/*.md file names the chat addendum.

## How

1. yudame/skills (public; nothing client-identifying): clone main (4607830), branch, edit
   the three files, update `tests/check_writing.py`, run `check_writing`, `check_email`,
   `check_skills`, `check_install`; PR from valorengels, squash-merge.
2. Plugin on the four Macs as P-044 did: over ssh (`valor-the-{pirate,captain,bald}`,
   and locally on the Cowboy) `claude plugin marketplace update yudame` then
   `claude plugin update yudame@yudame`; confirm each marketplace clone is at the merge
   commit and its chat.md has "iMessage". The Bald may be unreachable: record which.
3. This repo: edit converse.md and channel.md, update the test, run the full suite.
4. The Doc: edit with `gws docs documents batchUpdate`. Comment 3 is anchored on "chat
   reply or a thread post", so the chat opening is changed by `insertText` around that
   span (never replacing it), keeping the anchor; the other edits by `replaceAllText` or
   index deletes on text outside the anchors. Read the Doc back and diff its addenda
   against the repo files: same sentences.
5. Reply on each of the three comments (`gws drive replies create`), "Now reads: ..." with
   the addendum's changed lines (1, 2) and the new opening (3). Leave resolving to Tom.

## Out of scope

The general guide's text; the "Other channels" section; the editor-pass steps; email
skill flow; any new check or mechanism. No Slack post (the chat session reports).

## Tests

- `tests/check_writing.py`: email addendum lacks "End on your last useful sentence" and
  has "your name, and nothing else"; chat addendum has the new opening (with "iMessage"
  and "not an email") and lacks "general guide’s calm tone"/"general guide's calm tone";
  SKILL.md names "not an email" and "iMessage" and lacks "(Telegram, Slack)". The
  existing channel-only assertions stay (reaction, thread, few lines, Hope this email).
- `tests/test_kernel.py::test_an_email_is_drafted_in_full_then_edited_against_the_guide`:
  the flow sentence updated to the new wording, for the chat session and `channel_text`;
  fails on the old wording.
- Full suite: separate any failure that also fails on main (known: test_usage_limit).

## Stakes

Wording in Valor's writing guide and prompt text, public and reversible by one commit;
0 critique rounds, 0 review rounds. No tech debt added.
