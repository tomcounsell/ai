"""Valor signs itself in to Google again with no one at the Mac
(`python -m core google-sign-in`, core/signin.py, docs/plans/df389551-self-sign-in.md):
the tool's own login through the account's own OAuth client, Google's pages answered by
`google.step` in the account's own Chrome, each secret served once and never in a call."""

import asyncio
import json
import re
import urllib.error
import urllib.request

import pytest

from bridges.meet import google
from bridges.meet.google import Account, Step
from core import signin

pytestmark = pytest.mark.spend(usd=0)
CLIENT = "valor@client.test"
SENDS = ("https://mail.google.com/", "gmail.modify", "gmail.compose", "gmail.send", "gmail.insert")


@pytest.fixture
def clients(tmp_path, monkeypatch):
    """Each account's OAuth client file in `tmp_path`."""

    def client_file(account):
        path = tmp_path / f"{account.email}.json"
        path.write_text(json.dumps({"installed": {"client_id": f"id-{account.email}", "client_secret": "s"}}))
        return path

    monkeypatch.setattr(signin, "client_file", client_file)


# -- The tool's login --------------------------------------------------------------


def test_gcloud_signs_in_as_the_account_through_its_workspaces_own_client(clients):
    argv, env = signin.login(Account(CLIENT), "gcloud", "client")
    assert argv == ["gcloud", "auth", "login", CLIENT, "--force", "--configuration=client"]
    assert env["CLOUDSDK_AUTH_CLIENT_ID"] == f"id-{CLIENT}" and env["BROWSER"] == "/usr/bin/true"
    argv, env = signin.login(Account.own(), "gcloud")
    assert argv[-1] == "--force" and env["CLOUDSDK_AUTH_CLIENT_ID"] == f"id-{Account.own().email}"
    argv, _ = signin.login(Account(CLIENT), "adc")
    assert argv[:4] == ["gcloud", "auth", "application-default", "login"]
    assert argv[4] == f"--client-id-file={signin.client_file(Account(CLIENT))}"


def test_gws_signs_in_to_workspace_only_and_reads_mail_without_sending_it(clients):
    for account, scopes in ((Account.own(), signin.GWS_SCOPES), (Account(CLIENT), signin.CLIENT_GWS_SCOPES)):
        argv, env = signin.login(account, "gws")
        assert argv[:4] == ["gws", "auth", "login", "--scopes"] and argv[4].split(",") == list(scopes)
        assert "https://www.googleapis.com/auth/gmail.readonly" in scopes
        assert not [s for s in scopes if "cloud-platform" in s or "pubsub" in s or s.endswith(SENDS)]
        assert env["GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND"] == "file"
    assert signin.login(Account(CLIENT), "gws")[1]["GOOGLE_WORKSPACE_CLI_CONFIG_DIR"].endswith(
        f"gws-{CLIENT}"
    )
    assert "GOOGLE_WORKSPACE_CLI_CONFIG_DIR" not in signin.login(Account.own(), "gws")[1]


@pytest.mark.parametrize(
    "printed",
    [
        (
            "Your browser has been opened to visit:\n\n    https://accounts.google.com/o/oauth2/auth?response_type=code"
            "&client_id=1.apps.googleusercontent.com&redirect_uri=http%3A%2F%2Flocalhost%3A8085%2F&state=x\n\n"
        ),
        (
            "Open this URL in your browser to authenticate:\n\n  https://accounts.google.com/o/oauth2/auth?scope=openid%20"
            "https://www.googleapis.com/auth/userinfo.email&redirect_uri=http://localhost:50585&state=x\n"
        ),
    ],
)
def test_the_page_is_read_from_what_gcloud_and_gws_print(printed):
    url = signin.page_url(printed)
    assert url.startswith("https://accounts.google.com/o/oauth2/auth?") and url.endswith("state=x")
    assert signin.page_url("ERROR: no network") is None


def tool(script: str):
    return lambda *a, **k: (["sh", "-c", script], {})


