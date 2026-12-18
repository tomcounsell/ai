"""Valor signs itself in to Google again, on any Mac, with no one at it
(docs/plans/df389551-self-sign-in.md): `python -m core google-sign-in`.

A lapsed sign-in of `gcloud`, of application-default credentials (`adc`)
or of `gws` is renewed by that tool's own login. The tool prints its
Google page and listens for the answer on localhost; Valor answers the
page in its own Chrome, the profile signed in as the account, through
byob's MCP server. Google refuses a headless or automated Chrome
(`/v3/signin/rejected`, or a 500 on the code, a Mac, 2026-12-09); the
real Chrome signed in as the account asks only for consent.

Each of Google's pages is answered as `google.step` says, the rules the
call's own sign-in walks by. The page side is `bridges/meet/google_page.js`,
run in the extension's isolated world by byob's own extension tab: byob's
debugger cannot attach to Google's sign-in pages (docs/browser.md), and
from the page a fetch to this Mac is refused. The extension tab fetches a
password or code once from `Secret`, here, and hands it to the page script
as an argument, so it is in no tool call, transcript or log.

gcloud and adc sign in through the account's own Workspace's OAuth client,
the one gws uses: Yudame's is Trusted and exempt from Google Cloud session
control, so its sign-in does not lapse after 16 hours as gcloud's own does.
"""

import asyncio
import contextlib
import json
import os
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

from aiohttp import web

from bridges.meet import google
from bridges.meet.google import Account
from core import runs
from core.permissions import CHROME_APP
from core.settings import settings

# gws's sign-in: Workspace only, never a Cloud scope (Yudame's Cloud session
# control would make it lapse, 2026-10-17), and Gmail read-only (Tom,
# 2026-11-01, docs/plans/one-voice-mail.md).
GWS_SCOPES = tuple(
    f"https://www.googleapis.com/auth/{s}"
    for s in (
        "gmail.readonly", "calendar", "drive", "documents", "spreadsheets", "presentations", "tasks",
        "contacts", "chat.messages", "chat.spaces", "forms.body", "forms.responses.readonly",
        "meetings.space.created", "meetings.space.readonly",
    )
) + ("openid", "https://www.googleapis.com/auth/userinfo.email")  # fmt: skip
CLIENT_GWS_SCOPES = tuple(
    f"https://www.googleapis.com/auth/{s}"
    for s in (
        "calendar", "spreadsheets", "drive", "documents", "gmail.readonly", "meetings.space.created",
        "meetings.space.readonly",
    )
) + ("openid", "https://www.googleapis.com/auth/userinfo.email")  # fmt: skip
PAGE = (Path(google.__file__).parent / "google_page.js").read_text()
BYOB_CONFIG = Path.home() / ".claude.json"  # its `mcpServers.byob`, as every turn starts it
URL_S = 90  # the tool prints its page by then: gcloud waits ~37 s on a reverse lookup of localhost in a Mac's own session (2026-12-09)
PROFILE_S = 30  # a profile opened by the command shows its bridge by then
DONE_S = 60  # the tool exits by then once Google has answered it
STUCK_READS = 4  # reads of up to 10 s each: the page Valor cannot answer, named
# byob allows 5 `browser_eval` calls a minute in one tab ("rate_limited", a
# Mac, 2026-12-09); the sign-in keeps to 4.
EVALS_A_MINUTE = 4


class Stopped(Exception):
    """Why the sign-in stopped, said as is."""


def client_file(account: Account) -> Path:
    """The account's own Workspace's OAuth client, gws's."""
    return Path(account.config_dir) / "client_secret.json"


def login(account: Account, what: str, configuration: str | None = None) -> tuple[list[str], dict[str, str]]:
    """The tool's own login for `account`, and what it runs with: a
    `BROWSER` that opens nothing, so the tool prints its page."""
    env = {"BROWSER": "/usr/bin/true"}
    if what == "gws":
        scopes = GWS_SCOPES if account.is_own else CLIENT_GWS_SCOPES
        env |= {"GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND": "file", **account.env}
        return ["gws", "auth", "login", "--scopes", ",".join(scopes)], env
    if what == "adc":
        return [
            "gcloud",
            "auth",
            "application-default",
            "login",
            f"--client-id-file={client_file(account)}",
        ], env
    installed = json.loads(client_file(account).read_text())["installed"]
    env |= {
        "CLOUDSDK_AUTH_CLIENT_ID": installed["client_id"],
        "CLOUDSDK_AUTH_CLIENT_SECRET": installed["client_secret"],
    }
    argv = ["gcloud", "auth", "login", account.email, "--force"]
    return argv + ([f"--configuration={configuration}"] if configuration else []), env


