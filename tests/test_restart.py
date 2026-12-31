"""The weekly restart (docs/plans/e1a05a13-weekly-restart.md): the kernel's
hold, a Mac's turn, the Delta's walk of Tom's accepted slot, the permissions check health gives after a
start, the watch's reports of it, and Chrome's tabs kept before it. Made-up Macs."""

import asyncio
import json
import plistlib
import sqlite3
import tempfile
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
# Thursday 2026-12-03, 14:01 in Bangkok: in the first slot.
NOW = datetime(2026, 12, 3, 7, 1, tzinfo=UTC)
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


def test_a_background_turn_runs_on_until_the_request_is_4_minutes_old_then_is_cancelled(fresh, monkeypatch):
    clock = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0]

    monkeypatch.setattr(serve, "datetime", Clock)

    async def go():
        kernel = serve.Kernel(Stand(), {}, None, fresh)
        kernel.jobs["bg"] = job = asyncio.create_task(asyncio.Event().wait())
        kernel.background.add("bg")
        await request(fresh)
        at = (await opened(fresh))["at"]
        async with await db.connect(fresh) as conn:
            clock[:] = [at + timedelta(minutes=3, seconds=59)]
            await kernel.hold(conn)
            assert not job.cancelled() and not kernel.restarting["drained"]
            clock[:] = [at + timedelta(minutes=4)]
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
    state = restart.state(run(opened(fresh)))
    assert state["request"] == {"at": at.isoformat(timespec="seconds"), "update": True} and state["booted"]


# -- a Mac's turn ----------------------------------------------------------------------------


class Mac:
    """Stand-in shell: what each command answers, and every call with its stdin.
    `refuse` fails every command holding it, as sudo without its line does;
    `fail` fails each command holding one of its words, the setup check aside."""

    def __init__(self, dsn, *, listing="", refuse=None, fail=()):
        self.dsn, self.listing, self.refuse, self.fail = dsn, listing, refuse, fail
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
        if self.refuse and self.refuse in argv:
            return 1, "sudo: a password is required\n"
        if "-l" not in argv and any(w in argv for w in self.fail):
            return 1, "Error: not enough free space\n"
        return 0, ""


# The walk the main Mac's job is given (`VALOR_RESTART_ORDER`), the walker last.
ORDER = ("Valor the Alpha", "Valor the Bravo", "Valor the Charlie", "Valor the Delta")
SETUP = ["/usr/bin/sudo", "-n", "-l", *restart.FDESETUP]


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """The Alpha, no call live, its turn file in `tmp_path`."""
    from routines.weekly_restart import runner

    monkeypatch.setattr(runner, "settings", replace(settings, machine="Valor the Alpha", restart_order=()))
    monkeypatch.setattr(restart, "GO", tmp_path / "restart-go")

    async def no_call(conn):
        return None

    monkeypatch.setattr(runner.call, "in_progress", no_call)
    monkeypatch.setattr(restart, "user", lambda: "alpha")
    return SimpleNamespace(runner=runner)


async def no_tabs():
    return {}


def turn(dsn, shell, *, update=True, until=None, secret=lambda ref: PASSWORD, **kw):
    """The Alpha's routine fired once with its turn given (`update=None`: none given)."""
    from routines.weekly_restart import runner

    if update is not None:
        restart.GO.write_text(json.dumps({"until": (until or NOW + timedelta(minutes=40)).isoformat(),
                                          "update": update}))  # fmt: skip

    async def go():
        objective = await new_task(dsn)
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=NOW)
            return await runner.runner(
                shell=shell,
                secret=secret,
                poll_s=0,
                **{"wait": timedelta(seconds=0.05), "tabs": no_tabs, **kw},
            )(ctx)

    return run(go())


def ends(dsn):
    return typed(run(rows(dsn, restart.STREAM)), "restart.ended")


def test_a_mac_not_given_a_turn_or_given_one_past_its_slot_does_nothing(fresh, mac):
    shell = Mac(fresh)
    assert turn(fresh, shell, update=None).outcome == "nothing_due"
    assert turn(fresh, shell, until=NOW - timedelta(minutes=1)).outcome == "nothing_due"
    assert shell.calls == [] and run(rows(fresh, restart.STREAM)) == [] and not restart.GO.exists()


def test_a_live_call_skips_the_turn_and_one_that_begins_while_work_ends_lifts_the_hold(
    fresh, mac, monkeypatch
):
    live = [{"session_id": "s1"}]

    async def call(conn):
        return live[0]

    monkeypatch.setattr(mac.runner.call, "in_progress", call)
    shell = Mac(fresh)
    assert turn(fresh, shell).summary == "skipped: a call is live"
    assert shell.calls == [] and [e["outcome"] for e in ends(fresh)] == ["skipped"]

    later = [None, {"session_id": "s2"}]

    async def begins(conn):
        return later.pop(0)

    monkeypatch.setattr(mac.runner.call, "in_progress", begins)
    assert turn(fresh, shell, wait=timedelta(seconds=1)).summary.startswith("skipped: a call began")
    assert ends(fresh)[-1]["outcome"] == "skipped" and run(opened(fresh)) is None
    assert not any(a[0] == "/usr/bin/sudo" and a[2] not in ("-l", "--download") for a, _ in shell.calls)


def test_a_mac_whose_setup_is_not_done_is_skipped_with_what_to_do(fresh, mac):
    """sudo asking for a password is the sudoers line missing: a plain skip."""
    shell = Mac(fresh, refuse="authrestart")
    assert turn(fresh, shell).summary.startswith("not set up: sudo asks for a password")
    (ended,) = ends(fresh)
    assert ended["outcome"] == "not set up" and restart.SUDOERS.format(user="alpha") in ended["reason"]
    assert (
        shell.calls == [(SETUP, None)] and typed(run(rows(fresh, restart.STREAM)), "restart.requested") == []
    )
    turn(fresh, Mac(fresh), secret=lambda ref: None)
    assert ends(fresh)[-1] == {"request_id": None, "outcome": "not set up",
                               "reason": "its login password is not in 1Password as "
                               "op://m-valor/li6s55dhyhih4b6ntvumk3cjfe/password"}  # fmt: skip