def test_a_tool_that_fails_after_googles_page_or_prints_none_is_not_signed_in(monkeypatch):
    said, chrome = [], []

    async def answered(account, url):
        chrome.append(url)

    monkeypatch.setattr(signin, "URL_S", 2)
    monkeypatch.setattr(signin, "login", tool("echo https://accounts.google.com/o/oauth2/auth?x=1; exit 3"))
    assert signin.sign_in(Account(CLIENT), "gcloud", say=said.append, chrome=answered) == 1
    assert (
        chrome == ["https://accounts.google.com/o/oauth2/auth?x=1"]
        and "failed after Google's page" in said[-1]
    )
    monkeypatch.setattr(signin, "login", tool("echo offline; sleep 5"))
    assert signin.sign_in(Account(CLIENT), "gcloud", say=said.append, chrome=answered) == 1
    assert "printed no Google page: offline" in said[-1] and len(chrome) == 1


def test_a_sign_in_counts_once_the_tool_exits_and_its_check_passes(monkeypatch):
    said = []

    async def answered(account, url):
        pass

    async def refused(account, url):
        raise signin.Stopped("Google's sign-in stopped at /v3/signin/rejected")

    monkeypatch.setattr(signin, "login", tool("echo https://accounts.google.com/o/oauth2/auth?x=1"))
    monkeypatch.setattr(signin, "check", lambda *a: ["true"])
    assert signin.sign_in(Account(CLIENT), "adc", say=said.append, chrome=answered) == 0
    assert said[-1].startswith(f"adc signed in again as {CLIENT}")
    monkeypatch.setattr(signin, "check", lambda *a: ["false"])
    assert (
        signin.sign_in(Account(CLIENT), "adc", say=said.append, chrome=answered) == 1
        and "still fails" in said[-1]
    )
    assert signin.sign_in(Account(CLIENT), "adc", say=said.append, chrome=refused) == 1
    assert said[-1].endswith("stopped at /v3/signin/rejected")


# -- Google's pages: one set of rules -------------------------------------------


def seen(fields=(), buttons=(), boxes=()):
    return {"fields": list(fields), "buttons": list(buttons), "boxes": list(boxes)}


@pytest.mark.parametrize(
    "path,passed,shows,want",
    [
        ("/v3/signin/confirmidentifier", set(), seen(buttons=["Next"]), Step("click", "^Next$")),
        ("/v3/signin/accountchooser", set(), seen(buttons=[f"Valor {CLIENT}"]), Step("account", CLIENT)),
        ("/v3/signin/identifier", set(), seen(fields=["email"]), Step("fill", "email")),
        ("/v3/signin/challenge/pwd", set(), seen(fields=["password"]), Step("fill", "password")),
        ("/v3/signin/challenge/totp", {"pwd"}, seen(fields=["otp"]), Step("fill", "otp")),
        ("/v3/signin/challenge/selection", set(), seen(buttons=["Enter your password"]), Step("click", "Enter your password")),
        ("/v3/signin/challenge/selection", {"pwd"}, seen(buttons=["Google Authenticator"]), Step("click", "Authenticator")),
        ("/v3/signin/challenge/pk", set(), seen(buttons=["Try another way"]), Step("click", "^Try another way$")),
        ("/signin/oauth/v3/consent", set(), seen(buttons=["Cancel", "Allow"]), Step("click", "^Allow$")),
        ("/signin/oauth/v2/consentsummary", set(), seen(buttons=["Continue"], boxes=["Select all"]), Step("check", "Select all")),
        ("/signin/oauth/v2/consentsummary", set(), seen(buttons=["Cancel", "Continue"]), Step("click", "^Continue$")),
    ],
)  # fmt: skip
def test_each_google_page_valor_answers_has_one_step(path, passed, shows, want):
    assert google.step(path, passed, CLIENT, shows) == want


