"""This Mac's database and services: whether they work, and the restart a
broken database needs (docs/plans/a4601299-db-self-recovery.md).

`probe` opens a new connection and runs an anonymous plpgsql block. On
2026-11-13 the nightly upgrade deleted the running server's keg: every new
backend failed to load plpgsql while old backends and `pg_isready` went on
answering, so only a new connection that loads plpgsql sees it. It then
reads one row of `events` within `PROBE_READ_S`: on 2026-12-10 a migrate
queued behind the nightly backup froze every read of the ledger while the
plpgsql block went on passing, and a ledger that does not answer
(`Frozen`) is a broken database no restart cures.

`curable` says whether a restart of the server cures a failure: a library
that will not load (SQLSTATE 58P01, or XX000 "could not load library"), or
a refused or lost connection. "The database system is starting up" (57P03)
is waited out, never restarted, and a server that answers a new connection
with any other refusal (a database that does not exist, a password it will
not take) is working: a restart cures none of them.

`restart_postgres` stops the cluster in `settings.pg_data_dir` with a fast
stop (a smart stop waits forever on the kernel's and the bridges'
sessions), an immediate one when that fails, then starts its launchd job
again (`launchctl kickstart`, or bootstrap when it is not loaded): launchd,
not `brew services`, which waits on Homebrew's lock. The job runs the
keg's `opt/` path, so a restart starts the upgraded server. Restarts are
spaced: none within `SPACING_S` of the last, by a stamp beside the data
directory, taken under an exclusive `flock`. The stamp holds while the
server is down and is shared by every restarter on the Mac: the kernel
(`Mend`), and `python -m core health --fix`, which a peer's `watch` runs
over ssh.

`Mend` is the kernel's clock: a curable probe failure that has lasted
`DOWN_S` restarts the server.

`tailscale` is this Mac's Tailscale.app: None when it is not installed,
`not running`, or the app's own `BackendState` (`unreadable` when its CLI
does not answer). Its binary is its CLI only with `TERM` set; without one,
as under launchd, it tries to start a second app and fails, so its calls get
`TERM`. Tailscale is Valor's only route to the other Macs; on
2026-10-28 a Mac fell off the tailnet and nobody was at it.
`reopen_tailscale` opens the app, or runs its `up` when it is `Stopped`;
it leaves `NeedsLogin` and `NeedsMachineAuth` to a person. Each action is
spaced `SPACING_S` by its own stamp in `settings.log_dir`, so an app that
reopens `Stopped` is brought up at the next check, not ten minutes later.
`Tailnet` is the kernel's clock for it, as `Mend` is for the database: a
down state that has lasted `DOWN_S` (Tailscale's own self-update relaunch
passes inside it) is acted on, checked at most every `TAILNET_EVERY_S`.

What needs a person (`needs`, docs/plans/e1a05a13-weekly-restart.md, the
permissions check Tom asked for after a restart): whether this user is
logged in, Yudame Tools and everyday Chrome are open (`apps`), Tailscale
waits for a sign-in, Valor.app's and Chrome's privacy grants hold
(`grants`), and Claude Code is more than `CLAUDE_BEHIND` releases behind
(`claude`), and sudo lets the weekly restart run without a password
(`sudo`, the sudoers line `restart.SUDOERS`). Each is `<why>: <step>`, the
"At the office" Sheet's two columns (`core/office.py`). ssh cannot read the privacy databases, so the kernel reads the
grants (`Grants`) and `report` shows its latest row with its time, current
only when written since this boot. Only a grant refused (a row that says
no, or Valor.app's Full Disk Access when the system database will not open)
needs someone: a grant with no row may be held under the app that launched
it (a call's Chrome is started by the kernel, through Valor.app), so it is
shown and not reported. macOS's periodic "keep recording the
screen?" approval is not in those databases, so a grant that reads allowed
can still wait on it. None of it is part of `healthy`: it holds no upgrade
and `--fix` does nothing about it. `report` also gives this Mac's boot time,
open restart request and latest ended try (`core/restart.py`).

`services` lists this Mac's launchd services (a loaded `com.valor.*` job
whose plist keeps it alive) with each one's pid, None when it is not
running; `report` is `python -m core health`'s JSON: the probe, the
services, free disk, an update failing now (`failing_update`), a
merge holding new jobs (`holding`; over `HOLD_STUCK_S` it is not healthy),
and the branches `python -m core realign` kept local commits on (`kept`), from
which the peer's `watch` starts a repair and a task to land or drop each.
"""

