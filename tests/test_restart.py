"""The weekly restart (docs/plans/e1a05a13-weekly-restart.md): the kernel's
hold, the routine's night, the permissions check health gives after a
start, the watch's reports of it, and Chrome at login. Made-up Macs."""

import asyncio
import plistlib
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import db, health, ledger, permissions, restart, serve
from core.settings import settings
from tests.bridges import new_task, rows, typed
from tests.test_health import Peers, Stand

pytestmark = pytest.mark.spend(usd=0)

run = asyncio.run
ROOT = Path(__file__).resolve().parent.parent
# Monday 2026-12-07, 05:15 in Bangkok: the Pirate's night.
MONDAY = datetime(2026, 12, 6, 22, 15, tzinfo=UTC)
PASSWORD = "not-a-real-password-7731"
LISTING = """Software Update found the following new or updated software:
* Label: Safari27.2TahoeAuto-27.2
\tTitle: Safari, Version: 27.2, Size: 250130KiB, Recommended: YES,
* Label: macOS Tahoe 26.7.3-25G342
\tTitle: macOS Tahoe 26.7.3, Version: 26.7.3, Size: 3107325KiB, Recommended: YES, Action: restart,
* Label: macOS 27.2.1-26B131
\tTitle: macOS 27.2.1, Version: 27.2.1, Size: 11188513KiB, Recommended: YES, Action: restart,
"""


async def request(dsn, update=()):
    async with await db.connect(dsn) as conn:
        return await restart.request(conn, list(update))


async def opened(dsn, **kw):
    async with await db.connect(dsn) as conn:
        return await restart.open_request(conn, **kw)


# -- the kernel's hold ------------------------------------------------------------------


def test_a_restart_request_starts_no_job_and_lets_a_running_one_end_before_it_is_drained(fresh):
    async def go():
        kernel = serve.Kernel(Stand(), {}, None, fresh)
        release = asyncio.Event()
        kernel.jobs["t1"] = asyncio.create_task(release.wait())
        request_id = await request(fresh)
        async with await db.connect(fresh) as conn:
            await kernel.hold(conn)
            assert kernel.restarting["request_id"] == request_id and not kernel.restarting["drained"]
            await kernel.schedule(conn)
            assert set(kernel.jobs) == {"t1"} and not kernel.jobs["t1"].done()
            release.set()
            await kernel.jobs.pop("t1")
            await kernel.hold(conn)
            await kernel.hold(conn)
            await restart.end(conn, request_id, "skipped")
            await kernel.hold(conn)
        return request_id, kernel.restarting

    request_id, after = run(go())
    assert typed(run(rows(fresh, restart.STREAM)), "restart.drained") == [
        {"request_id": request_id, "cancelled": 0}
    ]
    assert after is None  # ended: scheduling goes on


def test_a_background_turn_runs_on_until_the_request_is_25_minutes_old_then_is_cancelled(fresh, monkeypatch):
    async def go():
        kernel = serve.Kernel(Stand(), {}, None, fresh)
        kernel.jobs["bg"] = job = asyncio.create_task(asyncio.Event().wait())
        kernel.background.add("bg")
        await request(fresh)
        async with await db.connect(fresh) as conn:
            await kernel.hold(conn)
            assert not job.cancelled() and not kernel.restarting["drained"]
            monkeypatch.setattr(restart, "CANCEL_AFTER", timedelta(0))
            await kernel.hold(conn)
        return job

    assert run(go()).cancelled()
    (drained,) = typed(run(rows(fresh, restart.STREAM)), "restart.drained")
    assert drained["cancelled"] == 1


def test_a_request_holds_until_a_boot_after_it_and_lapses_at_90_minutes(fresh):
    request_id = run(request(fresh))
    at = run(opened(fresh))["at"]
    # A kernel restarted without a boot (a rollout, a Python move): still open.
    assert run(opened(fresh, booted=at - timedelta(days=3)))["request_id"] == request_id
    assert run(opened(fresh, booted=at - timedelta(days=3), now=at + timedelta(minutes=89))) is not None
    assert run(opened(fresh, booted=at + timedelta(minutes=4))) is None
    (ended,) = typed(run(rows(fresh, restart.STREAM)), "restart.ended")
    assert ended["outcome"] == "done" and ended["request_id"] == request_id

    second = run(request(fresh))
    at = run(opened(fresh, booted=at))["at"]
    assert run(opened(fresh, booted=at - timedelta(days=3), now=at + restart.LAPSE)) is None
    assert (
        typed(run(rows(fresh, restart.STREAM)), "restart.ended", request_id=second)[0]["outcome"] == "lapsed"
    )


