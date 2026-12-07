"""`python -m bridges.whatsapp run | pair --phone N [--qr PNG] | install | --plist`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.valor.kernel.whatsapp"
ROOT = Path(__file__).resolve().parents[2]
# Settings a launchd job needs in its environment.
PLIST_ENV = (
    "VALOR_PGHOST",
    "VALOR_PGPORT",
    "VALOR_DB",
    "VALOR_PG_PASSFILE",
    "VALOR_MACHINE",
    "VALOR_DEFAULT_MACHINE",
    "VALOR_PROJECTS",
    "VALOR_OPERATOR_CHANNEL",
    "VALOR_OPERATOR_CHAT",
    "VALOR_INBOUND",
    "VALOR_SERVE_TICK_S",
)


def plist(*, python: str | None = None) -> bytes:
    from core.settings import settings

    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "VALOR_NODE": settings.node}
    env.update({k: os.environ[k] for k in PLIST_ENV if k in os.environ})
    log = Path(settings.log_dir) / "whatsapp.log"
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [
                settings.launcher,
                python or sys.executable,
                "-m",
                "bridges.whatsapp",
                "run",
            ],
            "WorkingDirectory": str(ROOT),
            "EnvironmentVariables": env,
            "RunAtLoad": True,
            "KeepAlive": True,
            # An unpaired child exits at once: launchd tries again no more
            # than once a minute.
            "ThrottleInterval": 60,
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bridges.whatsapp")
    parser.add_argument("--plist", action="store_true", help="print the launchd job")
    sub = parser.add_subparsers(dest="verb")
    sub.add_parser("run", help="run the bridge")
    sub.add_parser("install", help="npm ci for the child, when its packages are not from its lockfile")
    pair = sub.add_parser(
        "pair", help="link this Mac to Valor's WhatsApp: prints a code to type on the phone"
    )
    pair.add_argument("--phone", required=True, help="Valor's own number, with its country code")
    pair.add_argument("--qr", help="also write each QR code to this PNG")
    args = parser.parse_args(argv)

    if args.plist:
        sys.stdout.buffer.write(plist())
        return 0
    if args.verb == "install":
        from bridges.whatsapp import install

        print("installed" if install() else "current")
        return 0
    if args.verb == "pair":
        from bridges.whatsapp import CHILD, auth_dir
        from core.settings import settings

        extra = ["--qr", args.qr] if args.qr else []
        cmd = [settings.node, str(CHILD / "wa.mjs"), "pair", "--auth", str(auth_dir()), "--phone", args.phone]
        return subprocess.run([*cmd, *extra], check=False).returncode
    if args.verb == "run":
        from bridges.whatsapp import WhatsAppBridge
        from core import bridge, sentry

        sentry.init("whatsapp")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        asyncio.run(bridge.serve(WhatsAppBridge()))
        return 1  # serve returned: launchd restarts the job
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