def test_every_mac_reads_toms_one_login_item_by_id(fresh, mac, monkeypatch):
    """docs/rollout.md, the weekly restart's step 1: one Login item in m-valor,
    read by its id, the same for all four Macs."""
    assert restart.PASSWORD_REF == "op://m-valor/li6s55dhyhih4b6ntvumk3cjfe/password"
    read: list[str] = []
    for name in ("Valor the Alpha", "Valor the Bravo"):
        monkeypatch.setattr(mac.runner, "settings", replace(settings, machine=name, restart_order=()))
        turn(fresh, Mac(fresh), secret=lambda ref: read.append(ref) or None)
    assert read == [restart.PASSWORD_REF] * 2


def test_an_update_of_this_release_is_downloaded_before_the_hold_then_installed_with_the_password_on_stdin(
    fresh, mac
):
    shell = Mac(fresh, listing=LISTING)
    did = turn(fresh, shell)
    assert did.outcome == "finished" and "macOS Tahoe 26.7.3" in did.summary
    label = "macOS Tahoe 26.7.3-25G342"  # 27.2.1 is another major release: Tom's
    download = [a for a, _ in shell.calls if "--download" in a]
    assert download == [["/usr/bin/sudo", "-n", restart.SOFTWAREUPDATE, "--download", label]]
    assert shell.requested_at_download == 0  # downloaded before the request held anything
    argv, stdin = shell.calls[-1]
    assert argv == ["/usr/bin/sudo", "-n", restart.SOFTWAREUPDATE, "--install", label, "--restart",
                    "--user", "alpha", "--stdinpass"]  # fmt: skip
    assert stdin == f"{PASSWORD}\n".encode()


def test_a_turn_with_no_time_for_an_update_reads_none_and_authrestarts_with_the_password_only_on_stdin(
    fresh, mac
):
    shell = Mac(fresh, listing=LISTING)  # nothing drains: it goes on once the wait is up
    assert turn(fresh, shell, update=False, wait=timedelta(seconds=0.05)).summary == "restarting"
    assert not any(restart.SOFTWAREUPDATE in a for a, _ in shell.calls)
    argv, stdin = shell.calls[-1]
    assert argv == ["/usr/bin/sudo", "-n", *restart.FDESETUP]
    assert plistlib.loads(stdin) == {"Username": "alpha", "Password": PASSWORD}
    for a, _ in shell.calls:
        assert PASSWORD not in " ".join(a)
    written = ledger.render(run(rows(fresh, restart.STREAM)))
    assert PASSWORD not in written and "restart.restarting" in written


LABEL = "macOS Tahoe 26.7.3-25G342"
AUTHRESTART = ["/usr/bin/sudo", "-n", *restart.FDESETUP]


def booted_later(dsn):
    """The kernel's first wake after the boot: it ends the open request `done`."""

    async def go():
        async with await db.connect(dsn) as conn:
            return await restart.open_request(conn, booted=datetime.now(UTC) + timedelta(minutes=1))

    return run(go())


def test_an_update_that_does_not_download_still_restarts_with_authrestart_and_health_says_why(
    fresh, mac, monkeypatch, tmp_path
):
    """Tom asked for the restart; the update rides along."""
    shell = Mac(fresh, listing=LISTING, fail=("--download",))
    did = turn(fresh, shell)
    assert did.outcome == "finished" and did.summary == f"restarting without {LABEL}, which did not download"
    assert ends(fresh) == []
    (req,) = typed(run(rows(fresh, restart.STREAM)), "restart.requested")
    assert req["update"] == []  # held and drained as a plain restart
    argv, stdin = shell.calls[-1]
    assert argv == AUTHRESTART and plistlib.loads(stdin) == {"Username": "alpha", "Password": PASSWORD}
    assert not any("--install" in a for a, _ in shell.calls)
    (went,) = typed(run(rows(fresh, restart.STREAM)), "restart.restarting")
    assert went["not_updated"] == {"labels": [LABEL], "step": "download",
                                   "reason": "Error: not enough free space"}  # fmt: skip
    assert PASSWORD not in ledger.render(run(rows(fresh, restart.STREAM)))
    booted_later(fresh)
    (ended,) = ends(fresh)
    assert ended["outcome"] == "done" and ended["not_updated"]["step"] == "download"
    h = report(fresh, monkeypatch, tmp_path)
    assert h["restart"]["last"]["not_updated"]["labels"] == [LABEL]
    assert h["needs"] == [
        (
            f"its weekly restart was done without the macOS update ({LABEL}), it did not download: at the Mac, "
            "System Settings > General > Software Update, install it"
        )
    ]


def test_an_install_that_exits_is_followed_by_authrestart_in_the_same_held_request(
    fresh, mac, monkeypatch, tmp_path
):
    shell = Mac(fresh, listing=LISTING, fail=("--install",))
    did = turn(fresh, shell)
    assert did.summary == f"restarting without {LABEL}, which did not install"
    install, authrestart = shell.calls[-2:]
    assert "--install" in install[0] and install[1] == f"{PASSWORD}\n".encode()
    assert authrestart[0] == AUTHRESTART
    assert plistlib.loads(authrestart[1]) == {"Username": "alpha", "Password": PASSWORD}
    (req,) = typed(run(rows(fresh, restart.STREAM)), "restart.requested")
    assert req["update"] == [LABEL] and run(opened(fresh))["request_id"] == req["request_id"]  # still held
    first, second = typed(run(rows(fresh, restart.STREAM)), "restart.restarting")
    assert "not_updated" not in first and second["not_updated"]["step"] == "install"
    assert second["argv"] == AUTHRESTART and PASSWORD not in ledger.render(run(rows(fresh, restart.STREAM)))
    booted_later(fresh)
    assert report(fresh, monkeypatch, tmp_path)["needs"] == [
        (
            f"its weekly restart was done without the macOS update ({LABEL}), it did not install: at the Mac, "
            "System Settings > General > Software Update, install it"
        )
    ]


