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

1. **Unknown first: can a canvas read a second tab?** In Valor's browser, in the
   existing Desk canvas's Gemini chat, ask it to also read "At your computer" and
   show its row count; check the count against the tab (11 today). If it cannot,
   the fallback is the card order below plus, under the header, a chip "At your
   computer (N)" linking to that tab (`#gid=` of "At your computer"), N being
   the number of Copy cards in the stack; the delivery says the Macs steps are a
   tap away, not on the canvas.
2. **`docs/desk-standard-prompt.txt`: a block for Tom's Desk only** (marked, kept
   out of anyone else's desk), at the top of the layout, under the header,
   read-only (it writes nothing; Tom asked to start on these items, and a watch
   row keyed `<Mac>:<need>` marked done would be re-added by `desk.reconcile`):
   - **"At your computer (N)"**: the rows of the tab "At your computer" as
     written (Key, Title, Project, Where, Link, Since), in its order, N its rows
     with a Key. One mechanism: `publish_computer` decides what is on it, the
     canvas only shows it, so the panel and the icon agree by construction.
   - A row whose Key is on "At Valor's Macs" (joined by Key only): its Title, the
     Step and the Command in a Copy box from that row, waiting days from Since,
     Link as a chip. Any other row: its Title, Link as a chip, and "card below"
     when an Items card with that Key is in the card stack.
   - Empty tab: no panel.
   - **The card stack starts with the Copy cards** (Copy (P) not blank, picked by
     Status as every card is; the usual ranking among themselves, each project
     together), then the rest as now; a Copy card's top line carries a chip "At
     your computer". The general sentence "Cards of one Project (O) always come
     together" stays as it is (`tests/test_desk_answer.py:998` keeps passing);
     the block adds the exception for Tom's Desk, that a project may show in the
     Copy group and again later, and `docs/desk-standard.md` says so, so a later
     regeneration keeps it.
   - **Accepted difference:** the stack picks by Status, the tab by
     `publish_computer`. A Copy card waiting on tasks, or with a tax word, leads
     the stack but is not on the panel (tax items stay off the icon's list, Tom's
     "no reminders about them"; the canvas showed them before and still does).
     The panel's "card below" is shown only when the Key is in the stack, so it
     is never wrong.
3. **Regenerate Tom's canvas** in that same chat with the fix-up prompt and the
   new block, so the tab and its id stay; else a fresh canvas renamed "Desk" (the
   app finds it by title) and the old one renamed "Old desk". Check against the
   checklist plus the new lines.
4. **Confirm in Valor's browser** by opening the exact link the app opens: the
   panel is first, its rows are the tab's key for key, the first card is a Copy
   card, nothing written (the Macs tab and Items unchanged).
5. **Docs**: `docs/desk-standard.md` (Tom's Desk's tabs and canvas: the "At your
   computer" tab shown read-only on Tom's canvas; the grouping exception;
   checklist lines) and the toms-desk skill.
6. **Release**: start a yudame-tools task (`valor-record act start --project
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

- `tests/test_desk_answer.py`: the prompt's Tom's-Desk block names the tab
  `desk.COMPUTER` and its columns (`desk.COMPUTER_HEADER`) as what the panel shows,
  joins `desk.MACS` by Key only, names no write, and states the Copy-first
  exception; the existing assertion that one project's cards come together still
  holds.
- In the browser (step 4): the panel's rows match the tab key for key on today's
  data; Copy card first; nothing written. Full suite run.

No check, gate or approval step is added; no governance grant is needed.
