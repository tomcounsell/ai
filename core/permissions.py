"""Valor.app, and the macOS privacy grants asked for once, at the Mac.

macOS keys a privacy (TCC) grant to a launchd job's executable, and for a
bare binary to its resolved path. Every job ran the Homebrew Python, whose
path changes with each upgrade, so each upgrade asked again for every
grant: thirteen rows for `python@3.14/3.14.8_1` alone on one Mac
(2026-10-21), some denied because nobody was there. Every job now runs
its command through Valor.app's `valor-run` (`settings.launcher`,
`valor_run.c`), which is built once and never rebuilt, since a rebuild
changes its code hash and drops every grant made to it.

`python -m core permissions`, run once at the Mac, builds Valor.app when
it is missing and runs `probe` inside it through LaunchServices, so Valor,
not the terminal, is the one asking. The grants are the ones the kernel's
Python was granted before. Full Disk Access covers its folder, volume,
iCloud and app-data rows, so only four are asked for.

Every update checks this Mac's setup (`ensure`): it builds Valor.app when
it is missing, puts the launcher first in every `com.valor.*` job that
still runs a bare Python, and reloads those jobs, the kernel's own last,
from a one-shot job of its own, since a job cannot reload itself. Any
other `com.valor.*` job whose plist is in place but is not loaded is
loaded: a turn's sandbox cannot bootstrap one (the main Mac's
`com.valor.brew-nightly`, put back by a turn on 2026-10-28), and launchd
would otherwise read it only at the next login. A routine's job
(`com.valor.routine.<name>`) whose routine the checkout no longer holds is
booted out and its plist deleted first, so deleting a routine takes it off
every Mac's schedule at its next update (the weekly `invoices`, Tom,
2026-11-02). Last, a routine the checkout holds whose job has no plist is
installed from `routines.plist`, printed in the kernel's process with its
settings, and loaded, so a new routine reaches every Mac at its next update
(`summary`, on no Mac for two weeks after it shipped, 2026-11-30). A plist
already in place is left as it is. With no routines directory none is
removed or installed.

Chrome is the `chrome` routine's alone (`chrome`): the old login job
`com.valor.chrome` is removed, and `google-chrome` is added to Yudame
Tools' Don't-update list, so neither Homebrew nightly quits and swaps it.
`granted` reads any app's grants: the kernel reads Valor.app's and
Chrome's call grants hourly for `python -m core health` (`core/health.py`),
since ssh cannot read the privacy databases.

It also makes sure Slack is served where this Mac's projects list a
Slack chat (`slack`, Tom, 2026-10-25): `python -m bridges.slack keys`
copies this Mac's own app's tokens in each workspace from the vault (none:
`slack: no keys`,
and nothing is started), a missing `com.valor.kernel.slack` job is written
from `python -m bridges.slack --plist` with the settings of this Mac's
Telegram job, and loaded, and a job whose keys changed or that is not
loaded is enabled and (re)loaded. Each
Mac has its own app, so this never starts a second bridge on one token.
The iMessage bridge is served the same way where this Mac's projects list
an iMessage chat (`imessage`), with no keys: it reads Messages on this
Mac's own Apple ID through Valor.app's Full Disk Access and Automation of
Messages, both asked for above. The WhatsApp bridge is served the same way
where this Mac's projects list a WhatsApp chat (`whatsapp`), after `npm ci`
installs its child's packages when they were not installed from its
lockfile (`python -m bridges.whatsapp install`); a job whose packages changed is
reloaded. No other Mac runs npm.
"""

import ctypes
import os
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from core.settings import settings

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_ID = "com.valor.app"
DATABASES = (
    Path("/Library/Application Support/com.apple.TCC/TCC.db"),
    Path.home() / "Library/Application Support/com.apple.TCC/TCC.db",
)
# (service, Automation target or "UNUSED", the Settings pane, its name there)
GRANTS = (
    ("kTCCServiceSystemPolicyAllFiles", "UNUSED", "Privacy_AllFiles", "Full Disk Access"),
    ("kTCCServiceSystemPolicyAppBundles", "UNUSED", "Privacy_AppBundles", "App Management"),
    ("kTCCServiceScreenCapture", "UNUSED", "Privacy_ScreenCapture", "Screen & System Audio Recording"),
    ("kTCCServiceAppleEvents", "com.apple.MobileSMS", "Privacy_Automation", "Automation: Messages"),
)
# Everyday Chrome's grants a call needs (docs/browser.md), read like Valor.app's.
CHROME = "com.google.Chrome"
CHROME_APP = "/Applications/Google Chrome.app"
CHROME_JOB = "com.valor.chrome"  # the old login job, removed by `chrome`
FROZEN_HEAD = "# Apps the nightly Homebrew update never updates, one Homebrew cask name per line. Lines starting with # are notes."
CHROME_GRANTS = (
    ("kTCCServiceMicrophone", "UNUSED", "Privacy_Microphone", "Microphone"),
    ("kTCCServiceScreenCapture", "UNUSED", "Privacy_ScreenCapture", "Screen & System Audio Recording"),
)
WAIT_S = 900
AGENTS = Path.home() / "Library/LaunchAgents"
SLACK = "com.valor.kernel.slack"  # `bridges/slack/__main__.py`'s LABEL
TELEGRAM = "com.valor.kernel.telegram"
IMESSAGE = "com.valor.kernel.imessage"  # `bridges/imessage/__main__.py`'s LABEL
WHATSAPP = "com.valor.kernel.whatsapp"  # `bridges/whatsapp/__main__.py`'s LABEL