def test_an_install_and_then_authrestart_that_both_exit_end_the_turn_failed_and_lift_the_hold(fresh, mac):
    turn(fresh, Mac(fresh, listing=LISTING, fail=("--install", "authrestart")))
    (ended,) = ends(fresh)
    assert ended["outcome"] == "failed" and run(opened(fresh)) is None
    assert ended["reason"] == (
        f"{restart.SOFTWAREUPDATE} --install exited 1: Error: not enough free space; "
        "then /usr/bin/fdesetup authrestart exited 1: Error: not enough free space"
    )
    assert PASSWORD not in ended["reason"]


def test_chromes_tabs_are_kept_after_work_ends_and_before_the_restart_and_one_that_fails_restarts_anyway(
    fresh, mac
):
    """For the chrome routine to check after the boot (core/chrome.py)."""
    shell, kept = Mac(fresh), []

    async def tabs():
        kept.append(len(shell.calls))
        return {"Default": ["https://example.com/"]}

    assert turn(fresh, shell, update=False, tabs=tabs).outcome == "finished"
    assert kept == [1] and shell.calls[1][0][:3] == ["/usr/bin/sudo", "-n", "/usr/bin/fdesetup"]

    async def broken():
        raise RuntimeError("byob did not start")

    assert turn(fresh, Mac(fresh), update=False, tabs=broken).summary == "restarting"


def test_a_plain_restart_that_exits_ends_the_turn_failed_and_lifts_the_hold(fresh, mac):
    turn(fresh, Mac(fresh, fail=("authrestart",)), update=False)
    (ended,) = ends(fresh)
    assert ended["outcome"] == "failed" and ended["reason"].startswith(
        "/usr/bin/fdesetup authrestart exited 1:"
    )
    assert run(opened(fresh)) is None


def test_only_the_requests_own_missed_update_is_carried_to_its_end(fresh, mac, monkeypatch, tmp_path):
    """An older request's `not_updated` never reaches a later clean restart's end."""
    turn(fresh, Mac(fresh, listing=LISTING, fail=("--download",)))
    booted_later(fresh)
    turn(fresh, Mac(fresh, listing=LISTING))
    booted_later(fresh)
    older, newer = ends(fresh)
    assert older["not_updated"] and "not_updated" not in newer
    assert report(fresh, monkeypatch, tmp_path)["needs"] == []


def test_the_sudoers_line_in_the_rollout_doc_is_the_routines_own_argv():
    """A sudoers command with arguments matches only those arguments."""
    line = restart.SUDOERS.format(user="valorengels")
    assert line in (ROOT / "docs/rollout.md").read_text()
    assert " ".join(restart.FDESETUP) in line and restart.restart_argv([], "x")[2:] == list(restart.FDESETUP)


def test_the_routine_fires_every_five_minutes_under_a_new_name_so_updates_replace_the_0515_job():
    from core import routines

    r = routines.load("weekly_restart")
    assert r.runner == "restart" and r.interval == 300 and restart.LABEL == f"{routines.LABEL}.weekly_restart"
    assert "restart" not in routines.names()


# -- the Delta's walk of the slot ------------------------------------------------------------


def slot(answer, start=NOW - timedelta(minutes=1), minutes=45):
    end = start + timedelta(minutes=minutes)
    return [{"id": "ev_1", "status": "confirmed",
             "start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()},
             "attendees": [{"email": "valor@yuda.me", "responseStatus": "accepted"},
                           {"email": "Tom@example.com", "responseStatus": answer}]}]  # fmt: skip


class Macs:
    """Stand-in ssh to the Alpha, the Bravo and the Charlie: each one's
    health (None: unreachable), and every command sent."""

    def __init__(self):
        old = (NOW - timedelta(days=9)).isoformat()
        self.health = {h: {"restart": {"booted": old}, "needs": []} for h in
                       ("valor-the-alpha", "valor-the-bravo", "valor-the-charlie")}  # fmt: skip
        self.sent: list[str] = []
        self.refused: set[str] = set()  # reachable for health, but the turn's ssh fails

    async def __call__(self, host, command):
        if command.endswith(" health"):
            h = self.health[host]
            return (255, "no route") if h is None else (0, json.dumps(h))
        if host in self.refused:
            return 255, "ssh: connect to host: Operation timed out"
        self.sent.append(host)
        return 0, ""

    def back(self, host, at):
        self.health[host] = {"restart": {"booted": at.isoformat()}, "needs": ["Google Chrome is not open"]}

    def ended(self, host, outcome, at):
        self.health[host]["restart"]["last"] = {"outcome": outcome, "at": at.isoformat(), "reason": "r"}


@pytest.fixture
def delta(monkeypatch, tmp_path):
    from routines.weekly_restart import runner

    monkeypatch.setattr(runner, "settings", replace(settings, machine="Valor the Delta", restart_order=ORDER,
                                                    operator_email=("tom@example.com",)))  # fmt: skip
    monkeypatch.setattr(restart, "GO", tmp_path / "restart-go")
    monkeypatch.setattr(restart, "boot_time", lambda: NOW - timedelta(days=9))
    told = []

    async def notice(conn, task_id, **kw):
        told.append(kw["about_key"])

    monkeypatch.setattr(runner.notices, "request", notice)
    return SimpleNamespace(runner=runner, told=told)


