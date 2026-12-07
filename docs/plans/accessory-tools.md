# Accessory tools: CompanyCam and PLAUD for a client project

Task 9771837aa8f3. Tom, #valor-dev, 2026-12-03: tooling for one project goes
in Valor's codebase as distinct modules, accessory tools, not core.

## Where it goes, and why

No existing place fits whole. The plugin (`skills/valor`) and the operator's
`~/.claude.json` MCP servers load into every project's turns; `tools/` holds
vendor code but nothing scopes it to a project; the spec has no MCP field.
So: each tool is its own directory under `tools/` (vendor-dependent, outside
`core/`), and the project spec gains one field, `tools`, naming the
accessory tools its turns load. Core learns one generic thing (a spec names
tool directories whose `mcp.json` joins the turn's `--mcp-config`) and
nothing about either vendor.

## What is built

1. **Spec field `tools`** (`core/workspace.py` `Spec`): a table, tool name to
   its settings, e.g. `tools.companycam = { token = "op://<Client>/CompanyCam/credential" }`,
   `tools.plaud = {}`. Read live each turn, like `client_op`, so adding it
   reaches a running chat session.
2. **Loading** (`core/__main__.py` `_turn_for`, `harnesses/claude_code.py`):
   for each named tool, `tools/<name>/mcp.json` (its `mcpServers` entries),
   with `{dir}`, `{op_token}` (the variable `tasks.client_op` derives from
   the spec's `client`, so it is named in one place) and each setting's
   `{key}` filled in, merged after the operator's user servers into
   `--mcp-config`. Chat sessions and tasks alike; other projects' turns get
   nothing new. Codex and Pi turns: not in scope (the client project runs Claude Code);
   said in the docs.
3. **`tools/companycam/`**: `mcp.json`, CompanyCam's official MCP server,
   streamable HTTP at `https://api.companycam.com/public_api/mcp` (probed
   2026-12-03: 401 asking for a Bearer token; read scope `read`), with
   Claude Code's `headersHelper` running `headers.py`. `headers.py` runs
   `op read <token ref>` with `OP_SERVICE_ACCOUNT_TOKEN=$<op_token>` at
   connection time and prints `{"Authorization": "Bearer …"}` to Claude Code
   only; on failure, one line on stderr naming what failed, never a value.
   Effect class `read`.
4. **`tools/plaud/`**: `mcp.json` runs PLAUD's official stdio MCP,
   `plaud-mcp` from `@plaud-ai/mcp@0.3.15` installed globally on Mac C
   (`npm install -g`, the Pi CLI's precedent in docs/rollout.md). Not the
   vendor's remote MCP (`https://mcp.plaud.ai/mcp`): Claude Code would keep
   its OAuth tokens in each turn's own `CLAUDE_CONFIG_DIR`, so they would not
   carry across turns, while the stdio server's `~/.plaud` files do.

   **Login.** The package's own `plaud-mcp login` needs a TTY, a browser on
   Mac C and the callback to `localhost:8199` within 120 s; a chat turn
   cannot hold a process across the client owner's reply. `login.mjs` (Node, run with
   Mac C's `node`) does the same login in two steps **with the package's
   own code**, imported from the pinned install (`getClient()` from its
   `dist/chunk-PWBSVRYN.js`): no token file in `~/.plaud`, so the client is
   the package's default **identity chain** (`resolveMcpConfig`: dynamic
   client registration at `https://mcp.plaud.ai/register`, cached in
   `oauth-client-mcp.json`; authorize and token at `mcp.plaud.ai`; scope
   `files-all file-sources file-notes file-audio`; tokens in
   `tokens-mcp-identity.json`). The identity chain because it is what the
   package itself chooses for a new login; the portal chain is its legacy
   fallback. `start`: `auth.createAuthorizationRequest()`, saves verifier
   and state (`~/.plaud/valor-login.json`, mode 600), prints the URL.
   `finish <address>`: checks the state, `auth.exchangeCode(code, verifier,
   state)` (the package writes the token file), removes the saved verifier,
   and prints the account the package reads
   (`/api/v2/account/current`). No `mcp-identity.json` is written: the
   package's `LocalIdentityGuard.assertReadAllowed` allows reads with no
   record, so its "confirm this identity" prompt, which only its own login
   asks, is skipped; the client owner's own Authorize click is that confirmation. Each
   `start` replaces any earlier pending one. Effect class `read`.
   Confirmed at build: `/register` issues a client id and the authorize URL
   opens Plaud's sign-in. A token for a real account is confirmed only by
   the client owner's login: Valor has no Plaud account and signs up for none.
5. **Docs**: `tools/README.md` (an Accessory tools section: the shape, each
   tool, its secret, what a person must do; that the address the client owner pastes
   back carries a single-use, short-lived code useless without the verifier
   kept on Mac C, so it may sit in a chat and the record, and that he
   replies within minutes; that `~/.plaud` is readable by any turn on
   Mac C, so "that project only" holds at the MCP config, a deny being governance), `projects/README.md` (`tools`),
   `projects/example.toml` (a made-up `tools` line), `docs/machine.md`
   (secrets table: CompanyCam token read at use time; PLAUD's token file).
6. **Live on Mac C**: merge; Mac C's update; Node ≥ 20 and the pinned
   package fetched there; the private `<client>.toml` gains the `tools` table
   (loaded with `Spec.load`, diff in the delivery); a turn of that project shows both
   servers in its config.
7. **The client session's instructions**, outside the public repo: a
   `Processes/PLAUD login.md` in the client's knowledge base on Mac C
   (`~/work-vault/<Client>`, which its turns read) and one sentence in the
   private spec's room text pointing at it: run `node <ai>/tools/plaud/login.mjs
   start`, send the client owner the link, run `finish` with the address he sends back;
   the vendor's "run plaud-mcp login in an interactive terminal" means this.
   The client session runs the real `start`, not this build.

## Out of scope

Knowify (held). Writes to either vendor. Codex/Pi wiring. Creating the vault,
service account or token (Tom and the client owner). Anything sent to the client owner.

## What waits on others (for the report)

- Tom: vault `<Client>`; a 1Password service account (e.g. `Valor <Client>`)
  with read on it only, its token placed as `op-token.<client>` in Mac C's
  kernel key directory (`OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>`). Item
  `CompanyCam`, type API Credential, field `credential`.
- The client owner: CompanyCam, a Read-only Personal Access Token (Integrations > Access
  Tokens) into that item. PLAUD, from the client session: open the link in
  any browser signed in to Plaud, Authorize, send back the address the page
  lands on, within minutes.
  A plain screen-share shows Mac C but gives the client owner no way to type his
  Plaud sign-in there; the build confirms what remote control Mac C
  offers and the report says so.

## Governance

Adds no check, gate, hook, validator or approval step. `tools` only adds
servers to a project's turns; it restricts nothing that exists today.

## Tests

- Spec: `tools` loads; absent means `{}`.
- Turn: a made-up project naming a made-up tool gets its servers in
  `--mcp-config` with `{dir}` and settings filled, beside the user servers;
  a project without `tools` gets only the user servers.
- `headers.py`: with a stub `op`, prints the header and runs `op` with the
  named client token as `OP_SERVICE_ACCOUNT_TOKEN`; with no token variable
  or a failing `op`, exits non-zero and prints no token text.
- `login.mjs`, against a local fake identity server (`/register`,
  `/authorize`, `/token`, `/api/v2/account/current`, a read route) named by
  the package's own `PLAUD_DEVKITS_URL`, with `HOME` a temp dir: `start`
  prints a URL with the registered client id, redirect
  `localhost:8199/auth/callback`, S256 challenge and state, saving the
  verifier mode 600; `finish` writes `tokens-mcp-identity.json` mode 600;
  then the pinned `plaud-mcp` over stdio, same `HOME` and server, answers
  `list_recordings` without AUTH_REQUIRED (the package's own read, its
  identity guard included). `finish` with a wrong state, or with no pending
  login, writes nothing and says to run `start`. Skipped when the pinned
  package is not installed (Mac C and the main Mac have it).
- `mcp.json` files parse and name only `{dir}` and declared settings.
