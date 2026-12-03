# Accessory tools: CompanyCam and PLAUD for the Solace project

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
   its settings, e.g. `tools.companycam = { token = "op://…", op_token = "OP_SERVICE_ACCOUNT_TOKEN_…" }`,
   `tools.plaud = {}`. Read live each turn, like `client_op`, so adding it
   reaches a running chat session.
2. **Loading** (`core/__main__.py` `_turn_for`, `harnesses/claude_code.py`):
   for each named tool, `tools/<name>/mcp.json` (its `mcpServers` entries),
   with `{dir}` and each setting's `{key}` filled in, merged after the
   operator's user servers into `--mcp-config`. Chat sessions and tasks
   alike; other projects' turns get nothing new. Codex and Pi turns: not in
   scope (Solace runs Claude Code); said in the docs.
3. **`tools/companycam/`**: `mcp.json`, CompanyCam's official MCP server,
   streamable HTTP at `https://api.companycam.com/public_api/mcp` (probed
   2026-12-03: 401 asking for a Bearer token; read scope `read`), with
   Claude Code's `headersHelper` running `headers.py`. `headers.py` runs
   `op read <token ref>` under the client's service account
   (`OP_SERVICE_ACCOUNT_TOKEN=$<op_token>`) at connection time and prints
   `{"Authorization": "Bearer …"}` to Claude Code only; on failure, one line
   on stderr naming what failed, never a value. Effect class `read`.
4. **`tools/plaud/`**: `mcp.json`, PLAUD's official stdio MCP pinned
   (`npx -y @plaud-ai/mcp@0.3.15`; tokens in `~/.plaud/tokens-mcp.json`), and
   `login.py`, a two-step login. Why written, not reused (rule 10): the
   vendor's `plaud-mcp login` needs a TTY, a browser on the same Mac and a
   callback to `localhost:8199` within 120 s, none of which John has from
   his own computer, and a chat turn cannot hold a process across his reply.
   `login.py start` makes the PKCE verifier, saves it (`~/.plaud`, mode
   600), prints the vendor's authorize URL (vendor client id and redirect);
   John opens it where he is signed in to Plaud, clicks Authorize, and sends
   back the address his browser lands on (`localhost:8199/auth/callback?code=…`,
   which fails to load on his machine). `login.py finish <address>`
   exchanges the code exactly as the pinned package does, writes
   `tokens-mcp.json` and the identity record the package's
   `LocalIdentityGuard` reads (`mcp-identity.json`, confirmed: John's own
   Authorize is the confirmation), both mode 600, and prints the account
   name. The vendor's own refresh then keeps it. Effect class `read`.
5. **Docs**: `tools/README.md` (an Accessory tools section: the shape, each
   tool, its secret, what a person must do), `projects/README.md` (`tools`),
   `projects/example.toml` (a made-up `tools` line), `docs/machine.md`
   (secrets table: CompanyCam token read at use time; PLAUD's token file).
6. **Live on the Bald**: merge; the Bald's update; Node ≥ 20 and the pinned
   package fetched there; the private `solace.toml` gains the `tools` table
   (loaded with `Spec.load`, diff in the delivery); a Solace turn shows both
   servers in its config; `login.py start` run once to show the URL forms.

## Out of scope

Knowify (held). Writes to either vendor. Codex/Pi wiring. Creating the vault,
service account or token (Tom and John). Anything sent to John.

## What waits on others (for the report)

- Tom: vault `Solace`; a 1Password service account (e.g. `Valor Solace`)
  with read on it, its token placed as `op-token.solace` in the Bald's
  kernel key directory (`OP_SERVICE_ACCOUNT_TOKEN_SOLACE`). Item
  `CompanyCam`, type API Credential, field `credential`.
- John: CompanyCam, a Read-only Personal Access Token (Integrations > Access
  Tokens) into that item. PLAUD, the link, Authorize, the address back.
  A plain screen-share shows the Bald but gives John no way to type his
  Plaud sign-in there; the build confirms what remote control the Bald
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
- `login.py`: `start` prints a URL with the vendor client id, redirect,
  S256 challenge and state, and saves the verifier mode 600; `finish`
  against a local fake token and user endpoint (the package's own
  `PLAUD_TOKEN_URL`/`PLAUD_API_BASE` overrides) writes `tokens-mcp.json` and
  `mcp-identity.json` mode 600 in the shapes the pinned package reads;
  `finish` with no pending login says to run `start`.
- `mcp.json` files parse and name only `{dir}` and declared settings.