def check(account: Account, what: str) -> list[str]:
    """The command whose exit 0 shows the sign-in works."""
    if what == "gws":
        return ["gws", "gmail", "users", "getProfile", "--params", '{"userId":"me"}']
    if what == "adc":
        return ["gcloud", "auth", "application-default", "print-access-token"]
    return ["gcloud", "auth", "print-access-token", f"--account={account.email}"]


def page_url(text: str) -> str | None:
    """Google's page in what a tool printed."""
    found = re.search(r"https://accounts\.google\.com/\S+", text)
    return found.group(0) if found else None


# -- Chrome's profiles and byob --------------------------------------------------


def _profiles() -> dict[str, str]:
    """Each Chrome profile's folder and the account signed in to it."""
    info = json.loads((Path(settings.chrome_dir) / "Local State").read_text())["profile"]["info_cache"]
    return {name: str(i.get("user_name", "")).lower() for name, i in info.items()}


def device(email: str) -> str | None:
    """The live byob bridge in the Chrome profile signed in as `email`:
    the device id its extension storage holds. None when that profile
    runs none, or nothing can be read."""
    try:
        profiles = _profiles()
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        return None
    found = bridges()
    return next((found[n] for n, a in profiles.items() if a == email.lower() and n in found), None)


def bridges() -> dict[str, str]:
    """Each Chrome profile running a live byob bridge, and that bridge's
    device id (the one its extension storage holds); none when nothing can
    be read."""
    chrome = Path(settings.chrome_dir)
    found: dict[str, str] = {}
    try:
        live = {
            e["deviceId"]
            for e in json.loads(Path(settings.byob_registry).read_text())
            if runs.alive(e["pid"])
        }
        for name in _profiles():
            for f in (chrome / name / "Local Extension Settings").glob("*/*"):
                if f.is_file() and (d := next((d for d in live if d.encode() in f.read_bytes()), None)):
                    found[name] = d
                    break
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        return found
    return found


def profile_dir(email: str) -> str | None:
    try:
        return next((n for n, a in _profiles().items() if a == email.lower()), None)
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        return None


def extension_id(profile: str) -> str | None:
    """byob's extension id in `profile`: loaded unpacked, so it differs per
    Mac; the entry whose path is byob's extension, in `Secure Preferences`,
    else `Preferences`."""
    byob = str(Path(settings.byob_registry).parent / "packages" / "extension")
    for name in ("Secure Preferences", "Preferences"):
        try:
            entries = json.loads((Path(settings.chrome_dir) / profile / name).read_text())["extensions"][
                "settings"
            ]
        except OSError, ValueError, KeyError, TypeError:
            continue
        if found := next((i for i, e in entries.items() if str(e.get("path", "")).startswith(byob)), None):
            return found
    return None


async def bridge(email: str, opener=None) -> str:
    """The account's live bridge, its profile opened when it runs none;
    never another account's."""
    if found := device(email):
        return found
    if not (profile := profile_dir(email)):
        raise Stopped(f"no Chrome profile on {settings.machine} is signed in as {email}")
    (opener or _open)(profile)
    for _ in range(PROFILE_S * 2):
        await asyncio.sleep(0.5)
        if found := device(email):
            return found
    raise Stopped(f"Chrome's profile {profile!r} ({email}) shows no byob bridge after {PROFILE_S} s")


def _open(profile: str) -> None:
    """Chrome on `profile`, by path: LaunchServices may name a copy of
    Chrome.app a call's launch left."""
    subprocess.run(
        ["/usr/bin/open", "-na", CHROME_APP, "--args", f"--profile-directory={profile}"], check=False
    )


