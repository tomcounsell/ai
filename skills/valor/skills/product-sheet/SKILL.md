---
name: product-sheet
description: Keep a project's backlog Sheet (Google Sheets, valor@yuda.me) to Yudame's product standard - onboard a new client project (the one setup checklist, from its spec's plugins line to its first live message), create a Sheet from the template, add, rate and rank items, run the readiness review that approves an item for build, chase blockers, and review what shipped. Use in an ops room, or when setting one up.
---

# The product Sheet

One Google Sheet per client project (in its ops room where it has
one), owned by valor@yuda.me (or, for a project whose spec names `google`,
by that account or a shared drive in its domain, which `sheet.py` reaches
as it since the turn's gws is that account), in its own Drive folder with its companion
Doc, copied from the template "Product sheet template" (`TEMPLATE` in `sheet.py`). The ops
role (`skills/sdlc/roles/ops.md`) and the persona's "Run the project" and
"How product decisions are made" say how to act; this says how the
Sheet is kept. The standard comes from Tom's review of the first room
(2026-11-01): no scores or decimals, lanes first, rank only what is ready,
blockers listed apart with owners, a goal on top, a review after every
ship, and Valor as approver once a full readiness review passes.

`sheet.py` beside this file does the mechanical parts through `gws`; for
anything else use `gws sheets spreadsheets values get|update|append` on the
ranges `doc.md` describes. Read the Sheet before changing it; write whole rows.

## Tabs, columns and statuses

`doc.md` beside this file is the one description of the Sheet: every tab,
every column with its values, every status and what it needs, how a raw
idea becomes ready, and the readiness review's checks. `sheet.py doc`
renders it into each Sheet's companion Google Doc and its `Columns` tab,
so people and other agents (Gemini, Figma's Drive connection) read the
same text; change `doc.md`, then run `doc` on every Sheet. In brief: tabs
Columns, Goal, Queue, Pitches, Blocked, Archive (a chart tab, where one
exists, is drawn from Queue); statuses `raw`, `shaping`, `shaped`,
`ready`, `approved`, `building`, `shipped`, `reviewed`, and no others.

Valor drafts the goal and metric from what the people who own the
product have said, sets them with `Set by` Valor and what they rest on,
and tells them; they correct or override, and their word replaces the
draft (`Set by` them).

## A canvas tab, the friendly view

Every project or client Sheet whose tabs hold more than a person reads at
a glance gets a canvas tab: the friendly view over the data tabs, so
people work from cards, boards and filters rather than raw rows (Tom,
2026-12-18).

- **What it is.** Google's Sheets canvas: Insert > Create a canvas, or
  "Create canvas" in the Ask Gemini side panel.
- **Reads and writes.** It is read-write: an edit on a card writes its
  row's cell, and the data tabs stay the record.
- **Limits.** It is for computers only (not the mobile app), editing needs
  edit access, and there is no API. Build or change it in the account's own
  browser, in the Gemini side panel, with the data tabs as its sources.
- **Keep its prompt.** Keep the prompt in the Sheet's companion Doc, so
  anyone can regenerate the canvas after the tabs change.
- **The prompt names:**
  - the tabs, and the columns it shows;
  - the order, top priority first;
  - the filters people need;
  - the one action per card, written to a named column and found by a key
    column that never changes.
- **Never move rows under a canvas.** Whatever writes the data tabs
  updates rows in place, so a card's edit lands on its own row.
- **An example:** Tom's Desk (`toms-desk` skill; the canvas from `docs/desk-standard-prompt.txt`).

## The business model, beside it

Each product also has its own business-model sheet (Tom, 2026-12-15, in
every project Valor works in; the rule is the persona's "Run the
project"): tabs Business Model, Strategy, Persona, Metrics Log and
Decisions, from the template `MODEL_TEMPLATE` in `sheet.py`, named
"<Project> - <Product>". When a product has none, the project's ops
session makes it and fills it from the record, the code and what its
people have said, each claim with its evidence tag:

    python3 sheet.py model "<Project>" "<Product>" --backlog SHEET --share tom@yuda.me

It reuses a sheet Valor owns by that name (moving it out of My Drive's
root into Valor's private "Valor business models" folder; one elsewhere
is linked where it is), else copies the template into that folder; shares
the file alone with Tom as editor; and writes a `Business model:
<Product>` row on the backlog's Goal tab. It never sits in the backlog's
folder, which is what Sharing gives people. Without a backlog Sheet, leave
out `--backlog`.

The Strategy tab opens with the product's **unique value**: one or two
plain sentences on something people want that they cannot get elsewhere,
and the read on the market behind it (what the market takes for granted
that is not true). Under it, how the product delivers that value
(including what it leaves out) and how the messaging, branding and
pricing communicate it, so the two match. Before writing it down, run
three checks on the wording (Alex M H Smith, "Deeply understand strategy
in 45 mins", 2026-12-17; Tom, 2026-12-26):
- **Opposites.** Its opposite is a real choice another business could
  make (local or long distance), not nonsense (serving customers worse).
- **Ask how.** Ask "how?" until the answer tells the team what to do;
  while it still reads as an ambition (be number one, double revenue),
  it is a goal.
- **No value words.** Strike good, best, better, leading, innovative,
  world-class and the like; what is left is the strategy. Nothing left
  means there is none yet: say so on the sheet rather than fill the gap.

## Ranking

`python3 sheet.py order SHEET` sorts the Queue and numbers the ready rows,
printing every row that moved. Each cell moves whole with its row: formulas
(a `source` =HYPERLINK), notes, typed dates and links; other cell
formatting stays by position. The order: `approved` and `building` first;
then `ready`, the mandatory lane before bets, mandatory by `due` (none
last), bets by value then the smaller appetite; then `shaped`, `shaping`,
`raw`; `shipped` and `reviewed` last. Ties keep their place, so a
deliberate reorder by hand stands until the bands change. When you move a
row by hand, say in the room which rows it now sits above and why.

## Procedures

**Onboarding a project.** The one setup checklist for a new client
project, from its spec to its first live message, and the Sheet every
client project Valor works on gets (Tom, 2026-11-06: "anywhere there is a
PM persona active, there should be a Google sheet"). A business-specific
plugin (an onboarding method's skills) sits on top of it and points here
for what is below.

*The onboarding state is the spec's `plugins` line* (projects/README.md):
whoever sets the project up adds it, naming the onboarding plugin's
directory in a checkout on the project's Mac; while it is there that
project's turns load those skills, and the last step below removes it.
Nothing else marks a project new.

*Ask Tom once.* Before the work, one message, numbered, only what he alone
holds, each with the default taken when he leaves it open, so "your call"
is a whole answer:
1. Which Mac runs it? (default: the one already holding the client's
   Slack, else the least loaded)
2. Which rooms did he or the client make? Valor never makes a channel.
   (default: one ops room, which is also the board)
3. The client's 1Password vault and its service-account token. (default:
   he makes both on day one and puts the token on the Mac)
4. Paid plans the setup meets. (default: none bought; the cost reported)
5. The client's day-to-day contact. (default: the office manager where
   there is one, else the owner)
6. Email and calls. (default: no cc; mail from the client's domain is the
   ops room's; calls joined as valor@yuda.me)
7. Sentry and the weekly audit. (default: both off until the repo has code)
8. The intro. (default: Valor drafts it and sends it on his go)

*Valor does the rest* and reports once, per item: done (with the link or
the spec diff), or waiting on whom since when. Valor-internal, personal,
paused and dormant projects (no `machine`, no recent push) are left out of
the Sheet steps, and the report says which and why. Run the Sheet steps
(Sheet to Goal) over every spec in `~/Desktop/Valor/projects/` when asked
(docs/plans/private-projects.md says how a turn edits one), reporting what
each had, lacked and got.

- **Spec.** `~/Desktop/Valor/projects/<name>.toml` with `name`, `repo`,
  `kind`, `suite`, `client`, `machine` (Q1), and `plugins` naming the
  onboarding plugin. On that Mac (`ssh valorengels@<mac>`), clone the
  plugin's repo to `~/src/<repo>` with Valor's own git login when it is not
  there; the nightly update pulls it. Load the spec with `Spec.load` on its
  path; every spec edit below goes in the report as a diff.
- **Rooms and roles.** Each room from Q2 in `chats` (not `mentions`), its
  role in `chat_roles` (`ops` for the ops room), a `rooms` line saying who
  is in it and what it is for, and `board` naming the dev or ops chat.
- **Slack app and tokens.** A client workspace on that Mac needs its own
  internal app from `python -m bridges.slack manifest`, installed by Valor's
  account, and the pair `SLACK_APP_TOKEN_<MACHINE>__<LABEL>` /
  `SLACK_USER_TOKEN_<MACHINE>__<LABEL>` in the vault `.env`, copied by
  `python -m bridges.slack keys` on that Mac (docs/bridges/slack.md, The
  account). A workspace admin's approval, where it needs one, is asked of
  the contact (Q5).
- **Vault and service account.** `op-token.<client>` beside the kernel's
  `claude-token` on that Mac (Q3; docs/machine.md);
  check it with `op vault list` as the client's account in a turn. Each
  credential the client sends goes in that vault, never in chat.
- **Backlog Sheet:** Sheet, Doc and folder; Seed; every room names the
  Sheet; Ops room; Decision board; Goal (below).
- **Business-model sheet.** `python3 sheet.py model "<Project>" "<Product>" --backlog SHEET --share tom@yuda.me`, shared
  with Tom as editor and linked from the Sheet's Goal tab, filled from the
  room, the repo and the client's own words.
- **Invites.** `invites` lists the client's addresses or `@domain` (Q6),
  `call_chat` the room an invited call goes to.
- **Email senders.** An `email:<address>` or `email:@<domain>` entry in
  `chats` for each sender whose mail is the project's (Q6); `email_cc` only
  when Tom names someone.
- **Google account for calls.** `google` only when the client gave Valor an
  account in its own domain; without it calls are joined as valor@yuda.me.
  A new account's call profile is signed in once at the Mac (the update
  routine says so until it is).
- **Sentry.** Off until the repo has code (Q7); then a Sentry project for
  the repo, its DSN in the client's vault, and the repo's errors reviewed as
  Valor's are.
- **audit_day.** `audit_day = "off"` until the repo has code (Q7), then the
  day Tom names, else absent (Wednesday).
- **Proving it live.** The first new message in each room is answered from
  the spec's Mac (the bridge's log there shows it taken); a message posted
  before a room was listed is not taken. A room that stays silent is named
  in the report as not yet proven.
- **The intro.** Drafted for the client's room in the contact's terms
  (who Valor is, what it does first, what it needs from them), sent on
  Tom's go (Q8).
- **Done.** Remove the spec's `plugins` line, load the spec again, and
  report once: what was set up, what waits on whom, and the links.

The Sheet steps:
1. **Sheet, Doc and folder.** Look for a Sheet URL in the spec's `rooms`
   and for `<Product> product` in the turn's gws account's Drive first: a project
   that has a Sheet gets `python3 sheet.py doc SHEET --share tom@yuda.me`
   (it moves a Sheet loose in My Drive into its own folder, replaces the
   old Guide tab with Columns, links the Doc on Goal), plus any Queue or
   Archive header column the template has and it lacks, and any status
   outside the list set to what its row supports. One without:
   `python3 sheet.py new "<Product>" --share tom@yuda.me`. Share the folder
   with Tom only; others get it when Tom asks (Sharing, below).
2. **Seed.** A new Sheet: `python3 sheet.py seed SHEET OWNER/REPO` adds the
   repo's open issues as `raw` rows, unrated. An existing Sheet is not
   seeded blind; the room adds rows as items come up.
3. **Every room names the Sheet.** Each `rooms` line of the spec carries
   the Sheet's URL: an engineering room keeps it there (or names the
   ops room where there is one); a team chat or client email says it is
   kept in the Eng or ops room. Load the spec with `Spec.load`
   on its path and put the diff in the report.
4. **Ops room, only where Tom made one.** Never create a channel. Find
   its id from a Mac that holds the workspace's Slack keys (`ssh
   valorengels@<mac>`, then `users.conversations` with the user token in
   `~/.config/valor-kernel/slack-keys`; a task cannot read its own Mac's
   key directory, and `valor-slack read` needs the id first). A public
   channel is received like a private one. In the spec: the channel in
   `chats` (not `mentions`), `chat_roles` `ops`, and a `rooms` line
   naming the Sheet and the dev chat's id, as the first ops room's is.
   On the spec's `machine` (over ssh: `stat` the spec for the iCloud sync,
   the bridge's log `~/Library/Logs/valor/slack.log` for a live
   connection): ownership is reread on every message, so no restart; a
   message posted before the channel was listed is not taken (the first
   new one is the live test).
5. **Decision board.** The spec's `board` names its dev channel; its
   "Valor Decisions" canvas is made by that chat's session at the first
   open decision, so a project with none open shows no canvas yet.
6. **Goal.** The room's session drafts the product goal and metric first,
   from the room, the code and the record, and tells the room.

**Answering about the backlog.** Whenever anyone in any chat or task asks
about the backlog, answer from the Sheet as it is now, never from memory:
- **One item** (its size, value, due date, status, blocker, pitch, evidence):
  `python3 sheet.py lookup SHEET "<their words>"`. People describe an item
  loosely ("the memory thing", "the bug where the email never got a
  reply"), so pass their words as they said them; the lookup ranks the
  items whose title and pitch (job, problem, evidence, solution) share the
  most of them, best first, each with its values, its Pitches row and its
  Blocked rows. An id (`P-004`) is for your own use. When several fit, say
  in a few words what each is and ask which they mean; when none does,
  say it is not on the Sheet.
- **The whole backlog, its directions or its top priority**: `read`, whose
  row order is the ranking (run `order` first if rows were added); group
  by theme for directions, and name the ranking rule above for the order.

Answer in their terms (what the item does for them, its values, the
evidence with its tag), never by id or the Sheet's own title for it. A
call has the same lookup as its `backlog` tool.

**Adding an item.** Read the code and the issues first; if it exists or
shipped, say so instead. Otherwise append a Queue row (next free id,
status `raw`, lane, value and appetite as your first read with the
evidence for them) and, once there is more than a sentence, a Pitches row.
Merge duplicates into the older id.

**Blockers.** Each dependency is a Blocked row. Ask the owner in the room
(or where they are), set `asked on` to today and `chase on` three days on.
`python3 sheet.py due SHEET` lists what to chase today, and every open
blocker with its owner and the days it has waited: chase once, then at
the second chase take it to Tom in the room. Clear the row when it is done
and remove it from the item's `blocked by`.

**The readiness review.** Run all twelve checks in `doc.md` ("The
readiness review") in full for the top candidate, after `order`, writing
each check's result in the item's `readiness` cell. It passes only when
every check does. A builder question only a person can answer is asked of
that person and the item waits; never answer one on their behalf.

A pass makes the item `ready`; then approve it as the role says (post in
the dev chat, `valor-record act start --in` it, status `approved`).

**After shipping.** When it ships, tell the room and whoever asked for it
what the item now does for them, benefit first, with anything they must do
up front; the task or wait that held their ask is closed, as for any
send. Set
`review on` 14 days after the merge. When `due` lists it, read the outcome
(the metric, usage, support, the client's word) against the revert result
its rabbit holes named, write keep, iterate or revert with the reason in its Pitches row, and mark
it `reviewed`; an iterate becomes a new row.

**Sharing.** When Tom asks to give someone the Sheet, share its folder
(the Doc comes with it):
`gws drive permissions create --params '{"fileId": "<folder id>", "sendNotificationEmail": false}' --json '{"role": "writer", "type": "user", "emailAddress": "<email>"}'`.

**The private working notes.** The ops role's notes per project (its
section "Your private notes") are written with
`python3 sheet.py notes <project> --share tom@yuda.me < notes.md`: one
Google Doc per project in Valor's own "Valor working notes" folder, never
in the Sheet's folder, rewritten in place each time and shared with Tom
alone. Never share it with anyone else or link it in a client's room.
