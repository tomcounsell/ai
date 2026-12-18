"""Everyday Chrome brought all the way back with no one at the Mac
(core/chrome.py, routines/chrome; Tom, 2026-12-18). Made-up profiles,
accounts and pages; a fake Mac stands in for ps, open, kill and byob."""

import asyncio
import json
import plistlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import chrome, db, permissions, routines, signin
from core.settings import settings
from tests.bridges import new_task, of_type, rows, typed

pytestmark = pytest.mark.spend(usd=0)

run = asyncio.run
ROOT = Path(__file__).resolve().parent.parent
AT_SIX = datetime(2026, 12, 19, 6, 10, tzinfo=UTC)  # the runner is given UTC as local time
AT_NOON = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


class Mac:
    """Chrome as `core.chrome` sees it. `connects`: the profiles whose bridge
    comes up when opened; `quits`: whether SIGTERM ends it."""

    QUIT_S, BRIDGE_S, UPDATE_HOUR = 0.05, 0.05, 6

    def __init__(self, *, pid=100, live=(), needed=("Default",), last_active=("Default",), connects=None,
                 versions=("1.0", "1.0"), tabs=None, quits=True, snap=None):  # fmt: skip
        self.number, self.live = pid, {p: f"dev-{p}" for p in live}
        self.need, self.last, self.vers, self.quits = list(needed), list(last_active), versions, quits
        self.connects = set(needed if connects is None else connects)
        self.pages = {p: list(t) for p, t in (tabs or {}).items()}
        self.snap, self.opened, self.killed, self.reopened, self.picker, self.restored = (
            snap,
            [],
            [],
            {},
            [],
            [],
        )

    def pid(self):
        return self.number

    def needed(self):
        return self.need

    def bridges(self):
        return dict(self.live)

    def last_active(self):
        return self.last

    def versions(self):
        return self.vers

    def picker_off(self):
        self.picker.append(True)
        return True

    def open_profile(self, profile, restore=True):
        self.opened.append(profile)
        self.restored.append(restore)
        if self.number is None:
            self.number = 200
            self.vers = (self.vers[1], self.vers[1])
        if profile in self.connects:
            self.live[profile] = f"dev-{profile}"

    def kill(self, number):
        self.killed.append(number)
        if self.quits:
            self.number, self.live = None, {}

    def alive(self, number):
        return self.number == number

    async def tabs(self, device):
        return self.pages.get(device.removeprefix("dev-"), [])

    async def reopen(self, device, urls):
        self.reopened[device.removeprefix("dev-")] = urls
        self.pages.setdefault(device.removeprefix("dev-"), []).extend(urls)

    async def snapshot(self):
        self.snap = {p: list(self.pages.get(p, [])) for p in self.live}
        return self.snap

    def read_snapshot(self):
        return self.snap

    def drop_snapshot(self):
        self.snap = None


@pytest.fixture
def quiet(monkeypatch):
    """No call live, no restart open, unless a test says so."""
    from routines.chrome import runner

    async def none(conn, **kw):
        return None

    monkeypatch.setattr(runner.call, "in_progress", none)
    monkeypatch.setattr(runner.restart, "open_request", none)
    return runner


def fire(dsn, mac, now=AT_NOON, objective=None):
    from routines.chrome import runner

    async def go():
        nonlocal objective
        objective = objective or await new_task(dsn)
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=now)
            return await runner.runner(mac=mac, poll_s=0.01, tz=UTC)(ctx), objective

    return run(go())


def opened_rows(dsn, objective):
    return typed(run(rows(dsn, objective)), "chrome.opened")


def told(dsn):
    return [
        r["about_key"] for r in run(of_type(dsn, "child.reported")) if r["about_key"].startswith("chrome:")
    ]


# -- bringing Chrome back ---------------------------------------------------------


def test_chrome_up_with_every_needed_profile_bridged_does_nothing_and_writes_nothing(fresh, quiet):
    mac = Mac(live=["Default"])
    did, objective = fire(fresh, mac)
    assert did.outcome == "nothing_due" and mac.opened == [] and opened_rows(fresh, objective) == []


def test_chrome_down_opens_every_profile_open_at_its_last_quit_and_every_needed_one_by_name(fresh, quiet):
    mac = Mac(pid=None, needed=["Default", "Profile 4"], last_active=["Default", "Profile 2"])
    did, objective = fire(fresh, mac)
    assert mac.picker == [True] and mac.opened == ["Default", "Profile 2", "Profile 4"]
    assert did.outcome == "finished"
    row = opened_rows(fresh, objective)[-1]
    assert row["bridged"] == ["Default", "Profile 4"] and row["waiting"] == [] and row["pid"] == 200


