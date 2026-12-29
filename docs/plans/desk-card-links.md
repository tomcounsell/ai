# Desk cards: the thread link opens in Slack; options for progress, projects, media

Tom, call of 2026-12-29 (decision fact 277992). Item 1 is a fix; items 2 and 3 are options only.

## 1. Fix: "Open the thread" opens in the Slack app

**Cause (observed in the code).** The card's link is the row's Answer here, built by
`core/record.py:link` as `https://slack.com/archives/<C>/p<ts>`: no workspace in the
host, so Slack cannot tell which workspace it is and hands it to the browser. The link
Slack's own "Copy link" and `chat.getPermalink` give is
`https://<workspace>.slack.com/archives/<C>/p<ts>?thread_ts=..&cid=..`, the form the
Slack clients open in place (assumed from common use; Slack's docs do not say which
form opens in-app, read 2026-12-29). `slack://channel?team=&id=` is documented but opens
only the channel, not the message, so it is not used.

**Change.** A new `SlackWire.message_link(channel, ts)` calls `chat.getPermalink` (the
existing `permalink(file_id)` for canvases is left alone). `Cards._show` turns a bare link
(`https://slack.com/archives/<C|D|G>/p<7+ digits>`, any query ignored, since Slack adds
`thread_ts` for a reply) into its channel and ts (the dot goes back before the last six
digits) and asks each workspace's wire in turn; the first answer is kept on the card's
item as `Link` in the `desk.card` record `carded` already writes, so a redraw and a
restart reuse it (one store, no cache). A link that has its workspace already, names
only the chat, is too short to be a ts, or is not Slack is shown as it is; so is one no
wire resolves (another person's DM). The Sheet keeps its Answer here.

**Tests** (`tests/test_desk_answer.py`): a reply's link resolved through a second
workspace, the first refusing, kept through the redraw and asked once; a DM link no
workspace resolves shown as it is; the Sheet row unchanged; the workspace form, a
chat-only link, `p1`, a Telegram link and a PDF link shown as they are and never asked.

Merging is the kernel's; each Mac takes it through its own update job, and the chat
session confirms all four.

## 2 and 3. Options only (no code)

Delivered as text in the delivery, with an A4 PDF of mocks in the workspace for the
session to attach:
- **2.** Progress ("3 of 8") and separating projects, starting from the project
  heading the first card of a run already has: a count in that heading, a grey count
  line on every card, a divider between projects; each says what it changes.
- **3.** A file, diagram or video on a card: a Slack file uploaded into the card's
  own thread (`files:write`, the bridge already uploads), an image block from that
  uploaded file (`slack_file`), a Drive link on the card (sharing to Tom), and the
  video block (`links.embed:write`, an embeddable https player on an unfurl domain;
  a raw mp4 will not play). For each: what a session writes in its wake note, what the
  Sheet holds (a link only), scopes and manifest changes. One recommendation.

## Out of scope

No change to `record.link`, the Sheet, the canvas, or any other link Valor posts. No
build of items 2 or 3. No new check, gate or guard: this adds no governance.

## Unverified until Tom taps

That the workspace permalink opens in-app on his phone and laptop: nothing is posted
from this task, so the first real card is the proof; the chat session asks him.