@pytest.mark.parametrize(
    "path,shows",
    [
        ("/v3/signin/challenge/pwd", seen(fields=["email"])),  # the password's page, its field not drawn yet
        ("/v3/signin/identifier", seen()),
        ("/v3/signin/accountchooser", seen(buttons=["someone@else.test"])),
        (
            "/signin/oauth/warning",
            seen(buttons=["Advanced", "Back to safety"]),
        ),  # an app Google has not verified
        ("/signin/oauth/danger", seen(buttons=["Continue"])),
        ("/v3/signin/rejected", seen(buttons=["Learn more"])),
        ("/ServiceLogin", seen()),
    ],
)
def test_a_page_not_drawn_yet_or_not_valors_to_answer_has_no_step(path, shows):
    assert google.step(path, set(), CLIENT, shows) is None


def test_the_calls_own_walker_answers_as_before_and_never_a_consent():
    assert google.step("/v3/signin/challenge/pwd", set(), CLIENT) == Step("fill", "password")
    assert google.step("/signin/oauth/v3/consent", set(), CLIENT) is None


# -- The page side --------------------------------------------------------------


def on_page(html: str, calls: list[tuple]) -> list:
    """`google_page.js` run on a fake Google page at accounts.google.com, once
    per (step, value, wait before); the results, and each request it made."""
    from playwright.async_api import async_playwright

    async def go():
        out, requests = [], []
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True)
            page = await browser.new_page()

            async def fulfil(route):
                await route.fulfill(body=html, content_type="text/html")

            await page.route("**/*", fulfil)
            await page.goto("https://accounts.google.com/v3/signin/challenge/pwd")
            page.on("request", lambda r: requests.append(r.url))
            for s, value, wait in calls:
                await asyncio.sleep(wait)
                out.append(await page.evaluate(f"([s, v]) => ({signin.PAGE})(s, v)", [s, value]))
            out.append(
                await page.evaluate("[...document.querySelectorAll('input')].map(i => [i.name, i.value])")
            )
            out.append(await page.evaluate("window.clicked || []"))
            await browser.close()
        return out, requests

    return asyncio.run(go())


LATE_PASSWORD = """<div>Hi Valor
<input name="identifier" type="email" value="">
<input name="hiddenPassword" type="password" style="display:none">
<div id="pwd" style="display:none"><input name="Passwd" type="password"></div>
<button onclick="(window.clicked = window.clicked || []).push('Next')">Next</button></div>
<script>setTimeout(() => document.getElementById('pwd').style.display = 'block', 400)</script>"""


def test_a_password_goes_only_into_the_password_field_once_it_shows_and_the_page_asks_nothing():
    fill = {"do": "fill", "target": "password"}
    (early, late, inputs, clicked), requests = on_page(
        LATE_PASSWORD, [(fill, "s3cret", 0), (fill, "s3cret", 0.8)]
    )
    assert (
        early["acted"] is False
        and early["fields"] == ["email"]
        and early["path"] == "/v3/signin/challenge/pwd"
    )
    assert late["acted"] is True and late["fields"] == ["email", "password"] and "Next" in late["buttons"]
    assert dict(inputs) == {"identifier": "", "hiddenPassword": "", "Passwd": "s3cret"} and clicked == [
        "Next"
    ]
    assert "s3cret" not in json.dumps([early, late]) and requests == []


CONSENT = """<h1>Valor Workspace CLI wants access</h1>
<label><input type="checkbox" aria-label="Select all"></label>
<button onclick="(window.clicked = window.clicked || []).push('Cancel')">Cancel</button>
<button onclick="(window.clicked = window.clicked || []).push('Continue')">Continue</button>
<div style="display:none"><button onclick="(window.clicked = window.clicked || []).push('Allow')">Allow</button></div>"""


def test_a_consent_reads_its_boxes_and_clicks_only_the_button_shown():
    read, ticked, go, _, clicked = on_page(
        CONSENT,
        [(None, None, 0), ({"do": "check", "target": "Select all"}, None, 0), ({"do": "click", "target": "^Continue$"}, None, 0)],
    )[0]  # fmt: skip
    assert read["acted"] is False and read["boxes"] == ["Select all"] and "Allow" not in read["buttons"]
    assert google.step("/signin/oauth/v2/consentsummary", set(), CLIENT, read) == Step("check", "Select all")
    assert ticked["acted"] and ticked["boxes"] == []
    assert go["acted"] and clicked == ["Continue"]


