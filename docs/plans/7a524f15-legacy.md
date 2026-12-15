# Legacy: a private repo and project for taking businesses onto AI-native ops

Tom, Telegram DM, 2026-12-15 06:52–06:56 UTC (messages 12142, 12144, 12145,
12147): a private repo and Valor project `legacy`. It does the lead-up work
that ends in a business getting its own project (as `solace` was): finding
and assessing a business, the legal, financing and communications around
buying or taking it on, then the hand-off. It starts with setup runbooks,
and tools come later. Google Sheets is its primary database for as long as
Sheets holds up. `solace` is the first business through the pipeline.

This repo (ai) is public, so this plan names no client details. Nothing
here changes Valor's code. The work lands in `yudame/legacy`, in
`yudame/client-solace`, in the private spec folder and in one Sheet.

## What gets built

1. **`yudame/legacy`, private, branch `main`**, created with
   `gh repo create yudame/legacy --private`. Check `gh repo view --json
   visibility` reads `PRIVATE` before the first push. It holds:
   - `README.md`:
     - What Legacy is, in Tom's words: owners keep their legacy while their
       operations move to AI-native ops, and the ops of buying small
       businesses across the USA.
     - Its scope: the lead-up work, ending in the hand-off.
     - The layout: `runbooks/` now, `tools/` later.
     - The data rule: no business's data is ever committed here. Before
       hand-off, a business has one row in the pipeline Sheet, and its
       files go in a Drive folder owned by valor@yuda.me that the row links
       to. At hand-off they move to the business's own project and repo.
     - The pipeline Sheet's link.
     - The backlog for Tom (item 5).
   - `runbooks/`, one file per runbook. Each says who does each step (the
     owner, Tom, Valor), gives the exact steps and commands, and says what
     to check after. Each is written from what was actually done for the
     first client. Sources: its spec, its client repo, its knowledge base
     on the Bald, and the record (tasks 8c0f73eacfc9, fccec04ceeea,
     9771837aa8f3, a8481d16ced4, and its ops room's history read with
     `valor-slack read`). No client name, customer, id, phone number or
     amount appears in any of them. The runbooks:
     1. `pipeline.md`: the Sheet's stages, from first lead to own project
        created; what moves a row to the next stage; who moves it.
     2. `handoff.md`: what Legacy holds on a business at hand-off, then the
        steps to create its project:
        - the private `client-<slug>` repo, made while empty;
        - its spec in `~/Desktop/Valor/projects/`;
        - its knowledge base folder;
        - moving its Drive files over;
        - setting its Sheet row to the last stage.
     3. `slack-workspace.md`: joining the owner's Slack and its rooms. Covers
        the invite, the Google sign-in, the Mac's Slack app and tokens in
        the vault, the ops room in the spec (mentions-only, DMs, unlisted
        channels), and a read-only proof that the room is received.
     4. `contacts.md`: iMessage and DM contacts, including the owner's 1:1
        and team members the owner names.
     5. `vault-and-tools.md`: the 1Password vault, the service account and
        `op-token.<client>`, receiving secrets without chat, and read-only
        tool access (CompanyCam and PLAUD as the examples).
     6. `knowledge-base-and-backlog.md`: the `~/work-vault/<Business>/`
        layout and the backlog Sheet (the `valor:product-sheet` skill).
     7. `daily-rhythm.md`: the morning brief and the evening sweep, in the
        owner's time zone.
   - `templates/` and `processes/`, moved from the client repo with the
     client details made into placeholders:
     - the welcome email;
     - the punch list (.md and the Sheet copy link, if that Sheet holds no
       client name);
     - the shape of "working with Valor" and of the job lifecycle, as fill-in
       templates.

     The client's filled-in versions stay in its own repo, and its README
     says what moved and where. The builder reads each file and decides by
     content. A file that is all client facts stays and is not copied.
2. **The pipeline Sheet**, "Legacy pipeline", made with `gws` as
   valor@yuda.me and shared with tom@yuda.me as editor:
   - Columns: Business, Stage, Owner contact, Next step, Next step date,
     Who has it, Links (Drive folder, project spec, repo), Updated.
   - The Stage column is a dropdown of `pipeline.md`'s stages.
   - Row 1 is the first client, at "own project created".
   - Pipeline-level facts only: no jobs, customers or money.
3. **`~/Desktop/Valor/projects/legacy.toml`**, modelled on `solace.toml`:
   - `client = "yudame"`;
   - `repo` and `merge_url` set to the GitHub URL;
   - `kind = "plain"`, `branch = "main"`, `suite = "true"`;
   - `machine = "Valor the Bald"`;
   - no `chats`, so no `chat_roles`. A header comment quotes Tom and says
     tasks under it run as ops (P-054: a project with no ops room runs its
     non-engineering tasks as ops);
   - no `knowledge_base` yet.

   `solace.toml` gets a dated comment that it is Legacy's first client.
   Check: `Spec.load` loads both, and `Spec.all()` lists both.
4. **The client repo**: one commit to `main` that removes the moved generic
   files, or keeps the client's filled copies, and adds a README line
   "Moved to yudame/legacy: …". The client's plans stay as they are.
5. **README backlog**, short. Each item says what it is for and what it
   needs (data sources, accounts), and that it is not built:
   - lead gen (business-for-sale listings, state business registries,
     owner-age or succession signals);
   - due diligence (financials the seller gives, reviews, licences, liens);
   - legal and financing (LOI and APA templates, SBA 7(a) lenders, an
     attorney);
   - owner communications (an outreach and follow-up record in the Sheet);
   - a CRM beyond Sheets, only once Sheets stops holding up, with the sign
     to look for.

## Out of scope

- Building any of the tools above.
- A chat for Legacy.
- Any message to the client or its owner.
- Making anything public.
- Signing up for anything or paying for anything.
- Any change to Valor's code.
- Rewriting the client's own plans.

## Tests and checks (no code, so no suite change)

- `gh repo view yudame/legacy --json visibility` reads `PRIVATE`.
- A grep of the legacy tree finds no client-identifying text:
  - the business's and owner's names, and customer or job names;
  - Slack team and channel ids;
  - phone numbers and email addresses other than Yudame's;
  - the client's Sheet ids.
- `Spec.load` loads `legacy.toml` and the edited `solace.toml`.
- The Sheet's sharing lists tom@yuda.me as writer, with no link sharing.
- The client repo's README names each moved file. Each moved file's client
  copy is still there or is named as moved.
- Every runbook names a who for each step and ends with a "Check" section.
