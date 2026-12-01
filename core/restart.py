"""This Mac's weekly restart (docs/plans/e1a05a13-weekly-restart.md): one Mac
a night at 05:15 Bangkok after the nightly jobs, so three stay up.

The `restart` routine (`routines/restart`) runs every day and does nothing
unless its own job carries `VALOR_RESTART=on` (`settings.restart`) and today
is this Mac's night (`NIGHTS`). The switch is off on every Mac until Tom has
watched a first restart there, which he starts at the Mac with
`VALOR_RESTART=now` (docs/rollout.md). On its night it:

1. skips the night when a call is live here (`call.in_progress`);
2. downloads the pending macOS updates of the release this Mac runs
   (`pending`; another major release is left to Tom), so the hold that
   follows covers only the install and the restart;
3. writes `restart.requested` on `STREAM` (`update`: whether it installs);
   the kernel then starts no job and lets running ones end (`open_request`,
   `core/serve.py`), cancelling background turns only `CANCEL_AFTER` in, and
   writes `restart.drained`; the routine waits for that, and for the vault's
   nightly Homebrew run to exit, at most `WAIT`, then goes on: an
   interrupted turn resumes after the start;
4. checks for a live call again: one that began meanwhile ends the request
   `skipped`;
5. reads this Mac's login password from Valor's 1Password (`PASSWORD_REF`)
   and gives it only on stdin: `softwareupdate --install ... --restart
   --stdinpass` with updates, else `fdesetup authrestart -inputplist`, both
   through `sudo -n` (`SUDOERS`, the one line Tom installs at each Mac).

FileVault stays on: `authrestart` unlocks the disk once for the next boot.
A failure ends the request `failed`, which lifts the hold; health's
`restart.last` carries it, with its reason, as a need the watch reports. The kernel's first wake after the boot ends
the request `done` (`kern.boottime` later than the request); a kernel that
restarted without a boot (a rollout, a Python move) still holds. A request
open `LAPSE` holds nothing, so a routine that died never holds a Mac.
"""

import os
import plistlib
import re
import subprocess
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any

from core import ledger

STREAM = "restart"
# Python's weekday of each Mac's night, in Bangkok: Monday to Thursday.
NIGHTS = {"Valor the Pirate": 0, "Valor the Bald": 1, "Valor the Captain": 2, "Valor the Cowboy": 3}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
AT = (5, 15)  # the routine's hour and minute, Bangkok (`routines/restart/routine.toml`)
WAIT = timedelta(minutes=30)
CANCEL_AFTER = timedelta(minutes=25)
LAPSE = timedelta(minutes=90)
PASSWORD_REF = "op://Valor env/Mac login - {machine}/password"
SUDO = ("/usr/bin/sudo", "-n")
FDESETUP = ("/usr/bin/fdesetup", "authrestart", "-inputplist")
SOFTWAREUPDATE = "/usr/sbin/softwareupdate"
# The sudoers line Tom installs at each Mac (`visudo -f /etc/sudoers.d/valor-restart`):
# a command given with arguments matches only those, so it is `FDESETUP` byte for byte.
SUDOERS = f"{{user}} ALL=(root) NOPASSWD: {' '.join(FDESETUP)}, {SOFTWAREUPDATE}"


def night(machine: str) -> int | None:
    return NIGHTS.get(machine)


@cache
def boot_time() -> datetime:
    """When this Mac booted (`sysctl kern.boottime`)."""
    out = subprocess.run(
        ["/usr/sbin/sysctl", "-n", "kern.boottime"], capture_output=True, text=True, check=True
    )
    return datetime.fromtimestamp(int(re.search(r"sec = (\d+)", out.stdout).group(1)), UTC)


