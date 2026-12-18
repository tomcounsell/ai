"""This Mac's weekly restart (docs/plans/e1a05a13-weekly-restart.md), with
Tom in the room: in the weekly slot of the calendar event `EVENT` on
Valor's own calendar, in a week whose occurrence Tom has accepted (Tom,
2026-12-01: "you can schedule it as a calendar event that I accept to
represent my agreement to be present"). Declined, tentative or no answer:
nothing restarts that week.

The `restart` routine (`routines/weekly_restart`) fires every few minutes on every
Mac. The main Mac, last in `settings.restart_order` (`VALOR_RESTART_ORDER`, set
in its job only) and the one whose session hears Tom, reads the occurrence and
walks that order one Mac at a time: it writes `GO` on the
next Mac over ssh and starts that Mac's routine, waits until the Mac is
back (its health read over ssh shows a boot inside the slot, recorded as
`restart.back`) or ended its try otherwise (`restart.last`), or reports it
not back after `NOT_BACK` (`NOT_BACK_UPDATE` when it was let install an
update), then the next. A Mac it cannot reach before its turn is reported
once as `restart.unreachable` and skipped while it stays so; a turn is
recorded (`restart.sent`) only once the ssh that gives it succeeded. A Mac
starts only with `MAC_FIT` of the slot left (the last, `LAST_FIT`),
and installs an update only with `UPDATE_FIT` left; the rest waits for the
next accepted week. The walker restarts itself last of the first round, in its
own firing. A Mac not yet given a turn in the slot goes before any retry,
and retries go oldest turn first, so every Mac has one turn before any has
a second; a retry may come after the walker's restart.

A Mac given `GO` (`local`):

1. skips when a call is live here (`call.in_progress`);
2. skips, `not set up`, when sudo would ask for a password for the restart
   (`sudo -n -l`: the one sudoers line, `SUDOERS`, not yet installed) or
   its login password does not read from 1Password (`PASSWORD_REF`); a Mac
   not set up is tried again in the same slot once every other Mac due
   has had its turn, and no sooner than `RETRY` after the walker's
   firing that gave its last turn;
3. downloads the pending macOS updates of the release it runs (`pending`;
   another major release is left to Tom), when it may install;
4. writes `restart.requested` on `STREAM`, its `update` the labels it
   installs; the kernel then starts
   no job and lets running ones end (`open_request`, `core/serve.py`),
   cancelling background turns `CANCEL_AFTER` in, and writes
   `restart.drained`; the routine waits for that, at most `WAIT`, then goes on: an interrupted turn
   resumes after the start;
5. checks for a call again (`skipped`);
6. gives the password only on stdin: `softwareupdate --install ...
   --restart --stdinpass` with updates, else `fdesetup authrestart
   -inputplist`, both through `sudo -n`.

The restart is Tom's ask; the update rides along. An update that does not
download (step 3) leaves the turn going on with none; an install that
exits non-zero is followed, in the same request, by `fdesetup authrestart`.
Either way `restart.restarting` carries `not_updated` (the labels, the step,
and softwareupdate's output), the request ends `done` with it after the
boot, and health names the update not done as a need. Whether an install
short of space exits before its reboot (then this runs) or reboots and
fails is not known; in the second case `NOT_BACK_UPDATE` reports it.

FileVault stays on: `authrestart` unlocks the disk once for the next boot.
A failure ends the request `failed`, which lifts the hold; health's
`restart.last` carries a failure, with its reason, as a need the watch
reports. `not set up` is shown in health and is no need: the restart is
optional, done when Tom is at the Macs (Tom, 2026-12-18: "a nice to have
if Tom happens to be around to help, never a requirement"). The kernel's first wake after the boot ends the
request `done` (`kern.boottime` later than the request); a kernel that
restarted without a boot (a rollout, a Python move) still holds. A request
open `LAPSE` holds nothing, so a routine that died never holds a Mac.
"""

import os
import plistlib
import re
import subprocess
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from core import ledger

