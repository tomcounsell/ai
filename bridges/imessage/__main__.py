"""`python -m bridges.imessage run | --plist`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import plistlib
import sys
from pathlib import Path

LABEL = "com.valor.kernel.imessage"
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
    "VALOR_IMSG",
    "VALOR_INBOUND",
    "VALOR_SERVE_TICK_S",
)


def plist(*, python: str | None = None) -> bytes:
    from core.settings import settings

    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    env.update({k: os.environ[k] for k in PLIST_ENV if k in os.environ})
    log = Path(settings.log_dir) / "imessage.log"
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [
                settings.launcher,
                python or sys.executable,
                "-m",
                "bridges.imessage",
                "run",
            ],
            "WorkingDirectory": str(ROOT),
            "EnvironmentVariables": env,
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bridges.imessage")
    parser.add_argument("--plist", action="store_true", help="print the launchd job")
    sub = parser.add_subparsers(dest="verb")
    sub.add_parser("run", help="run the bridge")
    args = parser.parse_args(argv)

    if args.plist:
        sys.stdout.buffer.write(plist())
        return 0
    if args.verb == "run":
        from bridges.imessage import IMessageBridge
        from core import bridge, sentry

        sentry.init("imessage")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        asyncio.run(bridge.serve(IMessageBridge()))
        return 1  # serve returned: launchd restarts the job
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
