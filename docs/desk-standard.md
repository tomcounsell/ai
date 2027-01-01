# The desk standard

One Google Sheet per person, of what waits on them: decisions, approvals,
things to do, and the record of what they decided. The same Sheet serves one
person or each lead of a team (one Sheet each, each holding only their own
rows). Started from a client executive's decision board, with Tom's Desk's
one-card-at-a-time view, filters and delivery of answers (Tom, #valor-product,
2026-12-28). The canvas is rebuilt with `desk-standard-prompt.txt`.
Tom's Desk and everyone else's are kept the same way (`core/desk.py`):
the main Mac's watch reconciles Tom's, and each Mac's watch the desks of
the people in its own projects.

## The expectation for every desk

Tom, 2026-12-30 10:57 UTC, of a client person's desk as it then worked:
"that is the expectation for all stakeholder, desks and canvases". Every
person's desk, Tom's included, is:

- **On this standard, kept by the record:** the Items tab A to AC, rows
  found by Key, the watch writing A to R only; the same mechanism as Tom's
  Desk.
- **A Gemini canvas** built from `desk-standard-prompt.txt` and checked
  against its Checklist, named Desk and the first tab; every old tab
  hidden, never deleted (the watch hides each `(old)` tab). Sheets still
  shows a canvas tab marked hidden (seen 2026-12-30, on every desk), so an
  old canvas tab is also moved last, after Items, by hand (the watch moves
  only Desk, to first).
- **Answered in place:** each card is answered on it (type and Send; Other,
  Dismiss, Add a note, Not me), the answer read back into the record and
  reported to the project's ops chat naming the person.
- **Theirs to edit:** the person is an editor, shared with no Drive
  notification, and a card with no thread to link says "Answer on this
  card", never to reply by email or in a chat.

**Never write rows onto a desk sheet by hand; add them to the record.**
Eight rows typed onto a person's desk on 2026-12-30 were wiped by the next
30-minute rewrite.