STREAM = "restart"
EVENT = "g2ed21mular7bef4ld9qr6qmo4"  # "Weekly restart of Valor's Macs (Tom in the room)"
GO = Path.home() / ".config/valor/restart-go"
LABEL = "com.valor.routine.weekly_restart"
# A Mac is started only with this much of the slot left; with this much it may install an update.
# The last Mac, with no one after it, needs only its drain and the command in the slot.
# An install takes 30-40 min: in a 45-min slot only the first Mac can (the routine
# fires within 5 min of the start); the walker, last, needs a slot of about 90 min.
MAC_FIT = timedelta(minutes=15)
LAST_FIT = timedelta(minutes=7)
# After its slot ends, an occurrence is still read this long, so a Mac given its turn
# near the end is still found back or reported not back; no turn is given then.
SETTLE = timedelta(minutes=50)
UPDATE_FIT = timedelta(minutes=40)
NOT_BACK = timedelta(minutes=20)
NOT_BACK_UPDATE = timedelta(minutes=50)
RETRY = timedelta(minutes=5)
WAIT = timedelta(minutes=5)
CANCEL_AFTER = timedelta(minutes=4)
LAPSE = timedelta(minutes=90)
# Tom's one Login item for every Mac (2026-12-18: "has login to all 4 macs"), by id so a rename
# keeps it; the user is this Mac's own (`user`).
PASSWORD_REF = "op://m-valor/li6s55dhyhih4b6ntvumk3cjfe/password"
SUDO = ("/usr/bin/sudo", "-n")
FDESETUP = ("/usr/bin/fdesetup", "authrestart", "-inputplist")
SOFTWAREUPDATE = "/usr/sbin/softwareupdate"
# The sudoers line Tom installs at each Mac (`visudo -f SUDOERS_FILE`):
# a command given with arguments matches only those, so it is `FDESETUP` byte for byte.
SUDOERS_FILE = "/etc/sudoers.d/valor-restart"
SUDOERS = f"{{user}} ALL=(root) NOPASSWD: {' '.join(FDESETUP)}, {SOFTWAREUPDATE}"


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


# The update a request restarted without (`not_updated` on its own `restart.restarting`).
MISSED = (
    "SELECT payload->'not_updated' FROM events WHERE task_id = %(s)s AND type = 'restart.restarting' "
    "AND payload->>'request_id' = %(r)s AND payload ? 'not_updated' ORDER BY id DESC LIMIT 1"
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
            more = {"booted": booted.isoformat(timespec="seconds")}
            missed = await (await conn.execute(MISSED, {"s": STREAM, "r": payload["request_id"]})).fetchone()
            if missed is not None:
                more["not_updated"] = missed[0]
            await end(conn, payload["request_id"], "done", **more)
        return None
    if now - at >= LAPSE:
        if settle:
            await end(conn, payload["request_id"], "lapsed")
        return None
    return {**payload, "at": at, "drained": drained}


LAST = "SELECT payload, at FROM events WHERE task_id = %s AND type = 'restart.ended' ORDER BY id DESC LIMIT 1"


async def last(conn) -> dict[str, Any] | None:
    """This Mac's latest ended turn: `outcome`, `at`, and `reason` when it failed."""
    row = await (await conn.execute(LAST, (STREAM,))).fetchone()
    if row is None:
        return None
    payload, at = row
    return {
        "outcome": payload["outcome"],
        "at": at.isoformat(timespec="seconds"),
        "reason": payload.get("reason"),
        **({"not_updated": payload["not_updated"]} if payload.get("not_updated") else {}),
    }


async def request(conn, update: list[str]) -> str:
    request_id = ledger.new_id()
    await ledger.append(conn, STREAM, "restart.requested", {"request_id": request_id, "update": update})
    return request_id


async def end(conn, request_id: str | None, outcome: str, **more: Any) -> None:
    """The turn's end; a failure before any request (the download) has no `request_id`."""
    await ledger.append(conn, STREAM, "restart.ended", {"request_id": request_id, "outcome": outcome, **more})


async def drained(conn, request_id: str, cancelled: int) -> None:
    await ledger.append(conn, STREAM, "restart.drained", {"request_id": request_id, "cancelled": cancelled})


def state(request: dict[str, Any] | None, ended: dict[str, Any] | None = None) -> dict[str, Any]:
    """Health's `restart`: when this Mac booted, the open request, and the
    latest ended try (`last`), whose failure or `not set up` is a `needs` item."""
    out: dict[str, Any] = {"booted": boot_time().isoformat(timespec="seconds")}
    if request is not None:
        out["request"] = {
            "at": request["at"].isoformat(timespec="seconds"),
            "update": bool(request["update"]),
        }
    if ended is not None:
        out["last"] = ended
    return out


def occurrence(
    items: list[dict[str, Any]], now: datetime, operator: tuple[str, ...]
) -> dict[str, Any] | None:
    """The occurrence of `EVENT` (`gws calendar events instances`' `items`)
    whose slot holds `now`, or ended within `SETTLE`: `start`, `end`, and
    `answer`, Tom's response on it (`accepted` alone lets it run)."""
    for i in items:
        start = datetime.fromisoformat(i["start"]["dateTime"])
        end = datetime.fromisoformat(i["end"]["dateTime"])
        if start <= now < end + SETTLE and i.get("status") != "cancelled":
            answers = [
                a.get("responseStatus")
                for a in i.get("attendees") or ()
                if a.get("email", "").lower() in operator
            ]
            return {"id": i["id"], "start": start, "end": end, "answer": answers[0] if answers else None}
    return None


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
