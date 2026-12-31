"""The `pages` routine (docs/memory.md, People; Tom, 2026-12-30: "a
scheduled pruner should compact those sheets so they can't grow
indefinitely"): weekly, each project placed on this Mac has the page of
each person over `memory.LIMIT` tokens compacted (`memory.compact`), on
light-seat calls metered on one run task (`routines.Words`). Each note it
writes supersedes the facts it came from, which stay in the ledger, so
`valor-record fact unmerge` undoes one. The watch writes the changed pages
again on its next run.
"""

from collections.abc import Callable
from typing import Any

from core import memory, routines, workspace
from core.routines import Context, Ran


def _line(spec: workspace.Spec, d: dict[str, Any]) -> str:
    said = f"{spec.name}: {d['person']} {d['before']} -> {d['after']} tokens, {d['notes']} notes"
    if d["refused"]:
        said += f", {len(d['refused'])} refused ({d['refused'][0]})"
    if d["error"]:
        said += f", call failed: {d['error']}"
    if d["after"] > memory.LIMIT:
        said += f", still over {memory.LIMIT}"
    return said


def runner(*, projects: Callable[[], list[workspace.Spec]] = workspace.Spec.here, word=None):
    """The `pages` runner; tests give their own projects and `word` (given
    the run's context, called `(text, system)`)."""

    async def run(ctx: Context) -> Ran:
        say = (
            word(ctx)
            if word is not None
            else routines.Words(ctx, memory.COMPACTING, "compact the pages on people")
        )
        lines, over = [], False
        try:
            for spec in projects():
                try:
                    done = await memory.compact(
                        ctx.conn, spec, lambda system, text: say(text, system=system),
                        source=f"task:{ctx.objective}", since=ctx.now.isoformat(),
                    )  # fmt: skip
                except memory.Unavailable as exc:
                    return Ran(None, "failed", f"memory unread: {exc}")
                for d in done:
                    lines.append(_line(spec, d))
                    over = over or d["after"] > memory.LIMIT
        finally:
            if isinstance(say, routines.Words):
                await say.close()
        if not lines:
            return Ran(None, "nothing_due", f"no page over {memory.LIMIT} tokens")
        return Ran(getattr(say, "run_id", None), "failed" if over else "finished", "\n".join(lines))

    return run