import asyncio
import contextlib
import fcntl
import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from core import binaries, db, ledger, permissions, restart
from core.settings import settings

SPACING_S = 600.0
PROBE_READ_S = 20
# A hold longer than this is stuck: in 30 days to 2026-12-10 the longest
# healthy one took 1 h 55 m (the Captain), the median seconds to a minute.
HOLD_STUCK_S = 6 * 3600.0
# `python -m core health` prints what it has and exits past this (`main`):
# on 2026-12-10 it hung on a frozen ledger, the peer's ssh gave up, and the
# Mac was filed unreachable rather than broken.
HEALTH_LIMIT_S = 120.0
DOWN_S = 60.0
STOP_TIMEOUT_S = 60
START_TIMEOUT_S = 120
PROBE = "DO $$BEGIN END$$"
AGENTS = Path.home() / "Library/LaunchAgents"
TAILSCALE_APP = Path("/Applications/Tailscale.app")
TAILSCALE_STATUS_TIMEOUT_S = 10
TAILNET_EVERY_S = 30.0
NEEDS_PERSON = ("NeedsLogin", "NeedsMachineAuth")
PGREP = "/usr/bin/pgrep"
OPEN = "/usr/bin/open"
PS = "/bin/ps"
GRANTS_EVERY_S = 3600.0
STREAM = "health"
CLAUDE = Path.home() / ".local/bin/claude"
CLAUDE_LATEST = "https://registry.npmjs.org/@anthropic-ai/claude-code/latest"
# More releases behind than this is a hand's work: the nightly update did not update it.
CLAUDE_BEHIND = 3
UNKNOWN = "unknown"
# The apps a working Mac has open, each by its process's path (`apps`).
APPS = {
    "Yudame Tools": "YudameTools.app/Contents/MacOS/YudameTools",
    "Google Chrome": f"{permissions.CHROME_APP}/Contents/MacOS/Google Chrome",
}
GRANT_APPS = {"Valor": (permissions.BUNDLE_ID, permissions.GRANTS),
              "Google Chrome": (permissions.CHROME, permissions.CHROME_GRANTS)}  # fmt: skip


def _cli_env() -> dict[str, str]:
    """The environment with the `TERM` Tailscale's CLI needs (module docstring)."""
    return {**os.environ, "TERM": os.environ.get("TERM") or "dumb"}


class Frozen(Exception):
    """The ledger did not answer a read in `PROBE_READ_S`."""


async def _bounded(conn) -> None:
    await conn.execute(f"SET statement_timeout = '{PROBE_READ_S:g}s'")


async def probe(dsn: str | None = None) -> Exception | None:
    """None when a new connection loads plpgsql and reads the ledger within
    `PROBE_READ_S`, else the failure (`Frozen` for the read)."""
    try:
        async with await db.connect(dsn) as conn:
            await conn.execute(PROBE)
            await _bounded(conn)
            await conn.execute("SELECT 1 FROM events LIMIT 1")
    except psycopg.errors.QueryCanceled:
        return Frozen(f"the ledger did not answer in {PROBE_READ_S:g} s")
    except psycopg.Error as exc:
        return exc
    return None


def curable(exc: BaseException) -> bool:
    """Whether restarting the server cures `exc` (module docstring)."""
    if not isinstance(exc, psycopg.Error):
        return False
    text = str(exc)
    if exc.sqlstate == "57P03" or "starting up" in text:
        return False
    if exc.sqlstate in ("58P01", "XX000"):
        return "could not load library" in text
    if exc.sqlstate is None and isinstance(exc, psycopg.OperationalError):
        return "FATAL:" not in text  # refused, or lost: no server answered
    return exc.sqlstate in ("57P01", "57P02")  # the server ended the session


def _stamp(data_dir: str) -> Path:
    d = Path(data_dir)
    return d.with_name(f"{d.name}.valor-restart")


