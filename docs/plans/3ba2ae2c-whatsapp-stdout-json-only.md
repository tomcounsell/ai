# WhatsApp child: stdout carries JSON-RPC only (#3697, Sentry VALOR-Q4)

A bug fix: one commit with its test; this file is removed in that commit.

**Defect.** `bridges/rpc.py:75` (`_read`) parses every stdout line of the
WhatsApp child as JSON. Baileys's libsignal dependency calls
`console.info("Closing session", ...)` / `"Opening session"` at runtime;
Node writes `console.log/info/debug` to stdout, so the first such line
raises `JSONDecodeError: Expecting value: line 1 column 1 (char 0)` and the
bridge dies. (Observed: Sentry VALOR-Q4. Cause inferred from the code.)

**Fix.**
- New dependency-free `bridges/whatsapp/child/stdio.mjs`, imported first in
  `wa.mjs` (ahead of `@whiskeysockets/baileys`, so it is in place before any
  Baileys code runs). On import, unless `process.argv[2] === "pair"`, it sets
  `console.log`, `console.info` and `console.debug` to write to stderr
  (`console.error`). `warn`/`error` already go to stderr. `say()` keeps
  writing to `process.stdout` directly, so the RPC stream is unchanged.
- Pair mode is untouched: its `qr:` / `code:` / `paired` lines stay on
  stdout via `console.log`.
- One sentence in `docs/bridges/whatsapp.md`'s stdio JSON-RPC bullet: in
  `run`, console output goes to stderr, so stdout is JSON-RPC only.

A separate module rather than a body statement in `wa.mjs`, because the test
must run it without Baileys installed (the suite has no `node_modules`).

**Out of scope.** Filtering or tolerating non-JSON lines in `bridges/rpc.py`
(that would hide the defect and is a guard); Baileys version bump; changing
what libsignal logs.

**Tests** (`tests/test_whatsapp.py`, run with `settings.node`, a script in
`tmp_path` that imports `stdio.mjs` by absolute path, then calls
`console.info("Closing session")`, `console.log`, `console.debug` and
writes one JSON-RPC line with `process.stdout.write`):
1. Argv `run`: stdout is exactly the one JSON line (every line
   `json.loads`), and stderr holds "Closing session" and the others.
2. Argv `pair`: `console.log("code: ABCD-EFGH")` reaches stdout.
3. No mode argument (wa.mjs runs `run()` for anything but `pair`): stdout
   JSON-only, as in 1.
4. Source check: `wa.mjs`'s first import is `./stdio.mjs`, before the
   Baileys import.

Then the WhatsApp tests and the full suite. Commit message ends
"Closes #3697".

**Stakes.** Low: a reversible change to one child process's logging; a miss
leaves the bridge crashing as it does today.