# -- The walk: secrets once, never in a call ----------------------------------------


class Google:
    """byob's `browser_eval` on a fake run of Google's pages: each call's
    code is read for the step it carries and the value it fetches, which
    it fetches as the extension tab would; `pages`, the path after each act."""

    def __init__(self, pages: list[str]):
        self.pages, self.calls, self.fetched, self.at = pages, [], [], pages[0]

    async def __call__(self, tool, **args):
        assert tool == "browser_eval"
        code = args["code"]
        self.calls.append(code)
        step = json.loads(re.search(r"let s = await run\((null|\{[^}]*\}), ", code).group(1))
        if '(await fetch("' in code:
            url = code.split('(await fetch("', 1)[1].split('"', 1)[0]
            self.fetched.append(await asyncio.to_thread(lambda: urllib.request.urlopen(url).read().decode()))
        if step and len(self.pages) > 1:
            self.pages.pop(0)
        path = self.pages[0]
        host = "accounts.google.com" if not path.startswith("http") else "localhost"
        fields = {"pwd": ["password"], "totp": ["otp"], "identifier": ["email"]}.get(
            path.rsplit("/", 1)[-1], []
        )
        state = seen(fields=fields, buttons=["Next", CLIENT, "Allow", "Try another way"])
        return {"result": {**state, "acted": bool(step), "host": host, "path": path, "title": path}}


def test_a_signed_out_profile_walks_to_the_tools_answer_each_secret_fetched_once(monkeypatch):
    monkeypatch.setattr(
        google, "secret", lambda field, account=None: {"password": "pw-1", "otp": "123456"}[field]
    )
    fake = Google(["/v3/signin/accountchooser", "/v3/signin/challenge/pk", "/v3/signin/challenge/pwd",
                   "/v3/signin/challenge/totp", "/signin/oauth/v3/consent", "http://localhost:8085/"])  # fmt: skip
    assert asyncio.run(signin.walk(fake, 1, 2, Account(CLIENT))) is None
    assert fake.fetched == ["pw-1", "123456"]
    assert not [c for c in fake.calls if "pw-1" in c or "123456" in c]


def test_a_code_google_refuses_is_not_tried_again_and_the_page_is_named(monkeypatch):
    monkeypatch.setattr(google, "secret", lambda field, account=None: "123456")
    monkeypatch.setattr(signin, "STUCK_READS", 2)
    fake = Google(["/v3/signin/challenge/totp"])
    why = asyncio.run(signin.walk(fake, 1, 2, Account(CLIENT)))
    assert why.startswith("Google's sign-in stopped at /v3/signin/challenge/totp") and "totp: fill otp" in why
    assert fake.fetched == ["123456"]


def test_an_unverified_apps_warning_is_never_clicked_through(monkeypatch):
    monkeypatch.setattr(signin, "STUCK_READS", 2)
    fake = Google(["/signin/oauth/warning"])
    assert "stopped at /signin/oauth/warning" in asyncio.run(signin.walk(fake, 1, 2, Account(CLIENT)))
    assert all("let s = await run(null" in c for c in fake.calls)


def test_a_secret_is_served_once_only_on_its_path_and_not_after_its_time():
    def get(url):
        try:
            return urllib.request.urlopen(url, timeout=2).read().decode()
        except urllib.error.HTTPError as e:
            return e.code

    async def go():
        async with signin.Secret("v") as once:
            port_root = once.url.rsplit("/", 1)[0]
            wrong = await asyncio.to_thread(get, port_root + "/guess")
            first = await asyncio.to_thread(get, once.url)
            again = await asyncio.to_thread(get, once.url)
        async with signin.Secret("w", ttl_s=0.1) as late:
            await asyncio.sleep(0.3)
            expired = await asyncio.to_thread(get, late.url)
        return wrong, first, again, expired

    assert asyncio.run(go()) == (404, "v", 404, 404)