def test_health_reads_the_request_without_ending_it(fresh):
    run(request(fresh, ["macOS Tahoe 26.7.3-25G342"]))
    at = run(opened(fresh))["at"]
    assert run(opened(fresh, booted=at + timedelta(minutes=1), settle=False)) is None
    assert typed(run(rows(fresh, restart.STREAM)), "restart.ended") == []
    state = restart.state("Valor the Pirate", True, run(opened(fresh)))
    assert state == {"switch": "on", "night": "Monday", "request": {"at": at.isoformat(timespec="seconds"),
                                                                   "update": True}}  # fmt: skip


# -- the routine --------------------------------------------------------------------------


class Mac:
    """Stand-in shell: what each command answers, and every call with its stdin."""

    def __init__(self, dsn, *, listing="", refuse=None, drain=False):
        self.dsn, self.listing, self.refuse, self.drain = dsn, listing, refuse, drain
        self.calls: list[tuple[list[str], bytes | None]] = []
        self.requested_at_download: int | None = None

    async def __call__(self, argv, stdin=None):
        self.calls.append((argv, stdin))
        if argv[0] == "/usr/bin/sw_vers":
            return 0, "26.6.2\n"
        if argv[-1] == "-l":
            return 0, self.listing
        if "--download" in argv:
            self.requested_at_download = len(typed(await rows(self.dsn, restart.STREAM), "restart.requested"))
        if argv[0] == "/usr/bin/pgrep":
            if self.drain:
                async with await db.connect(self.dsn) as conn:
                    found = await restart.open_request(conn)
                    await restart.drained(conn, found["request_id"], 0)
            return 1, ""
        if self.refuse and self.refuse in argv:
            return 1, "sudo: a password is required\n"
        return 0, ""


@pytest.fixture
def night(monkeypatch):
    """The Pirate's routine, switched on, no call live, its notices kept."""
    from routines.restart import runner

    monkeypatch.setattr(runner, "settings", replace(settings, restart="on", machine="Valor the Pirate"))
    told = []

    async def notice(conn, task_id, **kw):
        told.append(kw)

    async def no_call(conn):
        return None

    monkeypatch.setattr(runner.notices, "request", notice)
    monkeypatch.setattr(runner.call, "in_progress", no_call)
    monkeypatch.setattr(restart, "user", lambda: "pirate")
    return SimpleNamespace(runner=runner, told=told)


def restart_once(dsn, mac, now=MONDAY, secret=lambda ref: PASSWORD, **kw):
    from routines.restart import runner

    async def go():
        objective = await new_task(dsn)
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=now)
            return await runner.runner(shell=mac, secret=secret, poll_s=0, **kw)(ctx)

    return run(go())


def test_switched_off_or_not_its_night_the_routine_does_nothing(fresh, night, monkeypatch):
    mac = Mac(fresh)
    assert restart_once(fresh, mac, now=MONDAY + timedelta(days=1)).outcome == "nothing_due"
    monkeypatch.setattr(night.runner, "settings", replace(settings, restart="", machine="Valor the Pirate"))
    assert restart_once(fresh, mac).outcome == "nothing_due"
    assert mac.calls == [] and run(rows(fresh, restart.STREAM)) == []
    # The first watched restart, started at the Mac: whatever the night.
    monkeypatch.setattr(
        night.runner, "settings", replace(settings, restart="now", machine="Valor the Pirate")
    )
    assert restart_once(fresh, Mac(fresh, drain=True), now=MONDAY + timedelta(days=1)).summary == "restarting"