def build(exe: Path) -> None:
    """Valor.app around `exe`, ad-hoc signed as `BUNDLE_ID`, when `exe` is missing."""
    if exe.exists():
        return
    app = exe.parents[2]
    exe.parent.mkdir(parents=True)
    subprocess.run(["clang", "-O2", "-o", exe, Path(__file__).with_name("valor_run.c")], check=True)
    info = {
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleName": "Valor",
        "CFBundleExecutable": exe.name,
        "CFBundlePackageType": "APPL",
        "LSUIElement": True,
    }
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "-s", "-", "-f", "-i", BUNDLE_ID, app], check=True, capture_output=True)


def ensure(
    own: str,
    agents: Path = AGENTS,
    exe: Path | None = None,
    reload: Callable[[str, Path, bool], str | None] | None = None,
    loaded: Callable[[str], bool] | None = None,
    bootout: Callable[[str], object] | None = None,
) -> dict[str, list[str]]:
    """Every update's check of this Mac's setup (module docstring). `own` is
    the label of the job running this, reloaded by a one-shot job of its
    own. Returns `fixed`, each job put on the launcher, and `failed`, each
    job not reloaded with why; empty ones left out."""
    exe = exe or Path(settings.launcher)
    reload = reload or _reload
    loaded = loaded or _loaded
    bootout = bootout or _bootout
    fixed, failed = [], []
    gone(agents, bootout, fixed)
    if not exe.exists():
        build(exe)
        fixed.append(exe.parents[2].name)
    slack(agents, reload, fixed, failed)
    imessage(agents, reload, fixed, failed)
    whatsapp(agents, reload, fixed, failed)
    chrome(agents, bootout, fixed)
    jobs = sorted(agents.glob("com.valor.*.plist"), key=lambda p: p.stem == own)
    for plist in jobs:
        job = plistlib.loads(plist.read_bytes())
        argv = job.get("ProgramArguments", [])
        if len(argv) >= 2 and Path(argv[0]).name.startswith("python") and argv[1] == "-m":
            job["ProgramArguments"] = [str(exe), *argv]
            plist.write_bytes(plistlib.dumps(job))
            fixed.append(plist.stem)
        elif loaded(plist.stem):
            continue
        else:
            fixed.append(f"{plist.stem}: not loaded")
        if why := reload(plist.stem, plist, plist.stem == own):
            failed.append(f"{plist.stem}: {why}")
    install(agents, reload, fixed, failed)
    return {k: v for k, v in (("fixed", fixed), ("failed", failed)) if v}


