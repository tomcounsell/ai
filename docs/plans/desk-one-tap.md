# Tom's Desk, answered with one tap

Tom, 2026-12-29: answer an item with one tap on his iPhone, Valor has the
answer within seconds, and the next open item appears by itself. It replaces
the Claude widget and its web page, which kept answers in their own store.

## What was found

- **Writing and reading.** The main Mac's watch rewrites "At Tom's laptop"
  every 30 minutes from each Mac's asks file. It reads the Decision column,
  and each Mac delivers its own on its next run (`desk.deliver`): up to 30
  minutes on the main Mac, about an hour on another.
- **Slack.** Valor is a user account acting through an internal Slack app: a
  Socket Mode app token and a user token, no bot token.
- **Public endpoint.** None. Every kernel port is on 127.0.0.1, and Tailscale
  has no serve or funnel configured on the main Mac.

## What is built

1. **`record_desk_answer`** (`core/desk_answer.py`), the one function a front
   end calls: approve, no, later or note. The answer is a `desk.answered` row
   (key, choice, words, by, source). The same choice twice is a no-op. It
   returns the next open item by priority, then age.
2. **Ten seconds to undo**, then `settle` writes the Decision cell and passes
   the answer on by the existing `desk.deliver`. An undo never has to recall
   work that has begun.
3. **Another Mac's item** goes to its ledger over ssh (`core desk answered`,
   the way `core receive` works). If that fails, the Decision cell carries it
   as before.
4. **Later** is no decision: nothing is written on the Sheet and no task is
   woken. The item is offered again the next day.
5. **Slack cards** (`bridges/slack/cards.py`): one open card at a time in
   Tom's DM, with Approve, No, Later and Answer in words, then the answer
   with Undo.
6. **Left off the cards:** tax items (Tom: "Skip every tax item"), and the
   steps at Valor's Macs, which can't be done from a phone.

## Exceptions, on Tom's ask of 2026-12-29

- The cards are the one thing the bridge posts that no session wrote
  ("No routine or system should be impersonating you", 2026-11-01). Their
  words are the item's own, written by the session that asked.
- No check, gate or limit is added. A tap counts only from Tom's own Slack
  ids, as his reactions already do.

## Before merging

The main Mac's Slack app needs Interactivity switched on (`python -m
bridges.slack manifest` has it). No new scope. Slack's docs do not say whether
buttons on a message posted with a user token send their taps to the app, so
one test card is tapped first.

Done when Tom has answered a real item from his phone, recorded here with the
date and the seconds the bridge's log gives.
