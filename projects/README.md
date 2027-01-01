# projects

Project specs: one TOML file per repository the kernel provisions
workspaces for (`python -m core start ... --project NAME`). This directory
holds one made-up spec, `example.toml`, the shape of a real one.

**Where the real specs live.** The real specs name Tom's clients, their
repositories, chats and people, and this repository is public, so they live
in `~/Desktop/Valor/projects/` (the iCloud folder every Mac syncs), the
default `projects_dir`; `VALOR_PROJECTS` overrides it
([private-projects.md](../docs/plans/private-projects.md)). A Mac whose
folder is missing or unreadable reads no spec: Tom's own chats still reach
it (they come from settings), and loading a spec names the folder.

- **Editing a spec** is a turn editing `~/Desktop/Valor/projects/NAME.toml`
  in place, loading the edited file with the loader
  (`workspace.Spec.load("<path>")`, or `python -m core start --project
  <path>`), and putting the diff and that result in its delivery. Nothing
  versions the folder and no merge reviews a spec. What the suite used to
  hold for the real specs is that turn's to check: each listed project
  loads and is placed on the same machine as the one listing it.
- **Over ssh** the folder cannot be read (`~/Desktop` is a privacy-protected
  folder and sshd holds no grant; Valor.app's Full Disk Access is what lets
  the launchd jobs and turns read it), so a command that reads a spec
  runs on the Mac through a chat or a turn.

## Scope

- What the kernel needs to make a task's workspace runnable and to check
  it: the repository, its kind (`python-uv`, `django`, `node`, `plain`),
  the services its tests need (`postgres`, `redis`), extra Postgres roles, the extensions the app's tests create (`extensions`, made by the superuser in the task's `template1`, so the app role holds them without being a superuser),
  the setup commands, the suite and lint commands, and the environment.
- The suite command is the kernel's, never the candidate's: a command the
  candidate chose could be `true`. A spec is read once at start and copied
  into the task's Brief, so editing it never changes a running task's
  ports, services or environment; its `setup`, `suite` and `lint` are read
  again at each test check and review, and `email_cc`, `links` and `merge`
  are read live (below).
