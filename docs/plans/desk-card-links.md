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

**Change.** `SlackWire.permalink(channel, ts)` calls `chat.getPermalink`. When `Cards`
posts or redraws a card, a link of the `https://slack.com/archives/` form is resolved
through each of the bridge's wires in turn (a card's thread may be in another
workspace Valor is in) and the first answer is the link on the card; the item and the
Sheet keep their link unchanged. Resolved links are kept for the bridge's life, so a
redraw makes no second call. Where no wire can resolve it (not a member, Slack down)
the card keeps the old link, so a card is never held back by its link. `blocks()`
takes the link to show; nothing else on the card changes.

**Tests** (`tests/test_desk_answer.py`, the fake wire gets `permalink`):
- a top-level post's link and a thread reply's link (with `thread_ts`) are shown as
  the workspace permalink the wire returns;
- a link in a second workspace resolves through that workspace's wire, the first
  wire refusing it;
- no wire resolves it: the card is posted with the original link;
- a redraw (the Undo, the answer shown) uses the kept link and asks Slack once;
- a link that is not a Slack archive link (a PDF, a Telegram link) is left as it is;
- the Sheet row's Answer here is unchanged.

Merging is the kernel's; each Mac takes it through its own update job, and the chat
session confirms all four.

## 2 and 3. Options only (no code)

Delivered as text in the delivery, with an A4 PDF of mocks in the workspace for the
session to attach:
- **2.** Progress ("3 of 8") and separating projects: three placements each (header
  line, context line under the buttons, in the button row), mocked as Block Kit, with
  one recommendation. Notes what each needs from `core/desk_answer.py` (the open
  count per project and overall).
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