def walk(dsn, objective, macs, items, now, shell=None):
    from routines.weekly_restart import runner

    async def calendar(at):
        return items

    async def go():
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=now)
            return await runner.runner(shell=shell or Mac(dsn), secret=lambda ref: PASSWORD, remote=macs,
                                       calendar=calendar, poll_s=0, wait=timedelta(0))(ctx)  # fmt: skip

    return run(go())


@pytest.mark.parametrize("answer", ["needsAction", "declined", "tentative", None])
def test_a_week_tom_has_not_accepted_restarts_nothing(fresh, delta, answer):
    macs = Macs()
    items = slot(answer) if answer else []
    did = walk(fresh, run(new_task(fresh)), macs, items, NOW)
    assert did.outcome == "nothing_due" and macs.sent == []


def test_a_mac_with_no_order_walks_nothing_in_an_accepted_slot(fresh, delta, monkeypatch):
    """`VALOR_RESTART_ORDER` unset (every Mac but the walker): no Mac is given a turn."""
    monkeypatch.setattr(delta.runner, "settings", replace(delta.runner.settings, restart_order=()))
    macs = Macs()
    did = walk(fresh, run(new_task(fresh)), macs, slot("accepted"), NOW)
    assert did.outcome == "nothing_due" and macs.sent == []


def test_a_mac_not_in_the_order_is_never_given_a_turn(fresh, delta, monkeypatch):
    order = ("Valor the Alpha", "Valor the Delta")
    monkeypatch.setattr(delta.runner, "settings", replace(delta.runner.settings, restart_order=order))
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted", minutes=90)
    hosts = fire(fresh, objective, macs, items, 4, set(), Mac(fresh))
    assert hosts == list(order) and "valor-the-bravo" not in macs.sent


def test_an_accepted_week_restarts_one_mac_at_a_time_the_delta_last(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted")
    walk(fresh, objective, macs, items, NOW)
    assert macs.sent == ["valor-the-alpha"]
    macs.health["valor-the-alpha"] = None  # restarting
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=5))
    assert macs.sent == ["valor-the-alpha"]  # the next waits
    macs.back("valor-the-alpha", NOW + timedelta(minutes=6))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=10))
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo"]
    (back,) = typed(run(rows(fresh, objective)), "restart.back")
    assert back["host"] == "Valor the Alpha" and back["needs"] == ["Google Chrome is not open"]
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=11))  # Bravo draining: reachable, not ended
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo"]
    macs.ended("valor-the-bravo", "skipped", NOW + timedelta(minutes=12))  # a call was live there
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=13))
    assert macs.sent[-1] == "valor-the-charlie"
    macs.back("valor-the-charlie", NOW + timedelta(minutes=20))
    shell = Mac(fresh)
    did = walk(fresh, objective, macs, items, NOW + timedelta(minutes=24), shell)
    assert did.summary == "restarting" and shell.calls[-1][0] == ["/usr/bin/sudo", "-n", *restart.FDESETUP]
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo", "valor-the-charlie"]
    sent = typed(run(rows(fresh, objective)), "restart.sent")
    # 44 min left at the Alpha's turn: it may install; 20 at the Delta's: it may not, and still goes.
    assert sent[0]["update"] and sent[-1]["host"] == "Valor the Delta" and not sent[-1]["update"]


def test_a_mac_not_back_is_reported_once_and_the_next_goes_on(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted", minutes=90)
    walk(fresh, objective, macs, items, NOW)
    macs.health["valor-the-alpha"] = None
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=49))  # it may be installing an update
    assert macs.sent == ["valor-the-alpha"] and delta.told == []
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=51))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=52))
    assert delta.told == ["not-back:ev_1:Valor the Alpha"] and macs.sent == [
        "valor-the-alpha",
        "valor-the-bravo",
    ]


def test_a_mac_not_set_up_lets_the_next_go_and_is_tried_again_once_every_mac_had_a_turn(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted")
    walk(fresh, objective, macs, items, NOW)
    macs.ended("valor-the-alpha", "not set up", NOW + timedelta(minutes=1))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=2))
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo"]
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=8))  # Bravo still on its turn
    assert macs.sent[-1] == "valor-the-bravo"
    macs.back("valor-the-bravo", NOW + timedelta(minutes=9))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=10))  # the Charlie, never tried, first
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo", "valor-the-charlie"]
    macs.back("valor-the-charlie", NOW + timedelta(minutes=11))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=12), Mac(fresh, refuse="authrestart"))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=13))  # the Delta had its turn: the retry
    assert macs.sent == ["valor-the-alpha", "valor-the-bravo", "valor-the-charlie", "valor-the-alpha"]
    hosts = [s["host"] for s in typed(run(rows(fresh, objective)), "restart.sent")]
    assert hosts[3:] == ["Valor the Delta", "Valor the Alpha"]


def fire(fresh, objective, macs, items, firings, not_set_up, delta_shell):
    """The slot at the routine's real cadence (a firing every 5 min 10 s): each Mac in
    `not_set_up` ends its turn so 10 s after it; the Charlie, set up, is back 8 min after
    its turn. The hosts given a turn, in order."""
    start = datetime.fromisoformat(items[0]["start"]["dateTime"])
    for k in range(firings):
        at = start + timedelta(seconds=23 + 310 * k)
        before = len(macs.sent)
        walk(fresh, objective, macs, items, at, delta_shell)
        for host in macs.sent[before:]:
            if host in not_set_up:
                macs.ended(host, "not set up", at + timedelta(seconds=10))
            else:
                macs.back(host, at + timedelta(minutes=8))
    return [s["host"] for s in typed(run(rows(fresh, objective)), "restart.sent")]


