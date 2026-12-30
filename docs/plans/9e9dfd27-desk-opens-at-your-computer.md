# The Desk canvas opens on what waits at Tom's computer

Tom, Telegram DM 2026-12-30 (voice notes 12394, 12396): a click on Yudame Tools'
menu-bar icon goes to the Desk canvas "and start[s] with the items … I can only run
locally, on my computer", in the default browser. The app's click (task 3643ed33,
merged on yudame-tools main, not yet released) already opens
`…/edit#gid=<the "Desk" tab>` in the default browser, the tab found by its title.

## What was found

- **A link parameter is not relied on** (assumed, not tried: the canvas runs in a
  frame of Sheets' own, and no Gemini canvas is documented to read the page's
  link). So the
  canvas itself starts there, and **the app's link does not change**. Since the
  canvas works only at a computer, starting there is right however it is opened.
- **The icon counts 11 today; the canvas shows 1 of them.** The "At your computer"
  tab (what the icon counts) holds every open Copy card from Items (1) and every
  open row of the At Valor's Macs tab (10, the oldest from 14 Dec). The canvas reads
  Items only, and the standard says the Macs tab is "not on the canvas". Sorting
  Copy cards first alone would answer 1 of the 11.

## What will be built

1. **`docs/desk-standard-prompt.txt`: a block for Tom's Desk only** (marked, kept
   out of anyone else's desk), added at the top of the layout, under the header:
   - **"At your computer (N)"**, a panel listing, oldest first, each Items card row
     with Copy set and Status Open or Waiting on tasks, and each row of the tab
     "At Valor's Macs" whose Status is `to do` (columns found by their header
     names: Mac, Step, Command, Why, Status, Added, Done, Context, Key). N is the
     icon's number, by the same rule as `desk_answer.publish_computer`.
   - A Macs line: "On <Mac>: <Why or Step>", the Step, waiting days from Added,
     its Command in a Copy box, its Context as a link chip when it is a URL, and a
     **Done** button that writes, on the Macs row whose Key matches at that moment,
     Status `done` and Done today (`YYYY-MM-DD`); a toast with Undo writes back
     `to do` and blank. Nothing else on that tab is written.
   - A card line: its Title and "card below"; it is answered on its card.
   - **The card stack starts with the Copy cards** (by the usual ranking among
     themselves, each project together), then the rest as now. A Copy card's top
     line carries a chip "At your computer".
   - Empty panel: not shown.
2. **Regenerate Tom's canvas** in Valor's browser (valor@yuda.me), Gemini panel:
   the fix-up prompt in the existing Desk canvas's chat with the new block, so the
   tab and its id stay; else a fresh canvas renamed "Desk" (the app finds it by
   title) and the old one renamed "Old desk". Check against the checklist plus the
   new lines.
3. **Confirm in Valor's browser** by opening the exact link the app opens: the
   panel is first with N equal to the tab's row count, the first card is a Copy
   card. One Done on a Macs row, checked on the tab, then Undo, checked again.
4. **Docs**: `docs/desk-standard.md` (Tom's Desk's tabs, canvas, checklist lines),
   the toms-desk skill (the Macs tab is now on the canvas; Tom can tick a step
   done there), `core/desk.py`'s module docstring line on who closes a Macs row.
5. **Release**: start a yudame-tools task (`valor-record act start --project
   yudame-tools`) to publish the next release from main with its `release` skill,
   carrying the icon; if the start is refused again, the delivery carries that
   instruction word for word for the chat session to start. Tom's copy checks every
   4 hours and installs while he is away from the Mac, so he sees the icon within
   about 4 hours of the release being published (sooner with Check for Updates).

## Out of scope

The app's code; other people's desks (their canvases keep the standard as is); the
watch's 30-minute rewrite of the "At your computer" tab (the icon lags a Done by up to
30 minutes); marking Items cards done from the panel (their card does it).

## Tests

- `tests/test_desk_answer.py`: the prompt's Tom's-Desk block names the Macs tab's
  `desk.TODO` and `desk.CLOSED` values exactly, writes only Status and Done there by
  Key, and puts Copy cards first, so the canvas and `publish_computer` keep one rule.
- In the browser (step 3): N matches the tab; Copy card first; Done and Undo land on
  the Key's row only; a desk with no Copy card and no open step shows no panel (read
  from the rule, as Tom's has both). Full suite run.

No check, gate or approval step is added; no governance grant is needed.
