"""`python -m bridges.email run | keys | --plist`."""

import argparse
import asyncio
import logging
import os
import plistlib
import sys
from pathlib import Path

from core import credentials
from core.settings import settings

from .config import PASSWORD_COMMAND, PASSWORD_NAMES, SINCE_NAME, USER_NAMES

LABEL = "com.valor.email"
ROOT = Path(__file__).resolve().parent.parent.parent
PLIST_ENV = (
    "VALOR_PGHOST",
    "VALOR_PGPORT",
    "VALOR_DB",
    "VALOR_PG_PASSFILE",
    "VALOR_PROJECTS",
    "VALOR_LOG_DIR",
    "VALOR_MACHINE",
    "VALOR_DEFAULT_MACHINE",
    "VALOR_OPERATOR_TELEGRAM_ID",
    "VALOR_OPERATOR_EMAIL",
    "VALOR_OPERATOR_SLACK_IDS",
    "VALOR_OPERATOR_CHANNEL",
    "VALOR_OPERATOR_CHAT",
    "VALOR_INBOUND",
    "VALOR_SERVE_TICK_S",
    "VALOR_EMAIL_ADDRESS",
    "VALOR_EMAIL_SINCE",
    "VALOR_IMAP_HOST",
    "VALOR_IMAP_PORT",
    "VALOR_SMTP_HOST",
    "VALOR_SMTP_PORT",
    "VALOR_MAIL_CAFILE",
)


def plist(python: str | None = None, root: Path = ROOT) -> bytes:
    """The launchd job: the bridge kept alive from this checkout, started
    at load."""
    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    env.update({k: os.environ[k] for k in PLIST_ENV if k in os.environ})
    log = str(Path(settings.log_dir) / "email.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [
                settings.launcher,
                python or str(root / ".venv" / "bin" / "python"),
                "-m",
                "bridges.email",
                "run",
            ],
            "WorkingDirectory": str(root),
            "EnvironmentVariables": env,
            "KeepAlive": True,
            "RunAtLoad": True,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bridges.email")
    parser.add_argument("verb", nargs="?", choices=["run", "keys"])
    parser.add_argument("--plist", action="store_true", help="print the launchd job")
    args = parser.parse_args(argv)
    if args.plist:
        print(plist().decode(), end="")
        return 0
    if args.verb == "keys":
        status = credentials.copy_keys(settings.vault_env, settings.mail_keyfile, USER_NAMES)
        for name in PASSWORD_NAMES:  # held only in mail-keys, copied from the main Mac's
            try:
                credentials.read_key(settings.mail_keyfile, name, PASSWORD_COMMAND)
                status[name] = "kept"
            except credentials.MissingKey:
                status[name] = f"missing; copy the main Mac's mail-keys: {PASSWORD_COMMAND}"
        for name in [*USER_NAMES, *PASSWORD_NAMES]:
            print(f"{name}: {status[name]}")
        from bridges.meet.google import Account

        for who in Account.here()[1:]:  # another account's mailbox: its keys are typed in, never copied
            for name in [*USER_NAMES, *PASSWORD_NAMES, SINCE_NAME]:
                key = f"{name}.{who.email}"
                try:
                    credentials.read_key(settings.mail_keyfile, key)
                    print(f"{key}: kept")
                except credentials.MissingKey:
                    print(f"{key}: missing; that mailbox is not watched and sends from it fail")
        return 1 if any(v.startswith("missing") for v in status.values()) else 0
    if args.verb == "run":
        from core import sentry

        from . import EmailBridge, serve

        sentry.init("email")

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        try:
            asyncio.run(serve(EmailBridge()))
        except asyncio.CancelledError:
            pass
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
