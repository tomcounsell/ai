"""One `gws` call (Google Workspace's CLI), shared by the routines and the
to-do Sheet (`core/desk.py`): `gws <resource...> <method> --params JSON [--json BODY]`, as
an account's gws folder (`env`), its JSON output parsed."""

import asyncio
import json
import os
from typing import Any


class Failed(Exception):
    """gws did not do what was asked."""


async def call(
    gws: str,
    resource: tuple[str, ...],
    method: str,
    params: dict[str, Any],
    body: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """`gws *resource method`; `env` (an `Account.env`) over this process's."""
    argv = [gws, *resource, method, "--params", json.dumps(params)]
    if body is not None:
        argv += ["--json", json.dumps(body)]
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, **(env or {})},
        )
    except OSError as exc:
        raise Failed(f"gws: {exc}") from None
    out, err = await proc.communicate()
    text = out.decode(errors="replace")
    if proc.returncode != 0:
        said = (err.decode(errors="replace") or text).strip()[:300]
        raise Failed(f"gws {' '.join(resource)} {method}: {said}")
    return json.loads(text[text.index("{") :]) if "{" in text else {}
