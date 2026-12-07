# Names in config, not in the repo (task 7ea07539)

Tom, 2026-12-07: names of the projects Valor works on, how they work, and the
names of Valor's Macs belong in config; "Valor Engels" stays. He confirmed the
defaults (02:21 UTC: a library or service keeps its name where code imports or
calls it) and, for Macs: "don't sacrifice capability in order to fulfill this
goal". The repository is public; this page names no project or Mac, and the
builder takes the list from the Brief.

## What the tree holds (git grep, 2026-12-07)

- **Machine names**, ~180 files. Code that behaves by name: `core/restart.py`
  `ORDER`, `bridges/email/config.py` `PASSWORD_COMMAND`, and the ssh hosts in
  `routines/memory-bench/routine.toml`. The rest is incident comments,
  docstrings, routine prose and quotes, docs, ~100 plans and tests.
- **Project names**: the research service (deep-research skill, researcher
  agent, `run.py`, tests), `docs/local-models.md`, plans, a few tests; the
  memory library named as a project in incident citations (`core/guards.py`,
  docs). One real chat id in code: `intake.UPDATE_CHAT`, a fallback for a valor
  spec without `update_chat`.
- No secret or client personal detail beyond names: no history rewrite.

## What will be built

1. **Restart order from config.** `settings.restart_order` from
   `VALOR_RESTART_ORDER` (comma-separated machine names, the walker last). Empty:
   this Mac walks nothing; a `GO` given to it still restarts it. `restart.ORDER`
   goes, and the runner's `ORDER[-1]` uses (L216, L240) handle an empty order.
   Added to `core/routines.py` `PLIST_ENV` only, beside `VALOR_WATCH`; printed by
   hand into the main Mac's `weekly_restart` job, as `docs/rollout.md` does for
   `VALOR_WATCH`.
2. **Update room from the spec only.** `intake.UPDATE_CHAT` goes; the valor
   spec's `update_chat` is the one source (`docs/plans/update.md`'s stage 2b).
3. **Research service names in config.** `run.py` reads `VALOR_RESEARCH_REPO`
   (the gh repo) and `VALOR_RESEARCH_SERVICE` (the Render env group and web
   service), set once in the vault `.env` every Mac's shells export; a missing
   one fails the run naming the variable. The managed clone stays where it is,
   now derived as `~/.cache/<VALOR_RESEARCH_REPO>`, so no Mac re-clones. The
   old checkout override (set nowhere today) becomes `VALOR_RESEARCH_DIR`,
   per Mac only, never in the synced `.env`. SKILL.md's hard-coded checkout paths
   (the NotebookLM refresh script, the `.venv` binary, the clone) become
   "the checkout (`$VALOR_RESEARCH_DIR`, else `~/.cache/$VALOR_RESEARCH_REPO`)".
   Prose in skill, agent, `run.py` and tests says "the research service".
4. **Prose goes generic where it costs nothing.** Comments and docstrings: "a
   Mac, <date>" / "the main Mac", date kept. Quotes of Tom naming a Mac are
   paraphrased with their date. Incident citations name the task id, not the
   project. Tests use made-up Macs (`Valor the Alpha`..`Delta`) and projects.
5. **Plans.** Edited to roles; the 9 whose file names name a Mac or a project are
   renamed and references repointed. Plans that are only one client project's
   operations (a move between Macs, episode fixes, an episode publish, an
   outage-restart ops task) move to that project's private folder; references
   to them are dropped.

## What stays, and why (named in the delivery)

- **Machine names where ops use them** (Tom, 02:21): `docs/machine.md` and
  `docs/rollout.md` where a step targets one Mac; the email bridge's copy
  command (`PASSWORD_COMMAND`, the exact ssh a person runs); memory-bench's ssh
  hosts; `VALOR_WATCH`-style examples. Moving these to config adds a lookup
  and loses the copy-paste command.
- **The research service's episode procedure** in `run.py` and SKILL.md
  (`manage.py episode`, `/research-workflow`, the audio worker, NotebookLM): code
  that calls the service, kept under the confirmed default; its prose loses
  the project name. Moving it to the service's own repo is a later task if Tom
  wants it.
- `Valor Engels`, Tom, Yudame, `yuda.me` addresses, `yudame:*` plugins, Yudame Tools
  (Yudame's own Mac tooling, as its plugins are: the `CLAUDE.md` Slack block it writes, its models in
  `docs/local-models.md`), Yudame's
  podcast slugs; the memory library where imported, pinned or described as the
  library, and memory-bench's "the library's harness"; `~/work-vault` as the
  knowledge-base folder (lifting it is a spec migration on every Mac: out of
  scope); ledger and memory rows already written.

## Rollout (each Mac stays up)

1. *Before the merge, config today's code ignores:* `update_chat` in the private
   valor spec (the constant's value), checked to load on each Mac's synced copy;
   `VALOR_RESEARCH_REPO` and `VALOR_RESEARCH_SERVICE` in the vault `.env`.
2. *One merge*; every Mac updates through the normal path. Then on the main Mac,
   before the next accepted restart slot (Thu 10 Dec): reprint `weekly_restart`'s
   job with `VALOR_RESTART_ORDER` set (today's order), bootout, bootstrap. Until
   then it walks nothing, harmless outside a slot. On each Mac: `health` clean,
   bridges serving, `/update` still recognised in the room, and the research
   runner resolves its checkout in a fresh shell.

## Tests

Restart: the walker is the last configured name; an empty order walks nothing,
and a local `GO` still restarts; a Mac not in the order gets no turn. Settings
parses the order (spaces, empty). Intake: `/update` in the spec's `update_chat`
updates, elsewhere not; no `update_chat`, or one that fails to normalise, updates
from no chat. `tests/test_rollout.py:618` builds a valor spec with a made-up
`update_chat` instead of reading the constant. Research: repo and service from
env; missing repo fails naming the variable; Render lookup uses the configured
service; `VALOR_RESEARCH_DIR` used as is. Full suite green under 5 minutes,
renamed tests not weakened.

No check, gate, hook or scanner is added. Out of scope: history rewrite, GitHub
issues and PR bodies, `~/work-vault`.