@contextlib.contextmanager
def _spaced(stamp: Path):
    """Under an exclusive `flock` on `stamp`: True, and the stamp written,
    when nothing was done within `SPACING_S`; else False."""
    with open(stamp, "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        if time.time() - stamp.stat().st_mtime < SPACING_S and stamp.stat().st_size:
            yield False
            return
        stamp.write_text(f"{time.time():.0f}\n")
        yield True


def _job(data_dir: str, agents: Path = AGENTS) -> tuple[str, Path] | None:
    """The launchd job that runs the cluster in `data_dir`: its label and plist."""
    want = os.path.realpath(data_dir)
    for path in sorted(agents.glob("*.plist")):
        try:
            job = plistlib.loads(path.read_bytes())
        except OSError, plistlib.InvalidFileException:
            continue
        argv = [str(a) for a in job.get("ProgramArguments") or []]
        at = argv.index("-D") + 1 if "-D" in argv else len(argv)
        if at < len(argv) and os.path.realpath(argv[at]) == want and job.get("Label"):
            return job["Label"], path
    return None


def _launchctl(*argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [binaries.require(binaries.LAUNCHCTL), *argv],
        capture_output=True, text=True, timeout=START_TIMEOUT_S, check=False,
    )  # fmt: skip


def restart_postgres(data_dir: str | None = None, pg_bin: str | None = None, agents: Path = AGENTS) -> str:
    """Stop and start the cluster (module docstring). Returns what was done:
    `restarted`, `spaced` (one ran within `SPACING_S`), `no job`, or why
    the start failed."""
    data_dir = data_dir or settings.pg_data_dir
    pg_ctl = str(Path(pg_bin or settings.pg_bin) / "pg_ctl")
    found = _job(data_dir, agents)
    if found is None:
        return "no job"
    label, plist = found
    with _spaced(_stamp(data_dir)) as due:
        if not due:
            return "spaced"
        if (Path(data_dir) / "postmaster.pid").exists():
            for mode in ("fast", "immediate"):
                stopped = subprocess.run(
                    [pg_ctl, "-D", data_dir, "-m", mode, "-t", str(STOP_TIMEOUT_S), "stop"],
                    capture_output=True, text=True, timeout=STOP_TIMEOUT_S + 10, check=False,
                )  # fmt: skip
                if stopped.returncode == 0:
                    break
        domain = f"gui/{os.getuid()}"
        if _launchctl("print", f"{domain}/{label}").returncode != 0:
            started = _launchctl("bootstrap", domain, str(plist))
        else:
            started = _launchctl("kickstart", f"{domain}/{label}")
        if started.returncode != 0:
            return f"launchctl exited {started.returncode}: {started.stderr.strip()[-200:]}"
    return "restarted"


class Mend:
    """The kernel's database clock (module docstring)."""

    def __init__(self, dsn: str):
        self.dsn = dsn
        self.down_since: float | None = None  # the first curable failure of this outage
        self.cause: str | None = None
        self.restarted: list[str] = []  # what each restart of this outage did

    async def check(self) -> bool:
        """Probe; restart the server when it has failed curably for
        `DOWN_S`. True when the database works."""
        failed = await probe(self.dsn)
        if failed is None:
            if not self.restarted:
                self.down_since = self.cause = None  # it passed without a restart
            return True
        if not curable(failed):
            return False
        now = time.monotonic()
        if self.down_since is None:
            self.down_since, self.cause = now, str(failed).strip().splitlines()[0][:300]
        if now - self.down_since >= DOWN_S:
            done = await asyncio.to_thread(restart_postgres)
            if done != "spaced":
                self.restarted.append(done)
                print(f"database failing since {self.cause!r}: restart {done}", flush=True)
        return False

    def outage(self) -> dict[str, Any] | None:
        """The outage just ended, if a restart was part of it; and reset."""
        ended = None
        if self.restarted:
            ended = {
                "cause": self.cause,
                "down_s": round(time.monotonic() - (self.down_since or time.monotonic())),
                "restarts": self.restarted,
                "machine": settings.machine,
            }
        self.down_since, self.cause, self.restarted = None, None, []
        return ended


def tailscale() -> str | None:
    """This Mac's Tailscale.app state (module docstring)."""
    if not TAILSCALE_APP.is_dir():
        return None
    if subprocess.run([PGREP, "-xq", "Tailscale"], check=False).returncode != 0:
        return "not running"
    try:
        status = subprocess.run(
            [str(TAILSCALE_APP / "Contents/MacOS/Tailscale"), "status", "--json"],
            capture_output=True, text=True, timeout=TAILSCALE_STATUS_TIMEOUT_S, check=False, env=_cli_env(),
        )  # fmt: skip
        return str(json.loads(status.stdout)["BackendState"])
    except OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError:
        return "unreadable"


def reopen_tailscale(state: str, stamps: Path | None = None) -> str:
    """Act on a down Tailscale (module docstring). Returns what was done:
    `opened`, `up`, `spaced`, `needs a person`, or why it failed."""
    if state in NEEDS_PERSON:
        return "needs a person"
    if state == "Stopped":
        action, argv = "up", [str(TAILSCALE_APP / "Contents/MacOS/Tailscale"), "up"]
    else:
        action, argv = "opened", [OPEN, "-a", str(TAILSCALE_APP)]
    stamps = Path(stamps or settings.log_dir)
    stamps.mkdir(parents=True, exist_ok=True)
    with _spaced(stamps / f"tailscale-{action}.valor-reopen") as due:
        if not due:
            return "spaced"
        try:
            done = subprocess.run(
                argv, capture_output=True, text=True, timeout=START_TIMEOUT_S, check=False, env=_cli_env()
            )
        except subprocess.TimeoutExpired:
            return f"{action} timed out"
        if done.returncode != 0:
            return f"{action} exited {done.returncode}: {done.stderr.strip()[-200:]}"
    return action


class Tailnet:
    """The kernel's Tailscale clock (module docstring)."""

    def __init__(self):
        self.down_since: float | None = None
        self.checked: float | None = None

    async def check(self) -> str | None:
        """The state, when one was read; acts on one down for `DOWN_S`."""
        now = time.monotonic()
        if self.checked is not None and now - self.checked < TAILNET_EVERY_S:
            return None
        self.checked = now
        state = await asyncio.to_thread(tailscale)
        if state in (None, "Running", *NEEDS_PERSON):
            self.down_since = None
            return state
        if self.down_since is None:
            self.down_since = now
        if now - self.down_since >= DOWN_S:
            done = await asyncio.to_thread(reopen_tailscale, state)
            if done != "spaced":
                print(f"tailscale {state}: {done}", flush=True)
        return state


def services(agents: Path = AGENTS) -> dict[str, int | None]:
    """Each loaded `com.valor.*` job whose plist keeps it alive, with its pid."""
    listed = _launchctl("list")
    found: dict[str, int | None] = {}
    for line in listed.stdout.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) != 3 or not parts[2].startswith("com.valor."):
            continue
        try:
            job = plistlib.loads((agents / f"{parts[2]}.plist").read_bytes())
        except OSError, plistlib.InvalidFileException:
            continue
        if job.get("KeepAlive"):
            found[parts[2]] = int(parts[0]) if parts[0].isdigit() else None
    return found


