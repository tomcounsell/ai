# tools

Non-core components and vendor-dependent tooling.

## Scope

- Anything the core can run without: vendor API clients, ingestion, search.
- Each tool declares its effect class and reaches the world through the broker. The judgement legs are the exception: `read`-class clients the judgement port calls directly from the kernel process, metered and recorded on the task. The accessory tools are the other: MCP servers a project's turns call directly, every operation `read`.
- A tool is extracted on a demonstrated second need, never on a first. A tool unused for ninety days is deleted by default.

Governed by [docs/architecture.md](../docs/architecture.md) (effect classes and the broker) and [docs/tech-stack.md](../docs/tech-stack.md) (the broker's performers, in [docs/performers.md](../docs/performers.md)).

## Performers

- `push_branch.py`: `push_branch` (`act`) pushes one commit of a task's workspace to one branch of its origin, never with force, when requested; never to the task's target branch. `merge` (`act`) is the kernel's push of a passed candidate onto the target branch, performed only when the merge predicate holds; no turn is offered it. `push_branch` pushes to the task's `push_url` (else the origin URL recorded at start) and never carries a credential. `merge` is built from the task's Brief, pushes to the origin URL and target branch recorded there at start, from the kernel mirror with the GitHub token, whose own reach bounds which repositories it can write ([docs/machine.md](../docs/machine.md), Keychain). For a project whose spec sets `merge = "pr"`, `merge` is `PullRequestMerge`: it lands the head through the task's GitHub pull request, squashed with `gh` once its checks have passed, and never pushes the target branch ([docs/machine.md](../docs/machine.md), Where a merge lands). A performer's `usage` line is what a turn's Brief lists; `refuse` is checked at request and again before the intent.

- `meet.py`: `meet.join` (`act`), offered to a group chat's session or that of a DM a project spec takes: opens a call's
  session (`core/call.py`), on a new Meet (`gws meet spaces create`, open to anyone with its link),
  a given Meet link, or a Zoom meeting's link (docs/bridges/zoom.md), reports to the asking session that Valor is joining (the link comes only once Valor
  is in: the call's process posts it in the asking thread), and starts the call's process
  ([docs/bridges/meet.md](../docs/bridges/meet.md)).

## Accessory tools

A tool one project's turns load and no other's (Tom, 2026-12-03: "distinct
modules with clear separation of concern ... accessory tools, not core
capabilities"). Each is a directory here holding an `mcp.json` (Claude
Code's `mcpServers` shape) and whatever that server needs; a project's spec
names it under `tools`, with its settings (projects/README.md). Each turn of
that project, chat sessions and tasks alike, reads the spec and loads the
tool's servers after the operator's own (`tasks.tool_servers`, passed as
`--mcp-config`), with `{dir}` the tool's directory, `{op_token}` the
variable the client's own 1Password token is in
(`OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>`, named whether or not the token is
placed yet), and each setting by its name. Claude Code turns only; a Codex
or Pi turn loads none. "Only that project" holds at the MCP config: a
tool's files on the Mac (PLAUD's `~/.plaud`) are readable by any turn there,
as everything outside the kernel's paths is.

- `companycam/` (`read`): CompanyCam's official MCP server (beta),
  streamable HTTP at `https://api.companycam.com/public_api/mcp`, Bearer
  auth. Setting `token`, a 1Password reference to a Read-only Personal
  Access Token (CompanyCam, Integrations > Access Tokens, made by an Admin
  or Manager). Claude Code's `headersHelper` runs `headers.py` each time it
  connects: `op read` of the reference with the client's own service
  account, the header printed to Claude Code alone; no token in a file, a
  log or the config. With the client's token not yet placed, or the item
  missing, the server fails to connect and `headers.py`'s one stderr line
  says which.
- `plaud/` (`read`): PLAUD's official MCP server, `plaud-mcp` from
  `@plaud-ai/mcp@0.3.15` installed globally (`npm install -g
  @plaud-ai/mcp@0.3.15`, Node 20 or later), over stdio; its tokens are in
  `~/.plaud`, refreshed by the package. Not PLAUD's remote server
  (`https://mcp.plaud.ai/mcp`): Claude Code keeps a remote server's OAuth
  tokens in each turn's own config directory, so they would not outlast the
  turn. The vendor's `plaud-mcp login` (and the server's `login` tool) needs
  a terminal and a browser on this Mac within two minutes, so its "run
  plaud-mcp login in an interactive terminal" means instead `login.mjs`,
  which drives the package's own OAuth client (its default identity chain:
  client registration, authorize and token at `mcp.plaud.ai`) in two steps:
  - `node tools/plaud/login.mjs start` prints a link and keeps its PKCE
    verifier in `~/.plaud/valor-login.json` (mode 600); a later `start`
    replaces it. The account's owner opens the link in any browser where they
    can sign in to Plaud, on their own computer, and clicks Authorize. The
    browser then lands on `http://localhost:8199/auth/callback?code=…`,
    which fails to load there; they copy that address from the address bar
    and send it back, within minutes (the code's lifetime is PLAUD's, not
    stated).
  - `node tools/plaud/login.mjs finish '<address>'` exchanges the code
    (the package writes `tokens-mcp-identity.json`, mode 600; a legacy,
    pre-4.0 account's Portal token is moved to `tokens-mcp.json`, as the
    vendor's login does, and reads with the classic tools `list_files`,
    `get_file`, `get_note`, `get_transcript`), clears any
    pending identity confirmation the vendor's own login left, and prints
    the account it signed in as. The vendor's "confirm this identity" step
    is skipped: the owner's own Authorize is that confirmation.

  The address carries a one-time code, useless without the verifier kept
  on this Mac, so it may pass through a chat and the record.

