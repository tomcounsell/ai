# Desk cards: a line between projects, and files three ways

Tom's Desk, 2026-12-31 03:57 UTC, on task b1e2fa3c's options page
(`~/Desktop/Valor/projects/valor/desk-card-options.pdf`), verbatim:
"Use option C with a line between projects" / "For media types, try all and
I'll tell you after using which is best." This builds option C and the
page's media options a, b and c, side by side, on the one card path
(`bridges/slack/cards.py`). Nothing else his words do not cover.

## What is built

1. **Between projects (option C).** When `_show` posts the first card of a
   new project's run and an earlier card belonged to another project, the
   card opens with a grey context line, a divider, then the heading it has
   today: `Alpha done · next: Beta, 3 waiting · 7 left in all`. "Alpha
   done ·" only when no open item of Alpha remains; the counts are from the
   open items (`desk.waiting`'s list), so `_show` takes that list instead of
   one item (`Recorded` carries the list it already computes as `next`).
   The line is kept with the card as `item["Between"]`, like `Link`, so a
   redraw shows it. The first card ever, or after a restart, has no line
   and no divider. No per-card count (option B is not built).
2. **A `File:` line in the wake note** (the skill's card section). `_row`
   reads it into a new last `LAPTOP_HEADER` column, `File` (old rows pad,
   as `card()` already does); `_lines` leaves it out of the context; `card()`
   writes it as a second Links line: `Thread: <url>` then `File: <value>`.
   The Sheet carries only that name or link. `_thread` takes the first link
   of a line that is not `File:`.
3. **The card shows the file by what the line names**, one rule:
   - **c, a link** (`http…`, a Drive file shared with Tom): "Open the file"
     beside "Open the thread". No upload.
   - **a, a file in the shared Valor folder** (a path under
     `settings.VALOR_FOLDER`, relative or `~/…`): after posting, the bridge
     uploads it into the card's own thread (`wire.upload`, `thread_ts` the
     card's ts) and redraws the card with "1 file in the thread". The file id
     is kept as `item["Filed"]`.
   - **b, a PNG, JPG or GIF there**: the same upload, and the redraw adds an
     image block (`slack_file` by that id) above the buttons.
   - **Not on this Mac yet** (iCloud still syncing): the card says "<name>
     reaches the thread once it is on this Mac." `tick`, at its next Sheet
     look, uploads it for the open card and redraws; once, as `Filed` says.
4. **Redraws keep what the card was given.** `_answer`'s `Changed` branch
   lays the fresh Sheet item over the card's own (`Link`, `Between`, `Filed`
   stay); today it drops `Link`.
5. **Skill text.** The toms-desk card section: the `File:` line, what each
   kind shows, that a path must be in the shared Valor folder, and that
   Tom is trying all three to pick one.

## Out of scope

Option d (Slack's video player: a new Slack permission and a hosted video;
the brief scopes three). Option B's counts. The canvas and other people's
desks (their Links get the line; nothing new is drawn). Re-posting cards
already up. No check, gate or limit is added: no governance.

## Unknown first

Whether an image block may point at a just-uploaded private file by
`slack_file` id with Valor's user token, and how soon after upload. The
builder tries it first in Valor's own self-DM with the real wire; if Slack
refuses, b is reported as not working, not faked another way.

## Tests (tests/test_desk_answer.py, tests/test_desk.py; made-up names)

- A project switch: line, divider, heading in that order, with the right
  counts; "done" dropped while the old project still has an open item; the
  first card and a restart card have neither.
- A redraw (an answer, Undo, `Changed`) keeps line, image and file text.
- Link: "Open the file" beside the thread link, no upload; a File link
  with no Thread line is not taken as the thread.
- A PDF: uploaded once into the card's thread, card redrawn "1 file in the
  thread", no image block. A PNG: the image block above the actions.
- Missing file: the waiting text, no upload; it appears, the next tick
  uploads and redraws; a later tick does not upload again. Relative and
  `~/` paths resolve to the shared folder.
- A note's `File:` line lands in Links after Thread and not in the Context;
  a note without one leaves Links as today; an old short row still pads.

Full suite under 5 minutes. Merge by the kernel; each Mac's update job
rolls it out. A real card of each kind only if an open item has a file;
else the delivery says how the next one will show.
