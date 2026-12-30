# The Desk canvas opens on what waits at Tom's computer

Tom, Telegram DM 2026-12-30 (voice notes 12394, 12396): a click on Yudame Tools'
menu-bar icon goes to the Desk canvas "and start[s] with the items … I can only run
locally, on my computer", in the default browser. The app's click (task 3643ed33,
merged on yudame-tools main, not yet released) already opens
`…/edit#gid=<the "Desk" tab>` in the default browser, the tab found by its title.

## What was found

- **A link parameter is not relied on** (assumed, not tried: the canvas runs in a
  frame of Sheets' own, and no Gemini canvas is documented to read the page's
  link). So the canvas itself starts there, and **the app's link does not change**.
  Since the canvas works only at a computer, starting there is right however it is
  opened.
- **The icon counts 11 today; the canvas shows 1 of them.** The "At your computer"
  tab (what the icon counts) holds every open Copy card from Items (1) and every
  open row of the At Valor's Macs tab (10, the oldest from 14 Dec). The canvas reads
  Items only, and the standard says the Macs tab is "not on the canvas". Sorting
  Copy cards first alone would answer 1 of the 11.

## What will be built

1. **`docs/desk-standard-prompt.txt`: a block for Tom's Desk only** (marked, kept
   out of anyone else's desk), at the top of the layout, under the header. It is
   read-only: it writes nothing (Tom asked to start on these items, not to close
   them there; a watch row keyed `<Mac>:<need>` marked done would be re-added by
   `desk.reconcile` within 30 minutes anyway).
   - **"At your computer (N)"**, a panel listing, oldest first, the same items the
     icon counts, by `desk_answer.publish_computer`'s rule written out:
     - each Items row with Type Approve, Choose, Do or Input, Copy (P) not blank,
       Answer (S), Hand to (V) and Closed (R) blank, and none of the words tax,
       taxes, VAT, IRS, HMRC (whole words, any case) in Question, Context or
       Project (`desk_answer._open(computer=True)`, `TAX`);
     - each row of the tab "At Valor's Macs" (columns by header name: Mac, Step,
       Command, Why, Status, Added, Done, Context, Key) whose Status, trimmed and
       in any case, is not `done`, and whose Step or Why is not blank
       (`desk._open`).
   - A Macs line: "On <Mac>: <Why or Step>", the Step, waiting days from Added,
     its Command in a Copy box, its Context as a link chip when it is a URL.
   - A card line: its Title and "card below"; it is answered on its card.
   - **The card stack starts with the Copy cards** (the usual ranking among
     themselves, each project together), then the rest as now. A Copy card's top
     line carries a chip "At your computer". This bends, for Tom's Desk only, the
     rule that one project's cards always come together (a project may show in the
     Copy group and again later); the prompt and `docs/desk-standard.md` say so, so
     a later regeneration keeps it.
   - Empty panel: not shown.
   - **Known difference from the icon:** a Copy card answered in Slack but not yet
     written to its row (`_answers` on the latest Slack answer) still shows on the
     canvas until the next watch run. Copy cards get no Slack card, so this needs
     an old card from before 2026-12-30; accepted.
2. **Regenerate Tom's canvas** in Valor's browser (valor@yuda.me), Gemini panel:
   the fix-up prompt in the existing Desk canvas's chat with the new block, so the
   tab and its id stay; else a fresh canvas renamed "Desk" (the app finds it by
   title) and the old one renamed "Old desk". Check against the checklist plus the
   new lines.
3. **Confirm in Valor's browser** by opening the exact link the app opens: the
   panel is first, its rows are the tab's rows key for key, and the first card is a
   Copy card.
4. **Docs**: `docs/desk-standard.md` (Tom's Desk's tabs and canvas: the Macs tab is
   shown read-only on Tom's canvas; the project-grouping exception; checklist
   lines) and the toms-desk skill.
5. **Release**: start a yudame-tools task (`valor-record act start --project
   yudame-tools`) to publish the next release from main with its `release` skill,
   carrying the icon; if the start is refused again, the delivery carries that
   instruction word for word for the chat session to start. Tom's copy checks every
   4 hours (`SUScheduledCheckInterval` 14400, v0.4.0) and installs after 5 idle
   minutes, or once the update has waited 24 hours: he sees the icon within about 4
   hours of the release if he steps away from the Mac, at most about a day and 4
   hours, or at once with Check for Updates.

## Out of scope

The app's code; other people's desks (their canvases keep the standard as is); any
write from the panel; the watch's 30-minute rewrite of the "At your computer" tab.

## Tests

- `tests/test_desk_answer.py`: the prompt's Tom's-Desk block states the rule of
  `publish_computer`: the Macs status word is `desk.CLOSED` compared trimmed and in
  any case, with Step or Why present; every `TAX` word is named; Answer, Hand to and
  Closed blank; Copy cards first with the grouping exception stated; and the block
  names no write to "At Valor's Macs".
- In the browser (step 3): the panel's rows match the tab key for key on today's
  data (11); Copy card first; nothing written (the Macs tab unchanged after the
  check). Full suite run.

No check, gate or approval step is added; no governance grant is needed.