**Rows come only from the record.** Valor appends a row for a wait or a
held question (`question` fact) whose note or claim names the person
(a `Desk:` line on someone else's desk), and nothing else. A row typed
onto Items, by a person or by another Claude, has a Key that is no Mac's:
Valor never rewrites it, closes it or delivers its answer. Its answer is
delivered nowhere even when its Key is a Mac's: a person's desk delivers
only answers on the rows the pass wrote for them. To put an item
on a desk, record it (2026-12-30: eight rows written straight onto a
desk's old grid were wiped by the next rewrite). On someone else's desk a
row with no `Type:` line is an Input card, and a recommendation on an
Input card is in its Context.

Feedback from anyone using a desk is a row on Valor's backlog Sheet; the
standard and its prompt change together in one commit, and each desk's
canvas takes the change by the fix-up prompt (Tom, 2026-12-29: "plan to
improve as feedback comes in from anyone using this").
A client's person's desk is written and read as the client's project's
Google account, on the Mac the client is placed on; once recorded as a
`board` fact about them, the watch passes each answer they give on a card
to the client's product room (`core/desk.py` `pass_on`).

## Tabs

- **Items**: the data. One running list: a row is appended when an item
  arrives and is never deleted or reordered by Valor; a closed row stays as
  the record of what was decided.
- **Desk**: the canvas, built only by Gemini in the Sheets side panel
  (Insert > Create a canvas) from the prompt, and the first tab, so it is
  what the person sees on opening the Sheet (Tom, #valor-dev, 2026-12-30).
  Works at a computer, not in the phone app.
- **At your computer** (Tom's Desk only): what waits on Tom at a computer,
  rewritten by the main Mac's watch every 30 minutes, for Yudame Tools'
  menu bar to read: each open card with a Copy, and each open row of the
  At Valor's Macs tab. Columns Key, Title, Project, Where (`Your computer`
  or the Mac), Link (the thread, the row's Context link, else the Sheet;
  a Slack link may be the bare `https://slack.com/archives/<C>/p<ts>`
  form), Since (`YYYY-MM-DD`); oldest first. Nobody types rows here.
  Tom's canvas shows it as written, read-only, at the top ("At your
  computer (N)", N the icon's count), each Macs row with its Step and
  Command from the Macs tab by Key; and on his canvas the cards with a Copy
  come first, so a project may show twice there (Tom, 2026-12-30: the icon
  "start[s] with the items … I can only run locally"). The prompt's "TOM'S
  DESK ONLY" section does both; it is left out of anyone else's desk.
  Gemini binds a tab to the rows holding values when it binds (blank
  formula results do not count; seen 2026-12-30: bound to 12 rows, a 13th
  missing), so both tabs carry a filler column added past Z, `AA1:
  =ARRAYFORMULA(ROW(A1:A1000)>0)`, outside the `A1:Z` the watch reads, and
  the canvas is bound to `A1:AA1000` of each (its columns A to F and A to I
  read, the filler ignored).

## Items columns

| Col | Header | Written by | Values |
|---|---|---|---|
| A | Key | Valor | unique, never changes; how every write finds its row |
| B | Card | Valor | on a Task row, the Key of its card; else blank |
| C | Updated | Valor | date Valor last changed the row |
| D | Urgent | Valor | Yes, No (see the rating below); blank counts as No |
| E | Important | Valor | Yes, No; blank counts as Yes |
| F | Order | Valor | number, lower first, within a label; blank after numbers |
| G | Type | Valor | Approve, Choose, Do, Input, Record, FYI, Task |
| H | Title | Valor | a few words |
| I | Question | Valor | the one question or action, in a sentence |
| J | Context | Valor | what the person needs to answer without opening anything else |
| K | Options | Valor | choices, `A \| B \| C` (Choose; an Approve card's recommendation and its stated alternative, else `Not yet`) |
| L | Proposed | Valor | the recommended choice, word for word one of the buttons |
| M | Then | Valor | what happens after the answer |
| N | Links | Valor | one per line, `Name: URL`; the thread first; a note's file as a `File:` line (a link, or a path: relative ones in the shared Valor folder) |
| O | Project | Valor | for the grouping and the filter |
| P | Copy | Valor | what the person does at a computer: a command to paste, the page or settings path; set means the item waits at their computer, with no card on their phone |
| Q | Asked since | Valor | date the item first waited on them |
| R | Closed | Valor | when Valor closes it as settled elsewhere: date and why |
| S | Answer | person | the button's exact text, `Other`, `Dismiss`, or Input's text |
| T | Note | person | free text |
| U | Done | person | checkbox, Task rows |
| V | Hand to | person | a name, when it is not theirs |
| W | Answered by | person | the canvas writes the desk owner's name |
| X | Answered at | person | ISO 8601 UTC |
| Y | Answered where | person | `Desk`; for a Record, the channel |
| Z | Label | formula | Do now, Delegate, Schedule, Drop; blank on Record, FYI, Task |
| AA | Section | formula | Now, Coming next, Bench, FYI; blank on Record, Task |
| AB | Status | formula | Open, Waiting on tasks, Answered, Handed, Dismissed, Done, Closed, FYI |
| AC | Open tasks | formula | a card's tasks not Done and not dismissed |

**Neither side overwrites the other.** The canvas writes only S–Y; Valor
writes only A–R. Two exceptions, so who, when and where hold for every
answer: a **Record** (a decision made elsewhere, which the canvas never
answers), and a card the person answered in their Slack DM (Y `Slack`), have
S, T, W, X and Y written by Valor. **Answered by is the
desk owner's name by design**: one Sheet per person, so the name the canvas
writes is the `{{NAME}}` the prompt was given.

**Z to AC are one formula each, in the header row, over whole columns**, so
an appended row gets them with nothing per row, and a row inserted at row 2
does not shift them (a formula over `A2:A` did, in the first test):

```
Z1:  =ARRAYFORMULA(IF(ROW(A:A)=1,"Label",IF(A:A="","",IF((G:G="Record")+(G:G="FYI")+(G:G="Task"),"",IF(D:D="Yes",IF(E:E="No","Delegate","Do now"),IF(E:E="No","Drop","Schedule"))))))
AA1: =ARRAYFORMULA(IF(ROW(A:A)=1,"Section",IF(A:A="","",IF(G:G="FYI","FYI",IF((Z:Z="Do now")+(Z:Z="Delegate"),"Now",IF(Z:Z="Schedule","Coming next",IF(Z:Z="Drop","Bench","")))))))
AB1: =ARRAYFORMULA(IF(ROW(A:A)=1,"Status",IF(A:A="","",IF(G:G="FYI","FYI",IF(R:R<>"","Closed",IF(S:S="Dismiss","Dismissed",IF(G:G="Task",IF(U:U=TRUE,"Done","Open"),IF(S:S<>"",IF(AC:AC>0,"Waiting on tasks","Answered"),IF(V:V<>"","Handed","Open")))))))))
AC1: =ARRAYFORMULA(IF(ROW(A:A)=1,"Open tasks",IF(A:A="","",IF(G:G="Task","",COUNTIFS(B:B,A:A,G:G,"Task",U:U,"<>TRUE",S:S,"<>Dismiss")))))
```
Validation: D and E Yes/No, G from its list above; U a checkbox. Row 1
frozen. The tab has 1000 rows: Gemini binds the canvas to the grid as it is
when built (`Items!A1:AC<rows>`), so appends stay inside it.

## Urgent and important

Every card (Approve, Choose, Do, Input) is rated twice, yes or no. **Valor
sets both** when it writes the card, from the item's source (the wait, the
held question, the thread, the backlog row), and re-rates on each refresh,
so a date coming due makes a card urgent. The person changes a rating by
saying so in a note; Valor re-rates the row and records why in Context.

- **Urgent: Yes** when work or a person is stopped on the answer now, or the
  item has a date within one working day of the person's own time zone.
  Otherwise No.
- **Important: Yes** when the answer moves one of the person's goals or
  dated commitments, touches a client, money, people, security or data, or
  is hard to undo. **No** when it is routine, easy to undo, and Valor's
  default would do.

The pair is the Eisenhower quadrant, which sets the card's label, its
section and its order:

| Urgent | Important | Label | Section | Tom's Desk Priority | What the card proposes |
|---|---|---|---|---|---|
| Yes | Yes | Do now | Now | 1 | the answer Valor recommends |
| Yes | No | Delegate | Now | 1 | the answer that takes it off them: Valor's default, or a name to hand it to |
| No | Yes | Schedule | Coming next | 2 | the answer Valor recommends; it may wait |
| No | No | Drop | Bench | 3 | `Dismiss` |

FYI rows are not rated and stay in the FYI section. The labels are the
matrix's own words: a busy reader knows them, and each one says what to do
with the card. Both urgent labels sit in Now, because on a desk "urgent"
means something is stopped on this person; a Delegate card is built to be
cleared in one tap, so it costs little to keep it there. Tom's Desk's
Priority 1/2/3 is already urgency ("1 when it blocks work now or has a date
within a day, 3 when nothing waits on it"), so it maps onto the quadrants
with no change in meaning; importance only splits 1 into Do now and
Delegate.

**Order of the cards**, the same as Tom's Desk's Slack cards (task
ccf4e86d): grouped by project, and within a project by label (Do now, Delegate,
Schedule, Drop), then Order, then Asked since, oldest first; projects come
in the order of their own first card by that same ranking. Every open card is in the walk, Now first
within each project; there is no cap on how many are in Now.

## Rules

- **Answers stay with their item.** Every write, Valor's and the canvas's,
  finds the row by Key at the moment of writing, never by row number.
- **What puts an item on a desk:** something waits on that person's decision
  or action: a wait or held question naming them, or "put it on my desk" in
  any thread. Valor writes the card whole (question, context, options,
  proposal, then, links, and the two ratings), so the person answers from
  the card alone.
- **What takes it off:** an answer (with every task done or dismissed),
  Dismiss, Hand to, or Valor closing it as settled elsewhere (R). It moves to
  Decided; the row stays.
- **Short list:** the rating keeps it short, not a cap. Only urgent cards
  are in Now; a Drop card proposes Dismiss, so it leaves in one tap. FYI is
  one line each, nothing to answer.
- **No bare dates or numbers in what can be tapped.** Valor writes cells as
  plain text (RAW), but the canvas stores a tapped "March 3" as a date
  number (seen in the test). Options and Proposed read as words ("Launch on
  March 3"); an Input card does not ask for a bare date or number.
- **Every card can be dismissed, nothing is deleted.** A card with tasks is
  not closed until each task is done or dismissed (Status Waiting on tasks).
- **An answer reaches the waiting task.** Valor reads S–Y by Key and
  delivers it where the item came from as the pair: the words the card
  showed and the button, option or words the person gave, verbatim, with
  who and when (`ledger.heard`). Only that pair is their decision, and it
  covers only what those words state; work needing more is a gap, not an
  approval, and is asked again (Tom, 2026-12-30).
- **A re-ask shows it is one.** A wait note's `Again: <the gap> | <link to
  the earlier ask>` line makes the row's Context start "Asked again: <the
  gap> (earlier: <link>)" (`desk.again`), so each re-ask links the one
  before.

## The canvas

From the board: its header and counts, card anatomy (question, context box,
link chips, one-tap options with the proposal tagged, Then line, note), task
list under the card, a Decided log with Undo, FYI. From Tom's Desk: one card
at a time, top first, grouped by project with the project named once,
"Card X of N", Previous and Next, Project filter. New: the label chip on
each card, the "Do now" count in the header, and a Label filter in place of
the board's Type filter. The prompt fixes every label, colour, empty state
and the cell each control writes.

## Making a desk

1. Make the Sheet with an Items tab as above (header row, Z1 to AC1,
   validation), owned by the account of that person's Workspace, shared with
   them as an editor (the canvas writes need edit access).
2. Open it in that account's browser, Insert > Create a canvas, paste
   `desk-standard-prompt.txt` with `{{NAME}}` replaced by the person's first
   name, send, leaving out its "TOM'S DESK ONLY" section
   except on Tom's Desk.
3. Gemini names the tab itself; rename it "Desk" and drag it first
   (double-click the tab, or the Sheets API's `updateSheetProperties`), and
   hide every old tab (never delete one). On a desk the watch keeps
   (`core/desk.py` `front`), its next pass does all three, renaming a grid
   tab already called Desk to "Desk (old)" and hiding each `(old)` tab.
4. Check the result against the checklist; if anything differs, send the
   fix-up prompt with the differing lines.

## Checklist

1. Tab named "Desk", the first tab, every old tab hidden; header reads "{{NAME}}'s desk" with the initial square
   and the three chips (Needs, Do now, Decided), no Add button.
2. Project and Label filters; "Card X of N"; one card shows, Previous/Next.
3. One project's cards come together, Do now, Delegate, Schedule, Drop;
   the project whose own first card ranks highest comes first; Records, FYI
   and Tasks never show as cards. On Tom's Desk this holds after the Copy
   cards, which come first (line 11), so a project may show twice there.
4. Above the card, the project's name and "X of N in this project"; the
   card shows the label chip in its colour, the Type chip, waiting days,
   Question, Context box, link chips, Copy box when there is one.
5. Options as one-tap buttons in two columns, "Proposed" tag on the proposal
   (Dismiss too, on a Drop card), then Other and Dismiss; Approve and Do show
   their defaults when Options is empty; Input shows a text box and Send.
6. Tapping a choice writes S and W/X/Y on that row only, and the next card
   shows with the "Saved" toast and Undo.
7. A card with an open task shows its tasks; ticking writes U; it stays as
   "Waiting on N tasks" after an answer.
8. Decided lists answers with by · when · where and Undo only for Desk
   answers; FYI one line each.
9. Empty states read as in the prompt.
10. A row appended at the bottom of Items appears without a rebuild; with
    rows sorted under the open canvas, an answer still lands on its Key's row.
11. Tom's Desk only: "At your computer (N)" above the filters lists that
    tab's rows key for key in its order, with a Macs row's Step and Command;
    the first card is one with a Copy, chipped "At your computer"; the panel
    writes nothing.

## Fix-up prompt

Paste in the same Gemini chat, listing the checklist lines that failed:

> The Desk canvas differs from the spec in my first message. Change only
> these, exactly as that spec says, and leave everything else as it is:
> [the failing checklist lines, each with what you see instead]. Also
> confirm: it reads Items open-ended from row 2; every write finds its row
> by Key at the moment of writing; it writes only S to Y.