## Workspace tools

Installed into every turn's `bin/` (`core/workspace.py` `WORKSPACE_TOOLS`, before each turn).

- `look` (`read`): a page's screenshot and DOM ([docs/browser.md](../docs/browser.md)).
- `valor_record.py`, as `valor-record`: `chats`, `messages [CHAT] [--search TEXT]`, `tasks`, `task ID`, `call CODE` (a Meet call's transcript; `call [CODE] --search WORDS` finds the lines and summaries of the project's calls holding every word, each with its call's date, title and code), `hours [--since D] [--until D]` (the blocks of time Valor worked on the project, as the `hours` routine writes them to its calendar), `waits` (what is waiting now: each task's open question and each post a chat session awaits a reply to, with how long, in Tom's working hours too, and each named wake still set, such as an ops room's `rhythm`, with when it is due; with `--json`, a question and a post carry a `link` to where it is answered, where the chat has one) read the turn's own project's record (messages and their bindings, tasks, effects), `memory WORDS` searches its memory as recall reads it, and `facts`, `sources`, `fact`, `entity`, `link` and `source` read and write the project's facts over time (docs/memory.md, Facts), `person WORDS` prints the dossier of each of the project's people a name or loose description fits (docs/memory.md, People), `page NAME` prints the sealed page on someone a turn is about to write to first, by a name, an alias or `<channel>:<id>`, or how to start one, `desk rows NAME` prints what waits on a person on their desk and `desk open NAME --folder F --email E` makes or finds their desk Sheet as the project's Google account (`core/desk.py`; here, since a turn cannot reach the kernel's Postgres), and `act start|answer|steer|stop|used` is a chat session's hands on its tasks, done in the turn through the gateway's `act` route, printing the outcome (`chat_tasks.py`), from the kernel at `$VALOR_RECORD_URL` (`core/record.py`). Standard library and Python 3.9. A read, but the fact writes, `desk open` and `act`, which POST to the kernel.
- `valor_read.py`, as `valor-telegram` and `valor-slack` (`read`): `read [CHAT] [--search TEXT]` reads or searches a chat's history through its running bridge, with Valor's own account. `valor-telegram chats [--search TITLE]` lists every chat Valor's Telegram account is in (id, kind, last active, title) and `valor-telegram members [CHAT]` a chat's members (id, name, username), to find a chat's id: metadata only, no message read or recorded. Standard library and Python 3.9, the turn's `python3`. No send: sends stay broker effects.