def test_the_2026_12_03_slot_replayed_with_two_macs_not_set_up_first_gives_all_four_a_turn(fresh, delta):
    """On 2026-12-03 the Alpha, not set up, took every firing for 73 min and neither the
    Bravo nor the Charlie was given a turn."""
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted", minutes=90)
    hosts = fire(fresh, objective, macs, items, 5, {"valor-the-alpha", "valor-the-bravo"}, Mac(fresh))
    assert hosts == ["Valor the Alpha", "Valor the Bravo", "Valor the Charlie", "Valor the Delta"]


def test_with_every_mac_not_set_up_each_has_its_nth_turn_before_any_has_another(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted", minutes=90)
    every = {"valor-the-alpha", "valor-the-bravo", "valor-the-charlie"}
    hosts = fire(fresh, objective, macs, items, 10, every, Mac(fresh, refuse="authrestart"))
    assert hosts[:8] == [*ORDER, *ORDER]


def test_a_mac_not_set_up_is_tried_again_5_minutes_after_its_turn_on_the_deltas_clock(
    fresh, delta, monkeypatch
):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted")
    monkeypatch.setattr(restart, "boot_time", lambda: NOW)  # the Delta is back
    for host in ("valor-the-bravo", "valor-the-charlie"):
        macs.back(host, NOW - timedelta(seconds=30))
    walk(fresh, objective, macs, items, NOW)
    macs.ended("valor-the-alpha", "not set up", NOW + timedelta(seconds=10))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=4, seconds=59))
    assert macs.sent == ["valor-the-alpha"]
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=5))
    assert macs.sent == ["valor-the-alpha", "valor-the-alpha"]


def test_a_mac_the_slot_has_no_time_for_waits_for_the_next_accepted_week(fresh, delta):
    objective, macs = run(new_task(fresh)), Macs()
    items = slot("accepted", start=NOW - timedelta(minutes=39))  # 6 minutes left: none fits
    did = walk(fresh, objective, macs, items, NOW)
    assert macs.sent == [] and did.summary.endswith(
        "Valor the Alpha, Valor the Bravo, Valor the Charlie, Valor the Delta wait for the next accepted week"
    )


def test_with_10_minutes_left_an_earlier_mac_due_waits_and_the_delta_still_goes(fresh, delta):
    objective, macs = run(new_task(fresh)), Macs()
    macs.back("valor-the-alpha", NOW - timedelta(minutes=20))
    items = slot("accepted", start=NOW - timedelta(minutes=35))  # 10 minutes left: the Bravo is due
    shell = Mac(fresh)
    assert walk(fresh, objective, macs, items, NOW, shell).summary == "restarting"
    assert macs.sent == [] and shell.calls[-1][0] == ["/usr/bin/sudo", "-n", *restart.FDESETUP]
    assert [s["host"] for s in typed(run(rows(fresh, objective)), "restart.sent")] == ["Valor the Delta"]


def test_a_mac_offline_at_its_turn_is_reported_once_as_unreachable_and_the_next_goes_on(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted")
    macs.health["valor-the-alpha"] = None
    walk(fresh, objective, macs, items, NOW)
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=1))
    assert macs.sent == ["valor-the-bravo"] and delta.told == ["unreachable:ev_1:Valor the Alpha"]
    assert not any(s["host"] == "Valor the Alpha" for s in typed(run(rows(fresh, objective)), "restart.sent"))


def test_a_turn_command_that_fails_on_a_reachable_mac_is_reported_once_and_the_bravo_goes(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted", minutes=90)
    macs.refused.add("valor-the-alpha")  # its health reads; its turn command fails
    did = walk(fresh, objective, macs, items, NOW)
    assert "Valor the Alpha could not be given its turn" in did.summary and macs.sent == ["valor-the-bravo"]
    assert delta.told == ["unreachable:ev_1:Valor the Alpha"]
    (gone,) = typed(run(rows(fresh, objective)), "restart.unreachable")
    assert "Operation timed out" in gone["error"]
    macs.back("valor-the-bravo", NOW + timedelta(minutes=4))
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=5))
    assert (
        macs.sent == ["valor-the-bravo", "valor-the-charlie"] and len(delta.told) == 1
    )  # the Alpha is not retried
    assert not any(s["host"] == "Valor the Alpha" for s in typed(run(rows(fresh, objective)), "restart.sent"))


def test_a_turn_given_near_the_end_and_never_back_is_still_reported_after_the_slot(fresh, delta):
    objective, macs = run(new_task(fresh)), Macs()
    for h in ("valor-the-alpha", "valor-the-bravo"):
        macs.back(h, NOW - timedelta(minutes=10))
    items = slot("accepted", start=NOW - timedelta(minutes=29))  # 16 minutes left
    walk(fresh, objective, macs, items, NOW)
    assert macs.sent == ["valor-the-charlie"]
    macs.health["valor-the-charlie"] = None
    for m in (5, 15, 19):
        walk(fresh, objective, macs, items, NOW + timedelta(minutes=m))
    assert delta.told == []
    did = walk(fresh, objective, macs, items, NOW + timedelta(minutes=21))  # 5 minutes past the end
    assert delta.told == ["not-back:ev_1:Valor the Charlie"] and did.summary.endswith("the slot has ended")
    assert macs.sent == ["valor-the-charlie"]  # no turn past the end, the Delta's included


def test_a_reachable_mac_that_neither_restarts_nor_ends_its_turn_is_reported_and_the_next_goes(fresh, delta):
    objective, macs, items = run(new_task(fresh)), Macs(), slot("accepted")
    walk(fresh, objective, macs, items, NOW)  # the Alpha given its turn, may update: 50 min
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=30))
    assert macs.sent == ["valor-the-alpha"] and delta.told == []
    restart_sent = typed(run(rows(fresh, objective)), "restart.sent")
    assert restart_sent[0]["update"]
    objective, macs = run(new_task(fresh)), Macs()
    items = slot("accepted", start=NOW - timedelta(minutes=6))  # 39 left: no update, so 20 min
    walk(fresh, objective, macs, items, NOW)
    walk(fresh, objective, macs, items, NOW + timedelta(minutes=21))
    assert delta.told == ["not-back:ev_1:Valor the Alpha"] and macs.sent == [
        "valor-the-alpha",
        "valor-the-bravo",
    ]


