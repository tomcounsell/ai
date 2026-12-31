# ui

The read-only dashboard.

## Scope

- Views over `core/` read models: tasks grouped as Needs you, Active and Recent with children under their root, what is alive (`/live`: lock connections, open turns with their processes and subagents, recently ended turns), metered spending, the ledger (a task page shows its newest 300 rows with payloads cut to 2000 characters; `?all=1` every row, `python -m core ledger ID` them whole), the attention log, and each routine with its last run and period spending.
- Delegation (`/delegation`): over a window of UTC days (by default the last 30; a link for 1 Nov–29 Dec; a GET form of two dates), subagents per turn from each `turn.ended` `agents` and child tasks per request (a task started from a chat, or a root that is not a chat session, with every task below it): depth, breadth, most running at once, the share with no delegation and the median, p90 and max, the tenth-step split on each subagent's own steps, tokens and cost, by agent type and by project, with Mac, kind, project, agent type and steps as filters (`core/delegation.py`). It reads every Mac the project specs name, live over ssh (`python -m core delegation`, 20 s each), says which Macs it shows and which were not reached, and says that subagent data starts on the day each Mac began recording trees, earlier runs showing tasks only.
- What came after a task's merges: the index's counts (merges, feedback after, used, reworked by), and on the task page an After merge table (head, time, feedback, used marks, paths, later merges sharing code or only docs, revert and on-branch) and a Used list of deliveries marked with no merge.
- The old dashboard's dark theme and header on every page: "Valor System", the page buttons, and Services (the kernel and each installed bridge, green with uptime or red when not connected; `rollout.services`).
- Children and older routine runs collapse under a ▶ count toggle (CSS only). A click on a task row opens its metadata in a modal (`/task/ID/modal`). Ids are never printed; a row carries its task as `data-task`. `static/style.css` holds the theme; `static/app.js`, the one script, opens the modal and reloads `/live` while none is open.
- `python -m ui` serves `127.0.0.1:8790` (`VALOR_UI_PORT`), aiohttp, GET only; `ui/app.py` holds the pages. `python -m ui --plist` prints its launchd job, `com.valor.ui`, which every kernel start that ends a rollout restarts (`core.serve.restart_bridges`).
- Read-only. Stops and replies come by message, not here.

Governed by [docs/tech-stack.md](../docs/tech-stack.md) (Surfaces) and [docs/mission.md](../docs/mission.md) (The attention log).

## Imports

- May import: `core/` read models only; `core/delegation.py`'s `gather` reads the other Macs' over `core/remote.py`.
- Imported by: nothing.

## Effect classes

Holds none. The dashboard reads; it performs no effect.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Buttons that stop or change state. Those go through a message and `core/`.
- The public site. That is `site/`.
- Governance or guard dashboards.