def test_a_live_call_skips_the_night_and_one_that_begins_while_work_ends_lifts_the_hold(
    fresh, night, monkeypatch
):
    live = [{"session_id": "s1"}]

    async def call(conn):
        return live[0]

    monkeypatch.setattr(night.runner.call, "in_progress", call)
    mac = Mac(fresh)
    assert restart_once(fresh, mac).summary == "skipped: a call is live"
    assert mac.calls == [] and run(rows(fresh, restart.STREAM)) == []

    later = [None, {"session_id": "s2"}]

    async def begins(conn):
        return later.pop(0)

    monkeypatch.setattr(night.runner.call, "in_progress", begins)
    assert restart_once(fresh, mac, wait=timedelta(seconds=1)).summary.startswith("skipped: a call began")
    (ended,) = typed(run(rows(fresh, restart.STREAM)), "restart.ended")
    assert ended["outcome"] == "skipped" and run(opened(fresh)) is None
    assert not any(a[0] == "/usr/bin/sudo" and "--download" not in a for a, _ in mac.calls)


def test_an_update_of_this_release_is_downloaded_before_the_hold_then_installed_with_the_password_on_stdin(
    fresh, night
):
    mac = Mac(fresh, listing=LISTING, drain=True)
    did = restart_once(fresh, mac)
    assert did.outcome == "finished" and "macOS Tahoe 26.7.3" in did.summary
    label = "macOS Tahoe 26.7.3-25G342"  # 27.2.1 is another major release: Tom's
    download = [a for a, _ in mac.calls if "--download" in a]
    assert download == [["/usr/bin/sudo", "-n", restart.SOFTWAREUPDATE, "--download", label]]
    assert mac.requested_at_download == 0  # downloaded before the request held anything
    argv, stdin = mac.calls[-1]
    assert argv == ["/usr/bin/sudo", "-n", restart.SOFTWAREUPDATE, "--install", label, "--restart",
                    "--user", "pirate", "--stdinpass"]  # fmt: skip
    assert stdin == f"{PASSWORD}\n".encode()
    (req,) = typed(run(rows(fresh, restart.STREAM)), "restart.requested")
    assert req["update"] == [label]


def test_with_no_update_it_waits_out_the_drain_then_authrestarts_and_the_password_is_only_on_stdin(
    fresh, night
):
    mac = Mac(fresh)  # nothing drains: it goes on once the wait is up
    assert restart_once(fresh, mac, wait=timedelta(seconds=0.05)).summary == "restarting"
    argv, stdin = mac.calls[-1]
    assert argv == ["/usr/bin/sudo", "-n", *restart.FDESETUP]
    assert plistlib.loads(stdin) == {"Username": "pirate", "Password": PASSWORD}
    assert any(a[0] == "/usr/bin/pgrep" for a, _ in mac.calls)
    for a, _ in mac.calls:
        assert PASSWORD not in " ".join(a)
    written = ledger.render(run(rows(fresh, restart.STREAM)))
    assert PASSWORD not in written and "restart.restarting" in written


@pytest.mark.parametrize(
    "why, kw",
    [
        ("sudo refused", {"refuse": "authrestart"}),
        ("the install failed", {"refuse": "--install", "listing": LISTING}),
    ],
)
def test_a_failed_restart_lifts_the_hold_with_one_notice_naming_the_mac(fresh, night, why, kw):
    restart_once(fresh, Mac(fresh, drain=True, **kw))
    (ended,) = typed(run(rows(fresh, restart.STREAM)), "restart.ended")
    assert ended["outcome"] == "failed" and "password is required" in ended["reason"]
    assert run(opened(fresh)) is None
    (told,) = night.told
    assert told["text"].startswith("Valor the Pirate did not restart tonight")
    assert PASSWORD not in told["text"] + ended["reason"]


def test_no_password_in_1password_fails_the_night_and_says_where_it_goes(fresh, night):
    restart_once(fresh, Mac(fresh, drain=True), secret=lambda ref: None)
    (ended,) = typed(run(rows(fresh, restart.STREAM)), "restart.ended")
    assert (
        ended["outcome"] == "failed"
        and "op://Valor env/Mac login - Valor the Pirate/password" in ended["reason"]
    )


def test_the_sudoers_line_in_the_rollout_doc_is_the_routines_own_argv():
    """A sudoers command with arguments matches only those arguments."""
    line = restart.SUDOERS.format(user="valorengels")
    assert line in (ROOT / "docs/rollout.md").read_text()
    assert " ".join(restart.FDESETUP) in line and restart.restart_argv([], "x")[2:] == list(restart.FDESETUP)


