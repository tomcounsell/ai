"""Everyday Chrome, brought all the way back with no one at the Mac
(docs/plans/011d891d-chrome-relaunch.md; Tom, Slack DM 2026-12-18: a
restarted Chrome waiting at its profile picker leaves browser control down
until someone stands at the Mac).

The `chrome` routine (`routines/chrome`) is the one path that quits or
opens everyday Chrome (the one with no `--user-data-dir`; a call's and
`look`'s are never touched). Homebrew leaves it alone (`google-chrome` in
`FROZEN`, written by `permissions.ensure`); Google's own updater only stages
a new version on disk, and this routine applies it.

A profile is opened by name (`open_profile`): `--profile-directory` never
shows the picker, and `--restore-last-session` reopens that profile's
windows and tabs whatever its startup setting (on these Macs it is unset,
and a plain relaunch restores nothing). The user-level policy key
`RestoreOnStartup` the vault's Homebrew script writes is shown on
`chrome://policy` as "Recommended, Error, Ignored" on an unmanaged Mac
(checked on the main Mac, 2026-12-18), so no policy key is relied on.
`picker_off` sets the picker's own "Show on startup" box off in `Local
State`, written only while Chrome is down (Chrome rewrites the file as it
quits), for the launches this routine does not make: a login's reopen,
Chrome's own relaunch.

A needed profile (`needed`) is one signed in as Valor's own Google account
or a Google account one of this Mac's projects names, with byob's extension:
the profiles a turn's `BYOB_DEVICE_ID` can name. Tabs are kept in
`SNAPSHOT`, written before a relaunch and before the weekly restart, so it
survives the reboot; the next bring-back compares each profile's tabs with
it, opens through byob any that did not come back, and deletes it.
"""

import json
import os
import plistlib
import signal
import subprocess
from pathlib import Path

from core import signin
from core.permissions import CHROME_APP
from core.settings import settings
from core.signin import bridges  # noqa: F401  (the routine's `mac.bridges`)

EXE = f"{CHROME_APP}/Contents/MacOS/Google Chrome"
SNAPSHOT = Path.home() / ".config/valor/chrome-tabs.json"
FROZEN = Path.home() / ".config/brew-status/frozen.txt"
CASK = "google-chrome"
BRIDGE_S = 30  # a profile opened shows its bridge by then (12 s on the main Mac, 2026-12-18)
QUIT_S = 60  # SIGTERM ended Chrome in 2 s on the main Mac, 2026-12-18
UPDATE_HOUR = 6  # 06:00-07:00 local: after both Homebrew nightlies, outside the weekly restart's slot


def pid(listing: str | None = None) -> int | None:
    """Everyday Chrome's main process: Chrome's executable with no
    `--user-data-dir` and not headless; None when it is not running."""
    if listing is None:
        listing = subprocess.run(
            ["/bin/ps", "-axo", "pid=,args="], capture_output=True, text=True, check=False
        ).stdout
    for line in listing.splitlines():
        number, _, args = line.strip().partition(" ")
        args = args.strip()
        if (
            (args == EXE or args.startswith(EXE + " "))
            and "--user-data-dir" not in args
            and "--headless" not in args
        ):
            return int(number)
    return None


def _local_state() -> Path:
    return Path(settings.chrome_dir) / "Local State"


def needed() -> list[str]:
    """The profiles a turn can name: signed in as Valor's own Google
    account or one of this Mac's projects' (`google`), with byob's extension."""
    from bridges.meet.google import Account
    from core.workspace import Spec

    accounts = {Account.own().email} | {s.google.lower() for s in Spec.here() if s.google}
    try:
        profiles = signin._profiles()
    except OSError, ValueError, KeyError, TypeError:
        return []
    return sorted(p for p, a in profiles.items() if a in accounts and signin.extension_id(p))


def last_active() -> list[str]:
    """The profiles open when Chrome last quit (`Local State`)."""
    try:
        return list(json.loads(_local_state().read_text())["profile"].get("last_active_profiles") or [])
    except OSError, ValueError, KeyError, TypeError:
        return []


def picker_off() -> bool:
    """The picker's "Show on startup" off in `Local State`; whether it was
    changed. Only while Chrome is down."""
    path = _local_state()
    try:
        state = json.loads(path.read_text())
    except OSError, ValueError:
        return False
    if state.setdefault("profile", {}).get("show_picker_on_startup") is False:
        return False
    state["profile"]["show_picker_on_startup"] = False
    new = path.with_name(path.name + ".valor")
    new.write_text(json.dumps(state))
    os.replace(new, path)
    return True


def versions() -> tuple[str | None, str | None]:
    """The version Chrome runs (its `Last Version`) and the one on disk."""
    try:
        running = (Path(settings.chrome_dir) / "Last Version").read_text().strip()
    except OSError:
        running = None
    try:
        with open(f"{CHROME_APP}/Contents/Info.plist", "rb") as f:
            installed = plistlib.load(f).get("CFBundleShortVersionString")
    except OSError, ValueError:
        installed = None
    return running, installed


def open_profile(profile: str) -> None:
    subprocess.run(
        [
            "/usr/bin/open",
            "-na",
            CHROME_APP,
            "--args",
            f"--profile-directory={profile}",
            "--restore-last-session",
        ],
        check=False,
    )


def kill(number: int) -> None:
    """SIGTERM: Chrome's own clean quit, saving its session (AppleScript's
    quit hung on the main Mac on 2026-12-17)."""
    try:
        os.kill(number, signal.SIGTERM)
    except ProcessLookupError:
        pass


def alive(number: int) -> bool:
    try:
        os.kill(number, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def tabs(device: str) -> list[str]:
    async with signin.byob(device) as call:
        return [t["url"] for t in (await call("browser_list_tabs"))["tabs"]]


async def reopen(device: str, urls: list[str]) -> None:
    async with signin.byob(device) as call:
        for url in urls:
            await call("browser_navigate", url=url, waitUntil="domcontentloaded")


async def snapshot() -> dict[str, list[str]]:
    """Each bridged profile's tabs, written to `SNAPSHOT`; a profile whose
    bridge does not answer is left out."""
    found: dict[str, list[str]] = {}
    for profile, device in signin.bridges().items():
        try:
            found[profile] = await tabs(device)
        except signin.Stopped, OSError:
            continue
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(json.dumps(found))
    return found


def read_snapshot() -> dict[str, list[str]] | None:
    try:
        return json.loads(SNAPSHOT.read_text())
    except OSError, ValueError:
        return None


def drop_snapshot() -> None:
    SNAPSHOT.unlink(missing_ok=True)
