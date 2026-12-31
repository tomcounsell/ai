# Desk cards: a line between projects, and files three ways

Tom's Desk, 2026-12-31 03:57 UTC, on task b1e2fa3c's options page
(`~/Desktop/Valor/projects/valor/desk-card-options.pdf`), verbatim:
"Use option C with a line between projects" / "For media types, try all and
I'll tell you after using which is best." This builds option C and the
page's media options a, b and c, side by side, on the one card path
(`bridges/slack/cards.py`). Nothing else his words do not cover.

## What is built

1. **Between projects (option C).** `_show(conn, wire, item, items)`: `item`
   is the card to post, as today (tick's gap re-ask still passes `same`);
   `items` is the open list, for counts only. `Recorded` gains `items` (the
   open list it already computes); `next` is unchanged. When the card opens
   a new project's run after a card of another project, it opens with a grey
   context line, a divider, then today's heading:
   `Alpha done · next: Beta, 3 waiting · 7 left in all`. Both counts include
   the card being posted (Beta's open items; all open items). "Alpha done ·"
   only when no open item of Alpha remains. Kept as `item["Between"]`, like
   `Link`, so redraws show it. The first card ever, or after a restart: no
   line, no divider. No per-card count (option B is not built).
2. **A `File:` line in the wake note.** `_lines` takes it out of the
   context; `_row` appends it to the row's existing "Answer here" value as a
   second line (`<where>\nFile: <value>`), so `card()` writes Links as
   `Thread: <url>` then `File: <value>`. **No column is added**: ask rows
   stay 17 long, and a Mac not yet updated, the main one that writes Items
   included, writes the same Links; rollout order does not matter. One
   helper, `desk.thread(links)`, takes the first link not on a `File:` line;
   the card (`cards._thread` goes) and the computer tab (`publish_computer`)
   both use it, so neither takes a Drive file for the thread.
3. **The card shows the file by what the line names**, one rule:
   - **c, a link** (`http…`): "Open the file" beside "Open the thread".
   - **a, any other file**: `~` expands to the home folder on the card's
     Mac (`~/Desktop/Valor/x.pdf` is found there); a relative path resolves
     against the shared Valor folder (`settings.VALOR_FOLDER`); an absolute
     path is used as written. After the card is posted **and recorded**, the bridge
     uploads it into the card's thread (`wire.upload`, `thread_ts` the
     card's ts); a `WireError` is logged and the next look retries, since `Filed` is
     unset. On success the card is redrawn "1 file in the thread" and the
     file id kept as `item["Filed"]`.
   - **b, a PNG, JPG or GIF**: the same upload (so b includes a's file in
     the thread), and the redraw adds an image block (`slack_file` by id)
     above the buttons. `_mark` returns whether `chat.update` succeeded
     (it still logs a `WireError`); only then is `item["Shown"]` set. While
     Slack refuses it (still processing), the card shows a's text and is
     redrawn on each look until taken.
   - **Not found** (iCloud still syncing, or a wrong path): the card says
     "The file <name> is not on this Mac yet." It is looked for again on
     each look and uploaded once it appears. A path that never appears
     keeps that line; it is the truth, and the card is answerable as ever.
   **Retries run on each Sheet look** (`LOOK_S`, every 5 minutes, or
   sooner on a gap or restart), in tick after the look, for the open card
   only: a missing file, a failed upload, an image not yet taken.
   Uploads run inside tick's lock; a large video holds Tom's taps until it
   is done. Accepted for the trial; the delivery names it.
4. **Redraws keep what the card was given.** `_answer`'s `Changed` branch
   lays the fresh Sheet item over the card's own (`Link`, `Between`,
   `Filed`, `Shown` stay); today it drops `Link`.
5. **Skill text** (toms-desk card section): the `File:` line; a Drive file
   for c is uploaded with `gws drive` to Valor's Drive and shared with Tom
   with no notification email, its link the line; a path for a or b; what
   each shows; that a file for a or b goes in the shared Valor folder
   (`~/Desktop/Valor/...`), since cards come from one Mac and a file left
   in a task workspace or `$TMPDIR` never reaches it; and that while Tom
   compares, sessions use each kind where it
   fits, so he sees all three.

## Out of scope

Option d (a new Slack permission and a hosted video; the brief scopes
three). Option B. The canvas and other desks draw nothing new (their Links
carry the line). Cards already up. No check, gate, limit or path refusal:
no governance.

## Unknown first

Whether Slack takes an image block pointing at a just-uploaded file by
`slack_file` id with Valor's user token, and after how long. The builder
tries it in Valor's self-DM with the real wire, at once and again five
minutes later (one look apart). If it never takes, b is reported not working, not faked.

## Tests (tests/test_desk_answer.py, tests/test_desk.py; made-up names)

- Project switch: line, divider, heading in order; counts include the
  posted card; "done" dropped while the old project has an open item;
  first and restart cards have neither; the gap re-ask posts `same`.
- Redraws (answer, Undo, `Changed`) keep line, link, file text and image.
- Link: "Open the file", no upload; a File link is never the thread.
- PDF: recorded, then uploaded once into the thread, redrawn, no image.
  PNG: image above the actions; a refused image redraw shows a's text and
  the next look redraws with the image.
- Upload raises: the card stays recorded (no duplicate, tap not OLD); the
  next look uploads.
- Missing file: the waiting line, no upload; it appears, the next look
  uploads once. `~/Desktop/Valor/x.pdf`, a relative and an absolute path
  are each found; retries wait for a look, not every tick.
- The computer tab and the card take the Thread link, never a File link.
- A note's `File:` line lands in Links after Thread, not in the Context;
  none leaves Links as today; ask rows stay `len(LAPTOP_HEADER)`.

Full suite under 5 minutes. Merge by the kernel; each Mac's update job
rolls it out. A real card of each kind only if an open item has a file;
else the delivery says how the next one will show.