def slack(
    agents: Path,
    reload: Callable[[str, Path, bool], str | None],
    fixed: list[str],
    failed: list[str],
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> None:
    """The Slack bridge served on this Mac when a spec placed here lists a
    Slack chat (module docstring); each change or failure appended to
    `fixed` or `failed`."""
    from core import workspace

    if not any(c.startswith("slack:") for spec in workspace.Spec.here() for c in spec.chats):
        return
    env = _job_env(agents)
    keys = run(
        [sys.executable, "-m", "bridges.slack", "keys"], cwd=ROOT, env=env, capture_output=True, text=True
    )
    if keys.returncode != 0:
        why = (keys.stderr.strip() or keys.stdout.strip()).splitlines()[-1:] or [f"status {keys.returncode}"]
        failed.append(f"slack: no keys ({why[0]})")
        return
    _bridge_job("slack", SLACK, agents, env, ": written" in keys.stdout, reload, fixed, failed, run)


def imessage(
    agents: Path,
    reload: Callable[[str, Path, bool], str | None],
    fixed: list[str],
    failed: list[str],
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> None:
    """The iMessage bridge served on this Mac when a spec placed here lists
    an iMessage chat (module docstring), as `slack` but with no keys."""
    from core import workspace

    if any(c.startswith("imessage:") for spec in workspace.Spec.here() for c in spec.chats):
        _bridge_job("imessage", IMESSAGE, agents, _job_env(agents), False, reload, fixed, failed, run)


def whatsapp(
    agents: Path,
    reload: Callable[[str, Path, bool], str | None],
    fixed: list[str],
    failed: list[str],
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> None:
    """The WhatsApp bridge served on this Mac when a spec placed here lists
    a WhatsApp chat (module docstring): its child's packages installed
    first (`python -m bridges.whatsapp install`), and the job reloaded when
    they changed."""
    from core import workspace

    if not any(c.startswith("whatsapp:") for spec in workspace.Spec.here() for c in spec.chats):
        return
    env = _job_env(agents)
    got = run(
        [sys.executable, "-m", "bridges.whatsapp", "install"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if got.returncode != 0:
        why = (got.stderr.strip() or got.stdout.strip()).splitlines()[-1:] or [f"status {got.returncode}"]
        failed.append(f"{WHATSAPP}: npm ci failed ({why[0]})")
        return
    _bridge_job("whatsapp", WHATSAPP, agents, env, "installed" in got.stdout, reload, fixed, failed, run)


def _job_env(agents: Path) -> dict[str, str]:
    """This process's environment with this Mac's Telegram job's settings."""
    env = dict(os.environ)
    telegram = agents / f"{TELEGRAM}.plist"
    if telegram.exists():
        job = plistlib.loads(telegram.read_bytes()).get("EnvironmentVariables", {})
        env |= {k: v for k, v in job.items() if k not in ("PATH", "HOME")}
    return env


def _bridge_job(
    module: str,
    label: str,
    agents: Path,
    env: dict[str, str],
    changed: bool,
    reload: Callable[[str, Path, bool], str | None],
    fixed: list[str],
    failed: list[str],
    run: Callable[..., subprocess.CompletedProcess],
) -> None:
    """A bridge's job written from `python -m bridges.<module> --plist` when
    missing, then enabled and loaded; one in place is reloaded when its keys
    `changed` or it is not loaded, and left alone otherwise."""
    plist = agents / f"{label}.plist"
    target = f"gui/{os.getuid()}/{label}"
    if plist.exists():
        if changed:
            fixed.append(f"{label}: new keys")
        elif run(["launchctl", "print", target], capture_output=True).returncode == 0:
            return
        else:
            fixed.append(f"{label}: not loaded")
    else:
        made = run(
            [sys.executable, "-m", f"bridges.{module}", "--plist"], cwd=ROOT, env=env, capture_output=True
        )
        if made.returncode != 0:
            failed.append(f"{label}: --plist exited with status {made.returncode}")
            return
        plist.write_bytes(made.stdout)
        fixed.append(label)
    # A disabled job's bootstrap fails (a Mac's, 2026-10-16 to 10-27).
    run(["launchctl", "enable", target], capture_output=True)
    if why := reload(label, plist, False):
        failed.append(f"{label}: {why}")


def chrome(
    agents: Path, bootout: Callable[[str], object], fixed: list[str], frozen: Path | None = None
) -> None:
    """Chrome is the `chrome` routine's alone (`core/chrome.py`): the old
    login job `CHROME_JOB` booted out and deleted, and `google-chrome` in
    Yudame Tools' Don't-update list, which both Homebrew nightlies read, so
    neither quits and swaps Chrome; the rest of the list kept."""
    from core import chrome as browser

    plist = agents / f"{CHROME_JOB}.plist"
    if plist.exists():
        bootout(CHROME_JOB)
        plist.unlink()
        fixed.append(f"{CHROME_JOB}: removed, the chrome routine opens Chrome")
    frozen = frozen or browser.FROZEN
    lines = frozen.read_text().splitlines() if frozen.exists() else [FROZEN_HEAD]
    if browser.CASK not in (line.split("#")[0].strip() for line in lines):
        frozen.parent.mkdir(parents=True, exist_ok=True)
        frozen.write_text("\n".join([*lines, browser.CASK]) + "\n")
        fixed.append(f"{browser.CASK}: frozen for Homebrew, the chrome routine updates it")


def gone(agents: Path, bootout: Callable[[str], object], fixed: list[str]) -> None:
    """Boot out and delete each routine job whose routine the checkout no
    longer holds; none when there is no routines directory."""
    from core import routines

    if not Path(settings.routines_dir).is_dir():
        return
    held = set(routines.names(settings.routines_dir))
    prefix = routines.LABEL + "."
    for plist in sorted(agents.glob(prefix + "*.plist")):
        if plist.stem[len(prefix) :] not in held:
            bootout(plist.stem)
            plist.unlink()
            fixed.append(f"{plist.stem}: removed, no such routine")


def install(
    agents: Path, reload: Callable[[str, Path, bool], str | None], fixed: list[str], failed: list[str]
) -> None:
    """Write and load the job of each routine the checkout holds that has no
    plist here; none when there is no routines directory."""
    from core import routines

    for name in routines.names(settings.routines_dir):
        plist = agents / f"{routines.LABEL}.{name}.plist"
        if plist.exists():
            continue
        plist.write_bytes(routines.plist(routines.load(name, settings.routines_dir)))
        fixed.append(f"{plist.stem}: installed")
        if why := reload(plist.stem, plist, False):
            failed.append(f"{plist.stem}: {why}")


def _bootout(label: str) -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True, check=False)


def _loaded(label: str) -> bool:
    done = subprocess.run(
        ["launchctl", "print", f"gui/{os.getuid()}/{label}"], capture_output=True, check=False
    )
    return done.returncode == 0


def _reload(label: str, plist: Path, own: bool) -> str | None:
    """launchd reads a plist only at bootstrap. The bootout returns before
    the job's process has exited, so the bootstrap is tried until it takes."""
    domain = f"gui/{os.getuid()}"
    if own:
        helper = Path(tempfile.gettempdir()) / f"{label}.reload.plist"
        script = (
            f"launchctl bootout {domain}/{label}; "
            f"until launchctl bootstrap {domain} '{plist}'; do sleep 1; done; "
            f"launchctl bootout {domain}/{label}.reload"
        )
        job = {"Label": f"{label}.reload", "ProgramArguments": ["/bin/sh", "-c", script], "RunAtLoad": True}
        helper.write_bytes(plistlib.dumps(job))
        argv = [["launchctl", "bootstrap", domain, str(helper)]]
    else:
        _bootout(label)
        argv = [["launchctl", "bootstrap", domain, str(plist)]] * 20
    for a in argv:
        done = subprocess.run(a, capture_output=True, text=True, check=False)
        if done.returncode == 0:
            return None
        time.sleep(0.5)
    return done.stderr.strip() or f"launchctl exited with status {done.returncode}"


def granted(client: str = BUNDLE_ID, grants: tuple = GRANTS) -> dict[str, bool | None]:
    """Each of `client`'s `grants` by name: allowed, denied, or None when
    never decided. Reading the databases needs Full Disk Access."""
    found: dict[tuple[str, str], int] = {}
    for db in DATABASES:
        try:
            with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
                rows = conn.execute(
                    "SELECT service, indirect_object_identifier, auth_value FROM access WHERE client = ?",
                    (client,),
                ).fetchall()
        except sqlite3.OperationalError:
            continue  # absent on this Mac, or Full Disk Access not yet on
        found |= {(s, target): value for s, target, value in rows}
    return {
        name: None if (service, target) not in found else found[service, target] == 2
        for service, target, _, name in grants
    }


def _pane(anchor: str) -> None:
    subprocess.run(["open", f"x-apple.systempreferences:com.apple.preference.security?{anchor}"], check=False)


def probe() -> int:
    """Inside Valor.app: wait for Full Disk Access, ask for what has a
    prompt, open the pane of what has none, and report each grant."""
    deadline = time.monotonic() + WAIT_S
    _pane("Privacy_AllFiles")
    while not _readable(DATABASES[0]) and time.monotonic() < deadline:
        time.sleep(2)
    if not _readable(DATABASES[0]):
        print("Full Disk Access: not granted")
        return 1
    ctypes.CDLL(
        "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
    ).CGRequestScreenCaptureAccess()
    subprocess.run(
        ["osascript", "-e", 'tell application "Messages" to count of accounts'],
        capture_output=True,
        check=False,
    )
    _pane("Privacy_AppBundles")
    while not all(granted().values()) and time.monotonic() < deadline:
        time.sleep(2)
    state = granted()
    for name, ok in state.items():
        print(f"{name}: {'allowed' if ok else 'denied' if ok is False else 'not granted'}")
    return 0 if all(state.values()) else 1


def _readable(path: Path) -> bool:
    try:
        path.open("rb").close()
    except PermissionError:
        return False
    return True


def run() -> int:
    """Build Valor.app if missing, then run `probe` inside it and print its report."""
    exe = Path(settings.launcher)
    build(exe)
    print(
        f"At this Mac, in System Settings > Privacy & Security, for {exe.parents[2]}:\n"
        "  Full Disk Access and App Management: + then the app, or turn on Valor\n"
        "  Screen Recording and Messages: allow when asked\n"
        f"Waiting up to {WAIT_S // 60} minutes...",
        flush=True,
    )
    with tempfile.NamedTemporaryFile("r", suffix=".log") as out:
        script = 'cd "$0" && "$1" -m core permissions --probe; echo "exit $?"'
        subprocess.run(
            ["open", "-W", "-n", "-a", exe.parents[2], "--stdout", out.name, "--stderr", out.name,
             "--args", "/bin/sh", "-c", script, ROOT, sys.executable],
            check=True,
        )  # fmt: skip
        report = out.read()
    print(report, end="")
    return 0 if report.rstrip().endswith("exit 0") else 1