def test_the_restart_routine_loads_at_0515_and_its_job_carries_the_switch_only_when_set(monkeypatch):
    from core import routines

    r = routines.load("restart")
    assert r.runner == "restart" and r.schedule == {"hour": 5, "minute": 15}
    monkeypatch.delenv("VALOR_RESTART", raising=False)
    assert "VALOR_RESTART" not in plistlib.loads(routines.plist(r))["EnvironmentVariables"]
    monkeypatch.setenv("VALOR_RESTART", "on")
    assert plistlib.loads(routines.plist(r))["EnvironmentVariables"]["VALOR_RESTART"] == "on"


# -- health: the permissions check ----------------------------------------------------------


def test_each_thing_that_needs_a_person_is_a_needs_item_and_none_touches_healthy(
    fresh, tmp_path, monkeypatch
):
    monkeypatch.setattr(health, "services", lambda agents: {"com.valor.kernel": 1})
    monkeypatch.setattr(health, "tailscale", lambda: "NeedsLogin")
    monkeypatch.setattr(health, "logged_in", lambda: False)
    monkeypatch.setattr(health, "apps", lambda: {"Yudame Tools": True, "Google Chrome": False})
    monkeypatch.setattr(health, "claude", lambda: {"version": "2.1.329", "latest": "2.1.333", "behind": 4})
    state = {
        "Valor": {"Full Disk Access": True},
        "Google Chrome": {"Microphone": False, "Screen & System Audio Recording": None},
    }

    async def grants():
        async with await db.connect(fresh) as conn:
            await ledger.append(conn, health.STREAM, "health.grants", {"grants": state})

    run(grants())
    h = run(health.report(fresh, agents=tmp_path))
    assert h["healthy"] is True and h["grants"]["current"] is True
    # Refused is reported; no row (perhaps held under the app that launched it) is shown, not reported.
    assert h["grants"]["grants"]["Google Chrome"]["Screen & System Audio Recording"] is None
    assert h["restart"] == {"switch": "off", "night": None}
    assert h["needs"] == [
        "nobody is logged in: at the Mac, log in",
        "Tailscale is NeedsLogin: at the Mac, open Tailscale and sign in",
        "Google Chrome is not open: at the Mac, open Google Chrome",
        (
            "Google Chrome is not allowed Microphone: at the Mac, System Settings > Privacy & Security > "
            "Microphone, turn on Google Chrome"
        ),
        (
            "Claude Code is still 2.1.329, more than 3 releases behind, so the nightly update did not update it: "
            "in Terminal there, run `claude update`"
        ),
    ]
    # Grants read before this boot are shown with their time, and are not current.
    monkeypatch.setattr(restart, "boot_time", lambda: datetime.now(UTC) + timedelta(minutes=1))
    h = run(health.report(fresh, agents=tmp_path))
    assert h["grants"]["current"] is False and h["grants"]["at"]
    assert not any("is not allowed" in n for n in h["needs"])


def test_a_mac_still_behind_is_one_claude_item_whatever_the_latest_release():
    def item(latest):
        return health.needs(
            {"logged_in": True, "claude": {"version": "2.1.318", "latest": latest, "behind": 9}}
        )

    assert item("2.1.327") == item("2.1.328") and len(item("2.1.328")) == 1