@contextlib.asynccontextmanager
async def byob(device_id: str):
    """A call into byob's MCP server for one bridge: `await call(tool, **args)`
    returns the tool's JSON, or raises `Stopped` with byob's error."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    conf = json.loads(BYOB_CONFIG.read_text())["mcpServers"]["byob"]
    env = {**os.environ, **conf.get("env", {}), "BYOB_DEVICE_ID": device_id}
    params = StdioServerParameters(command=conf["command"], args=conf.get("args", []), env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        evals: dict[int, list[float]] = {}

        async def call(tool: str, **args):
            if tool == "browser_eval":
                times = evals.setdefault(args["tabId"], [])
                if (
                    len(times) >= EVALS_A_MINUTE
                    and (wait := times[-EVALS_A_MINUTE] + 61 - time.monotonic()) > 0
                ):
                    await asyncio.sleep(wait)
                times.append(time.monotonic())
            got = await session.call_tool(tool, args)
            text = got.content[0].text if got.content else "{}"
            if got.is_error and "rate_limited" in text:  # evals in that tab before this sign-in
                await asyncio.sleep(61)
                got = await session.call_tool(tool, args)
                text = got.content[0].text if got.content else "{}"
            if got.is_error:
                raise Stopped(f"byob's {tool}: {text[:300]}")
            return json.loads(text)

        yield call


# -- Secrets, once -----------------------------------------------------------------


class Secret:
    """One value served once, to the first GET of a random path on
    127.0.0.1, for at most `ttl_s`; then nothing. `url` is where."""

    def __init__(self, value: str, ttl_s: float = 60):
        self.value, self.ttl_s, self.url, self.served = value, ttl_s, "", False
        self._path = "/" + secrets.token_urlsafe(24)

    async def _get(self, request: web.Request) -> web.Response:
        if self.served or request.path != self._path:
            raise web.HTTPNotFound()
        self.served, value, self.value = True, self.value, ""
        return web.Response(text=value)

    async def __aenter__(self):
        app = web.Application()
        app.router.add_get("/{tail:.*}", self._get)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}{self._path}"
        self._end = asyncio.get_running_loop().call_later(self.ttl_s, self._expire)
        return self

    def _expire(self) -> None:
        self.served, self.value = True, ""

    async def __aexit__(self, *exc):
        self._end.cancel()
        self._expire()
        await self._runner.cleanup()


# -- The walk ----------------------------------------------------------------------


def _eval(tab: int, step: google.Step | None, inline: str | None, secret_url: str | None, wait: int) -> str:
    """byob's extension tab's code: the value fetched (a secret) or given
    (the email), `PAGE` run with it on `tab`, then the page read every half
    second until its path changes, at most `wait` times."""
    value = f"await (await fetch({json.dumps(secret_url)})).text()" if secret_url else json.dumps(inline)
    s = json.dumps({"do": step.do, "target": step.target} if step else None)
    return f"""(async () => {{
  const T = {tab}, PAGE = {PAGE};
  const run = async (step, value) => {{
    const u = new URL((await chrome.tabs.get(T)).url);
    const bare = {{acted: false, host: u.hostname, path: u.pathname, title: "", fields: [], buttons: [], boxes: []}};
    if (!u.hostname.startsWith("accounts.google.")) return bare;
    try {{
      const [r] = await chrome.scripting.executeScript({{target: {{tabId: T}}, world: "ISOLATED", args: [step, value], func: PAGE}});
      return r.result || bare;
    }} catch (e) {{ return {{...bare, path: ""}}; }}
  }};
  let s = await run({s}, {value});
  const before = s.path;
  for (let i = 0; i < {wait}; i++) {{
    await new Promise((r) => setTimeout(r, 500));
    const n = await run(null, null);
    s = {{...n, acted: s.acted}};
    if (n.path !== before) break;
  }}
  return s;
}})()"""


async def walk(call, ext_tab: int, tab: int, account: Account) -> str | None:
    """Google's pages on `tab` answered as `account` until the tab leaves
    Google's accounts; None once it has, else the page it stopped on."""
    passed: set[str] = set()
    done: set[tuple[str, google.Step]] = set()
    trail: list[str] = []  # each page and what was done on it, for the reason
    state, stuck = await _look(call, ext_tab, tab, None, account), 0
    while (state.get("host") or "").startswith("accounts.google."):
        s = google.step(state["path"], passed, account.email, state)
        if s is None or (state["path"], s) in done:
            if (stuck := stuck + 1) >= STUCK_READS:
                shows = f"fields {state.get('fields')}, buttons {state.get('buttons', [])[:8]}"
                return f"Google's sign-in stopped at {state['path']} ({state.get('title')!r}; {shows}) after {trail}"
            state = await _look(call, ext_tab, tab, None, account)
            continue
        stuck, path = 0, state["path"]
        state = await _look(call, ext_tab, tab, s, account)
        trail.append(
            f"{path.rsplit('/', 1)[-1]}: {s.do} {s.target}{'' if state.get('acted') else ' (not done)'}"
        )
        if state.get("acted"):
            done.add((path, s))
            passed.add(path.rsplit("/", 1)[-1])
    return None


async def _look(call, ext_tab: int, tab: int, s: google.Step | None, account: Account) -> dict:
    if s is None:
        return (await call("browser_eval", tabId=ext_tab, code=_eval(tab, None, None, None, 20)))["result"]
    if s.do == "fill" and s.target != "email":
        value = google.secret(s.target, account)
        if not value:
            raise Stopped(f"its Google {s.target} could not be read from 1Password on {settings.machine}")
        async with Secret(value) as once:
            code = _eval(tab, s, None, once.url, 16)
            return (await call("browser_eval", tabId=ext_tab, code=code))["result"]
    inline = account.email if s.do == "fill" else None
    return (await call("browser_eval", tabId=ext_tab, code=_eval(tab, s, inline, None, 16)))["result"]


