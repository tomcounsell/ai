# The desk standard

One Google Sheet per person, of what waits on them: decisions, approvals,
things to do, and the record of what they decided. The same Sheet serves one
person or each lead of a team (one Sheet each, each holding only their own
rows). Started from a client executive's decision board, with Tom's Desk's
one-card-at-a-time view, filters and delivery of answers (Tom, #valor-product,
2026-12-28). The canvas is rebuilt with `desk-standard-prompt.txt`.

## Tabs

- **Items**: the data. One running list: a row is appended when an item
  arrives and is never deleted or reordered by Valor; a closed row stays as
  the record of what was decided.
- **Desk**: the canvas, built only by Gemini in the Sheets side panel
  (Insert > Create a canvas) from the prompt. Works at a computer, not in the
  phone app.

## Items columns

| Col | Header | Written by | Values |
|---|---|---|---|
| A | Key | Valor | unique, never changes; how every write finds its row |
| B | Card | Valor | on a Task row, the Key of its card; else blank |
| C | Updated | Valor | date Valor last changed the row |
| D | Section | Valor | Now, Coming next, Bench, FYI |
| E | Order | Valor | number, lower first |
| F | Type | Valor | Approve, Choose, Do, Input, Record, FYI, Task |
| G | Title | Valor | a few words |
| H | Question | Valor | the one question or action, in a sentence |
| I | Context | Valor | what the person needs to answer without opening anything else |
| J | Options | Valor | choices, `A \| B \| C` (Choose; optional for Approve and Do) |
| K | Proposed | Valor | the recommended choice, word for word one of the options |
| L | Then | Valor | what happens after the answer |
| M | Links | Valor | one per line, `Label: URL`; the thread first |
| N | Project | Valor | for the filter |
| O | Copy | Valor | text the person may need to paste: a command, an address |
| P | Asked since | Valor | date the item first waited on them |
| Q | Closed | Valor | when Valor closes it as settled elsewhere: date and why |
| R | Answer | person | the choice's exact text, `Other`, `Dismiss`, or Input's text |
| S | Note | person | free text |
| T | Done | person | checkbox, Task rows |
| U | Hand to | person | a name, when it is not theirs |
| V | Answered by | person | the canvas writes the desk owner's name |
| W | Answered at | person | ISO 8601 UTC |
| X | Answered where | person | `Desk`; for a Record, the channel |
| Y | Status | formula | Open, Waiting on tasks, Answered, Handed, Dismissed, Done, Closed, FYI |
| Z | Open tasks | formula | a card's tasks not Done and not dismissed |

**Neither side overwrites the other.** The canvas writes only R–X; Valor
writes only A–Q. One exception: a **Record** (a decision made elsewhere, such
as in a Slack DM, which the canvas never answers) has R, S, V, W and X written
by Valor, so who, when and where hold for every answer. **Answered by is the
desk owner's name by design**: one Sheet per person, so the name the canvas
writes is the `{{NAME}}` the prompt was given.

**Y and Z are one formula each, in the header row, over whole columns**, so
an appended row gets them with nothing per row, and a row inserted at row 2
does not shift them (a formula over `A2:A` did, in the test):

```
Y1: =ARRAYFORMULA(IF(ROW(A:A)=1,"Status",IF(A:A="","",IF((F:F="FYI")+(D:D="FYI"),"FYI",IF(Q:Q<>"","Closed",IF(R:R="Dismiss","Dismissed",IF(F:F="Task",IF(T:T=TRUE,"Done","Open"),IF(R:R<>"",IF(Z:Z>0,"Waiting on tasks","Answered"),IF(U:U<>"","Handed","Open")))))))))
Z1: =ARRAYFORMULA(IF(ROW(A:A)=1,"Open tasks",IF(A:A="","",IF(F:F="Task","",COUNTIFS(B:B,A:A,F:F,"Task",T:T,"<>TRUE",R:R,"<>Dismiss")))))
```
Validation: D and F from their lists above; T a checkbox. Row 1 frozen. The
tab has 1000 rows: Gemini binds the canvas to the grid as it is when built
(`Items!A1:Z<rows>`), so appends stay inside it.

