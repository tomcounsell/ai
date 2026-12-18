# Onboarding: a project's own plugins, and one setup checklist

Tom, #valor-dev, 2026-12-18 08:55 UTC: Valor should recognise when it is
onboarding a new client project, bring the onboarding skills into context
then, and run as comprehensive a setup with Tom as it can. Recommended in that
thread (task ddef13d1b8a4) and read back with no objection. Mission: rule 2
(Tom's ask). No check, gate, watcher or refusal is added: the trigger is a spec
line someone writes, and a missing directory is skipped as plugin dirs already
are. One mechanism: the existing `--plugin-dir` loop takes a per-project list.

## What is built

1. **`plugins` in the spec** (`core/workspace.py`). `plugins: tuple[str, ...]`,
   parsed as `tuple(os.path.expanduser(p) for p in raw.get("plugins") or ())`:
   no existence or name check (unlike `tools`). Spec docstring: its directories
   load beside `settings.plugin_dirs` on this project's turns only, read live
   each turn; while the line is there the project is onboarding: whoever sets
   it up adds it, the setup run removes it when its checklist is done.
2. **Per turn** (`core/__main__.py` `_turn_for`). With a project, the spec is
   loaded once and gives both `mcp_servers` (`tasks.tool_servers`, changed to
   take the loaded spec or None) and `harness["plugin_dirs"]` (the spec's
   `plugins`). A spec that does not load gives neither, as today.
3. **Harnesses.** Each loops over `(*settings.plugin_dirs,
   *harness.get("plugin_dirs", ()))` with its existing `isdir` skip:
   `claude_code.py` `--plugin-dir`, `pi.py` `--skill <d>/skills`, `codex.py`
   `link_skills(codex_home, extra)` links. Chat sessions and tasks share
   `_turn_for`, so both get it.
4. **The checkout on the client's Mac.** Today nothing puts a plugin repo on
   it. The checklist's first step clones it over ssh
   (`git clone <repo> ~/src/<name>` on the spec's `machine`), and the nightly
   `update` routine (`update_runner`) runs `git -C <toplevel> pull --ff-only -q`
   detached for each `plugins` dir of `Spec.here()` that sits in a git work
   tree, so the skills stay current through the window. About 10 lines. The
   build checks over ssh that the client's Mac fetches a private yudame repo
   with Valor's own git login; if not, the delivery says so.
5. **One checklist** (`skills/valor/skills/product-sheet/SKILL.md`,
   "Onboarding a project"). Grows from the Sheet into the items the last four
   onboardings needed, each a line with the command or doc it uses: the spec
   and its `plugins` line (with the checkout); rooms, `chats`, `chat_roles`
   and `board`; the Slack app and tokens; vault and service-account token;
   backlog Sheet (today's steps 1-6, kept); business-model sheet
   (`sheet.py model`); `invites` and `call_chat`; email senders and
   `email_cc`; `google` for calls; Sentry; `audit_day`; proving it live (the
   first message in each room answered on the spec's Mac); the intro. **Tom is
   asked once**, one numbered message, only what he alone holds, each with a
   default: which Mac (the one holding the client's Slack, else least loaded);
   which rooms he or the client made (one ops room that is also the board);
   the vault and its token (he creates them day one); paid plans (none
   bought, cost reported); the day-to-day contact (office manager where there
   is one); email and calls (no cc, the client's domain routed to the ops
   room, valor@yuda.me); Sentry and `audit_day` (off until the repo has code);
   the intro (drafted, sent on his go). Valor does the rest and reports once,
   per item done / waiting on whom. The last step removes the `plugins` line.
   The skill's description names onboarding so it is found for it. No client
   names: the public repo gets made-up examples only.
6. **Docs.** `projects/README.md` (the field, read live, the onboarding state,
   the checkout and nightly pull), `projects/example.toml` comment,
   `harnesses/README.md` line on plugin dirs, `core/README.md` update routine.

## Not here

- No watcher, no "new spec" detection, no flag beyond the line itself.
- The edits in yudame/legacy (`runbooks/handoff.md` step 4 adds the `plugins`
  line and the clone; `onboard-business` close-out removes it; its checklist's
  Sheet line points at product-sheet's "Onboarding a project"): not committed
  from here. The delivery carries a hand-on text for the #valor-dev session to
  pass to the Legacy room's session, which edits through its own practice.
- No edit to any real spec; the vault's brew script is untouched.

## Tests (made-up names and paths)

- A spec's `plugins` dirs reach that project's turn as `--plugin-dir` (claude
  code), `--skill` (pi) and a link (codex); another project's turn, and a turn
  with no project, get only `settings.plugin_dirs`.
- The line removed from the spec file: the next `_turn_for` has no such dir.
- A missing `plugins` dir is skipped in each harness, the rest still load.
- `~` expands; absent is `()`; an unknown path loads the spec without error.
- The update runner pulls a plugin dir's checkout (a local origin with a new
  commit) and leaves a non-git dir alone.

## Rollout

Merge; each Mac's kernel rolls its own merge, and the nightly update job
confirms it. Report two or three plain lines for thread 1797584119.049449.