## Voice

`voice.py`, the launchd job `com.valor.voice` (`python -m tools.voice run | fetch | --plist`), on `127.0.0.1:settings.voice_port` (8714). One process holds Parakeet for every bridge on the Mac, since it peaks near 1.7 GB resident.

- `POST /transcribe {path}` -> `{text}`: Parakeet TDT 0.6B v3 (`settings.asr_model`, the model Handy runs) through onnx-asr, int8 on the CPU, with Silero VAD so any length is cut into segments; ffmpeg decodes any audio first. A Meet call is heard by a Gemini Live session instead (`core/call.py`, docs/bridges/meet.md). The bridges call it through `core.bridge.transcribe` for every `audio/*` attachment, waiting at most `TRANSCRIBE_TIMEOUT_S` (600 s).

The engine is the function `listen`: another model is a setting (`VALOR_ASR_MODEL`), another engine is one function.

Speech out is the yudame present skill's `tts.py`, which a turn runs itself, in the call's voice: `settings.call_voice` (`Alnilam`, `VALOR_CALL_VOICE`) on Google's Gemini TTS with the turn's `GEMINI_API_KEY`, so a voice note, a narrated video and a call sound the same (P-044), in the same Alnilam voice (a call speaks through its Gemini Live session, `core/call.py`, with no respelling; voice notes and videos send Yudame respelled, `tts.py`'s `GEMINI_SAYS`). With no Gemini key it falls back to Kokoro v1.0 (its default `am_michael`), whose files sit in `settings.tts_model_dir` (`~/.cache/kokoro-onnx`). The kernel puts both in every turn's env (`YUDAME_TTS_VOICE`, `KOKORO_MODELS_DIR`), so another voice is the one setting `VALOR_CALL_VOICE`. `fetch` downloads Parakeet and Silero VAD into the Hugging Face cache and Kokoro's two files from the kokoro-onnx release; every model a Mac keeps is [docs/local-models.md](../docs/local-models.md).

## Judgement legs

Adapters behind `core/judgement.py`'s `JudgementPort` ([docs/judgement-layer.md](../docs/judgement-layer.md)). Each is built by the composition root with its endpoint, pinned model, timeout, and key; makes one POST per call with no retry; and decodes any response into probabilities per label or a failure with a fixed sentence, so no provider text or key reaches a row or an exception.

- `jev.py`: the primary, TypeSafe's Jev, pinned `jev-1.13.0`.
- `gemini_decisions.py`: the fallback, Google's Decisions API `gemini-decision-1`, asked beside Jev on every judgement.

## Imports

- May import: `core/`.
- Imported by: `core/` through the broker and, for the judgement legs, the composition root (`core/__main__.py`); `harnesses/`, `routines/`, and `tests/`. Tools do not import each other's internals.

## Effect classes

- Every tool declares one class per operation: `read`, `propose`, or `act`.
- `read`: queries and fetches with no effect.
- `propose`: workspace writes, branches, drafts, anything that can be withdrawn.
- `act`: merge, send, pay, deploy. Performed by the broker when requested inside the task's ceiling, and reported to the chat session the task reports to. Sends are offered only to a chat session's turn.
- A tool that cannot say which class an operation is does not ship.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Anything the kernel depends on to enforce authority. That is `core/`.
- Comms channels. Those are `bridges/`.
- Harness wrappers. Those are `harnesses/`.
- Validators, linters, or checks that police agent behavior.
- Speculative tools written for a first need.