def test_claude_is_behind_by_releases_and_an_unreadable_registry_gives_no_latest(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text("#!/bin/sh\necho '2.1.318 (Claude Code)'\n")
    fake.chmod(0o755)
    monkeypatch.setattr(health, "CLAUDE", fake)
    assert health.claude("2.1.333") == {"version": "2.1.318", "latest": "2.1.333", "behind": 15}
    assert health.claude("2.1.318")["behind"] == 0
    # A new minor the nightly has not had its run on yet: one behind, not a hand's work.
    assert health.claude("2.2.0")["behind"] == 1 and health.claude("3.0.4")["behind"] == 5
    monkeypatch.setattr(health, "CLAUDE_LATEST", "http://127.0.0.1:9/latest")
    assert health.claude() == {"version": "2.1.318"}
    monkeypatch.setattr(health, "CLAUDE", tmp_path / "absent")
    assert health.claude("2.1.333") is None


def test_everyday_chrome_is_the_one_without_its_own_profile_directory():
    listing = (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --user-data-dir=/x/meet-chrome\n"
        "/Users/someone/Applications/YudameTools.app/Contents/MacOS/YudameTools\n"
    )
    assert health.apps(listing) == {"Yudame Tools": True, "Google Chrome": False}
    assert health.apps(listing + "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n")[
        "Google Chrome"
    ]


def test_chromes_grants_are_its_own_rows_not_valors(tmp_path, monkeypatch):
    system, user = tmp_path / "system.db", tmp_path / "user.db"
    for path, rows_ in (
        (
            system,
            [
                ("kTCCServiceScreenCapture", permissions.BUNDLE_ID, 2),
                ("kTCCServiceSystemPolicyAllFiles", permissions.BUNDLE_ID, 2),
            ],
        ),
        (user, [("kTCCServiceMicrophone", permissions.CHROME, 2)]),
    ):
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE access (service, client, indirect_object_identifier, auth_value)")
            conn.executemany("INSERT INTO access VALUES (?, ?, 'UNUSED', ?)", rows_)
    monkeypatch.setattr(permissions, "DATABASES", (system, user))
    found = health.grants()
    assert found["Google Chrome"] == {"Microphone": True, "Screen & System Audio Recording": None}
    assert found["Valor"]["Screen & System Audio Recording"] is True
    # No per-user database (the Captain, 2026-12-01): a missing row is unknown, not refused.
    monkeypatch.setattr(permissions, "DATABASES", (system, tmp_path / "absent.db"))
    found = health.grants()
    assert (
        found["Google Chrome"]["Microphone"] == health.UNKNOWN and found["Valor"]["Full Disk Access"] is True
    )
    assert health.needs({"logged_in": True, "grants": {"current": True, "grants": found}}) == []
    # The system database will not open: Valor.app lacks Full Disk Access (the Pirate, 2026-12-01).
    monkeypatch.setattr(permissions, "DATABASES", (tmp_path / "absent.db", user))
    assert health.grants()["Valor"]["Full Disk Access"] is False


def test_the_kernel_writes_the_grants_when_they_change_and_once_each_boot(fresh, monkeypatch):
    read = [{"Valor": {"Full Disk Access": True}}]
    clock = health.Grants(lambda: read[0])

    async def go():
        async with await db.connect(fresh) as conn:
            await clock.check(conn)
            await clock.check(conn)  # within the hour: not read again
            clock.checked = None
            await clock.check(conn)  # the same: nothing written
            read[0] = {"Valor": {"Full Disk Access": False}}
            clock.checked = None
            await clock.check(conn)

    run(go())
    assert [r["grants"] for r in typed(run(rows(fresh, health.STREAM)), "health.grants")] == [
        {"Valor": {"Full Disk Access": True}},
        {"Valor": {"Full Disk Access": False}},
    ]


def test_the_switch_is_the_restart_jobs_own_setting(tmp_path):
    assert health.switch(tmp_path) is False
    job = {"Label": health.RESTART_JOB, "EnvironmentVariables": {"VALOR_RESTART": "on"}}
    (tmp_path / f"{health.RESTART_JOB}.plist").write_bytes(plistlib.dumps(job))
    assert health.switch(tmp_path) is True


def test_pending_takes_only_macos_updates_of_the_running_major_release():
    assert restart.pending(LISTING, "26.6.2") == ["macOS Tahoe 26.7.3-25G342"]
    assert restart.pending(LISTING, "27.2.1") == ["macOS 27.2.1-26B131"]
    assert restart.pending("No new software available.\n", "27.2.1") == []


# -- the watch's reports --------------------------------------------------------------------


def watch(dsn, objective, peers, own, targets=()):
    from routines.watch import runner as w

    async def go():
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=datetime.now(UTC), start_project=None)
            return await w.runner(remote=peers, holds=Path("/nonexistent"), targets=targets, own=own)(ctx)

    return run(go())