@pytest.mark.parametrize("kickstart", [0, 1])
def test_the_turn_command_writes_the_slot_end_and_a_failed_kickstart_leaves_no_turn_file(tmp_path, kickstart):
    import subprocess

    from routines.weekly_restart import runner

    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "launchctl").write_text(f'#!/bin/sh\necho "$@" > "$HOME/kicked"\nexit {kickstart}\n')
    (bin_ / "launchctl").chmod(0o755)
    env = {"HOME": str(tmp_path), "PATH": f"{bin_}:/usr/bin:/bin"}
    done = subprocess.run(["/bin/sh", "-c", runner._go(NOW, True)], env=env, check=False)
    go = tmp_path / ".config/valor/restart-go"
    assert (tmp_path / "kicked").read_text().strip().endswith(f"/{restart.LABEL}")
    if kickstart:
        assert done.returncode != 0 and not go.exists()
    else:
        assert done.returncode == 0 and json.loads(go.read_text()) == {
            "until": NOW.isoformat(),
            "update": True,
        }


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
    assert set(h["restart"]) == {"booted"}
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
    # No per-user database (the Charlie, 2026-12-01): a missing row is unknown, not refused.
    monkeypatch.setattr(permissions, "DATABASES", (system, tmp_path / "absent.db"))
    found = health.grants()
    assert (
        found["Google Chrome"]["Microphone"] == health.UNKNOWN and found["Valor"]["Full Disk Access"] is True
    )
    assert health.needs({"logged_in": True, "grants": {"current": True, "grants": found}}) == []
    # The system database will not open: Valor.app lacks Full Disk Access (the Alpha, 2026-12-01).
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


def test_pending_takes_only_macos_updates_of_the_running_major_release():
    assert restart.pending(LISTING, "26.6.2") == ["macOS Tahoe 26.7.3-25G342"]
    assert restart.pending(LISTING, "27.2.1") == ["macOS 27.2.1-26B131"]
    assert restart.pending("No new software available.\n", "27.2.1") == []


# -- the watch's needs go on the "At Valor's Macs" Sheet ----------------------------------------


def watch(dsn, objective, peers, own, targets=(), sheet=None, laptop=None, asks=None):
    def word(ctx):
        async def say(text, system=None):
            return f"worded: {text}"

        say.run_id = "words-run"
        return say

    from routines.watch import runner as w

    async def nowhere(macs):
        return {}

    async def go():
        async with await db.connect(dsn) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=datetime.now(UTC), start_project=None)
            return await w.runner(remote=peers, holds=Path("/nonexistent"), targets=targets, own=own,
                                  sheet=sheet, laptop=laptop or nowhere, word=word,
                                  asks=asks or Path(tempfile.mkdtemp()))(ctx)  # fmt: skip

    return run(go())


@pytest.fixture
def heard(monkeypatch):
    """A Mac with an operator chat (the main Mac); each reconcile's needs."""
    from routines.watch import runner as w

    told, chat, sheet = [], [("telegram", "1")], []

    async def notice(conn, task_id, **kw):
        told.append(kw)

    async def reconcile(needs, today):
        sheet.append({k: list(v) for k, v in needs.items()})

    monkeypatch.setattr(w.notices, "request", notice)
    monkeypatch.setattr(w.intake, "operator_chat", lambda: chat[0])
    # This Mac's own disk is read for real; under `DISK_LOW_GB` its report
    # joined what these tests hear (the Delta at 13 GB, 2026-12-03).
    monkeypatch.setattr(w.shutil, "disk_usage", lambda _: SimpleNamespace(free=80e9))
    return SimpleNamespace(told=told, chat=chat, sheet=sheet, reconcile=reconcile)


def test_a_macs_own_needs_go_on_the_sheet_every_run_never_to_chat_even_watching_no_other(fresh, heard):
    objective = run(new_task(fresh))
    peers = Peers()
    needs = ["Google Chrome is not open: at the Mac, open Google Chrome"]

    async def own():
        return {"needs": list(needs)}

    assert watch(fresh, objective, peers, own, sheet=heard.reconcile).outcome == "nothing_due"
    watch(fresh, objective, peers, own, sheet=heard.reconcile)
    needs.append("nobody is logged in: at the Mac, log in")
    watch(fresh, objective, peers, own, sheet=heard.reconcile)
    assert peers.commands == [] and heard.told == []
    assert heard.sheet == [
        {settings.machine: ["Google Chrome is not open: at the Mac, open Google Chrome"]},
        {settings.machine: ["Google Chrome is not open: at the Mac, open Google Chrome"]},
        {settings.machine: needs},
    ]
    # Its list is recorded when it changes, not at every run.
    assert [r["items"] for r in typed(run(rows(fresh, objective)), "watch.needs")] == [
        ["Google Chrome is not open: at the Mac, open Google Chrome"],
        sorted(needs),
    ]


def test_one_reconcile_a_run_with_every_mac_read_and_an_unreachable_mac_left_out(fresh, heard):
    objective = run(new_task(fresh))
    good = {"healthy": True, "probe": None, "services": {}, "free_gb": 80,
            "needs": ["Google Chrome is not open: at the Mac, open Google Chrome"]}  # fmt: skip
    peers = Peers(alpha=good, bravo=None, charlie={**good, "needs": [], "machine": "Valor the Charlie"})

    async def nothing():
        return {}

    watch(fresh, objective, peers, nothing, targets=("alpha", "bravo", "charlie"), sheet=heard.reconcile)
    # Bravo, not read, is not passed at all (not as an empty list), so its open rows stand.
    assert heard.sheet == [{settings.machine: [], "alpha": good["needs"], "Valor the Charlie": []}]
    assert heard.told == [] and not any("touch" in c for _, c in peers.commands)