## Rules

- **Answers stay with their item.** Every write, Valor's and the canvas's,
  finds the row by Key at the moment of writing, never by row number.
- **What puts an item on a desk:** something waits on that person's decision
  or action: a wait or held question naming them, or "put it on my desk" in
  any thread. Valor writes the card whole (question, context, options,
  proposal, then, links), so the person answers from the card alone.
- **What takes it off:** an answer (with every task done or dismissed),
  Dismiss, Hand to, or Valor closing it as settled elsewhere (Q). It moves to
  Decided; the row stays.
- **Short list:** at most 5 open cards in Now; the rest wait in Coming next
  and Bench, which Valor promotes as Now empties. FYI is one line each,
  nothing to answer.
- **No bare dates or numbers in what can be tapped.** Valor writes cells as
  plain text (RAW), but the canvas stores a tapped "March 3" as a date
  number (seen in the test). Options and Proposed read as words ("Launch on
  March 3"); an Input card does not ask for a bare date or number.
- **Every card can be dismissed, nothing is deleted.** A card with tasks is
  not closed until each task is done or dismissed (Status Waiting on tasks).
- **An answer reaches the waiting task.** Valor reads R–X by Key and acts on
  it as the person's reply where the item came from.

## The canvas

From the board: its header and counts, card anatomy (question, context box,
link chips, one-tap options with the proposal tagged, Then line, note), task
list under the card, Coming next & Bench folded, a Decided log with Undo, FYI.
From Tom's Desk: one Now card at a time, top first, "Card X of N", Previous
and Next, Project and Type filters. The prompt fixes every label, colour,
empty state and the cell each control writes.

## Making a desk

1. Make the Sheet with an Items tab as above (header row, Y1 and Z1,
   validation), owned by the account of that person's Workspace, shared with
   them as an editor (the canvas writes need edit access).
2. Open it in that account's browser, Insert > Create a canvas, paste
   `desk-standard-prompt.txt` with `{{NAME}}` replaced by the person's first
   name, send.
3. Gemini names the tab itself; rename it "Desk" (double-click the tab, or
   the Sheets API's `updateSheetProperties`).
4. Check the result against the checklist; if anything differs, send the
   fix-up prompt with the differing lines.

## Checklist

1. Tab named "Desk"; header reads "{{NAME}}'s desk" with the initial square
   and the three chips (Needs, Decided, Coming), no Add button.
2. Project and Type filters; "Card X of N"; one card shows, Previous/Next.
3. The first card is the lowest Order in Now; Records, FYI and Tasks never
   show as cards.
4. Card shows Type and Project chips, waiting days, Question, Context box,
   link chips, Copy box when there is one.
5. Options as one-tap buttons in two columns, "Proposed" tag on the proposal,
   then Other and Dismiss; Approve and Do show their defaults when Options is
   empty; Input shows a text box and Send.
6. Tapping a choice writes R and V/W/X on that row only, and the next card
   shows with the "Saved" toast and Undo.
7. A card with an open task shows its tasks; ticking writes T; it stays as
   "Waiting on N tasks" after an answer.
8. Coming next & Bench is folded; Decided lists answers with by · when ·
   where and Undo only for Desk answers; FYI one line each.
9. Empty states read as in the prompt.
10. A row appended at the bottom of Items appears without a rebuild; with
    rows sorted under the open canvas, an answer still lands on its Key's row.

## Fix-up prompt

Paste in the same Gemini chat, listing the checklist lines that failed:

> The Desk canvas differs from the spec in my first message. Change only
> these, exactly as that spec says, and leave everything else as it is:
> [the failing checklist lines, each with what you see instead]. Also
> confirm: it reads Items open-ended from row 2; every write finds its row
> by Key at the moment of writing; it writes only R to X.
