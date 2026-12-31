"""The model gateway: the one path a turn's model calls take.

It also answers a turn's `valor-record` (`GET <base>/record/<verb>`, and
`POST <base>/record/facts` for the project's facts) from `core/record.py`,
for the project of the token's task, never upstream; and a chat session's
`valor-record act` (`POST <base>/record/act`), which requests its
`task.start|answer|steer|stop|used` from the broker in the turn, so the turn
reads the outcome before it writes the reply that reports it.

A local HTTP proxy with two model routes. A turn is pointed at it with a per-turn
token in the path (`ANTHROPIC_BASE_URL`, or `<base>/openai/v1` for an
OpenAI client), so every call the harness makes, including its own side
calls, passes through here.

- **The Anthropic route** (every tail not starting `openai/`) speaks the
  Messages wire format to `settings.upstream` and is metered on
  `POST /v1/messages`, recorded `route: "gateway"`.
- **The OpenAI route** (tails starting `openai/`, the prefix removed)
  speaks the Responses API to `settings.openai_upstream` and is metered
  on `POST v1/responses`, recorded `route: "openai"`; any other POST
  (chat completions among them) is answered 400, not metered.

For each metered call the gateway:

1. prices the request and opens the call with a ledger row (refused, with
   a ledger row, only when the task is stopped; a model the tables lack is
   priced at its family's highest rates and its charge marked `unpriced`);
2. forwards the request upstream and streams the response back unchanged,
   reading the usage the provider reports as it passes;
3. charges what the provider reported when the call closes.

A revoke cuts every in-flight call of the task at once, and so does the
turn's exit; a call whose client disconnects is cut alone. The gateway sets
no timeout of its own: a call lasts as long as a client waits for it. A call
that ends without its final usage (cut, or the client died) is charged so
the ledger never records less than the invoice: on the Anthropic route its
input as reported plus every output token it was allowed; on the OpenAI
route, which reports input only at the end, the worst case estimated before
the call. Other paths (token counting, model lists) cost nothing and pass
through unmetered; `POST v1/messages/batches`, a model call the gateway
cannot meter, is answered 400.

**The Claude credential.** A turn runs with its own Claude Code config
directory, which holds no login, so it carries a placeholder (`TURN_TOKEN`)
and the gateway, when given a `credential`, drops whatever `authorization`
or `x-api-key` the turn sent and sets the kernel's own: a long-lived token
in the kernel key directory (`claude setup-token`) when one is there,
otherwise the access token of the machine's Claude Code login, read from
the Keychain through `security` at most once a minute,
except that the first 401 after a read allows one more (the user's own
sessions rotate the token). The kernel
never refreshes that login: refresh tokens rotate, and a refresh here could
sign out the user's own sessions. An expired login is a 401 naming the
remedy, never a silent fallback. A turn on a project whose spec names a
`client` with its own long-lived token, `claude-token.<client>` beside
`claude-token` (`claude setup-token` signed in as the client's account), is
sent that token instead, so the client's account bills it.

**The OpenAI key.** `OpenAIKey` reads the kernel's key from its key file
(`python -m core openai-key`). On the OpenAI route the turn's
`authorization`, `x-api-key`, `openai-organization`, and `openai-project`
are dropped and the kernel's key set; with no kernel key the turn's own
`authorization` is forwarded and metered the same way, recorded
`credential: "turn"`. An upstream 401 is answered with the
gateway's own body naming which key was refused, since OpenAI's can echo
part of the key; a refused kernel key invalidates only the OpenAI key. The
turn's `proxy-authorization` is dropped on both routes.

The path is matched and forwarded in one normal form (`_normal`), so what
is metered is what is forwarded. No credential is ever in a ledger row, an exception, or a
log line.
"""

import asyncio
import json
import posixpath
import secrets
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

import aiohttp
from aiohttp import web
from yarl import URL

from core import binaries, broker, credentials, db, record, spending, tasks
from core.ledger import new_id
from core.settings import model_effort, resolve_model, settings

# Hop-by-hop and length headers are recomputed on each side.
# A proxy credential is never the upstream's business, on either route.
DROP_REQUEST = {
    "host",
    "content-length",
    "accept-encoding",
    "connection",
    "transfer-encoding",
    "proxy-authorization",
}
DROP_RESPONSE = {"content-length", "content-encoding", "transfer-encoding", "connection"}


# What a turn carries in place of a Claude credential; the gateway replaces it.
TURN_TOKEN = "valor-turn-holds-no-credential"
CREDENTIAL_HEADERS = {"authorization", "x-api-key"}
# OpenAI's account headers: a turn never picks the organization or project
# a call bills to, and never learns the kernel's.
OPENAI_ACCOUNT_HEADERS = {"openai-organization", "openai-project"}
OPENAI_PREFIX = "openai/"
OPENAI_KEY_NAME = "OPENAI_API_KEY"
KEYCHAIN_SERVICE = "Claude Code-credentials"