@pytest.fixture
def heard(monkeypatch):
    from routines.watch import runner as w

    told, session, started = [], ["s"], []

    async def notice(conn, task_id, **kw):
        told.append(kw)

    async def operator(conn):
        started.append(1)  # the real one starts the session when none is open
        return session[0]

    monkeypatch.setattr(w.notices, "request", notice)
    monkeypatch.setattr(w.intake, "operator_session", operator)
    monkeypatch.setattr(w.intake, "operator_chat", lambda: session[0] and ("telegram", "1"))
    return SimpleNamespace(told=told, session=session, started=started)


def test_a_watch_run_with_no_new_need_starts_no_session(fresh, heard):
    objective = run(new_task(fresh))
    needs = ["Google Chrome is not open: at the Mac, open Google Chrome"]

    async def own():
        return {"needs": list(needs)}

    watch(fresh, objective, Peers(), own)
    assert heard.started == [1]  # the first need is reported, through the session
    watch(fresh, objective, Peers(), own)
    needs.clear()
    watch(fresh, objective, Peers(), lambda: _empty())
    watch(fresh, objective, Peers(), lambda: _empty())
    assert heard.started == [1, 1]  # the change to none writes its row; no change asks nothing


async def _empty():
    return {}


def test_a_macs_own_needs_are_reported_once_each_with_no_ssh(fresh, heard):
    objective = run(new_task(fresh))
    peers = Peers()
    needs = ["Google Chrome is not open: at the Mac, open Google Chrome"]

    async def own():
        return {"needs": list(needs)}

    watch(fresh, objective, peers, own)
    watch(fresh, objective, peers, own)
    needs.append("nobody is logged in: at the Mac, log in")
    watch(fresh, objective, peers, own)
    assert peers.commands == []
    assert [t["text"] for t in heard.told] == [
        f"{settings.machine} needs a hand: Google Chrome is not open: at the Mac, open Google Chrome.",
        f"{settings.machine} needs a hand: nobody is logged in: at the Mac, log in.",
    ]


def test_a_mac_no_session_hears_reports_no_needs_and_a_peer_with_only_needs_is_not_held(
    fresh, heard, tmp_path
):
    objective = run(new_task(fresh))
    heard.session[0] = None
    read = []

    async def own():
        read.append(1)
        return {"needs": ["Yudame Tools is not open: at the Mac, open Yudame Tools"]}

    watch(fresh, objective, Peers(), own)
    assert heard.told == [] and typed(run(rows(fresh, objective)), "watch.needs") == []
    assert read == []  # own health is not read where nothing can report it

    heard.session[0] = "s"
    good = {"healthy": True, "probe": None, "services": {}, "free_gb": 80,
            "needs": ["Google Chrome is not open: at the Mac, open Google Chrome"]}  # fmt: skip
    peers = Peers(pirate=good)

    async def nothing():
        return {}

    watch(fresh, objective, peers, nothing, targets=("pirate",))
    assert [t["text"] for t in heard.told] == [
        "pirate needs a hand: Google Chrome is not open: at the Mac, open Google Chrome."
    ]
    assert not any("touch" in c for _, c in peers.commands)


def test_a_switched_on_mac_not_back_from_its_night_is_reported_from_its_first_failed_read():
    from routines.watch import runner as w

    on = {"switch": "on", "night": "Monday"}
    down = datetime(2026, 12, 7, 5, 30).astimezone()  # Monday 05:30 local
    # Two hours, long enough for a macOS install, whatever the night held.
    assert not w._not_back(down + timedelta(minutes=119), down, on)
    assert w._not_back(down + timedelta(minutes=121), down, on)
    # Switched off, another night, or before 05:15 or after 08:00: the day's wait as before.
    assert not w._not_back(down + timedelta(hours=3), down, {**on, "switch": "off"})
    assert not w._not_back(down + timedelta(hours=3), down, {**on, "night": "Tuesday"})
    assert not w._not_back(down + timedelta(hours=3), down - timedelta(minutes=20), on)
    assert not w._not_back(down + timedelta(hours=5), down + timedelta(hours=3), on)