def test_chrome_at_the_picker_with_no_bridges_opens_every_needed_profile(fresh, quiet):
    mac = Mac(needed=["Default", "Profile 2"])
    fire(fresh, mac)
    assert mac.opened == ["Default", "Profile 2"] and mac.picker == [] and mac.killed == []


def test_one_needed_profile_missing_opens_only_that_one_without_its_last_session_so_no_window_doubles(
    fresh, quiet
):
    mac = Mac(live=["Default"], needed=["Default", "Profile 4"])
    fire(fresh, mac)
    assert mac.opened == ["Profile 4"] and mac.restored == [False]
    down = Mac(pid=None)
    fire(fresh, down)
    assert down.restored == [True]


def test_a_profile_still_without_a_bridge_is_opened_once_noticed_once_and_again_only_after_chrome_restarts(
    fresh, quiet
):
    mac = Mac(live=["Default"], needed=["Default", "Profile 4"], connects=["Default"])
    did, objective = fire(fresh, mac)
    assert did.outcome == "failed" and "no bridge: Profile 4" in did.summary
    assert opened_rows(fresh, objective)[-1]["waiting"] == ["Profile 4@100"]
    again, _ = fire(fresh, mac, objective=objective)
    assert again.outcome == "nothing_due" and mac.opened == ["Profile 4"]
    assert told(fresh) == ["chrome:Profile 4@100"]
    mac.number = 300  # Chrome restarted by something else
    fire(fresh, mac, objective=objective)
    assert mac.opened == ["Profile 4", "Profile 4"]


def test_a_profile_that_came_back_and_dropped_again_is_opened_again(fresh, quiet):
    mac = Mac(live=["Default"], needed=["Default", "Profile 4"], connects=["Default"])
    _, objective = fire(fresh, mac)
    mac.live["Profile 4"] = "dev-Profile 4"
    assert fire(fresh, mac, objective=objective)[0].outcome == "nothing_due"
    del mac.live["Profile 4"]
    mac.connects.add("Profile 4")
    fire(fresh, mac, objective=objective)
    assert mac.opened == ["Profile 4", "Profile 4"]


# -- an update Google's updater staged --------------------------------------------


def test_a_staged_update_is_applied_in_its_hour_with_every_profile_and_tab_back(fresh, quiet):
    tabs = {"Default": ["https://a.example/", "http://localhost:8790/"], "Profile 4": ["https://b.example/"]}
    mac = Mac(live=["Default", "Profile 4"], needed=["Default", "Profile 4"], versions=("1.0", "1.1"),
              last_active=["Default", "Profile 2", "Profile 4"], tabs=tabs)  # fmt: skip
    restored = {"Default": ["https://a.example/"], "Profile 4": ["https://b.example/"]}
    real_open = mac.open_profile

    def open_restoring(profile, restore=True):
        if mac.number is None:
            mac.pages = {p: list(t) for p, t in restored.items()}
        real_open(profile, restore)

    mac.open_profile = open_restoring
    did, objective = fire(fresh, mac, now=AT_SIX)
    assert mac.killed == [100] and did.outcome == "finished" and did.summary == "updated to 1.1"
    assert mac.opened == ["Default", "Profile 2", "Profile 4"]  # Profile 2 has no byob and still comes back
    assert mac.reopened == {"Default": ["http://localhost:8790/"]} and mac.snap is None
    row = opened_rows(fresh, objective)[-1]
    assert row["update"] == {"from": "1.0", "to": "1.1"} and row["reopened"] == {
        "Default": ["http://localhost:8790/"]
    }


@pytest.mark.parametrize("why", ["same version", "outside its hour", "a live call", "a restart open"])
def test_no_update_on_the_same_version_outside_its_hour_in_a_call_or_with_a_restart_open(
    fresh, quiet, monkeypatch, why
):
    mac = Mac(live=["Default"], versions=("1.0", "1.0" if why == "same version" else "1.1"))
    seen = []

    async def live_call(conn):
        return {"session_id": "s1"} if why == "a live call" else None

    async def restart_open(conn, **kw):
        seen.append(kw)
        return {"request_id": "r1"} if why == "a restart open" else None

    monkeypatch.setattr(quiet.call, "in_progress", live_call)
    monkeypatch.setattr(quiet.restart, "open_request", restart_open)
    did, _ = fire(fresh, mac, now=AT_NOON if why == "outside its hour" else AT_SIX)
    assert did.outcome == "nothing_due" and mac.killed == []
    assert all(kw == {"settle": False} for kw in seen)