OPEN = (
    "SELECT r.id, r.at, r.payload, EXISTS (SELECT 1 FROM events d WHERE d.task_id = %(s)s "
    "AND d.type = 'restart.drained' AND d.payload->>'request_id' = r.payload->>'request_id') "
    "FROM events r WHERE r.task_id = %(s)s AND r.type = 'restart.requested' AND NOT EXISTS "
    "(SELECT 1 FROM events e WHERE e.task_id = %(s)s AND e.type = 'restart.ended' "
    "AND e.payload->>'request_id' = r.payload->>'request_id') ORDER BY r.id DESC LIMIT 1"
)


async def open_request(
    conn, now: datetime | None = None, booted: datetime | None = None, *, settle: bool = True
) -> dict[str, Any] | None:
    """The restart request this Mac holds for: `request_id`, `at`, `update`,
    `drained`. One from before this boot is ended `done`, one open `LAPSE`
    is ended `lapsed` (`settle`; health only reads); neither holds."""
    row = await (await conn.execute(OPEN, {"s": STREAM})).fetchone()
    if row is None:
        return None
    _, at, payload, drained = row
    now, booted = now or datetime.now(UTC), booted or boot_time()
    if booted > at:
        if settle:
            await end(conn, payload["request_id"], "done", booted=booted.isoformat(timespec="seconds"))
        return None
    if now - at >= LAPSE:
        if settle:
            await end(conn, payload["request_id"], "lapsed")
        return None
    return {**payload, "at": at, "drained": drained}


LAST = "SELECT payload, at FROM events WHERE task_id = %s AND type = 'restart.ended' ORDER BY id DESC LIMIT 1"


async def last(conn) -> dict[str, Any] | None:
    """This Mac's latest ended night: `outcome`, `at`, and `reason` when it failed."""
    row = await (await conn.execute(LAST, (STREAM,))).fetchone()
    if row is None:
        return None
    payload, at = row
    return {
        "outcome": payload["outcome"],
        "at": at.isoformat(timespec="seconds"),
        "reason": payload.get("reason"),
    }


async def request(conn, update: list[str]) -> str:
    request_id = ledger.new_id()
    await ledger.append(conn, STREAM, "restart.requested", {"request_id": request_id, "update": update})
    return request_id


async def end(conn, request_id: str | None, outcome: str, **more: Any) -> None:
    """The night's end; a failure before any request (the download) has no `request_id`."""
    await ledger.append(conn, STREAM, "restart.ended", {"request_id": request_id, "outcome": outcome, **more})


async def drained(conn, request_id: str, cancelled: int) -> None:
    await ledger.append(conn, STREAM, "restart.drained", {"request_id": request_id, "cancelled": cancelled})


def state(
    machine: str, switch: bool, request: dict[str, Any] | None, ended: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Health's `restart`: the switch, this Mac's night, the open request,
    and the latest ended night (`last`), whose failure is a `needs` item."""
    n = night(machine)
    out: dict[str, Any] = {"switch": "on" if switch else "off", "night": None if n is None else DAYS[n]}
    if request is not None:
        out["request"] = {
            "at": request["at"].isoformat(timespec="seconds"),
            "update": bool(request["update"]),
        }
    if ended is not None:
        out["last"] = ended
    return out


def pending(listing: str, version: str) -> list[str]:
    """The labels in `softwareupdate -l`'s `listing` of a macOS update of
    the major release `version` (`sw_vers -productVersion`)."""
    major = version.split(".")[0]
    found = re.findall(r"\* Label: (.+)\n\s*Title: (.+?), Version: ([^,]+),", listing)
    return [label for label, title, v in found if title.startswith("macOS") and v.split(".")[0] == major]


def restart_argv(update: list[str], user: str) -> list[str]:
    """What restarts this Mac, its password on stdin (`stdin`)."""
    if update:
        return [*SUDO, SOFTWAREUPDATE, "--install", *update, "--restart", "--user", user, "--stdinpass"]
    return [*SUDO, *FDESETUP]


def stdin(update: list[str], user: str, password: str) -> bytes:
    if update:
        return f"{password}\n".encode()
    return plistlib.dumps({"Username": user, "Password": password})


def user() -> str:
    import pwd

    return pwd.getpwuid(os.getuid()).pw_name
