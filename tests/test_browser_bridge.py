"""A turn's browser is byob's bridge in the Chrome profile signed in as its
project's Google account, else Valor's own (docs/browser.md): byob's MCP
server refuses every call when several profiles run its extension and
`BYOB_DEVICE_ID` names none."""

import json
import os
import subprocess
import uuid
from pathlib import Path

import pytest

from core import __main__, tasks, workspace
from core.settings import settings
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)
OWN = "valor@yuda.me"  # persona/identity.toml's
CLIENT = "valor@client.test"
SPEC = 'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\n'
EXTENSION = "abcdefghijklmnopabcdefghijklmnop"


def leveldb_log(device: str) -> bytes:
    """byob's `chrome.storage.local` log as Chrome writes it: one record, key
    `deviceId`, the id JSON-quoted (the bytes of a real `000003.log`)."""
    return (
        bytes.fromhex("4649a9523d0001010000000000000001000000010864657669636549642622")
        + f'{device}"'.encode()
    )


def _reaped() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


@pytest.fixture
def mac(tmp_path):
    """Profiles: `Default` as Valor's own, `Profile 4` as the client's,
    `Profile 2` as someone else's, `Profile 5` without byob; `client` names
    the client's account, `plain` none."""
    chrome, ids = tmp_path / "Chrome", {}
    accounts = {
        "Default": OWN,
        "Profile 4": CLIENT.upper(),
        "Profile 2": "someone@else.test",
        "Profile 5": OWN,
    }
    chrome.mkdir()
    (chrome / "Local State").write_text(
        json.dumps({"profile": {"info_cache": {d: {"user_name": a} for d, a in accounts.items()}}})
    )
    for profile in ("Default", "Profile 4", "Profile 2"):
        ids[profile] = str(uuid.uuid4())
        store = chrome / profile / "Local Extension Settings" / EXTENSION
        store.mkdir(parents=True)
        (store / "000003.log").write_bytes(leveldb_log(ids[profile]))
        (store / "LOCK").write_bytes(b"")
    (chrome / "Profile 5" / "Local Extension Settings" / "other").mkdir(parents=True)
    registry = tmp_path / "bridges.json"
    with bridges.operator(tmp_path, email_address=OWN, chrome_dir=str(chrome), byob_registry=str(registry)):
        root = Path(settings.projects_dir)
        (root / "client.toml").write_text(SPEC.format(name="client") + f'google = "{CLIENT}"\n')
        (root / "plain.toml").write_text(SPEC.format(name="plain"))
        yield ids, registry


def live(registry: Path, *devices: str, dead: tuple[str, ...] = ()) -> None:
    rows = [{"deviceId": d, "pid": os.getpid(), "socket": f"/s/{d}.sock", "startedAt": 1} for d in devices]
    rows += [{"deviceId": d, "pid": _reaped(), "socket": f"/s/{d}.sock", "startedAt": 1} for d in dead]
    registry.write_text(json.dumps(rows))


def env(project: str | None = None) -> dict:
    return __main__._browser_env(tasks.Brief(instruction="x", project={"name": project} if project else None))


def test_a_project_gets_its_accounts_profile_else_valors_own(mac):
    ids, registry = mac
    live(registry, ids["Default"], ids["Profile 4"], ids["Profile 2"])
    assert env("client") == {"BYOB_DEVICE_ID": ids["Profile 4"]}
    for project in ("plain", "gone", None):
        assert env(project) == {"BYOB_DEVICE_ID": ids["Default"]}
    # The client's profile not running: Valor's own.
    live(registry, ids["Default"], ids["Profile 2"], dead=(ids["Profile 4"],))
    assert env("client") == {"BYOB_DEVICE_ID": ids["Default"]}


def test_nothing_when_neither_profile_runs_or_nothing_can_be_read(mac):
    ids, registry = mac
    # Only another profile's bridge, and a live id in no profile: byob takes its only one.
    live(registry, ids["Profile 2"], str(uuid.uuid4()), dead=(ids["Default"], ids["Profile 4"]))
    assert env("client") == env() == {}
    live(registry, ids["Default"])
    for broken in (settings.byob_registry, str(Path(settings.chrome_dir) / "Local State")):
        saved = Path(broken).read_bytes()
        Path(broken).write_text("{")
        assert env() == {}
        Path(broken).unlink()
        assert env() == {}
        Path(broken).write_bytes(saved)
    assert env() == {"BYOB_DEVICE_ID": ids["Default"]}


def test_every_turn_carries_it(mac, tmp_path):
    ids, registry = mac
    live(registry, ids["Default"], ids["Profile 4"])
    profile = workspace.check_harness(workspace.Layout(tmp_path), workspace.fresh_dir(tmp_path / "c"), [], {})
    harness = {"sandbox_profile": profile["sandbox_profile"]}
    for project, device in ((None, "Default"), ({"name": "client"}, "Profile 4")):
        b = tasks.Brief(instruction="x", harness=harness, project=project)
        assert __main__._turn_for("p", None, b)("http://h:1", "b", "t").env["BYOB_DEVICE_ID"] == ids[device]