def test_a_mac_with_no_operator_chat_puts_nothing_on_the_sheet_and_reads_no_own_health(fresh, heard):
    objective = run(new_task(fresh))
    heard.chat[0] = None
    read = []

    async def own():
        read.append(1)
        return {"needs": ["Yudame Tools is not open: at the Mac, open Yudame Tools"]}

    good = {"healthy": True, "probe": None, "services": {}, "free_gb": 80, "needs": ["x: y"]}
    watch(fresh, objective, Peers(alpha=good), own, targets=("alpha",), sheet=heard.reconcile)
    assert heard.sheet == [] and read == [] and typed(run(rows(fresh, objective)), "watch.needs") == []


def test_a_sheet_that_cannot_be_written_fails_the_run_after_the_watchs_own_work(fresh, heard, tmp_path):
    from core.gws import Failed
    from routines.watch import runner as w

    objective = run(new_task(fresh))
    broken = {"healthy": False, "probe": "frozen", "services": {}, "free_gb": 80, "needs": ["x: y"]}
    peers = Peers(alpha=broken)

    async def refused(needs, today):
        raise Failed("gws sheets spreadsheets values get: invalid_grant")

    async def go():
        async with await db.connect(fresh) as conn:
            ctx = SimpleNamespace(conn=conn, objective=objective, now=datetime.now(UTC), start_project=None)
            return await w.runner(remote=peers, holds=tmp_path, targets=("alpha",), own=_empty,
                                  sheet=refused, asks=tmp_path / "asks")(ctx)  # fmt: skip

    with pytest.raises(Failed):
        run(go())
    # The hold was written first; no needs row, so the next run tries again.
    assert (tmp_path / "hold-alpha").exists()
    types = [r["type"] for r in run(rows(fresh, objective))]
    assert "watch.held" in types and "watch.needs" not in types


def test_pages_are_written_last_so_one_that_fails_holds_up_no_desk(fresh, heard, tmp_path, monkeypatch):
    """docs/memory.md, People: the watch writes changed pages on the run that
    words desk rows, after every desk, so an error in a page leaves the desks
    written; the calls' run is still closed."""
    from core import memory
    from routines.watch import runner as w

    objective = run(new_task(fresh))
    done = []

    async def keep(conn):
        done.append("keep")

    async def pass_on(conn):
        done.append("pass_on")

    async def broken(conn, spec, word):
        done.append("pages")
        raise RuntimeError("the page store is full")

    monkeypatch.setattr(w.desk, "keep", keep)
    monkeypatch.setattr(w.desk, "pass_on", pass_on)
    monkeypatch.setattr(memory, "write_pages", broken)
    one = w.workspace.Spec.from_dict({"name": "p", "repo": "https://example.test/p.git", "kind": "plain",
                                      "suite": "true"})  # fmt: skip
    here = w.workspace.Spec.here
    monkeypatch.setattr(w.workspace.Spec, "here", classmethod(lambda cls: [*here(), one]))
    with pytest.raises(RuntimeError, match="page store"):
        watch(fresh, objective, Peers(), _empty, sheet=heard.reconcile, asks=tmp_path / "asks")
    assert done == ["keep", "pass_on", "pages"]
    assert (tmp_path / "asks" / f"{settings.machine}.json").exists()


def test_every_mac_saves_its_asks_and_only_the_main_mac_puts_every_macs_on_the_laptop_tab_last(
    fresh, heard, tmp_path, monkeypatch
):
    """Tom, 2026-12-18: what waits on him, from every project on every Mac, in one place."""
    from routines.watch import runner as w

    objective = run(new_task(fresh))
    mine = [["Decide: the logo", "", "yes", "", "a", "2026-12-18 10:00", "", f"{settings.machine}:q:t:q"]]
    other = [["Reply: the invoice", "", "", "", "b", "2026-12-17 10:00", "", "Valor the Bravo:post:c:1"]]

    given = []

    order, tabs, delivered = [], [], []

    async def deliver(conn, decided, macs, mine):
        order.append("deliver")
        delivered.append((decided, macs, mine))
        return []

    async def asks(conn, word, words, used):
        order.append("asks")
        given.append((await word("text"), words))
        used["d1"] = {"ask": True, "needed": "Decide the logo", "recommendation": "yes", "command": ""}
        return mine

    monkeypatch.setattr(w.desk, "asks", asks)
    monkeypatch.setattr(w.desk, "deliver", deliver)
    (tmp_path / "Valor the Bravo.json").write_text(json.dumps(other))
    decided = {"Valor the Bravo:post:c:1": {"needed": "Reply: the invoice", "decision": "pay it"}}

    async def sheet(needs, today):
        order.append("macs")

    async def laptop(macs):
        order.append("laptop")
        tabs.append(macs)
        return decided

    ran = watch(fresh, objective, Peers(), _empty, sheet=sheet, laptop=laptop, asks=tmp_path)
    assert ran.run == "words-run"  # the wording calls' run: its spend is the run's
    # Tom's decisions are delivered before this run's asks are read, so the asks they answer are gone.
    assert order == ["macs", "deliver", "asks", "laptop"]
    assert tabs == [{"Valor the Bravo": other, settings.machine: mine}]
    assert delivered[0] == ({}, {"Valor the Bravo"}, True)
    # The main Mac saves the answers the tab holds, for every Mac to deliver its own on its next run.
    assert json.loads((tmp_path / "desk" / "decisions.json").read_text()) == decided
    # A Mac with no operator chat saves its own and puts nothing on the tab.
    heard.chat[0] = None
    mine = [*mine, mine[0][:-1] + [f"{settings.machine}:q:t2:q"]]
    watch(fresh, objective, Peers(), _empty, sheet=sheet, laptop=laptop, asks=tmp_path)
    assert delivered[1] == (decided, {"Valor the Bravo", settings.machine}, False)
    saved = json.loads((tmp_path / f"{settings.machine}.json").read_text())
    assert len(tabs) == 1 and saved["rows"] == mine and list(saved["words"]) == ["d1"]
    # Each run's wording is the run's own call, given what earlier runs worded.
    assert given[0] == ("worded: text", {}) and given[1] == ("worded: text", saved["words"])