def test_the_restart_request_is_only_read_never_ended(fresh, monkeypatch):
    from core import restart
    from routines.chrome import runner

    async def none(conn):
        return None

    monkeypatch.setattr(runner.call, "in_progress", none)

    async def requested():
        async with await db.connect(fresh) as conn:
            return await restart.request(conn, [])

    run(requested())
    monkeypatch.setattr(restart, "LAPSE", restart.LAPSE * 0)  # lapsed: a settling read would end it
    fire(fresh, Mac(live=["Default"], versions=("1.0", "1.1")), now=AT_SIX)
    assert typed(run(rows(fresh, restart.STREAM)), "restart.ended") == []


def test_chrome_that_does_not_quit_is_left_running_untouched_and_said_once(fresh, quiet):
    mac = Mac(live=["Default"], versions=("1.0", "1.1"), quits=False)
    did, objective = fire(fresh, mac, now=AT_SIX)
    assert did.outcome == "failed" and mac.opened == [] and mac.snap is None
    assert opened_rows(fresh, objective)[-1]["update"]["quit"] is False


def test_after_the_weekly_restart_the_tabs_kept_before_it_are_checked_and_missing_ones_reopened(fresh, quiet):
    mac = Mac(pid=None, needed=["Default"], snap={"Default": ["https://a.example/", "https://c.example/"],
                                                  "Profile 9": ["https://gone.example/"]})  # fmt: skip
    mac.pages = {"Default": ["https://a.example/"]}
    did, objective = fire(fresh, mac)
    assert mac.opened == ["Default", "Profile 9"] and mac.reopened == {"Default": ["https://c.example/"]}
    assert did.outcome == "failed" and opened_rows(fresh, objective)[-1]["tabs_lost"] == {
        "Profile 9": ["https://gone.example/"]
    }
    assert mac.snap is None


# -- the Mac's own Chrome, read and opened --------------------------------------------


def test_everyday_chrome_is_the_one_with_no_user_data_dir_and_not_headless():
    listing = "\n".join([
        f"  90 {chrome.EXE} --headless=new --user-data-dir=/tmp/x",
        f"  91 {chrome.EXE} --user-data-dir=/Users/x/Library/Application Support/Valor/meet-chrome",
        "  92 /Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Helper --type=renderer",
        f"  93 {chrome.EXE} --profile-directory=Default --restore-last-session",
    ])  # fmt: skip
    assert (
        chrome.pid(listing) == 93
        and chrome.pid(f" 94 {chrome.EXE}") == 94
        and chrome.pid(listing[:60]) is None
    )


def chrome_dir(tmp_path, monkeypatch, profiles, state=None):
    d = tmp_path / "Chrome"
    byob = tmp_path / ".byob"
    cache = {name: {"user_name": account} for name, (account, _) in profiles.items()}
    d.mkdir()
    (d / "Local State").write_text(
        json.dumps({"profile": {"info_cache": cache, **(state or {})}, "other": 1})
    )
    for name, (_, has_byob) in profiles.items():
        (d / name).mkdir()
        ext = {"abc": {"path": str(byob / "packages" / "extension")}} if has_byob else {}
        (d / name / "Secure Preferences").write_text(json.dumps({"extensions": {"settings": ext}}))
    monkeypatch.setattr(
        chrome, "settings", replace(settings, chrome_dir=str(d), byob_registry=str(byob / "b.json"))
    )
    monkeypatch.setattr(signin, "settings", chrome.settings)
    return d


def test_needed_profiles_are_valors_and_this_macs_projects_accounts_with_byob(tmp_path, monkeypatch):
    from bridges.meet import google
    from core import workspace

    chrome_dir(tmp_path, monkeypatch, {"Default": ("valor@example.com", True), "Profile 2": ("me@example.org", True),
                                       "Profile 3": ("ops@client.example", True),
                                       "Profile 5": ("ops@client.example", False)})  # fmt: skip
    monkeypatch.setattr(google.Account, "own", classmethod(lambda cls: cls("valor@example.com")))
    monkeypatch.setattr(workspace.Spec, "here", classmethod(lambda cls: [SimpleNamespace(google="OPS@client.example"),
                                                                         SimpleNamespace(google=None)]))  # fmt: skip
    assert chrome.needed() == ["Default", "Profile 3"]