def kick(label: str) -> str | None:
    """Start or restart a service (`launchctl kickstart -k`); why it failed, or None."""
    done = _launchctl("kickstart", "-k", f"gui/{os.getuid()}/{label}")
    return None if done.returncode == 0 else f"exit {done.returncode}: {done.stderr.strip()[-200:]}"


def logged_in() -> bool:
    """Whether this user holds the console: logged in at the Mac."""
    return os.stat("/dev/console").st_uid == os.getuid()


def sudo() -> bool | None:
    """Whether sudo runs the weekly restart's `fdesetup` with no password
    (`restart.SUDOERS` installed); None when sudo cannot be asked."""
    try:
        argv = [*restart.SUDO, "-l", *restart.FDESETUP]
        return subprocess.run(argv, capture_output=True, check=False, timeout=10).returncode == 0
    except OSError, subprocess.TimeoutExpired:
        return None


def apps(listing: str | None = None) -> dict[str, bool]:
    """Whether each of `APPS` runs; everyday Chrome is the one with no
    `--user-data-dir` (a call's and `look`'s have one)."""
    if listing is None:
        try:
            listing = subprocess.run(
                [PS, "-axo", "args="], capture_output=True, text=True, check=False
            ).stdout
        except OSError:  # a turn's sandbox may not run ps: nothing known
            return {}
    lines = listing.splitlines()
    return {
        name: any(path in line and "--user-data-dir" not in line for line in lines)
        for name, path in APPS.items()
    }