def test_a_laptop_tab_that_cannot_be_written_holds_up_nothing_before_it(fresh, heard, tmp_path):
    from core.gws import Failed

    objective = run(new_task(fresh))
    done = []

    async def sheet(needs, today):
        done.append(needs)

    async def refused(macs):
        raise Failed("gws sheets spreadsheets values get: Unable to parse range")

    with pytest.raises(Failed):
        watch(fresh, objective, Peers(), _empty, sheet=sheet, laptop=refused, asks=tmp_path)
    assert done == [{settings.machine: []}]


async def _empty():
    return {}


def report(dsn, monkeypatch, tmp_path):
    monkeypatch.setattr(health, "services", lambda agents: {})
    monkeypatch.setattr(health, "logged_in", lambda: True)
    monkeypatch.setattr(health, "apps", dict)
    monkeypatch.setattr(health, "claude", lambda: None)
    monkeypatch.setattr(health, "tailscale", lambda: "Running")
    return run(health.report(dsn, agents=tmp_path))


def test_a_failed_turn_is_a_need_in_health_until_a_later_one_ends_otherwise_and_not_set_up_is_none(
    fresh, mac, monkeypatch, tmp_path
):
    """A Mac's own notice no session hears (the Alpha, the Bravo, the Charlie):
    its health carries a failed turn as a need, which the Delta's watch puts on
    the Sheet, each a why and a step (`desk.split`). A turn `not set up` is shown
    and needs no one: the restart is optional (Tom, 2026-12-18)."""
    from core import desk

    turn(fresh, Mac(fresh), secret=lambda ref: None)  # the runner's own text
    h = report(fresh, monkeypatch, tmp_path)
    assert h["restart"]["last"]["outcome"] == "not set up" and h["restart"]["booted"]
    assert h["needs"] == []

    async def ended(outcome, reason="exit 1: fdesetup: nope"):
        async with await db.connect(fresh) as conn:
            await restart.end(conn, "r2", outcome, reason=reason)

    run(ended("failed"))
    assert desk.split(report(fresh, monkeypatch, tmp_path)["needs"][0]) == (
        "its weekly restart failed (exit 1, fdesetup, nope)",
        "restart it from the Apple menu, typing its password if it asks",
    )
    # Restarted by hand since: no one is needed.
    booted = restart.boot_time
    monkeypatch.setattr(restart, "boot_time", lambda: datetime.now(UTC) + timedelta(minutes=1))
    assert report(fresh, monkeypatch, tmp_path)["needs"] == []
    monkeypatch.setattr(restart, "boot_time", booted)
    run(ended("done"))
    assert report(fresh, monkeypatch, tmp_path)["needs"] == []


def test_sudo_without_the_restarts_line_is_shown_and_needs_no_one(fresh, mac, monkeypatch, tmp_path):
    """The restart is optional (Tom, 2026-12-18): its missing sudoers line is no need."""
    turn(fresh, Mac(fresh, refuse="-inputplist"))  # the runner's own `not set up` for sudo
    assert ends(fresh)[-1]["reason"].startswith("sudo asks for a password")
    for read in (False, True, None):
        monkeypatch.setattr(health, "sudo", lambda read=read: read)
        h = report(fresh, monkeypatch, tmp_path)
        assert h["sudo"] is read and h["needs"] == []


def test_every_kind_of_need_splits_into_a_why_with_no_colon_and_a_step(monkeypatch):
    from core import desk

    h = {
        "logged_in": False,
        "tailscale": "NeedsLogin",
        "apps": {"Google Chrome": False},
        "grants": {"current": True, "grants": {"Valor": {"Full Disk Access": False}}},
        "sudo": False,
        "claude": {"version": "2.1.318", "behind": 9},
        "restart": {"booted": "2026-12-01T00:00:00+00:00",
                    "last": {"outcome": "failed", "at": "2026-12-10T07:00:00+00:00", "reason": "a: b"}},
    }  # fmt: skip
    found = health.needs(h)
    h["restart"]["last"] = {"outcome": "done", "at": "2026-12-10T07:00:00+00:00",
                            "not_updated": {"labels": ["macOS 27.2.1"], "step": "install"}}  # fmt: skip
    found += health.needs(h)[-2:-1]
    assert len(found) == 7
    for need in found:
        why, step = desk.split(need)
        assert why and step and ": " not in why and not step.startswith("at the Mac")
    assert desk.split(found[3]) == (
        "Valor is not allowed Full Disk Access",
        "System Settings > Privacy & Security > Full Disk Access, turn on Valor",
    )


def test_the_restart_job_carries_the_order_and_settings_reads_it_walker_last(monkeypatch):
    """docs/rollout.md: the main Mac's `weekly_restart` job is printed with
    `VALOR_RESTART_ORDER`; blanks and spaces around a name are dropped."""
    import plistlib

    from core import routines
    from core.settings import Settings

    monkeypatch.setenv("VALOR_RESTART_ORDER", " Valor the Alpha, ,Valor the Delta ")
    assert Settings().restart_order == ("Valor the Alpha", "Valor the Delta")
    job = plistlib.loads(routines.plist(routines.load("weekly_restart")))
    assert job["EnvironmentVariables"]["VALOR_RESTART_ORDER"] == " Valor the Alpha, ,Valor the Delta "
    monkeypatch.setenv("VALOR_RESTART_ORDER", "")
    assert Settings().restart_order == ()