def test_the_picker_is_switched_off_in_local_state_keeping_the_rest(tmp_path, monkeypatch):
    d = chrome_dir(tmp_path, monkeypatch, {"Default": ("valor@example.com", True)},
                   {"last_active_profiles": ["Default", "Profile 2"]})  # fmt: skip
    assert chrome.last_active() == ["Default", "Profile 2"]
    assert chrome.picker_off() is True and chrome.picker_off() is False
    state = json.loads((d / "Local State").read_text())
    assert state["profile"]["show_picker_on_startup"] is False and state["other"] == 1
    assert state["profile"]["info_cache"]["Default"]["user_name"] == "valor@example.com"


def test_a_profile_is_opened_by_path_by_name_with_its_last_session(monkeypatch):
    argv = []
    monkeypatch.setattr(chrome.subprocess, "run", lambda a, **kw: argv.append(a))
    monkeypatch.setattr(signin.subprocess, "run", lambda a, **kw: argv.append(a))
    chrome.open_profile("Profile 4")
    signin._open("Profile 4")
    chrome.open_profile("Profile 4", restore=False)
    assert argv == [
        ["/usr/bin/open", "-na", "/Applications/Google Chrome.app", "--args", "--profile-directory=Profile 4",
         "--restore-last-session"],
        ["/usr/bin/open", "-na", "/Applications/Google Chrome.app", "--args", "--profile-directory=Profile 4"],
        ["/usr/bin/open", "-na", "/Applications/Google Chrome.app", "--args", "--profile-directory=Profile 4"],
    ]  # fmt: skip


def test_the_tabs_snapshot_survives_in_its_file_and_a_silent_bridge_is_left_out(monkeypatch):
    monkeypatch.setattr(chrome, "bridges", lambda: {"Default": "d1", "Profile 2": "d2"})
    monkeypatch.setattr(signin, "bridges", lambda: {"Default": "d1", "Profile 2": "d2"})

    async def tabs(device):
        if device == "d2":
            raise signin.Stopped("byob's browser_list_tabs: no bridge")
        return ["https://a.example/"]

    monkeypatch.setattr(chrome, "tabs", tabs)
    assert run(chrome.snapshot()) == {"Default": ["https://a.example/"]}
    assert chrome.read_snapshot() == {"Default": ["https://a.example/"]}
    chrome.drop_snapshot()
    assert chrome.read_snapshot() is None


# -- Homebrew leaves Chrome alone; the old login job goes ------------------------------


def test_ensure_freezes_chrome_for_homebrew_once_keeping_the_list_and_removes_the_old_login_job(tmp_path):
    agents, booted, fixed = tmp_path / "agents", [], []
    agents.mkdir()
    (agents / "com.valor.chrome.plist").write_bytes(plistlib.dumps({"Label": "com.valor.chrome"}))
    frozen = tmp_path / "frozen.txt"
    frozen.write_text("# notes\n1password\niterm2  # pinned\n")
    permissions.chrome(agents, booted.append, fixed, frozen)
    assert booted == ["com.valor.chrome"] and not (agents / "com.valor.chrome.plist").exists()
    assert frozen.read_text() == "# notes\n1password\niterm2  # pinned\ngoogle-chrome\n"
    assert len(fixed) == 2
    permissions.chrome(agents, booted.append, fixed, frozen)
    assert len(fixed) == 2 and frozen.read_text().count("google-chrome") == 1


def test_ensure_writes_the_list_with_yudame_tools_heading_when_there_is_none(tmp_path):
    frozen = tmp_path / "brew-status" / "frozen.txt"
    permissions.chrome(tmp_path, list.append, [], frozen)
    assert frozen.read_text() == f"{permissions.FROZEN_HEAD}\ngoogle-chrome\n"


def test_the_chrome_routine_runs_at_load_every_five_minutes_and_at_load_is_refused_unless_true_or_false(
    tmp_path,
):
    r = routines.load("chrome", ROOT / "routines")
    job = plistlib.loads(routines.plist(r))
    assert job["RunAtLoad"] is True and job["StartInterval"] == 300
    assert "RunAtLoad" not in plistlib.loads(routines.plist(routines.load("update", ROOT / "routines")))
    bad = tmp_path / "x"
    bad.mkdir()
    text = (ROOT / "routines/chrome/routine.toml").read_text().replace('"chrome"', '"x"', 1)
    (bad / "routine.toml").write_text(text.replace("at_load = true", 'at_load = "yes"'))
    with pytest.raises(routines.Refused, match="at_load"):
        routines.load("x", tmp_path)