class CredentialUnavailable(RuntimeError):
    """The kernel has no usable Claude credential; the message names the
    remedy and never any part of a credential."""


class Unanswered(RuntimeError):
    """A one-shot call (`ask`) did not answer."""


async def ask(claude: str, base: str, home: Path, seat: str, system: str, text: str) -> str:
    """One `claude -p` call with no tools, settings or MCP on the `seat`,
    through the gateway at `base` (a runner's `issue`), so it is metered on
    that run: the reply's text, or `Unanswered`."""
    model = resolve_model(seat)
    argv = [claude, "-p", "--model", model, *model_effort(model), "--system-prompt", system, "--tools", "",
            "--setting-sources", "", "--strict-mcp-config", "--output-format", "json", text]  # fmt: skip
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "ANTHROPIC_BASE_URL": base,
           "CLAUDE_CONFIG_DIR": str(home), "CLAUDE_CODE_OAUTH_TOKEN": TURN_TOKEN}  # fmt: skip
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, env=env, cwd=str(home), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError as exc:
        raise Unanswered(f"claude: {exc}") from None
    out, _ = await proc.communicate()
    try:
        got = json.loads(out)
        said = str(got["result"]).strip()
    except ValueError, KeyError:
        raise Unanswered(f"claude returned {out.decode(errors='replace')[:200]!r}") from None
    if proc.returncode != 0 or got.get("is_error") or not said:
        raise Unanswered(f"claude failed: {said[:200]}")
    return said