async def _in_chrome(account: Account, url: str, opener=None) -> None:
    """Google's page `url` answered in the account's own Chrome."""
    device_id = await bridge(account.email, opener)
    profile = profile_dir(account.email)
    if not (ext := extension_id(profile)):
        raise Stopped(f"byob's extension is not in Chrome's profile {profile!r} on {settings.machine}")
    async with byob(device_id) as call:
        prefix = f"chrome-extension://{ext}/"
        tabs = (await call("browser_list_tabs")).get("tabs", [])
        ext_tab = next((t["id"] for t in tabs if str(t.get("url", "")).startswith(prefix)), None)
        if ext_tab is None:
            ext_tab = (await call("browser_navigate", url=prefix + "manifest.json"))["tabId"]
        # byob's block on sign-in pages, lifted (Tom, 2026-10-17 and 2026-12-09; docs/browser.md).
        await call(
            "browser_eval",
            tabId=ext_tab,
            code="chrome.storage.local.set({BYOB_ALLOW_AUTH_DOMAINS: true}).then(() => true)",
        )
        tab = (await call("browser_navigate", url=url, waitUntil="domcontentloaded"))["tabId"]
        # In front: a tab behind another never finishes drawing Google's next page (a Mac, 2026-12-09).
        await call("browser_switch_tab", tabId=tab)
        try:
            if why := await walk(call, ext_tab, tab, account):
                raise Stopped(why)
        finally:
            with contextlib.suppress(Exception):
                await call("browser_close_tab", tabId=tab)


# -- The command -------------------------------------------------------------------


def _drain(proc: subprocess.Popen, out: list[str], seen: threading.Event) -> None:
    for line in proc.stdout:
        out.append(line)
        if page_url(line):
            seen.set()


def _run(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv, env={**os.environ, **env}, capture_output=True, text=True, timeout=120, check=False
    )


def _export_gws(account: Account) -> None:
    """gws's new sign-in as a plain `credentials.json` (rollout step 6),
    which copies to any Mac and needs no keychain."""
    env = {"GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND": "file", **account.env}
    got = _run(["gws", "auth", "export", "--unmasked"], env)
    if got.returncode != 0 or "refresh_token" not in json.loads(got.stdout or "{}"):
        raise Stopped("gws signed in but its sign-in could not be exported")
    folder = Path(account.config_dir)
    fresh = folder / "credentials.json.new"
    fresh.write_text(got.stdout)
    fresh.chmod(0o600)
    fresh.replace(folder / "credentials.json")
    (folder / "credentials.enc").unlink(missing_ok=True)


def sign_in(
    account: Account, what: str, configuration: str | None = None, *, say=print, chrome=_in_chrome
) -> int:
    """`python -m core google-sign-in`: `what`'s login as `account`, its
    page answered in the account's own Chrome; 0 once the sign-in works."""
    argv, env = login(account, what, configuration)
    proc = subprocess.Popen(
        argv, env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    out: list[str] = []
    seen = threading.Event()
    threading.Thread(target=_drain, args=(proc, out, seen), daemon=True).start()
    try:
        if not seen.wait(URL_S):
            say(f"{argv[0]} printed no Google page: {''.join(out)[-400:].strip()}")
            return 1
        why = None
        try:
            asyncio.run(chrome(account, page_url("".join(out))))
        except* Stopped as group:  # raised inside byob's session, its task group wraps it
            why = group.exceptions[0]
            while isinstance(why, BaseExceptionGroup):
                why = why.exceptions[0]
        if why:
            say(f"Valor could not sign {account.email} in to {what} on {settings.machine}: {why}")
            return 1
        try:
            code = proc.wait(DONE_S)
        except subprocess.TimeoutExpired:
            say(f"Google answered, but {argv[0]} did not finish: {''.join(out)[-400:].strip()}")
            return 1
    finally:
        if proc.poll() is None:
            proc.kill()
    if code != 0:
        say(f"{argv[0]} failed after Google's page: {''.join(out)[-400:].strip()}")
        return 1
    try:
        if what == "gws":
            _export_gws(account)
    except Stopped as e:
        say(str(e))
        return 1
    if (
        _run(check(account, what), {"GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND": "file", **account.env}).returncode
        != 0
    ):
        say(f"{what} signed in as {account.email}, but {' '.join(check(account, what)[:4])} still fails")
        return 1
    say(
        f"{what} signed in again as {account.email} on {settings.machine} ({time.strftime('%H:%M UTC', time.gmtime())})"
    )
    return 0
