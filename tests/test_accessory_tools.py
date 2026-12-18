"""Accessory tools (tools/README.md, Accessory tools): a project spec's
`tools` names the tool directories whose MCP servers its turns load; the
CompanyCam header helper reads its token with the client's own 1Password
account; PLAUD's two-step login leaves the pinned package's MCP server able
to read."""

import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from core import tasks, workspace
from tests import bridges

ROOT = Path(__file__).resolve().parent.parent
SPEC = bridges.VALOR_SPEC.replace("valor", "acme")


def turn_argv(tmp_path, project=None):
    from core import __main__

    (tmp_path / "bin").mkdir(exist_ok=True)
    profile = workspace.check_harness(workspace.Layout(tmp_path), workspace.fresh_dir(tmp_path / "c"), [], {})
    b = tasks.Brief(
        instruction="x",
        harness={"sandbox_profile": profile["sandbox_profile"]},
        mirror=str(tmp_path / "t" / "kernel.git"),
        **({"project": {"name": project}} if project else {}),
    )
    return __main__._turn_for("p", None, b)("http://h:1", "b", "t").argv


def mcp_config(argv):
    return json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"] if "--mcp-config" in argv else {}


def test_a_projects_tools_join_its_turns_mcp_servers_and_no_other_projects(tmp_path):
    projects, keys = tmp_path / "projects", tmp_path / "keys"
    projects.mkdir(), keys.mkdir()
    (projects / "acme.toml").write_text(
        SPEC + 'client = "acme-co"\ntools.companycam = { token = "op://Acme/CompanyCam/credential" }\n'
        "tools.plaud = {}\n"
    )
    (projects / "other.toml").write_text(bridges.VALOR_SPEC.replace("valor", "other"))
    claude_json = tmp_path / ".claude.json"
    claude_json.write_text("{}")
    with bridges.configure(projects_dir=str(projects), pg_passfile=str(keys / "pgpass"),
                           claude_json=str(claude_json)):  # fmt: skip
        # No user servers, and the client's token not placed yet: the tools still load,
        # naming the variable the token will be in.
        servers = mcp_config(turn_argv(tmp_path, "acme"))
        assert set(servers) == {"companycam", "plaud"}
        helper = servers["companycam"]["headersHelper"]
        assert helper == (
            f"python3 '{ROOT / 'tools' / 'companycam'}/headers.py' "
            "'op://Acme/CompanyCam/credential' OP_SERVICE_ACCOUNT_TOKEN_ACME_CO"
        )
        assert servers["companycam"]["url"] == "https://api.companycam.com/public_api/mcp"
        assert servers["plaud"]["command"] == "plaud-mcp"
        assert mcp_config(turn_argv(tmp_path, "other")) == {}
        assert mcp_config(turn_argv(tmp_path)) == {}
        # Beside the operator's own servers; other projects get only those.
        byob = {"byob": {"type": "stdio", "command": "byob-mcp"}}
        claude_json.write_text(json.dumps({"mcpServers": byob}))
        assert set(mcp_config(turn_argv(tmp_path, "acme"))) == {"byob", "companycam", "plaud"}
        assert mcp_config(turn_argv(tmp_path, "other")) == byob


def test_tools_fill_dir_client_and_settings_and_absent_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "TOOLS_DIR", tmp_path / "tools")
    (tmp_path / "tools" / "widget").mkdir(parents=True)
    (tmp_path / "tools" / "widget" / "mcp.json").write_text(json.dumps({"mcpServers": {"widget": {
        "command": "{dir}/run", "args": ["{region}", "{op_token}"]}}}))  # fmt: skip
    projects = tmp_path / "projects"
    projects.mkdir()
    (projects / "acme.toml").write_text(SPEC + 'tools.widget = { region = "us \\"east\\"" }\n')
    (projects / "bare.toml").write_text(bridges.VALOR_SPEC.replace("valor", "bare"))
    with bridges.configure(projects_dir=str(projects)):
        assert tasks.tool_servers(workspace.Spec.load("acme")) == {"widget": {
            "command": f"{tmp_path / 'tools' / 'widget'}/run",
            "args": ['us "east"', "OP_SERVICE_ACCOUNT_TOKEN_"]}}  # fmt: skip
        bare = workspace.Spec.load("bare")
        assert bare.tools == {} and tasks.tool_servers(bare) == {}
        assert tasks.tool_servers(None) == {}
    for bad in ("tools.nothing = {}\n", 'tools = "widget"\n', "tools.widget = { n = 1 }\n"):
        with pytest.raises(workspace.Refused):
            workspace.Spec.from_dict(__import__("tomllib").loads(SPEC + bad))