def _version(text: str) -> tuple[int, ...] | None:
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(n) for n in found.groups()) if found else None


def claude(latest: str | None = None) -> dict[str, Any] | None:
    """This Mac's Claude Code against the latest published: `version`,
    `latest`, `behind` (releases by patch number, or across a minor or
    major release at least the new one's patches and its .0); None when not installed,
    and no `latest` when the registry cannot be read."""
    try:
        out = subprocess.run(
            [str(CLAUDE), "--version"], capture_output=True, text=True, timeout=30, check=False
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    mine = _version(out.stdout)
    if mine is None:
        return None
    found: dict[str, Any] = {"version": ".".join(map(str, mine))}
    if latest is None:
        try:
            with urllib.request.urlopen(CLAUDE_LATEST, timeout=10) as got:
                latest = json.load(got).get("version")
        except OSError, ValueError:
            return found
    newest = _version(latest or "")
    if newest is not None:
        found["latest"] = ".".join(map(str, newest))
        # Across a minor or major release, at least the new one's patches and
        # its .0: a fresh 2.2.0 is 1 behind, not a hand's work before a nightly ran.
        found["behind"] = (
            0 if newest <= mine else newest[2] - mine[2] if newest[:2] == mine[:2] else newest[2] + 1
        )
    return found


def _reads(db: Path) -> bool:
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            conn.execute("SELECT 1 FROM access LIMIT 1")
    except sqlite3.Error:
        return False
    return True


def grants() -> dict[str, dict[str, bool | str | None]]:
    """Each of `GRANT_APPS`' grants (`permissions.granted`): True, False
    (a row that refuses it), None (no row), or `unknown` (no row while a
    database will not open: a Mac has no per-user one, 2026-12-01).
    Needs Full Disk Access, which the kernel has through Valor.app and ssh
    does not; a system database that will not open is Valor.app's Full Disk
    Access missing (a Mac, 2026-12-01)."""
    every = all(_reads(db) for db in permissions.DATABASES)
    found = {
        app: {
            name: ok if ok is not None or every else UNKNOWN for name, ok in permissions.granted(c, w).items()
        }
        for app, (c, w) in GRANT_APPS.items()
    }
    if not _reads(permissions.DATABASES[0]):
        found["Valor"]["Full Disk Access"] = False
    return found


class Grants:
    """The kernel's clock for `grants`: read at start and every
    `GRANTS_EVERY_S`, a `health.grants` row when they changed or none was
    written since this boot, which `report` shows."""

    def __init__(self, read: Callable[[], dict] = grants):
        self.read = read
        self.checked: float | None = None

    async def check(self, conn) -> None:
        now = time.monotonic()
        if self.checked is not None and now - self.checked < GRANTS_EVERY_S:
            return
        self.checked = now
        read = await asyncio.to_thread(self.read)
        last = await latest_grants(conn)
        if last is None or last["grants"] != read or last["at"] < restart.boot_time():
            await ledger.append(conn, STREAM, "health.grants", {"grants": read})


async def latest_grants(conn) -> dict[str, Any] | None:
    row = await (
        await conn.execute(
            "SELECT payload, at FROM events WHERE task_id = %s AND type = 'health.grants' ORDER BY id DESC LIMIT 1",
            (STREAM,),
        )
    ).fetchone()
    return None if row is None else {"grants": row[0]["grants"], "at": row[1]}


def needs(h: dict[str, Any]) -> list[str]:
    """What on this Mac needs a person, each with what to do there. Read
    by the watch; it holds nothing and fixes nothing."""
    found = []
    if not h.get("logged_in"):
        found.append("nobody is logged in: at the Mac, log in")
    if h.get("tailscale") in NEEDS_PERSON:
        found.append(f"Tailscale is {h['tailscale']}: at the Mac, open Tailscale and sign in")
    for app, running in (h.get("apps") or {}).items():
        if not running:
            found.append(f"{app} is not open: at the Mac, open {app}")
    g = h.get("grants") or {}
    if g.get("current"):
        for app, state in g["grants"].items():
            for name, ok in state.items():
                if ok is False:
                    found.append(f"{app} is not allowed {name}: at the Mac, System Settings > Privacy & "
                                 f"Security > {name}, turn on {app}")  # fmt: skip
    if h.get("sudo") is False:
        found.append("sudo asks for a password for the weekly restart: in Terminal there, run `sudo visudo -f "
                     f"{restart.SUDOERS_FILE}`, paste this one line, then save and quit: "
                     f"{restart.SUDOERS.format(user=restart.user())}")  # fmt: skip
    r = h.get("restart") or {}
    last = r.get("last") or {}
    # Each `<why>: <step>` (`office.split`): the why carries no ": ".
    reason = str(last.get("reason") or "").replace(": ", ", ")
    # A try the Mac has booted past (Tom restarted it by hand) needs no one.
    at = datetime.fromisoformat(last["at"]) if "at" in last else None
    since = at is not None and "booted" in r and datetime.fromisoformat(r["booted"]) > at
    if last.get("outcome") == "failed" and not since:
        found.append(f"its weekly restart failed ({reason}): at the Mac, restart it from the Apple menu, "
                     "typing its password if it asks")  # fmt: skip
    elif last.get("outcome") == "not set up" and reason.startswith("its login password"):
        # Not sudo's: the line above is read live, so it clears as soon as it is installed.
        found.append("its weekly restart was skipped, its login password is not in 1Password: in 1Password, "
                     f"save this Mac's login password as {reason.rpartition(' as ')[2]}")  # fmt: skip
    elif last.get("outcome") == "done" and last.get("not_updated") and not since:
        # The update's outcome only: softwareupdate's output (often a disk-space message,
        # and Tom wants no low-disk alerts) stays on the ledger's `restart.restarting`.
        u = last["not_updated"]
        found.append(f"its weekly restart was done without the macOS update ({', '.join(u['labels'])}), it "
                     f"did not {u['step']}: at the Mac, System Settings > General > Software Update, install it")  # fmt: skip
    c = h.get("claude") or {}
    if (c.get("behind") or 0) > CLAUDE_BEHIND:
        # The installed version alone: a Mac still behind is not reported again at each new release.
        found.append(f"Claude Code is still {c['version']}, more than {CLAUDE_BEHIND} releases behind, so the "
                     "nightly update did not update it: in Terminal there, run `claude update`")  # fmt: skip
    return found


# Every `rollout.failed` row whose merge or update has no `rollout.ended`:
# the oldest one's time, and the newest one's step and reason.
FAILING = (
    "SELECT min(f.at), (array_agg(f.payload->>'step' ORDER BY f.id DESC))[1], "
    "(array_agg(f.payload->>'reason' ORDER BY f.id DESC))[1] FROM events f WHERE f.type = 'rollout.failed' "
    "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.type = 'rollout.ended' "
    "AND e.payload->>'effect_id' = f.payload->>'effect_id')"
)


async def failing_update(conn) -> dict[str, Any] | None:
    """This Mac's update failing now (`core/serve.py` `_failed`): `since`
    (UTC ISO), the latest `step` and `reason`; None when every failed
    rollout has since ended (done, up to date or superseded)."""
    since, step, reason = await (await conn.execute(FAILING)).fetchone()
    if since is None:
        return None
    return {"since": since.astimezone(UTC).isoformat(timespec="seconds"), "step": step, "reason": reason}


# The oldest `rollout.held` row (`core/serve.py` `_held`) that no later
# ended, restarting or failed row of its merge follows, nor a restarting
# row covering it.
HELD = (
    "SELECT h.at, h.payload->>'sha' FROM events h WHERE h.type = 'rollout.held' "
    "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.id > h.id "
    "AND e.type IN ('rollout.ended', 'rollout.restarting', 'rollout.failed') "
    "AND (e.payload->>'effect_id' = h.payload->>'effect_id' OR e.payload->'covers' @> "
    "jsonb_build_array(jsonb_build_object('effect_id', h.payload->>'effect_id')))) ORDER BY h.id LIMIT 1"
)


async def holding(conn) -> dict[str, Any] | None:
    """The merge holding new jobs now: its `sha`, `since` (UTC ISO), and
    `stuck` once it has held `HOLD_STUCK_S`; None when none holds."""
    row = await (await conn.execute(HELD)).fetchone()
    if row is None:
        return None
    since, sha = row
    stuck = time.time() - since.timestamp() >= HOLD_STUCK_S
    return {"sha": sha, "since": since.astimezone(UTC).isoformat(timespec="seconds"), "stuck": stuck}


async def kept(conn) -> list[dict[str, Any]]:
    """The branches `python -m core realign` kept this Mac's own commits on
    (`rollout.realigned`), oldest first, each `{branch, sha}`."""
    rows = await (
        await conn.execute(
            "SELECT payload->>'branch', payload->>'sha' FROM events WHERE type = 'rollout.realigned' ORDER BY id"
        )
    ).fetchall()
    return [{"branch": b, "sha": sha} for b, sha in rows]


async def report(
    dsn: str | None = None, *, fix: bool = False, agents: Path = AGENTS, out: dict[str, Any] | None = None
) -> dict[str, Any]:
    """`python -m core health [--fix]`: the probe, the services, Tailscale,
    free disk. `--fix` restarts a curably failing server, starts each
    service with no pid, and reopens a down Tailscale; it touches no
    running process. Tailscale is not part of `healthy`, nor is `update`
    (`failing_update`; it, `held` and `kept` are empty while the database
    fails its probe). A ledger read past `PROBE_READ_S` fails the probe
    as `Frozen`. Filled into `out` as it goes, so `main` can print what
    it has."""
    out = {} if out is None else out
    failed = await probe(dsn)
    out |= {
        "machine": settings.machine,
        "probe": None if failed is None else str(failed).strip().splitlines()[0][:300],
        "curable": failed is not None and curable(failed),
        "free_gb": round(shutil.disk_usage(Path.home()).free / 1e9, 1),
        "update": None,
        "held": None,
        "kept": [],
    }
    out["services"] = running = await asyncio.to_thread(services, agents)
    out["tailscale"] = tailnet = await asyncio.to_thread(tailscale)
    out["logged_in"] = await asyncio.to_thread(logged_in)
    out["apps"] = await asyncio.to_thread(apps)
    out["claude"] = await asyncio.to_thread(claude)
    out["sudo"] = await asyncio.to_thread(sudo)
    request = ended = None
    g = None
    if failed is None:
        try:
            async with await db.connect(dsn) as conn:
                await _bounded(conn)
                out["update"], out["kept"] = await failing_update(conn), await kept(conn)
                out["held"] = await holding(conn)
                request = await restart.open_request(conn, settle=False)
                ended = await restart.last(conn)
                g = await latest_grants(conn)
        except psycopg.errors.QueryCanceled:
            failed = Frozen(f"the ledger did not answer in {PROBE_READ_S:g} s")
            out["probe"], out["curable"] = str(failed), False
        if g is not None:
            out["grants"] = {"at": g["at"].astimezone(UTC).isoformat(timespec="seconds"),
                             "current": g["at"] >= restart.boot_time(), "grants": g["grants"]}  # fmt: skip
    out["restart"] = restart.state(request, ended)
    out["needs"] = needs(out)
    if fix:
        fixed: dict[str, Any] = {}
        if out["curable"]:
            fixed["postgres"] = await asyncio.to_thread(restart_postgres, None, None, agents)
        for label, pid in running.items():
            if pid is None:
                fixed[label] = await asyncio.to_thread(kick, label) or "started"
        if tailnet not in (None, "Running"):
            fixed["tailscale"] = await asyncio.to_thread(reopen_tailscale, tailnet)
        out["fixed"] = fixed
    out["healthy"] = (
        failed is None
        and all(pid is not None for pid in running.values())
        and not (out["held"] or {}).get("stuck")
    )
    return out


def main(fix: bool, limit: float = HEALTH_LIMIT_S) -> None:
    """`python -m core health`: `report` as one JSON line. Past `limit` it
    prints what it has, not healthy and `timed_out`, and ends the process
    at once: a thread stuck in a call (launchctl, lsof, a ledger read) would
    hold a normal exit, since `asyncio.run` joins its threads."""
    out: dict[str, Any] = {}

    def late() -> None:
        print(json.dumps({**out, "healthy": False, "timed_out": limit}, default=str), flush=True)
        os._exit(0)

    timer = threading.Timer(limit, late)
    timer.daemon = True
    timer.start()
    done = asyncio.run(report(fix=fix, out=out))
    timer.cancel()
    print(json.dumps(done))
