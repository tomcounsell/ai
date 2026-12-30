# A client's desk-standard board read as the client's Google account

Tom (#valor-product, 2026-12-30 03:38 UTC) asked whether a client account's
command-line Google sign-in needs that client's Workspace admin or him at a
Mac. Once it works, the answers a client executive writes on their
desk-standard board (`docs/desk-standard.md`) should reach Valor's work.

## What inspection found (observed 2026-12-30)

- **The sign-in already works, on the Mac the client is placed on.** That
  Mac has the client account's own OAuth client (`client_secret.json`, a
  Cloud project made in the client's organisation on 2026-11-24) and a
  sign-in with `signin.CLIENT_GWS_SCOPES`. `gws auth status` is valid, a
  Gmail profile read returns the account, and its backlog Sheet reads.
- **"No OAuth client configured" came from the wrong Mac.** The 2026-12-29
  desk-standard task ran on the Cowboy, whose `gws-<address>` folder has no
  client. Nothing needs doing on the Cowboy: client work runs on its own Mac.
- **The real block is sharing, not settings.** The board answers 404 to the
  client account: it is shared only with its owner (Tom's account at the
  client), Tom's and Valor's Yudame accounts, and the executive. Valor's
  Yudame account is a writer with `canShare`.
- **The board's rows (observed as Valor's Yudame account, 59 rows).** Keys
  are the board's own (`E<n>`, `E<n>.<task>`, `F<n>`), never this kernel's
  `<Mac>:q:`/`post:`/`fact:` keys: no row stands for a wait in a ledger, so
  `deliver`'s routing has nothing to route to, and the product room's
  session, which keeps the client's backlog, is the hearer. Every answered
  row with a time is from October; ten carried-over `Dismiss` rows have
  none; one reads `2026-10-08T04:00Z (approx.)`. No answer is after the
  move (2026-12-29 11:20 UTC, when the old canvas stopped counting). The
  canvas writes Answered at as an ISO string (`docs/desk-standard-prompt.txt`
  line 6); the Sheet is en_US, Asia/Bangkok.
- **Writes already go as the client account.** A turn of a project whose
  spec names `google` runs `gws` as that account (`core/tasks.py` Brief).
  The board was written as Valor's Yudame account on 2026-12-29 only because
  the client account had no access.
- **Nothing reads the board's answers.** `core/desk.py` reads only Tom's
  Items tab (`read_items` is pinned to `SHEET`). A person's desk is
  write-only (`keep` writes its `Desk` tab), and the 6d424f45 plan left
  "joining them" as its own item. The board's new canvas tab is also
  named `Desk`, so the board must never be given a `desk` fact.

So no admin clicks and nothing at a Mac. One share and one code path.

## Build

1. **Access (no code, on the client's Mac, in its own session).**
   (a) As Valor's Yudame account, share the board with the client account
   as writer, `sendNotificationEmail: false`. This sends nothing to anyone.
   (b) A Sheets read of the board's Items tab there, through
   `GOOGLE_WORKSPACE_CLI_CONFIG_DIR=~/.config/gws-<address>`, listing every
   answered card row whose time is on or after the cutover (below), so the
   first run's reports are known before it runs (none on 2026-12-30), and
   one harmless write test as that account (a value written and restored
   in a blank cell of a scratch copy made by it, not the board).
   (c) The client's `client_secret.json` goes into `m-valor` as a document,
   "Google OAuth client <address>", if it is not there (it is not today).
   It is copied with `op document create` from the file, never printed.
2. **`board` facts.** A `board` fact about the person, its claim the
   Sheet's id and its `since` the board's move to the standard,
   `2026-12-29T11:20:00Z`. Answers from then on are passed on; earlier ones
   were handled on the old board (Slack and the old canvas) and are not
   sent again. Nothing has read the board, so nothing between the move and
   the first run is lost. Recorded with `python -m core facts --project <p> apply` in the
   kernel job's environment on that Mac.
3. **`desk.boards(conn, specs)`**, as `desks`, groups by client: each
   person, the Sheet, the group and the fact's since.
   `read_items(google, sheet=SHEET)` takes the Sheet.
4. **`desk.pass_on(conn, specs=None, google=account)`**, run in the
   watch's `_laptop` after `keep`. For each board, it reads Items as the
   group's Google account (`google(group[0].name)`), never Valor's own. It
   reads with `valueRenderOption: UNFORMATTED_VALUE` and takes each row of
   a card type (`CARDS`) that is `answered`, has Closed blank, and whose
   Answered at is on or after since. Its time: an ISO prefix (`fromisoformat`
   of its first 19 or 16 characters, `Z` as UTC), or a number, a Sheets
   serial day in the Sheet's time zone. Blank: no time, not passed on (the
   canvas always writes one; only carried-over rows lack it). Anything else
   is passed on, never dropped. Task rows are the person's own to-dos and
   are not passed on. Each becomes one
   `notices.request(kind="desk")` to the product room session of the
   group's first spec (`_product_room`), else the operator session. The
   text: `On "<Question, else Title>", <person> decided: <answer_words>`
   plus the board's link. `about_key` is
   `board:<sheet>:<base key>:<digest(words + Answered at)>`, so a run read
   again reports nothing new, and a changed answer is a new report. It
   writes nothing to the board.
5. **Docs.** The `core/desk.py` docstring (a client's board), the watch
   line in `routines/README.md`, one line in `docs/desk-standard.md`, and
   one in the toms-desk skill: a client's board is read and written as the
   project's Google account, on the client's Mac (the share in 1(a) is
   writer for that), never as Valor's own.

## Out of scope

Writing cards or ratings to the board from code (sessions write them, as
the client account). The old canvas tab. A
client OAuth client on the Cowboy. Removing the Yudame account's access to
the board. Telling the executive, which is Tom's. This adds no check, gate
or guard.

## Tests (`tests/test_desk.py`, fakes only, made-up names)

- An answer on or after since gives one `desk` report to the product room
  session, with the words of each kind: Approve, Choose, Other with a
  note, Hand to.
- Run twice: one report. An answer changed later: a second report.
- No report for: an answer before since; a blank time; an unanswered row;
  a Closed row; an FYI row; a Task row.
- Times: ISO with `Z` and milliseconds, `2026-12-29T12:00Z (approx.)`, a
  serial number (46021.5 in Asia/Bangkok) each compared rightly; an
  unparseable non-blank time is reported once.
- Every call to the board runs as the client account
  (`GOOGLE_WORKSPACE_CLI_CONFIG_DIR` ends `gws-<address>`), and none
  writes (no `update` or `batchUpdate`).
- A spec with no product room: the report goes to the operator session.
- A board in another client's group is read with that client's account,
  never this one's.
- A person with both a desk and a board: `keep` writes only the desk's
  Sheet.
- Watch: `pass_on` runs after `keep`, on each Mac for its own projects.

## Proof

After rollout to the client's Mac, one answer the executive writes after
the since day reaches the product room session as a `desk` report. Until
he writes one, the proof is a run against the live board that reports
nothing, with every call shown made as the client account.