def test_the_watch_keeps_each_targets_restart_state_and_reports_a_mac_not_back_once(
    fresh, heard, monkeypatch
):
    from routines.watch import runner as w

    told, seen = [], []

    async def tell(conn, key, text):
        told.append(key)

    def not_back(now, down, r):
        seen.append(r)
        return True

    monkeypatch.setattr(w, "_tell", tell)
    monkeypatch.setattr(w, "_not_back", not_back)
    objective = run(new_task(fresh))
    # `last`, once a night has ended, is no change of the switch, night or request.
    last = {"outcome": "done", "at": "2026-12-07T22:40:00+00:00", "reason": None}
    state = {"switch": "on", "night": "Monday", "last": last}
    peers = Peers(pirate={"healthy": True, "probe": None, "services": {}, "free_gb": 80, "restart": state})

    async def nothing():
        return {}

    for _ in range(4):
        watch(fresh, objective, peers, nothing, targets=("pirate",))
    assert typed(run(rows(fresh, objective)), "watch.restart") == [
        {"host": "pirate", "switch": "on", "night": "Monday"}
    ]
    peers.states["pirate"] = None
    for _ in range(3):
        watch(fresh, objective, peers, nothing, targets=("pirate",))
    assert {k for k in told if ":not-back:" in k} and len(set(told)) == 1
    assert seen[-1]["switch"] == "on" and seen[-1]["night"] == "Monday"


# -- Chrome at login ------------------------------------------------------------------------


def test_ensure_writes_the_chrome_login_job_once_and_never_rewrites_it(tmp_path, monkeypatch):
    monkeypatch.setattr(permissions, "settings", replace(settings, routines_dir=str(tmp_path / "absent")))
    exe = tmp_path / "Valor.app/Contents/MacOS/valor-run"
    exe.parent.mkdir(parents=True)
    exe.touch()
    up, reloaded = set(), []

    def reload(label, plist, own):
        reloaded.append(label)
        up.add(label)

    assert permissions.ensure("com.valor.kernel", tmp_path, exe, reload, up.__contains__) == {
        "fixed": ["com.valor.chrome: not loaded"]
    }
    job = plistlib.loads((tmp_path / "com.valor.chrome.plist").read_bytes())
    assert job["RunAtLoad"] and job["ProgramArguments"] == [
        "/usr/bin/open",
        "-g",
        "-a",
        "/Applications/Google Chrome.app",
    ]
    (tmp_path / "com.valor.chrome.plist").write_bytes(plistlib.dumps({**job, "Kept": True}))
    assert permissions.ensure("com.valor.kernel", tmp_path, exe, reload, up.__contains__) == {}
    assert plistlib.loads((tmp_path / "com.valor.chrome.plist").read_bytes())["Kept"] and reloaded == [
        "com.valor.chrome"
    ]


def test_a_failed_night_on_a_mac_no_session_hears_reaches_the_watch_through_health(
    fresh, night, monkeypatch, tmp_path
):
    """The notice of a failed night is quiet where no session hears it (the
    Pirate, the Bald, the Captain): its health carries it as a need, which
    the Cowboy's watch reports."""
    restart_once(fresh, Mac(fresh, drain=True), secret=lambda ref: None)
    monkeypatch.setattr(health, "services", lambda agents: {})
    monkeypatch.setattr(health, "logged_in", lambda: True)
    monkeypatch.setattr(health, "apps", dict)
    monkeypatch.setattr(health, "claude", lambda: None)
    monkeypatch.setattr(health, "tailscale", lambda: "Running")
    h = run(health.report(fresh, agents=tmp_path))
    assert h["restart"]["last"]["outcome"] == "failed"
    (need,) = h["needs"]
    assert (
        need.startswith("its weekly restart failed at ")
        and "op://Valor env/Mac login - Valor the Pirate" in need
    )

    # The next night that restarts clears it.
    async def done():
        async with await db.connect(fresh) as conn:
            await restart.end(conn, "r2", "done")

    run(done())
    assert run(health.report(fresh, agents=tmp_path))["needs"] == []


def test_a_download_that_fails_before_any_request_still_ends_the_night_failed(fresh, night):
    restart_once(fresh, Mac(fresh, listing=LISTING, refuse="--download"))
    (ended,) = typed(run(rows(fresh, restart.STREAM)), "restart.ended")
    assert ended["outcome"] == "failed" and ended["request_id"] is None and "downloading" in ended["reason"]
