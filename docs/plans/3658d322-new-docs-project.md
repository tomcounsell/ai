# A new docs project on the Bald, with its ops room

Tom, Telegram DM, 2026-12-21 10:32 UTC (message 12191) and 10:33 UTC
(message 12192): a new Valor project on Valor the Bald, a new private repo
for it under `yudame`, its project info summarised from a public program's
website, and a private `<name>-ops` channel in the Yudame Slack where Tom
adds more. The project's name, repo and site are in the task Brief.

This repo (ai) is public. This plan, its commits and the delivery here name
neither the project nor the program; nothing here changes Valor's code. The
work lands in the new repo, the private spec folder and one Slack channel.

## What gets built

1. **The repo**, private, `main`, made with `gh repo create --private`;
   `gh repo view --json visibility` reads `PRIVATE` before the first push.
2. **`README.md`**, from the site only, read through `valor:web` (the home
   page and the pages it links to about the model). Sections: who it serves,
   the care model, the team, outcomes and evidence it cites, who runs it,
   training or licensing offered. Every claim carries the link of the page
   it came from; anything inferred is marked "(inferred)"; a section the
   site does not cover says so rather than filling it. A short "Open
   question" section: Tom has not said what Yudame's work on it is. Nothing
   guesses that work.
3. **The spec**, `~/Desktop/Valor/projects/<name>.toml`, modelled on
   `legacy.toml`: `client = "yudame"`, `repo` and `merge_url` the GitHub
   URL, `kind = "plain"`, `branch = "main"`, `suite = "true"`,
   `machine = "Valor the Bald"`; a header comment quoting both messages
   and one paragraph on the program from the site, saying the work is not
   yet set.
4. **The ops room**, as task 7a524f159ea0 made #legacy-ops (read its record
   for the commands): a private channel in the Yudame Slack
   (T0B6E8JPE3C) made as Valor, Tom invited; in the spec as the one chat,
   `chat_roles` `ops`, not in `mentions`, with a rooms line: running the
   project with Tom; what the program is, with the repo; the work is not
   yet set and Tom adds it here; nothing signed up for or paid for until
   Tom says; Valor building goes to #valor-dev.
5. **Live on the Bald**: the spec loads with the loader there, the Bald's
   kernel lists the channel as this project's chat with role ops, and its
   session is the one that would answer there (ledger evidence; nothing
   posted as a test).
6. **The one message**, last: handed to that room's session with
   `valor-record act steer --in <channel>` (not posted by this task): one
   top-level message to Tom with the repo link, a short summary of the
   program from the site, and the open question, what our work on it is,
   asking him to add more there. The delivery says whether it went, from
   the ledger.

## Out of scope

Any guess at Yudame's work on the program; a backlog or business-model
Sheet (the work is not set); contacting the program or anyone but Tom;
public visibility; signing up or paying for anything; changes to Valor.

## Tests (evidence, not code)

- Visibility `PRIVATE`; `main` is the default branch with the README.
- Each README claim has a page link that resolves on the site; a spot check
  of five claims against the pages; no section filled where the site is
  silent.
- The spec loads on the Bald and no other Mac claims it or the channel.
- Tom is a member of the channel; the channel is private.
- The handed-on message appears in the ledger as sent in the channel, once.
- `git grep` of this branch finds neither the project's name nor the site.
