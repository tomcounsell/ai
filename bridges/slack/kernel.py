"""The port, gathered from `core/` for the bridge.

The bridge reaches the kernel only through this one object. The tests
build it over the test database.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Kernel:
    Inbound: type
    Release: type
    ReactionDue: type
    Unknown: type
    Failed: type
    split_text: Any  # text -> posts within Slack's limit
    receive: Any
    recorded: Any
    lowest_ts: Any
    threads: Any
    root_of: Any
    claimed: Any
    owns: Any
    owned: Any
    catching: (
        Any  # channel -> each team whose catch a spec here lists, with "dm" (`/*`) and "channel" (`/#*`)
    )
    operators: tuple[str, ...]  # Tom's `<team>/<user>` ids, whose reactions are records
    conn: Any  # an async context manager giving one connection
    inbound_dir: str
    transcribe: Any  # attachment -> attachment, with its transcript when it is audio; blocks
    serve_tick_s: float
    desk: Any  # `core.desk_answer`: Tom's answers to Tom's Desk
    desk_chat: str | None  # Tom's Slack DM, when it is this Mac's operator chat


def from_core(dsn: str | None = None) -> Kernel:
    """The port; `dsn` names the database, the ledger when none."""
    from core import bridge, broker, db, desk_answer, intake
    from core.settings import settings

    @asynccontextmanager
    async def conn():
        c = await db.connect(dsn)
        try:
            yield c
        finally:
            await c.close()

    operator = intake.operator_chat() or ("", "")
    return Kernel(
        Inbound=intake.Inbound,
        Release=bridge.Release,
        ReactionDue=bridge.ReactionDue,
        Unknown=broker.Unknown,
        Failed=broker.Failed,
        split_text=lambda text: bridge.split_text("slack", text),
        receive=intake.receive,
        recorded=intake.recorded,
        lowest_ts=intake.lowest_ts,
        threads=intake.threads,
        root_of=intake.root_of,
        claimed=intake.claimed,
        owns=intake.owns,
        owned=intake.owned,
        catching=intake.catching,
        operators=settings.operator_slack_ids,
        conn=conn,
        inbound_dir=str(Path(settings.inbound_dir).expanduser()),
        transcribe=bridge.transcribe,
        serve_tick_s=settings.serve_tick_s,
        desk=desk_answer,
        desk_chat=operator[1]
        if operator[0] == "slack" and operator[1] in settings.operator_slack_ids
        else None,
    )


def key_dir() -> Path:
    """The kernel key directory: the one holding the database password
    file, which every sandbox profile denies."""
    from core.settings import settings

    return Path(settings.pg_passfile).expanduser().parent


def seen_path() -> Path:
    """Where each chat's next gap-fill pass starts."""
    return key_dir() / "slack-seen.json"


def keyfile() -> Path:
    """`SLACK_APP_TOKEN` and `SLACK_USER_TOKEN`, each under its team id."""
    return key_dir() / "slack-keys"