- The suite command's `{junit}` is where its JUnit report goes; `{base}`
  and `{head}` are the two commits the check compares, the same in both
  runs, so the suite can run what the project's own CI runs for that change
  (a scoping script that reads GitHub's pull request merge, for one). A
  suite that exits 77 says what follows cannot run on this Mac (a crate
  that builds only on Linux): the check records the last line it printed
  and is not failed for it, and the tests its report holds are compared as
  usual.
- The merge lands on `merge_url`, else on `repo`: a spec without
  `merge_url` (and without `merge = "pr"`) pushes straight to its `repo`'s
  target branch. It never lands on the task's own bare origin, which only
  `push_branch` writes. The kernel records the URL and the target branch
  in the task's Brief at start, and no turn changes either. The
  GitHub token's own reach bounds which repositories that can be
  ([machine.md](../docs/machine.md), Where a merge lands).
- `merge = "pr"` lands a project's merges through the task's GitHub pull
  request, squashed once its checks pass, instead of a push to the branch
  ([machine.md](../docs/machine.md), Where a merge lands). It is read live
  at each merge try, like `email_cc` and `links`. A kernel that predates it
  refuses the spec, so add it only once every Mac runs one that knows it.
- `branch` is the branch a task's clone, bare origin, and merge target use;
  without it the remote's default branch is used. A
  task started by a message has no `--branch`, so a project whose messages
  start tasks names it (`valor` names `main`); `start
  --branch` overrides it for one task.
- `chats` lists the chats whose messages start tasks under the project
  (`telegram:<chat id>`, `email:<sender address>`, `email:@<domain>` for
  every sender at that domain unless an address is listed,
  `slack:<team id>/<channel or user id>`, `slack:<team id>/*` for every DM
  and group DM in that workspace that no spec lists by id,
  `slack:<team id>/#*` for every channel, public or private, Valor is a
  member of there that no spec lists by id (Slack only; Telegram, iMessage
  and WhatsApp chats are read only when listed),
  `imessage:<handle or group chat guid>`, [imessage.md](../docs/bridges/imessage.md),
  `whatsapp:<+phone or group id@g.us>`, [whatsapp.md](../docs/bridges/whatsapp.md)), and `machine` the
  machine whose bridges receive them; none means the default machine, so
  each chat has one owner. Email is read only from a sender some spec's
  `email:` entry lists, or Tom (Tom, 2026-12-04: "Never read email from
  non-whitelist senders"); a project's own mailbox (`google`) only from
  that project's entries and Tom. An unlisted sender's mail is left unread
  in the mailbox, so a teammate who writes or is copied (`email_cc`) is
  listed. An email in a thread whose root Valor sent
  (an id carrying the sending Mac's tag) is received by that Mac instead,
  from any listed sender ([email.md](../docs/bridges/email.md), Receiving), and
  steers the thread only when its sender is Tom, one Valor's mail there went
  to, or one the thread's project lists. Tom's own DMs are owned this way too
  (`valor.toml`, which lists his address as `email:` so every Mac knows it), so only the main Mac's bridges take them. In a group chat or someone else's DM listed
  here, anyone's message is heard, not only Tom's (a team chat,
  [telegram.md](../docs/bridges/telegram.md)).
- `rooms` maps some of those chats to a description of what the chat is
  for (`rooms."telegram:<chat id>" = "..."`, and `rooms.email` for every
  email thread under the project), rendered on every turn of its chat
  session; Tom's own chat's is in `core/intake.py`
  ([telegram.md](../docs/bridges/telegram.md)).
- `chat_roles` maps chats to the role Valor plays there, "the hat"
  (`chat_roles."slack:<team>/<channel>" = "ops"`, and `chat_roles.email`):
  `engineer`, `teammate`, `customer-service` or `ops`, each a file in
  `skills/sdlc/roles/` rendered after the chat session's `converse.md`
  ([ONTOLOGIES.md](../ONTOLOGIES.md)). A chat with no entry is `ops`, the
  default for DMs and chat groups (Tom, 2026-12-03) and for every
  project's email (Tom, 2026-12-04: "all ops"), but someone's
  Telegram DM with no entry is `teammate` (Tom, 2026-12-04), and the rare
  `teammate` elsewhere is named. Every chat has a role: Tom's own chats
  are `ops` (Tom, 2026-12-04: "It should be ops"). A role
  named with no file fails that chat's turns, so after editing it render a
  dispatch for each listed chat.
- `mentions` lists those chats where only a message naming Valor, a
  reply to his post or down a reply chain from it, or an untagged message
  the `intake.addressed` question judges he should step in on (meant for
  him, a mistake he would prevent, or a task like one he has done before
  to offer; Tom, 2026-12-03) wakes the chat session; the rest reach it with
  the next.
- `board` names the one of its Slack channels whose canvas is the
  project's decision board: that chat's session keeps it, from the
  project's open questions and recent answers in the ledger
  (`core/board.py`, [slack.md](../docs/bridges/slack.md)).
- `product_room` names the one of its chats whose session keeps the
  project's backlog Sheet. A task's merge report, or its end decided
  `Done:`, heard by any other session also reaches that session, which
  marks the Sheet row shipped and tells whoever asked
  (`notices.shipped`). A project with none of its own is covered by the
  first spec listing it in `projects` that names one, as with `board`;
  with none at all, a report goes only to the session that started the
  task.
- `update_chat` names the one of its chats where exactly `/update` updates
  the Mac that receives it: Valor's engineering room, in `valor.toml`
  ([update.md](../docs/plans/update.md)).
- `projects` names other project specs whose repositories the project's
  chats work in too (a site project may list the app it ships with). A chat session's
  `valor-record act start --project` starts its task under one of them, its
  Brief lists them on a `Repos:` line, and its board covers their tasks.
  The `Repos:` line of any project but `valor` also names `valor`, listed or
  not, so a change to Valor's own code is a `--project valor` task and never
  a commit in a Mac's live `~/src/ai` (`tasks.repos`).
  Every chat of the project gets them, its team chats too; their room
  role (`ops`, or the rare `teammate`) is what keeps engineering out of a team chat. A child runs on the
  Mac holding the chat session, whatever the listed spec's `machine`, so a
  listed project is placed on the same machine as the one listing it. Another
  repository is one spec and one name here.
- `knowledge_base` names the business's folder in `~/work-vault`, where its
  description lives. A working task's turns read and write that folder
  (`VALOR_KNOWLEDGE_BASE` names it to them).
- **A project with no repository** (a business-only client) names a local
  empty bare repository on its Mac as `repo` (one empty commit on `main`),
  with `kind = "plain"` and `suite = "true"`: `_cache` takes a local path as
  it takes a URL. Only its own Mac fetches it, so the per-Mac path is safe in
  the synced folder. Its work products go to its knowledge base, its Sheet
  and the record; a task "merged" under it shipped nothing. A real
  repository added later changes `repo`, memory's project key, so records
  kept under the old path go out of reach.
- `client` names the client the project is for. Valor has one Mac per
  client, and an internal Yudame project's client is `yudame`. Every memory
  record ingested from the project's tasks carries it with the project, so
  a record marked a standard of working is recalled for other clients, and
  a record confined by a correction only for its own
  ([docs/memory.md](../docs/memory.md)). A spec without one gives its records
  the empty client. A client's own credentials on its Mac go with it too:
  `claude-token.<client>` bills its frontier turns to the client's Claude
  account, and `op-token.<client>` is its turns' own 1Password service account,
  `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>` beside Valor's ([docs/machine.md](../docs/machine.md)).
- `email_cc` lists the contacts copied on every email Valor sends for the
  project (`email_cc = ["lead@example.com"]`; Tom, 2026-11-10): the kernel
  adds each to the `cc` of every `email.send` of a task under the project,
  a reply to all too, but one already on the email and Valor's own address,
  and the send's line says who was added. Every Brief under the project
  names them on an `Email CC:` line, so a draft for someone else to send
  carries them. Unlike every other field it is read at each send and each
  turn, not once at start; a spec that does not load copies no one, and the
  send's line says why. It is config, not a memory, because a remembered
  rule can be missed. It only adds recipients; it refuses nothing.
- `invites` lists the addresses and `@domains` whose Google Calendar
  invites with a Meet or Zoom link are the project's (`invites =
  ["@example.com"]`; Tom, 2026-11-11): the `invites` routine accepts them
  and wakes the project's call chat minutes before each call, which preps
  and joins it (docs/plans/invite-calls.md). An address beats a domain;
  Yudame's own (Valor's, its domain, Tom's) never match, except a
  teammate's address at Yudame's domain named exactly here, which decides
  only when no client address or domain on the invite does
  (docs/plans/invite-team-addresses.md); an invite matching none or two
  projects goes to `valor`. An invite is handled only when its organizer
  is Tom, at Yudame's domain, one of Valor's accounts, or named here in
  `invites` or an `email:` entry; the organizer is the inviter Valor
  waits for in the call (docs/plans/d88aebc6-listed-inviters-and-threads.md).
  `call_chat` names the group chat
  those calls go to; without it, `board`, else the first group chat in
  `chats`.
- `google` names the Google account the project works as, one a client
  gave Valor in its own domain (`google = "valor@example.com"`; Tom,
  2026-11-24, docs/plans/9f4967d9-google-per-project.md): its turns' `gws`,
  its calls, new Meets and Sheet reads, its calendar's invites, its mail
  received and sent. Without it, Valor's own (valor@yuda.me). Set it only
  once that account is signed in on the project's Mac (docs/rollout.md,
  step 6).
- `links` maps a reference prefix to its URL prefix (`links = { "ENG-" =
  "https://linear.app/<workspace>/issue/ENG-" }`; Tom, 2026-11-12): in a
  call's saved summary, the prefix and its digits become a link to the URL
  plus the digits, as PR and issue numbers link to the project's GitHub
  `repo`. Read when the call is saved.
- `tools` names the accessory tools the project's turns load, each a
  directory in `tools/` with its settings (`tools.companycam = { token =
  "op://<vault>/<item>/<field>" }`, `tools.plaud = {}`; Tom, 2026-12-03):
  their MCP servers join the operator's in every turn of the project, and
  no other project's ([tools/README.md](../tools/README.md), Accessory
  tools). Read live each turn, so a running chat session gets an edit at
  its next turn.
- `plugins` lists Claude Code plugin directories (`~` expanded; one path
  is a list of one) that the project's chat sessions and tasks load beside
  everyone's (`settings.plugin_dirs`), and no other project's: Claude
  Code's `--plugin-dir`, Pi's `--skill`, Codex's skill links (a name
  already linked keeps the first). Read live each turn, so adding or
  removing the line reaches a running session at its next turn; a
  directory that is not there is skipped, never refused. The line's
  presence is the project's onboarding state: whoever sets the project up
  adds it, naming the onboarding plugin in a checkout on the project's
  Mac, and the setup run removes it when its checklist is done
  ([product-sheet](../skills/valor/skills/product-sheet/SKILL.md),
  Onboarding a project). The nightly `update` routine fast-forwards each
  listed directory that sits in a git checkout, for this Mac's projects
  (`core/__main__.py` `pull_plugins`); nothing else pulls one.
- `audit_day` is the weekday (`monday`..`sunday`, the UTC date, from 12:00 UTC)
  the weekly `security` and `dependencies` reviews look at the project's
  repository, or `off` for none (a notes vault, say); absent is
  `wednesday` (Tom, 2026-12-08; [routines](../docs/routines.md)). Any day
  but `off` also has the repository's open Dependabot alerts matched
  against CISA's known-exploited list every day. Where
  several specs name one repository, only the first by name sets its day
  and Mac (its owner; the others' `audit_day` and `machine` start no
  review or daily check of it). A key the
  running code does not know is ignored and logged, so a process started
  before a key was added reads the rest of the spec; code before the 12-10
  call fixes refused the spec whole ([docs/rollout.md](../docs/rollout.md)).
- `{port}` and `{passfile}` in `env` become the task's Postgres port and its
  password file.

Governed by [docs/architecture.md](../docs/architecture.md) (workspace
provisioning) and [docs/harnesses.md](../docs/harnesses.md) (the workspace).

## Imports

- Read by: `core/workspace.py` (`Spec.load`, `Spec.all`), through the
  `projects_dir` setting.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Secrets of any kind.
- The real specs, which name clients, their chats and people: they are in
  `~/Desktop/Valor/projects/`.