def stub_op(tmp_path, script):
    (tmp_path / "op").write_text("#!/bin/sh\n" + script)
    (tmp_path / "op").chmod(0o755)
    return {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}


def headers(env, *args):
    return subprocess.run(
        [sys.executable, ROOT / "tools" / "companycam" / "headers.py", "op://Acme/CompanyCam/credential",
         "OP_SERVICE_ACCOUNT_TOKEN_ACME", *args], env=env, capture_output=True, text=True, check=False)  # fmt: skip


def test_companycams_header_comes_from_the_clients_own_1password(tmp_path):
    env = stub_op(tmp_path, '[ "$OP_SERVICE_ACCOUNT_TOKEN" = acme-op ] && [ "$3" = op://Acme/CompanyCam/credential ]'
                            ' && printf cc-secret\n')  # fmt: skip
    got = headers({**env, "OP_SERVICE_ACCOUNT_TOKEN": "valor-op", "OP_SERVICE_ACCOUNT_TOKEN_ACME": "acme-op"})
    assert got.returncode == 0 and json.loads(got.stdout) == {"Authorization": "Bearer cc-secret"}
    # No client token yet: one line naming the variable, nothing on stdout.
    env.pop("OP_SERVICE_ACCOUNT_TOKEN_ACME", None)
    got = headers(env)
    assert (
        got.returncode == 1 and got.stdout == "" and "OP_SERVICE_ACCOUNT_TOKEN_ACME is not set" in got.stderr
    )
    env = stub_op(tmp_path, 'echo "[ERROR] isn\'t an item" >&2; exit 1\n')
    got = headers({**env, "OP_SERVICE_ACCOUNT_TOKEN_ACME": "acme-op"})
    assert got.returncode == 1 and got.stdout == "" and "isn't an item" in got.stderr
    assert "acme-op" not in got.stderr


