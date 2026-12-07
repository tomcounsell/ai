# Names in config, not in the repo (task 7ea07539)

Tom, 2026-12-07: names of the projects Valor works on, how they work, and the
names of Valor's Macs belong in config; "Valor Engels" stays. The repository is
public. This page names neither: the builder takes the list from the Brief.

## What the tree holds (git grep, 2026-12-07)

- **Machine names**: ~180 files. Code that *behaves* by name: three places.
  `core/restart.py` `ORDER` (the walk, the walker last), `bridges/email/config.py`
  `PASSWORD_COMMAND` (ssh to one named Mac), and the instruction of
  `routines/memory-bench/routine.toml` (four hosts). Everything else is comments
  citing an incident, docstrings, `routines/*/routine.toml` prose and quotes,
  docs (`machine.md`, `rollout.md`, `bridges/*`, `routines.md`, `local-models.md`),
  ~100 plans and tests. Plan file names name Macs (the `*-disk.md` ones and two more).
- **Project names**: the research service in the `valor` plugin's deep-research
  skill and researcher agent (code calls it: repo, checkout, Render service),
  `docs/local-models.md`, plans, tests; client rooms in a few plans and tests;
  the memory library's name as a project (incident citations in `core/guards.py`
  and docs), besides its import. One real chat id in code: `intake.UPDATE_CHAT`,
  a fallback "until every private valor spec names `update_chat`", which none does.
- No secret or client personal detail found beyond names: no history rewrite.

## What will be built

1. **Restart order from config.** `settings.restart_order` from `VALOR_RESTART_ORDER`
   (comma-separated machine names, the walker last; empty: this Mac walks nothing
   and still restarts when given `GO`). Added to both `PLIST_ENV`s. `restart.ORDER`
   goes; `routines/weekly_restart/runner.py` reads the setting.
2. **Mail key hint** names no Mac: `ssh valorengels@<a Mac that has it> cat ...`.
3. **Update room from the spec only.** `intake.UPDATE_CHAT` goes; the valor
   spec's `update_chat` is the one source (as `docs/plans/update.md` planned).
4. **Research service in config.** `run.py` reads `VALOR_RESEARCH_REPO` (the gh repo),
   `VALOR_RESEARCH_SERVICE` (the Render env group and web service name) and
   `VALOR_RESEARCH_DIR` (a checkout, replacing the old `*_DIR`) from the vault
   `.env` every shell exports; the managed clone moves to `~/.cache/valor/research`.
   A missing repo name fails the run with a line saying which variable to set.
   Names in skill, agent, run.py and tests become "the research service".
5. **Prose.** Comments and docstrings: "a Mac, <date>" / "the main Mac"; the
   date stays. Docs define *the main Mac* once (`docs/machine.md`: the Mac whose
   `VALOR_WATCH` lists the others, last in `VALOR_RESTART_ORDER`, with
   `VALOR_SNAPSHOT_DIR`) and use roles and `<machine>` placeholders. Quotes of
   Tom naming a Mac (`core/guards.py`, `routines/watch/routine.toml`) are
   paraphrased with their date. Incident citations name the task id, not the project.
6. **Plans.** Edited by hand to roles; renamed where the file name names a Mac or a
   project (references repointed). Plans that are only one client project's
   operations (the move of a project between Macs, the episode fixes, the episode
   publish, the outage-restarts ops task) move to that project's folder in
   `~/Desktop/Valor/projects/`; references to them are dropped or repointed.
7. **Tests** use made-up Macs (`Valor the Alpha`..`Delta`) and projects; no test
   asserts the absence of a name.
8. **Private roster** `~/Desktop/Valor/macs.md`: each Mac's name, tailnet host,
   role and projects, for operators. Code reads nothing from it.

## What stays, and why

`Valor Engels`, Tom, Yudame, `yuda.me` addresses, the `yudame:*` / `yudame-dev:*`
plugins, the Yudame Tools Slack block in `CLAUDE.md` (it is the operator and its
tooling); Yudame's podcast slugs; the memory library's name where it is imported,
pinned (`pyproject.toml`, `uv.lock`) or described as the library; `~/work-vault`
as the knowledge-base folder path (a folder convention like `~/src`; lifting it
needs a three-stage spec migration: out of scope, named in the delivery);
ledger and memory rows already written; stand-in names from the earlier scrub.

## Rollout (each Mac stays up)

1. *Config first, ignored by today's code:* `update_chat` in the private valor spec
   (the constant's value); the three `VALOR_RESEARCH_*` in the vault `.env`;
   on the main Mac `VALOR_RESTART_ORDER` (today's order) in the kernel's job and
   the hand-printed `weekly_restart` job (bootout, bootstrap); the roster. Check
   each Mac's spec loads and its synced copy has the key.
2. *One merge*; every Mac updates through the normal path. On each: `health`
   clean, bridges serving, `python -m core settings` shows its values, the
   research runner resolves its checkout; on the main Mac the order is read.

## Tests

Restart: walker is the last configured name; empty order walks nothing but a
local `GO` still restarts; a Mac not in the order is never given a turn. Settings
parses the order (spaces, empty). Intake: `/update` in the spec's `update_chat`
updates, elsewhere it does not, a spec without `update_chat` updates from no chat.
Research: repo, service and dir from env; missing repo fails with the variable
named; Render lookup uses the configured service. Mail hint names no host.
Full suite green under 5 minutes, existing tests renamed, none weakened.

No check, gate, hook or scanner is added. Out of scope: history rewrite, issues
and PR bodies on GitHub, `~/work-vault`.