class ClaudeLogin:
    """The credential the gateway sends upstream for every turn.

    The Keychain is read at most once a minute (`min_interval_s`), whether
    the last read succeeded or failed, so an expired login does not run
    `security` on every call; the one exception is the first 401 after a
    read, which may read again at once. `keychain` reads the login item's JSON, or returns None when there
    is none; tests pass their own."""

    def __init__(
        self,
        token_file: str | None = None,
        ttl_s: float = 60.0,
        service: str = KEYCHAIN_SERVICE,
        keychain=None,
        min_interval_s: float = 60.0,
    ):
        self.token_file = Path(token_file or settings.claude_token_file)
        self.service = service
        self.ttl_s = ttl_s
        self.min_interval_s = min_interval_s
        self.keychain = keychain or self._security
        self._cached: tuple[str | CredentialUnavailable, float] | None = None
        self._stale = False
        self._retried = False
        self._retry_now = False
        self._lock = threading.Lock()

    def invalidate(self) -> None:
        """A 401: the next call reads again. The first 401 after a read may
        read at once, since the user's own sessions rotate the token; later
        ones wait out `min_interval_s`."""
        with self._lock:
            if not self._stale and not self._retried:
                self._retry_now = True
            self._stale = True

    def token(self) -> str:
        with self._lock:
            now = time.monotonic()
            if self._cached is not None:
                value, at = self._cached
                fresh = not self._stale and now - at < self.ttl_s
                if fresh or (now - at < self.min_interval_s and not self._retry_now):
                    if isinstance(value, CredentialUnavailable):
                        raise value
                    return value
            self._retried = self._retry_now
            self._retry_now = False
            try:
                value = self._read()
            except CredentialUnavailable as exc:
                self._cached, self._stale = (exc, now), False
                raise
            self._cached, self._stale = (value, now), False
            return value

    def _security(self) -> str | None:
        try:
            done = subprocess.run(
                [binaries.require(binaries.SECURITY), "find-generic-password", "-s", self.service, "-w"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (binaries.Untrusted, subprocess.TimeoutExpired) as exc:
            raise CredentialUnavailable(f"the Keychain could not be read: {type(exc).__name__}") from None
        return done.stdout if done.returncode == 0 else None

    def _read(self) -> str:
        if self.token_file.is_file():
            value = self.token_file.read_text().strip()
            if value:
                return value
        raw = self.keychain()
        if raw is None:
            raise CredentialUnavailable(
                "no Claude login in the Keychain: log in with `claude`, or install a long-lived token "
                f"at {self.token_file}"
            )
        try:
            oauth = json.loads(raw)["claudeAiOauth"]
            access, expires = str(oauth["accessToken"]), oauth.get("expiresAt")
            expired = expires is not None and float(expires) / 1000 < time.time()
        except ValueError, KeyError, TypeError:
            raise CredentialUnavailable("the Keychain's Claude login is not in the shape expected") from None
        if expired:
            raise CredentialUnavailable(
                "the Claude login's access token has expired: run any claude session, or install a "
                f"long-lived token at {self.token_file} (`claude setup-token`)"
            )
        if not access:
            raise CredentialUnavailable("the Keychain's Claude login holds no access token")
        return access


class OpenAIKey:
    """The kernel's OpenAI key, read from `settings.openai_keyfile` at most
    once a minute, or at once after a 401. `token()` is None when the file
    or the key is missing, and the route then forwards the turn's own."""

    def __init__(self, keyfile: str | None = None, ttl_s: float = 60.0):
        self.keyfile = Path(keyfile or settings.openai_keyfile)
        self.ttl_s = ttl_s
        self._cached: tuple[str | None, float] | None = None
        self._lock = threading.Lock()

    def invalidate(self) -> None:
        with self._lock:
            self._cached = None

    def token(self) -> str | None:
        with self._lock:
            now = time.monotonic()
            if self._cached is not None and now - self._cached[1] < self.ttl_s:
                return self._cached[0]
            try:
                value = credentials.read_key(self.keyfile, OPENAI_KEY_NAME, "openai-key")
            except credentials.MissingKey, OSError:
                value = None
            self._cached = (value, now)
            return value


# A chat session's task actions, `valor-record act <verb>`.
ACTS = ("start", "answer", "steer", "stop", "used")


@dataclass(frozen=True)
class Grant:
    task_id: str
    turn_id: str


class Meter:
    """Reads provider usage out of a Messages response, streamed or not."""

    def __init__(self):
        self.usage: dict = {}
        self.started = False
        self.complete = False
        self._buffer = b""

    def feed(self, chunk: bytes) -> None:
        self._buffer += chunk
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            if line.startswith(b"data:"):
                try:
                    self._event(json.loads(line[5:]))
                except ValueError:
                    continue

    def whole(self, body: bytes) -> None:
        try:
            message = json.loads(body)
        except ValueError:
            return
        if isinstance(message, dict) and "usage" in message:
            self.usage = dict(message["usage"])
            self.started = self.complete = True

    def _event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "message_start":
            self.usage = dict(event.get("message", {}).get("usage") or {})
            self.started = True
        elif kind == "message_delta":
            for key, value in (event.get("usage") or {}).items():
                if value is not None:
                    self.usage[key] = value
        elif kind == "message_stop":
            self.complete = True


class OpenAIMeter:
    """Reads usage out of a Responses API response, streamed or not: the
    reported usage, the tier it ran at, and the fee-bearing tool calls.
    A `usage: null` (a queued response) is no usage."""

    FINAL = ("response.completed", "response.incomplete", "response.failed")

    def __init__(self):
        self.usage: dict | None = None
        self.tier: str | None = None
        self.started = False
        self.request_id: str | None = None
        self._seen: dict[str, str] = {}  # streamed call item id -> fee line
        self._final: dict[str, int] | None = None
        self._buffer = b""

    @property
    def complete(self) -> bool:
        return self.usage is not None

    @property
    def tool_calls(self) -> dict[str, int]:
        """Fee-bearing calls by fee line: the final output's when it came,
        otherwise those seen streaming, so no call is counted twice."""
        if self._final is not None:
            return self._final
        counts: dict[str, int] = {}
        for line in self._seen.values():
            counts[line] = counts.get(line, 0) + 1
        return counts

    def headers(self, headers) -> None:
        self.request_id = headers.get("x-request-id")

    def feed(self, chunk: bytes) -> None:
        self._buffer += chunk
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            if line.startswith(b"data:"):
                try:
                    event = json.loads(line[5:])
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self._event(event)

    def whole(self, body: bytes) -> None:
        try:
            response = json.loads(body)
        except ValueError:
            return
        if isinstance(response, dict) and "usage" in response:
            self.started = True
            self._response(response)

    def _event(self, event: dict) -> None:
        self.started = True
        kind = event.get("type")
        if kind == "response.output_item.added":
            item = event.get("item") or {}
            line = spending.fee_item(str(item.get("type")))
            if line:
                self._seen[str(item.get("id") or len(self._seen))] = line
        elif kind in self.FINAL and self.usage is None:
            self._response(event.get("response") or {})

    def _response(self, response: dict) -> None:
        if isinstance(response.get("usage"), dict):
            self.usage = dict(response["usage"])
            self.tier = response.get("service_tier")
            counts: dict[str, int] = {}
            for item in response.get("output") or []:
                line = spending.fee_item(str((item or {}).get("type")))
                if line:
                    counts[line] = counts.get(line, 0) + 1
            # The response's own count of a tool's requests, when it is
            # more than the items show.
            for line, used in (response.get("tool_usage") or {}).items():
                n = used.get("num_requests") if isinstance(used, dict) else None
                if line in counts or (isinstance(n, int) and n > 0 and spending.is_fee_line(line)):
                    counts[line] = max(counts.get(line, 0), n if isinstance(n, int) else 0)
            self._final = counts


class Gateway:
    def __init__(
        self,
        dsn: str | None = None,
        upstream: str | None = None,
        credential: ClaudeLogin | None = None,
        openai_upstream: str | None = None,
        openai_credential: OpenAIKey | None = None,
        performers=None,
        judgement_port=None,
    ):
        self.dsn = dsn or settings.dsn()
        # The judgement port the send check asks through (`sendcheck`); none, and it passes every send.
        self.judgement_port = judgement_port
        # The kernel's performers factory (`router.PerformersFactory`), for `act`.
        self.performers = performers
        self.credential = credential
        self.upstream = (upstream or settings.upstream).rstrip("/")
        self.openai_credential = openai_credential
        self.openai_upstream = (openai_upstream or settings.openai_upstream).rstrip("/")
        self.grants: dict[str, Grant] = {}
        # Each grant's client, read from its task's spec on its first call.
        self.client_of: dict[Grant, str | None] = {}
        self.client_credentials: dict[str, ClaudeLogin] = {}
        self.revoked: set[str] = set()
        # Each grant's calls, so a turn's end touches only its own.
        self.calls: dict[Grant, set[asyncio.Task]] = {}
        self.upstream_calls: dict[Grant, set[asyncio.Task]] = {}
        # Calls whose client left before they were sent: they are not sent.
        self.abandoned: set[asyncio.Task] = set()
        self.url: str | None = None
        self._runner: web.AppRunner | None = None
        self._session: aiohttp.ClientSession | None = None

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> str:
        app = web.Application(client_max_size=64 * 1024 * 1024)
        # Before the catch-all, which forwards any other tail upstream.
        app.router.add_route("*", "/t/{token}/record/{verb}", self.record)
        app.router.add_route("*", "/t/{token}/{tail:.*}", self.handle)
        self._runner = web.AppRunner(app, handler_cancellation=True)
        await self._runner.setup()
        site = web.TCPSite(self._runner, host, port)
        await site.start()
        bound = site._server.sockets[0].getsockname()[1]
        self.url = f"http://{host}:{bound}"
        self._session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None),
            auto_decompress=False,
        )
        return self.url

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
        if self._runner is not None:
            await self._runner.cleanup()

    # -- grants ---------------------------------------------------------------

    def issue(self, task_id: str, turn_id: str) -> str:
        """A base URL for one turn. The token lives only in this process."""
        token = secrets.token_urlsafe(24)
        self.grants[token] = Grant(task_id, turn_id)
        return f"{self.url}/t/{token}"

    def _of(self, grants, task_id: str, turn_id: str | None) -> list[Grant]:
        return [g for g in grants if g.task_id == task_id and turn_id in (None, g.turn_id)]

    def retire(self, task_id: str, turn_id: str | None = None) -> None:
        """Forget the turn's tokens, or with no turn every token of the task.
        Later calls on them are refused. A turn's end retires only its own:
        a call's front model shares its task with the worker's turns, and
        the worker's first turn ending retired the front's token (a
        Mac, 2026-11-05: Valor went silent mid-call)."""
        mine = self._of(self.grants.values(), task_id, turn_id)
        for token in [t for t, g in self.grants.items() if g in mine]:
            del self.grants[token]
        for grant in mine:
            self.client_of.pop(grant, None)

    def revoke(self, task_id: str) -> None:
        """Retire the task's tokens and cut its in-flight calls now, whether
        they are streaming or still waiting on the provider."""
        self.revoked.add(task_id)
        self.retire(task_id)
        self.cut(task_id)

    def cut(self, task_id: str, turn_id: str | None = None) -> None:
        """Cut the turn's (or with no turn, the task's) calls that are
        waiting on or streaming from the provider; each is still charged. A
        turn's exit cuts its calls, since no client is left to read them."""
        for grant in self._of(list(self.upstream_calls), task_id, turn_id):
            for call in list(self.upstream_calls[grant]):
                call.cancel()

    async def drain(self, task_id: str, turn_id: str | None = None) -> None:
        """Wait until every call of the turn (or the task) has been charged."""
        while pending := [c for g in self._of(list(self.calls), task_id, turn_id) for c in self.calls[g]]:
            await asyncio.wait(pending)

    # -- the project's record --------------------------------------------------

    async def record(self, request: web.Request) -> web.Response:
        """`valor-record`'s read of the turn's own project (`core/record.py`),
        on a connection of its own in a thread of its own, so a slow read
        never holds up a streaming call."""
        grant = self.grants.get(request.match_info["token"])
        if grant is None or grant.task_id in self.revoked:
            return web.json_response({"error": "turn token revoked or unknown"}, status=403)
        verb, body = request.match_info["verb"], None
        if request.method == "POST" and verb == "act":
            return await self._act(grant, request)
        if request.method == "POST" and verb == "sendcheck":
            return await self._sendcheck(grant, request)
        if request.method == "POST" and verb in record.WRITES:
            try:
                body = await request.json()
            except ValueError:
                return web.json_response({"error": "the body is not JSON"}, status=400)
        elif request.method != "GET":
            return web.json_response({"error": "the record is read with GET"}, status=405)
        try:
            found = await asyncio.to_thread(
                asyncio.run,
                record.answer(self.dsn, grant.task_id, verb, dict(request.query), body),
            )
        except record.NotFound as exc:
            return web.json_response({"error": str(exc)}, status=404)
        return web.json_response(found, dumps=lambda v: json.dumps(v, default=str, ensure_ascii=False))

    async def _sendcheck(self, grant: Grant, request: web.Request) -> web.Response:
        """The send check of a chat turn's sends (`core/send_check.py`), on this
        loop, the one the judgement port's held calls run on, so a judgement
        past the check's budget still writes its rows."""
        from core import send_check

        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "the body is not JSON"}, status=400)
        if not settings.send_check or self.judgement_port is None or not isinstance(body, dict):
            return web.json_response({"feedback": None})
        # The whole check, its ledger reads included, answers within its total: past it the
        # message goes, and the check (shielded) still writes its row.
        job = asyncio.shield(
            send_check.check(self.judgement_port, self.dsn, grant.task_id, grant.turn_id, body)
        )
        try:
            found = await asyncio.wait_for(job, send_check.TOTAL_S)
        except TimeoutError:
            found = {"feedback": None}
        return web.json_response(found)

    async def _act(self, grant: Grant, request: web.Request) -> web.Response:
        """A chat session's task action, `{verb, target, payload, key}`
        with `verb` one of `ACTS`, requested from the broker as
        `task.<verb>` now, with the request id `<turn>/act/<key>`: the same
        intent and outcome rows, performers and ceiling as an end-of-turn
        effect file, so the same key in a turn is the standing answer."""
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "the body is not JSON"}, status=400)
        verb = body.get("verb") if isinstance(body, dict) else None
        if verb not in ACTS or self.performers is None:
            return web.json_response({"error": f"no act {verb!r}; one of {', '.join(ACTS)}"}, status=404)
        action = broker.Action(f"task.{verb}", str(body.get("target") or ""), dict(body.get("payload") or {}))

        async def act() -> broker.Outcome:
            async with await db.connect(self.dsn, application_name="valor-record") as conn:
                built = self.performers(await tasks.brief(conn, grant.task_id))
                return await broker.request(
                    conn, built, grant.task_id, action, request_id=f"{grant.turn_id}/act/{body.get('key')}"
                )

        o = await asyncio.to_thread(asyncio.run, act())
        return web.json_response(
            {"kind": o.kind, "error": o.error, "result": o.result, "effect_id": o.effect_id},
            dumps=lambda v: json.dumps(v, default=str, ensure_ascii=False),
        )

    # -- the call path --------------------------------------------------------

    async def handle(self, request: web.Request) -> web.StreamResponse:
        grant = self.grants.get(request.match_info["token"])
        if grant is None or grant.task_id in self.revoked:
            return _error(403, "permission_error", "turn token revoked or unknown")
        raw_path, _, raw_query = request.raw_path.partition("?")
        prefix = f"/t/{request.match_info['token']}/"
        tail = _normal(raw_path[len(prefix) :] if raw_path.startswith(prefix) else "")
        query = f"?{raw_query}" if raw_query else ""
        body = await request.read()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in DROP_REQUEST}
        headers["accept-encoding"] = "identity"
        if tail.startswith(OPENAI_PREFIX):
            return await self._openai(request, grant, tail[len(OPENAI_PREFIX) :], query, headers, body)
        path = "/" + tail + query
        if self.credential is not None:
            headers = {k: v for k, v in headers.items() if k.lower() not in CREDENTIAL_HEADERS}
            credential = await self._claude(grant)
            try:
                headers["authorization"] = "Bearer " + await asyncio.to_thread(credential.token)
            except CredentialUnavailable as exc:
                return _error(401, "authentication_error", str(exc))
        if request.method == "POST" and tail == "v1/messages":
            return await self._call(grant, self._metered(request, grant, path, headers, body))
        if request.method == "POST" and tail.startswith("v1/messages/batches"):
            return _error(400, "invalid_request_error", "batches are not metered")
        return await self._forward(request, self.upstream + path, headers, body)

    async def _claude(self, grant: Grant) -> ClaudeLogin:
        """The Claude credential for the grant's calls: its client's own
        token when the file is there, else the kernel's."""
        if grant not in self.client_of:
            self.client_of[grant] = await asyncio.to_thread(asyncio.run, self._client(grant.task_id))
        client = self.client_of[grant]
        if client:
            path = self.credential.token_file.with_name(f"claude-token.{client}")
            if path.is_file():
                if client not in self.client_credentials:
                    self.client_credentials[client] = ClaudeLogin(str(path), keychain=lambda: None)
                return self.client_credentials[client]
        return self.credential

    async def _client(self, task_id: str) -> str | None:
        async with await db.connect(self.dsn) as conn:
            try:
                return (await record.spec_of(conn, task_id)).client
            except record.NotFound:
                return None

    async def _call(self, grant: Grant, coro) -> web.StreamResponse:
        """Run one metered call as its own task, which `drain` waits on. A
        client that leaves cancels only the wait: a call waiting on the
        provider is cut; one not yet sent is never sent; one being charged
        is left to finish. Either way its charge lands before this returns."""
        call = asyncio.create_task(coro)
        self.calls.setdefault(grant, set()).add(call)
        call.add_done_callback(self.calls[grant].discard)
        try:
            return await asyncio.shield(call)
        except asyncio.CancelledError:
            if call in self.upstream_calls.get(grant, ()):
                call.cancel()
            elif not call.done():
                self.abandoned.add(call)
                call.add_done_callback(self.abandoned.discard)
            await asyncio.shield(call)
            raise

    def _answered(self, status: int, openai: str | None) -> None:
        """A 401 invalidates the credential it refused. Here and not after
        `handle`'s await: a client that has read the whole 401 may leave
        before the call returns."""
        if status != 401:
            return
        if openai is None and self.credential is not None:
            for credential in (self.credential, *self.client_credentials.values()):
                credential.invalidate()
        elif openai == "kernel" and self.openai_credential is not None:
            self.openai_credential.invalidate()

    async def _openai(self, request, grant: Grant, tail: str, query: str, headers, body):
        """The OpenAI route: the turn's credential and
        account headers dropped, the kernel's key set when it has one and
        the turn's own forwarded when it has none, an upstream 401 answered
        with the gateway's own body."""
        headers = {k: v for k, v in headers.items() if k.lower() not in OPENAI_ACCOUNT_HEADERS}
        key = None
        if self.openai_credential is not None:
            key = await asyncio.to_thread(self.openai_credential.token)
        if key is not None:
            headers = {k: v for k, v in headers.items() if k.lower() not in CREDENTIAL_HEADERS}
            headers["authorization"] = "Bearer " + key
        url = self.openai_upstream + "/" + tail + query
        source = "kernel" if key is not None else "turn"
        if request.method == "POST" and tail == "v1/responses":
            return await self._call(grant, self._metered_openai(request, grant, url, headers, body, source))
        if request.method == "POST":
            # Chat completions, embeddings, batches and the rest report usage
            # in shapes the meter does not read.
            return _openai_error(400, "invalid_request_error", f"POST {tail} is not metered")
        return await self._forward(request, url, headers, body, openai=source)

    async def _forward(self, request, url, headers, body, openai: str | None = None) -> web.StreamResponse:
        """Forward one unmetered call. `openai` names the credential an
        OpenAI call carries ("kernel" or "turn"); None is the Anthropic
        route."""
        try:
            async with self._session.request(
                request.method, URL(url, encoded=True), headers=headers, data=body
            ) as up:
                self._answered(up.status, openai)
                if openai and up.status == 401:
                    return _openai_refused(openai)
                return web.Response(
                    status=up.status, body=await up.read(), headers=_response_headers(up, openai)
                )
        except aiohttp.ClientConnectorError as exc:
            return _unreachable(exc, openai)
        except aiohttp.ClientError as exc:
            return _ended(exc, openai)

    async def _metered(self, request, grant: Grant, path, headers, body) -> web.StreamResponse:
        try:
            message = json.loads(body)
            model = message["model"]
            max_tokens = int(message.get("max_tokens") or 0)
        except ValueError, KeyError, TypeError:
            return _error(400, "invalid_request_error", "gateway could not read the request")
        price, unpriced = spending.charge_prices(model)
        estimated = spending.estimate_input(message)
        call_id = new_id()
        call = {
            "call_id": call_id,
            "turn_id": grant.turn_id,
            "model": model,
            "route": "gateway",
            "estimated_input": estimated,
            "max_tokens": max_tokens,
            "estimate_usd_micros": spending.worst_case(estimated, max_tokens, price),
            "unpriced": unpriced,
            # The turn runs inside the task's run, which holds this lock.
            "holder": f"run:{grant.task_id}",
        }
        async with await db.connect(self.dsn) as conn:
            try:
                await spending.open_call(conn, grant.task_id, call)
            except tasks.TaskStopped:
                return _error(400, "invalid_request_error", "refused: the task is stopped")

        return await self._stream(
            request,
            grant,
            self.upstream + path,
            headers,
            body,
            Meter(),
            lambda meter, status, cut, unsent: self._close(grant, call, price, meter, status, cut, unsent),
            openai=None,
        )

    async def _metered_openai(self, request, grant: Grant, url, headers, body, source) -> web.StreamResponse:
        try:
            message = json.loads(body)
            model = message["model"]
            if not isinstance(model, str) or not isinstance(message.get("tools") or [], list):
                raise TypeError
        except ValueError, KeyError, TypeError:
            return _openai_error(400, "invalid_request_error", "gateway could not read the request")
        price, unpriced = spending.openai_charge_prices(model)
        unpriced_item = spending.openai_unpriced(message)
        estimate = spending.openai_estimate(message, price)
        call_id = new_id()
        call = {
            "call_id": call_id,
            "turn_id": grant.turn_id,
            "model": model,
            "route": "openai",
            "credential": source,
            "estimated_input": estimate["estimated_input"],
            "max_tokens": estimate["max_tokens"],
            "estimate_usd_micros": estimate["estimate_usd_micros"],
            "unpriced": unpriced or unpriced_item is not None,
            "unpriced_item": unpriced_item,
            # The turn runs inside the task's run, which holds this lock.
            "holder": f"run:{grant.task_id}",
        }
        async with await db.connect(self.dsn) as conn:
            try:
                await spending.open_call(conn, grant.task_id, call)
            except tasks.TaskStopped:
                return _openai_error(400, "invalid_request_error", "refused: the task is stopped")
        return await self._stream(
            request,
            grant,
            url,
            headers,
            body,
            OpenAIMeter(),
            lambda meter, status, cut, unsent: self._close_openai(
                grant, call, estimate, price, meter, status, cut, unsent
            ),
            openai=source,
        )

    async def _stream(self, request, grant: Grant, url, headers, body, meter, close, openai: str | None):
        """Forward one opened call and stream its response back, feeding the
        meter, then charge it through `close` whatever happened. `openai` is
        as in `_forward`."""
        fail = _openai_error if openai else _error
        status = None
        cut = False
        unsent = False
        response = None
        failed = None
        me = asyncio.current_task()
        upstream = self.upstream_calls.setdefault(grant, set())
        upstream.add(me)
        # From here `cut`, `revoke`, and a leaving client cancel this call.
        # One whose client already left, or whose token was retired while it
        # opened, is not sent: a turn that has exited is never waited on.
        if me in self.abandoned or self.grants.get(request.match_info["token"]) is not grant:
            upstream.discard(me)
            await close(meter, status, cut, True)
            return fail(403, "permission_error", "turn token revoked or unknown")
        try:
            async with self._session.post(URL(url, encoded=True), headers=headers, data=body) as up:
                status = up.status
                self._answered(status, openai)
                if hasattr(meter, "headers"):
                    meter.headers(up.headers)
                if openai and status == 401:
                    # The upstream's body can echo part of the key.
                    response = _openai_refused(openai)
                    return response
                response = web.StreamResponse(status=up.status, headers=_response_headers(up, openai))
                await response.prepare(request)
                streaming = "event-stream" in up.headers.get("content-type", "")
                if not streaming:
                    raw = await up.read()
                    meter.whole(raw)
                    await response.write(raw)
                else:
                    async for chunk in up.content.iter_any():
                        if grant.task_id in self.revoked:
                            cut = True
                            break
                        meter.feed(chunk)
                        await response.write(chunk)
                if cut:
                    request.transport.close()
                else:
                    await response.write_eof()
        except (aiohttp.ClientConnectorError, aiohttp.ConnectionTimeoutError) as exc:
            unsent, failed = True, exc  # never reached the provider: nothing billed
        except (ConnectionError, aiohttp.ClientError) as exc:
            cut, failed = True, exc
        except asyncio.CancelledError as exc:
            # Revoked, cut, or the client left: the charge still lands.
            me.uncancel()
            cut, failed = True, exc
            if request.transport is not None:
                request.transport.close()
        finally:
            # Out of the set first, so no cancel can land in the charge.
            upstream.discard(me)
            await close(meter, status, cut, unsent)
        if response is not None:
            return response
        return _unreachable(failed, openai) if unsent else _ended(failed, openai)

    async def _close(self, grant, call, price, meter: Meter, status, cut, unsent) -> None:
        if unsent:
            charged = 0
        elif meter.complete:
            charged = spending.cost(meter.usage, price)
        elif meter.started:
            # Input as reported, every allowed output token: never under the invoice.
            charged = spending.cost({**meter.usage, "output_tokens": call["max_tokens"]}, price)
        elif status is not None and status >= 400:
            charged = 0  # the provider refused before generating: nothing billed
        else:
            charged = call["estimate_usd_micros"]  # no usage reported: the worst case
        detail = {
            "turn_id": grant.turn_id,
            "model": call["model"],
            "price_checked": price["checked"],
            "unpriced": call["unpriced"],
            "status": status,
            "cut": cut,
            "unsent": unsent,
            "complete": meter.complete,
            "usage": meter.usage,
        }
        async with await db.connect(self.dsn) as conn:
            await spending.charge(conn, grant.task_id, call["call_id"], charged, detail)

    async def _close_openai(self, grant, call, estimate, price, meter: OpenAIMeter, status, cut, unsent):
        tier_unpriced = False
        calls = meter.tool_calls
        if unsent:
            charged = 0
        elif meter.complete:
            charged, tier_unpriced = spending.openai_cost(meter.usage, meter.tier, calls, price)
        elif status is not None and status >= 400 and not meter.started:
            charged = 0  # the provider refused before generating: nothing billed
        else:
            # No usage: OpenAI reports input only at the end, so the worst
            # case, and the fee-bearing calls seen or the request's cap on them.
            seen = sum(n * spending.tool_fee(f) for f, n in calls.items())
            charged = estimate["tokens_usd_micros"] + max(estimate["fee_cap_usd_micros"], seen)
        detail = {
            "turn_id": grant.turn_id,
            "model": call["model"],
            "route": "openai",
            "price_checked": price["checked"],
            "unpriced": call["unpriced"],
            "unpriced_item": call["unpriced_item"],
            "status": status,
            "cut": cut,
            "unsent": unsent,
            "complete": meter.complete,
            "usage": meter.usage,
            "request_id": meter.request_id,
            "tier": meter.tier,
            "tool_calls": calls,
            "tier_unpriced": tier_unpriced,
            "referenced": estimate["referenced"],
            "bounded": estimate["bounded"] or meter.complete,
        }
        async with await db.connect(self.dsn) as conn:
            await spending.charge(conn, grant.task_id, call["call_id"], charged, detail)


