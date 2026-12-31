# Remove the local chat page (task 610c32f7)

**Ask.** Tom, #valor-dev, 2026-12-31 16:40 UTC (message 1798735208.433239):
"No one has ever used chat in the dashboard. I don't think it ever worked.
It can be removed." Removing the capability is his own ask, so it is his OK
under hard rule 2; every commit names "Tom, 2026-12-31, message
1798735208.433239". This change adds no check of any kind.

**Use, checked first (observed 2026-12-31, each Mac's own ledger over ssh,
from 2026-10-02 on).** On the Captain, Cowboy, Pirate and Bald: no
`message.received` on channel `local`, no row of task `local`, no
`notice.sent` to `local`, and no `local.send_message` effect (the one text
match is this task's own brief). No Mac has `com.valor.kernel.local`
loaded or a plist for it in `~/Library/LaunchAgents`. Every Mac's
`VALOR_OPERATOR_CHANNEL` is `slack`. No spec in `~/Desktop/Valor/projects`
names a `local` chat, so no spec changes and none needs a backup. The
dashboard (`ui/`) has no link to the page; that part of the brief is moot.

**Build: remove, in one commit.**
- `bridges/local/` whole (page, script, vendored renderer and sanitizer,
  `__main__` with its launchd label), and `docs/bridges/local.md`.
- `core/`: the `local` channel and `LOCAL_CHAT` in `intake.py` (operator
  sender and chat checks, operator-channel branches, notice wording),
  `settings.py` (`_operator_chat`'s `local` branch, `local_port`,
  `local_tokenfile`), `bridge.py` (the `local.send_message` declaration,
  its target check, its channel limits and its place in the send list),
  `channels.py`, `limit.py`, `reactions.py`, `rollout.py` `BRIDGES`; then
  anything vulture finds left unused.
- Session and persona texts: `skills/sdlc/converse.md:507`,
  `skills/valor/hooks/send_check.py`, `docs/persona.md`. Docs: root and
  `bridges/` READMEs, `core/README.md`, `architecture.md`, `tech-stack.md`,
  `machine.md`, `rollout.md` (the "Mac with only the local bridge"
  setup), `harnesses.md`, `bridges/telegram.md`. Old plans stay as records.
- Tests that name `local`: `conftest.py`, `test_kernel`, `test_compaction`,
  `test_rollout`, `test_thread_tags`, `test_usage_limit`, `test_reactions`,
  `test_permissions`, `test_health` move to a channel that exists.

**Kept: the token code.** Both waiting tasks plan to reuse it: 094053ca393c
(the status page's token, question of 16:30 UTC) and 6a2f760e46ee (the
history ports' per-task tokens, question of 16:36 UTC), each pending Tom's
grant. `ensure_token(path)` (a mode-600 token file, made once by hard link,
never rewritten) moves to `core/credentials.py`, the module that already
makes the kernel key directory's secrets, with its docstring. The
`X-Valor-Token` name and the `local-token` path go: each task names its own
file and header. Nothing calls it until one of them lands, so vulture would
fail on it: it gets one `ignore_names` entry in `pyproject.toml` whose
comment names both tasks; whichever lands first removes the entry. If Tom
refuses both grants, the function and entry go with that refusal.

**Out of scope.** Any token, refusal or Host check on the status page or
the history ports (the two tasks above). The marketing site. Old plan files.

**Tests.**
- `tests/test_credentials.py` (new): `ensure_token` makes a mode-600 file and
  returns its token; a second call returns the same token and leaves the
  file unchanged; a name already taken at link time keeps what is there.
- A requested `local.send_message` is refused with the broker's existing
  `NO_PERFORMER` reason, and a `message.received` on channel
  `local` is not Tom's (`intake`'s operator check).
- `tests/test_bloat.py` passes; the full suite passes in under 5 minutes.

**Rollout.** After the kernel merges: `ssh <mac> 'launchctl kickstart
gui/$(id -u)/com.valor.routine.update'` on each of the four Macs; confirm
each head is the merge, `launchctl list | grep kernel.local` is empty, and
no `com.valor.kernel.local.plist` exists. Report in two plain lines for
thread 1798735208.433239: what the record showed, and what was removed and
kept.
