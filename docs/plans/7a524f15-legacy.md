# Legacy: a private repo and project for taking businesses onto AI-native ops

Tom, Telegram DM, 2026-12-15 06:52–06:57 UTC (messages 12142, 12144, 12145,
12147, 12148): a private repo and Valor project `legacy`. It does the
lead-up work that ends in a business getting its own project, as the first
client's was: finding and assessing a business, then the legal, financing
and communications around buying or taking it on, then the hand-off. It
starts with setup runbooks, and tools come later. Google Sheets is its
primary database for as long as Sheets holds up. Once everything is set up,
Tom works on Legacy with Valor in #legacy-ops.

This repo (ai) is public. This plan, its commits and its delivery name no
client: not its business, owner, project, repo, spec file or tools. Here the
first client is "the first client", its repo is "its client repo", and its
spec is "its spec". Nothing here changes Valor's code. The work lands in
`yudame/legacy`, in the client repo, in the private spec folder, in one
Sheet and in one Slack channel.

## What gets built

1. **`yudame/legacy`**, private, on `main`, created with `gh repo create
   --private`. `gh repo view --json visibility` must read `PRIVATE` before
   the first push. It holds:
   - **`README.md`:**
     - What Legacy is, in Tom's words: owners keep their legacy while their
       operations move to AI-native ops, and the ops of buying small
       businesses across the USA.
     - Its scope: the lead-up work, up to and including the hand-off.
     - The layout: `runbooks/` now, `tools/` later.
     - The data rule: no business's data is committed here. Before
       hand-off, a business is one row in the pipeline Sheet, and its files
       sit in a Drive folder owned by valor@yuda.me that the row links to.
       At hand-off they move to the business's own project and repo.
     - The Sheet's link.
     - The backlog (item 6).
   - **`runbooks/`.** Each runbook is generic and written from what was done
     for the first client. Sources: its spec, its client repo, its
     knowledge base on the Bald, tasks 8c0f73eacfc9, fccec04ceeea,
     9771837aa8f3 and a8481d16ced4, and its ops room's history (`valor-slack
     read`). Every step names who does it (the owner, Tom or Valor) and
     gives the exact command or click. Every runbook ends in a "Check"
     section. The runbooks:
     - `pipeline.md`: the stages, from first lead to "own project created",
       what moves a row and who moves it;
     - `handoff.md`: what Legacy holds at hand-off; the steps to create the
       private `client-<slug>` repo (while it is still empty), its spec, its
       knowledge base folder and the move of its Drive files; and the row
       set to the last stage;
     - `slack-workspace.md`: the invite, the Google sign-in, the Mac's app,
       the tokens into the vault, the ops room, DMs and unlisted channels
       in the spec, and a read-only proof the room is received;
     - `contacts.md`: the owner's iMessage 1:1, and team members the owner
       names;
     - `vault-and-tools.md`: the 1Password vault, the service account,
       `op-token.<client>`, taking secrets outside chat, and read-only tool
       access (a job-photo app and a meeting recorder as the examples);
     - `knowledge-base-and-backlog.md`: the `~/work-vault/<Business>/`
       layout and the backlog Sheet (`valor:product-sheet`);
     - `daily-rhythm.md`: the morning brief and the evening sweep, in the
       owner's time zone.
   - **`templates/` and `processes/`:** the client repo's generic files with
     the client details made into placeholders. Today that is the welcome
     email, the punch list, and the outlines of "working with Valor" and
     the job lifecycle. The builder decides each file by reading it; a file
     that is all client facts stays where it is.
2. **The pipeline Sheet, "Legacy pipeline"**, made with `gws` as
   valor@yuda.me and shared with tom@yuda.me as editor:
   - Columns: Business, Stage (a dropdown of `pipeline.md`'s stages),
     Owner contact, Next step, Next step date, Who has it, Links (Drive
     folder, spec, repo), Updated.
   - Row 1 is the first client, at "own project created".
   - Pipeline facts only: no jobs, customers or money.
3. **`~/Desktop/Valor/projects/legacy.toml`**, modelled on the first
   client's spec:
   - `client = "yudame"`;
   - `repo` and `merge_url` set to the GitHub URL;
   - `kind = "plain"`, `branch = "main"`, `suite = "true"`;
   - `machine = "Valor the Bald"`;
   - a header comment quoting Tom.

   It gets its room in item 7. The first client's spec gets a dated
   comment: Legacy's first client.
4. **The client repo, reference-checked:**
   - Before removing a moved file, grep for its path in the client repo, its
     knowledge base folder, and its spec's `rooms` lines.
   - A file anything still points to stays, or the pointer is updated in
     the same change.
   - The client's filled-in copies and its plans stay.
   - One commit to `main` adds a README line, "Moved to yudame/legacy: …",
     naming each moved file.
5. **Leak check.** Build the terms from the client's spec and repo, and keep
   them in `$TMPDIR`, never committed:
   - the business and owner names, and the city;
   - customer and job names;
   - Slack team and channel ids;
   - phone numbers, and the owner's non-Yudame email;
   - the backlog and punch-list Sheet ids, if the punch-list Sheet is
     client-named.

   Then `git grep -i -f` them over the whole committed legacy tree (README,
   runbooks, templates, processes), plus `git log -p`. There must be zero
   hits.
6. **README backlog**, at Tom's reach. Each item gets a line on what it
   needs (data sources, accounts), and none is built:
   - lead gen: business-for-sale listings, state registries, succession
     signals;
   - due diligence: the seller's financials, reviews, licences, liens;
   - legal and financing: LOI and APA templates, SBA 7(a) lenders, an
     attorney;
   - communications around buying a business: sellers, brokers, lenders,
     attorneys, and the employees and customers at the transition;
   - a CRM beyond Sheets, only when Sheets stops holding up, with the sign
     of that.
7. **Last, #legacy-ops (Tom, 12148):**
   - As Valor, use the Bald's Yudame user token (its `groups:write` scope,
     docs/bridges/slack.md) to call `conversations.create` with
     `is_private=true`, then `conversations.invite` for Tom, and set the
     purpose.
   - Add the channel to `legacy.toml`:
     - in `chats`;
     - `chat_roles` set to `ops`;
     - not in `mentions`;
     - a `rooms` line: running Legacy with Tom, plus the Sheet link.
   - Ready means proven on the Bald, read-only: `Spec.load` takes the spec,
     the Bald's kernel routes the channel to `legacy` as ops (a probe like
     the first client's), and the bridge lists the channel. Make whatever
     sync or restart the docs name. Post nothing.

## Out of scope

- Building the tools in item 6.
- Any message to the client, or posting in #legacy-ops.
- Anything public, any sign-up or payment.
- Any change to Valor's code.
- Rewriting the client's plans.

## Checks (no code, so no suite change)

- The repo's visibility is `PRIVATE`.
- The leak check (item 5) finds zero hits.
- `Spec.load` takes both specs. `Spec.all` drops bad specs silently, so it
  is no check.
- The Sheet's permissions list tom@yuda.me as a writer, with no link
  sharing.
- The client's README names each moved file. The reference grep found no
  pointer left dangling.
- Every runbook names a who for each step and has a "Check" section.
- #legacy-ops is private, Tom is a member, and the Bald routes it to
  `legacy` as ops.