def _response_headers(up: aiohttp.ClientResponse, openai: str | None = None) -> dict[str, str]:
    drop = DROP_RESPONSE | OPENAI_ACCOUNT_HEADERS if openai else DROP_RESPONSE
    return {k: v for k, v in up.headers.items() if k.lower() not in drop}


def _unreachable(exc: BaseException | None, openai: str | None = None) -> web.Response:
    # The exception's type only: aiohttp's text can carry headers.
    fail = _openai_error if openai else _error
    return fail(502, "api_error", f"the gateway could not reach the provider ({type(exc).__name__})")


def _ended(exc: BaseException | None, openai: str | None = None) -> web.Response:
    fail = _openai_error if openai else _error
    return fail(
        502, "api_error", f"the provider's connection ended before it answered ({type(exc).__name__})"
    )


def _normal(tail: str) -> str:
    """The tail in the one form it is matched and forwarded in: decoded,
    its empty, `.` and `..` segments collapsed, encoded again. So
    `v1//messages` and `v1/./messages` are metered as `v1/messages`."""
    return quote(posixpath.normpath("/" + unquote(tail)).lstrip("/"), safe="/:@!$&'()*+,;=-._~")


def _error(status: int, kind: str, message: str) -> web.Response:
    return web.json_response({"type": "error", "error": {"type": kind, "message": message}}, status=status)


def _openai_error(status: int, kind: str, message: str) -> web.Response:
    """An error in OpenAI's shape, for the OpenAI route."""
    return web.json_response({"error": {"message": message, "type": kind, "code": None}}, status=status)


def _openai_refused(source: str) -> web.Response:
    """The gateway's own 401, naming the key OpenAI refused: the kernel's,
    or the turn's own when the kernel has none."""
    return _openai_error(401, "authentication_error", f"the {source}'s OpenAI key was refused")