class FakePlaud(BaseHTTPRequestHandler):
    """PLAUD's identity server as the pinned package calls it."""

    seen: ClassVar[list] = []
    token: ClassVar[str] = "eyJhbGciOiJSUzI1NiJ9.e30.sig"

    def do_GET(self):
        self.answer()

    def do_POST(self):
        self.answer()

    def answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path = self.path.split("?")[0]
        FakePlaud.seen.append((path, self.headers.get("Authorization")))
        body, code = {
            "/register": ({"client_id": "fake-client"}, 201),
            "/token": (
                {"access_token": FakePlaud.token, "refresh_token": "r", "expires_in": 3600},
                200,
            ),
            "/api/v2/account/current": ({"id": "u1", "email": "owner@example.com"}, 200),
            "/api/v2/read/list_recordings": (
                {"schema_version": "1", "recordings": [], "next_cursor": None},
                200,
            ),
            "/open/third-party/users/current": ({"id": "u1", "email": "legacy@example.com"}, 200),
        }.get(path, ({"error": {"code": "NOT_FOUND"}}, 404))
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.mark.skipif(not shutil.which("plaud-mcp"), reason="@plaud-ai/mcp@0.3.15 is not installed globally")
def test_plauds_two_step_login_leaves_its_mcp_server_able_to_read(tmp_path):
    server = HTTPServer(("127.0.0.1", 0), FakePlaud)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {**os.environ, "HOME": str(tmp_path), "PLAUD_TELEMETRY_DISABLED": "1",
           "PLAUD_DEVKITS_URL": f"http://127.0.0.1:{server.server_port}"}  # fmt: skip

    def login(*args):
        return subprocess.run(["node", ROOT / "tools" / "plaud" / "login.mjs", *args], env=env,
                              capture_output=True, text=True, timeout=60, check=False)  # fmt: skip

    plaud = tmp_path / ".plaud"
    got = login("finish", "http://localhost:8199/auth/callback?code=c&state=s")
    assert got.returncode == 1 and "run `node login.mjs start`" in got.stderr
    url = login("start").stdout.strip()
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert url.startswith(f"http://127.0.0.1:{server.server_port}/authorize?")
    assert query["client_id"] == ["fake-client"] and query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://localhost:8199/auth/callback"]
    assert (plaud / "valor-login.json").stat().st_mode & 0o777 == 0o600
    got = login("finish", "http://localhost:8199/auth/callback?code=c&state=wrong")
    assert got.returncode == 1 and not (plaud / "tokens-mcp-identity.json").exists()
    # A pending confirmation the vendor's own login tool left is cleared.
    (plaud / "mcp-identity.json").write_text(json.dumps({"v": 1, "account": None, "pending": True}))
    got = login("finish", f"http://localhost:8199/auth/callback?code=c&state={query['state'][0]}")
    assert got.returncode == 0 and got.stdout.strip() == "Signed in to Plaud as owner@example.com"
    assert (plaud / "tokens-mcp-identity.json").stat().st_mode & 0o777 == 0o600
    assert not (plaud / "valor-login.json").exists() and not (plaud / "mcp-identity.json").exists()

    mcp = subprocess.Popen(["plaud-mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)  # fmt: skip
    try:
        for message in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "list_recordings", "arguments": {}}},
        ):  # fmt: skip
            mcp.stdin.write(json.dumps(message) + "\n")
            mcp.stdin.flush()
        replies = [json.loads(mcp.stdout.readline()) for _ in range(2)]
    finally:
        mcp.kill()
        server.shutdown()
    result = replies[1]["result"]
    assert not result.get("isError") and "AUTH_REQUIRED" not in json.dumps(result)
    assert result["structuredContent"]["recordings"] == []
    assert ("/api/v2/read/list_recordings", "Bearer eyJhbGciOiJSUzI1NiJ9.e30.sig") in FakePlaud.seen


@pytest.mark.skipif(not shutil.which("plaud-mcp"), reason="@plaud-ai/mcp@0.3.15 is not installed globally")
def test_plauds_login_moves_a_legacy_accounts_portal_token_to_the_portal_chain(tmp_path, monkeypatch):
    # A pre-4.0 account's identity login returns an HS256 Portal token, which the
    # identity endpoints refuse (a client project, 2026-12-05); the vendor's login adopts it.
    monkeypatch.setattr(FakePlaud, "token", "eyJhbGciOiJIUzI1NiJ9.e30.sig")
    server = HTTPServer(("127.0.0.1", 0), FakePlaud)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    env = {**os.environ, "HOME": str(tmp_path), "PLAUD_TELEMETRY_DISABLED": "1",
           "PLAUD_DEVKITS_URL": base, "PLAUD_API_BASE": base}  # fmt: skip

    def login(*args):
        return subprocess.run(["node", ROOT / "tools" / "plaud" / "login.mjs", *args], env=env,
                              capture_output=True, text=True, timeout=60, check=False)  # fmt: skip

    try:
        url = login("start").stdout.strip()
        state = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["state"][0]
        got = login("finish", f"http://localhost:8199/auth/callback?code=c&state={state}")
    finally:
        server.shutdown()
    plaud = tmp_path / ".plaud"
    assert got.returncode == 0 and got.stdout.strip() == "Signed in to Plaud as legacy@example.com"
    assert not (plaud / "tokens-mcp-identity.json").exists()
    assert (plaud / "tokens-mcp.json").stat().st_mode & 0o777 == 0o600
