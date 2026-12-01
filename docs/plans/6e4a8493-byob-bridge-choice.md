# A turn's browser picks its Chrome profile's byob bridge

Bug fix (hard rule 9): a fix and a test, no critique or review rounds.

## The defect (observed 2026-11-30 05:21 UTC onward, on the Captain)

byob's extension gives each Chrome profile it runs in its own device id
(`chrome.storage.local.deviceId`) and starts one bridge per profile.
`~/.byob/packages/mcp-server/src/resolve-bridge.ts` refuses when more than one
bridge is live and `BYOB_DEVICE_ID` is unset, so every browser tool call in
every turn fails with `bridge_not_running: Multiple live bridges found`.
Valor's turns load the byob server from `~/.claude.json` and never set
`BYOB_DEVICE_ID`.

On the Captain (`~/.byob/bridge.log`, Chrome's `Local State`, each profile's
`Local Extension Settings/<ext>/000003.log`):

| device id | Chrome profile | signed in as |
| --- | --- | --- |
| `0248c6f0-…76d` | `Default` ("Yudame") | Valor's own account |
| `337eaffd-…f10` | `Profile 2` ("Valor") | Valor's personal Gmail |
| `baee3c16-…44c` | `Profile 4` (a client's) | the client project's `google` account |

The extension was added to Profile 4 on 2026-11-18 and Profile 2 on
2026-11-24. Bridges were three at 2026-11-24 21:03 UTC, one (Profile 4) from
2026-11-25 21:54, and two (Default, Profile 2) from Chrome's restarts at
2026-11-30 05:17 and 05:21 UTC, still live.

## The fix

A project already names its Google account (`Spec.google`, read by
`bridges.meet.google.Account.of`; Valor's own when unset). The Chrome profile
signed in as that account is the profile the turn's browser should be.

- `byob_env(project) -> dict` beside `_client_env` in `core/__main__.py`
  (or `harnesses/claude_code.py` beside `user_mcp_servers`, builder's call):
  1. live bridges: `settings.byob_registry` (`~/.byob/bridges.json`), entries
     whose pid answers `os.kill(pid, 0)`, as byob's own resolver does;
  2. each Chrome profile's account: `settings.chrome_dir`
     (`~/Library/Application Support/Google/Chrome`) `Local State`,
     `profile.info_cache.<dir>.user_name`;
  3. each profile's device: the live device id whose bytes appear in a file
     under `<chrome_dir>/<dir>/Local Extension Settings/*/` (byob's extension
     id differs per Mac; a live id found there is that profile's);
  4. `{"BYOB_DEVICE_ID": id}` for the first of `Account.of(project)`, then
     `Account.own()`, whose profile has a live bridge; else `{}` (one live
     bridge: byob takes it; none: byob's own "No live byob bridge").
- `_turn_for` merges it into `harness["env"]` for every turn, project or
  none (task and chat session alike). Claude Code and Pi pass their env to a
  stdio MCP server; the builder confirms Claude Code's by running the byob
  server under `claude -p` with the variable set.
- Two `Settings` fields, `chrome_dir` and `byob_registry`, so tests point
  them at a temporary directory.
- `docs/browser.md`, "Valor's logged-in browser": one paragraph saying which
  bridge a turn gets and why.

## Out of scope

- Codex turns: Codex clears an MCP server's environment; no project runs on
  Codex today. Named in the delivery, not built.
- byob itself (`~/.byob`), Chrome, and any project spec: nothing is changed
  or killed there. No new spec field: `google` already says it.
- Opening the client profile's Chrome window: until it is open, that
  project's turns get Valor's own profile.

## Tests (`tests/test_kernel.py` or a new `tests/test_browser_bridge.py`)

A temporary Chrome dir with `Local State` naming three profiles (made-up
accounts), each with a storage file holding its device id, and a registry
whose live entries use `os.getpid()` and dead ones an unused pid:

- a project whose account's profile is live gets that profile's id;
- the same project with its profile's bridge dead gets Valor's own profile's;
- no project, or a project with no `google`, gets own's;
- neither profile live, one other live: `{}`; registry or `Local State`
  missing or unreadable: `{}`;
- a profile with no byob storage, and a live id in no profile, are ignored;
- `_turn_for` puts `BYOB_DEVICE_ID` in the turn's env.

Full suite under 5 minutes. After merge and update on the Captain, a task's
`browser_list_tabs` answers (reported in the delivery, or named as open).
