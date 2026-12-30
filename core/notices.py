"""Reports: what the kernel and the tasks under it tell Valor's sessions.

Only a chat session speaks as Valor, and only by its own sends (Tom,
2026-11-01: "No routine or system should be impersonating you."; plan
`docs/plans/one-voice.md`). The kernel never posts: everything it has to
say is a report, one `child.reported` row on the session that hears it,
which tells its chat in its own words, or nothing.

`request(conn, task_id, kind=, about_key=, text=)` writes the report,
once per reporter (`from`, a task or a stream such as `updates`) and
`about_key` (the `events_one_report` index; a reporter's `notice.requested`
of the same key, from before 2026-11-01, counts as made). The session that
hears it (`hears`): the reporter's nearest ancestor that is a chat session;
else the operator chat's session (`intake.operator_session`). One that has
ended hands on to its chat's live session (`live`), opened only by
`request` and only for a project placed on this Mac: another Mac's chat is
never opened here, and its report is the operator session's. A chat
session hears its own reports (a send in doubt, a message it could not
bind), but its end goes to the next session of its chat only when it
ended with a message unanswered (`unanswered`: its own, or one an earlier
session of the chat handed on, so a message survives any number of ended
sessions); a session that ends holding only reports says nothing further. A `session` the caller names (a
`/update` reply, to its room's) is taken as given. With no session to hear
it, the row is written on the reporter itself, quiet, so the record holds it.

`child_id` names the reporter for the kinds a session acts on (`ACTED`: a
question, an end, a merge's report), so `tasks.reporting` and an exact
`stop` reach what they reached before; the kernel's own kinds (credential,
binding, rollout, update, disk, send in doubt) carry none.

A routine's result (`RESULTS` from background work, `tasks.routine_of`) is
`quiet`: it wakes no turn and is shown at the session's next one as a
routine result held in the record. A routine's
question wakes the session, as everything else does, and so does the
result of a routine's task started as a child of the session that hears it
(a weekly review's fix task under its project's dev room, or a `now`
one under the operator session when there is no dev room,
`routines/audit`): that room is where its findings go.

`owe(conn, task_id)` writes the reports a task's fold owes: its open
question (`question:<id>`; none to its project's board session, whose board
row carries it, `core/board.py`), and its end without a merge
(`ended:<row>`). `credential` is the push credential a merge needs, and
`report` the merge that landed (`report:<effect>`). A report whose text
Postgres jsonb refuses is written with kernel text in its place.

`shipped`, from `owe`, sends what shipped to the
project's product room too (its spec's `product_room`, or the spec listing
it in `projects`, `board.covering`; Tom, 2026-12-10, "Fix 2 yes": a dev
task's merge never reached the session keeping the Sheet): each merge's
`report`, and an end the working session decided `Done:`, of the last
`SHIPPED_WINDOW`, is requested again on that room's session (opened when
it has none) as `ops:<key>`, with `ops` and the reporter's `child_id`, so
the room may read, steer and stop it. None when the report was quiet, the
reporter is a chat session, no product room covers the project, or a
session of that room heard it. It runs on `serve`'s wake, never inside the
merge's transaction, so opening the room's session takes no lock there.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from core import ledger, machine
from core.machine import State

# The kinds whose reporter a session answers, steers and stops.
ACTED = ("question", "ended", "report", "review")
# A routine's results: quiet.
RESULTS = ("ended", "report")
# How far back a merge or delivery is still sent to the product room: the
# day before the rollout is caught up, and no older one replays.
SHIPPED_WINDOW = timedelta(days=1)


async def request(
    conn, task_id: str, *, kind: str, about_key: str, text: str, session: str | None = None, ops: bool = False,
    said: dict[str, Any] | None = None,
) -> str | None:
    """One report, on the session that hears it; its `about_key`, or None
    when the reporter already made it. `said` is the pair a desk answer is
    (`ledger.said`), kept on the row so the session can act `--from
    report:<about_key>`."""
    if await _made(conn, task_id, about_key):
        return None
    hearer = session or await hears(conn, task_id, kind, opening=True)
    from core import tasks

    try:
        b = await tasks.brief(conn, task_id)
    except KeyError:
        b = None
    payload: dict[str, Any] = {
        "from": task_id,
        "child_id": task_id if b is not None and kind in ACTED and task_id != hearer else None,
        "kind": kind,
        "about_key": about_key,
        "text": text,
    }
    if b is None:
        payload["stream"] = True
    if ops:
        payload["ops"] = True
    if said:
        payload["said"] = said
    if hearer is None or (
        b is not None and kind in RESULTS and b.parent_id != hearer and await _routine_result(conn, task_id)
    ):
        payload["quiet"] = True
    try:
        async with conn.transaction():
            written, why = await ledger.try_append(conn, hearer or task_id, "child.reported", payload)
            if written is None:
                await ledger.append(conn, hearer or task_id, "child.reported", {
                    **payload, "text": _unstorable(await headline(conn, task_id), kind), "unstorable": why})  # fmt: skip
    except psycopg.errors.UniqueViolation:
        return None
    return about_key


async def _made(conn, task_id: str, about_key: str) -> bool:
    """Whether the reporter made this report already: a `child.reported`
    naming it (by `from`, or by `child_id` before reports named their
    reporter), or a `notice.requested` of the kernel's notices before
    2026-11-01, which a bridge sent."""
    found = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE (type = 'child.reported' AND (payload @> %s OR payload @> %s)) "
            "OR (type = 'notice.requested' AND task_id = %s AND payload->>'about_key' = %s) LIMIT 1",
            (
                Jsonb({"from": task_id, "about_key": about_key}),
                Jsonb({"child_id": task_id, "about_key": about_key}),
                task_id,
                about_key,
            ),
        )
    ).fetchone()
    return found is not None


async def _routine_result(conn, task_id: str) -> bool:
    """Whether the task is a routine's work."""
    from core import tasks

    return await tasks.routine_of(conn, task_id) is not None


async def hears(conn, task_id: str, kind: str, *, opening: bool = False) -> str | None:
    """The session that hears the reporter's report (module docstring): the
    reporter itself when it is a chat session, else its nearest ancestor
    that is one, else the operator chat's session. A chat session that has
    ended hands on to its chat's live session (`live`); an `ended` report is
    heard only while a message is unanswered."""
    from core import intake, tasks

    try:
        b = await tasks.brief(conn, task_id)
    except KeyError:
        return await intake.operator_session(conn)
    if b.chat:
        if kind == "ended":
            if await unanswered(conn, task_id, await ledger.read(conn, task_id)) is None:
                return None
            return await live(conn, b, opening=opening, ended=True)
        return await live(conn, b, opening=opening)
    while b.parent_id is not None:
        b = await tasks.brief(conn, b.parent_id)
        if b.chat:
            return await live(conn, b, opening=opening)
    return await intake.operator_session(conn)


def _spec(b) -> Any:
    from core import workspace

    try:
        return workspace.Spec.load(b.project["name"]) if b.project else None
    except workspace.Refused, FileNotFoundError:
        return None


async def live(conn, b, *, opening: bool = False, ended: bool = False) -> str | None:
    """The live session of chat session `b`'s chat: `b` while it is open
    (`ended` False). Once it has ended, the chat's open session; with none,
    one opened (`opening`, `request`'s) or else `b` itself, read but never
    opened (`record.waits` reads its hearer). Never one of a chat whose
    project is placed on another Mac: that report is the operator session's
    here, or None where this Mac has none."""
    from core import intake, tasks

    if not ended and machine.fold(await ledger.read(conn, b.id)).state not in tasks.TERMINAL:
        return b.id
    spec = _spec(b)
    if spec is not None and not spec.placed_here:
        return await intake.operator_session(conn)
    found = await intake.chat_session(conn, b.chat["channel"], b.chat["chat_id"])
    if found is not None:
        return found
    if opening:
        return await intake.session_for(conn, b.chat["channel"], b.chat["chat_id"], spec)
    return None if ended else b.id


async def owe(conn, task_id: str) -> list[str]:
    """Request every report the task's fold owes. Returns the new keys. A
    Meet call's session owes none: its call reports to the chat that asked
    for it (`core/call.py`)."""
    rows = await ledger.read(conn, task_id)
    f = machine.fold(rows)
    if f.legacy or f.calibration or f.state is State.STOPPED:
        return []
    if any(r["type"] == "task.started" and "call" in r["payload"] for r in rows[:1]):
        return []
    if f.state is State.MERGED:
        return await shipped(conn, task_id, f, rows)
    made: list[str | None] = []
    from core import board

    if f.state is State.WAITING and f.open_question and not await board.here(conn, task_id):
        asked = next(
            (r for r in rows if r["type"] == "question.asked"
             and r["payload"].get("question_id") == f.open_question),
            None,
        )  # fmt: skip
        if asked is not None:
            head, question = await headline(conn, task_id), str(asked["payload"].get("text", ""))
            made.append(
                await request(
                    conn,
                    task_id,
                    kind="question",
                    about_key=f"question:{f.open_question}",
                    text="\n\n".join([lead(head, "I have a question for you."), question]),
                )
            )
    ended = f"ended:{(f.entry or {}).get('id')}"
    if f.state is State.ENDED and f.entry is not None and not await _made(conn, task_id, ended):
        said = await unanswered(conn, task_id, rows)
        made.append(
            await request(
                conn,
                task_id,
                kind="ended",
                about_key=ended,
                text=ended_text(f, await headline(conn, task_id), said),
            )
        )
    if f.state is State.ENDED and f.entry is not None and f.entry["type"] == "task.ended":
        p = f.entry["payload"]
        if p.get("kind") == "decided" and _done(p.get("text")):
            made += await shipped(conn, task_id, f, rows)
    return [m for m in made if m]


async def shipped(conn, task_id: str, f: machine.Fold, rows: list[dict[str, Any]]) -> list[str]:
    """Send the merge's reports, or the `Done:` end's, to the project's
    product room too (module docstring). The cheap skips come first, the
    spec next, and the room's session last, so a report already sent opens
    no session."""
    since = datetime.now(UTC) - SHIPPED_WINDOW
    entry = next((r for r in rows if f.entry is not None and r["id"] == f.entry["id"]), None)
    if entry is None or entry["at"] < since:
        return []
    key = "report:%" if f.state is State.MERGED else f"ended:{entry['id']}"
    reports = await (
        await conn.execute(
            "SELECT task_id, payload FROM events WHERE type = 'child.reported' AND payload @> %s "
            "AND payload->>'about_key' LIKE %s AND at >= %s ORDER BY id",
            (Jsonb({"from": task_id}), key, since),
        )
    ).fetchall()
    owed = [
        (h, p)
        for h, p in reports
        if not p.get("quiet") and not await _made(conn, task_id, f"ops:{p['about_key']}")
    ]
    if not owed:
        return []
    from core import board, intake, tasks

    b = await tasks.brief(conn, task_id)
    spec = None if b.chat else board.covering((b.project or {}).get("name"), "product_room")
    if spec is None or spec.product_room is None:
        return []
    channel, _, chat_id = spec.product_room.partition(":")
    made: list[str | None] = []
    for hearer, p in owed:
        heard = (await tasks.brief(conn, hearer)).chat or {}
        if (heard.get("channel"), heard.get("chat_id")) == (channel, chat_id):
            continue
        session = await intake.session_for(conn, channel, chat_id, spec)
        made.append(
            await request(
                conn, task_id, kind=p["kind"], about_key=f"ops:{p['about_key']}", text=p["text"],
                session=session, ops=True,
            )
        )  # fmt: skip
    return [m for m in made if m]


def _done(text: str | None) -> bool:
    """Whether a working session's decided end says the work is done."""
    return str(text or "").lstrip().lower().startswith("done:")


async def unanswered(
    conn, task_id: str, rows: list[dict[str, Any]], *, people: bool = False
) -> dict[str, Any] | None:
    """The message a chat session has not answered: its latest
    `message.steered`, or the message an earlier session of the same chat
    ended without answering and handed on (its `ended` report), when no
    turn collected after it went through. So a message survives any number
    of sessions that end on it. None for a task that is no chat session.
    With `people`, a message another chat's session handed on (`handed_on`)
    is passed over: it was never said in this chat, so nobody here waits on
    it (the usage-limit notice, `core/limit.py`)."""
    from core import tasks

    chat = (await tasks.brief(conn, task_id)).chat
    if not chat:
        return None
    for r in reversed(rows):
        p = r["payload"]
        if r["type"] == "turn.collected" and p.get("verdict") != "failed":
            return None
        if r["type"] == "message.steered" and not (people and p.get("handed_on")):
            return p
        if r["type"] == "child.reported" and p.get("kind") == "ended" and p.get("child_id"):
            try:
                earlier = await tasks.brief(conn, p["child_id"])
            except KeyError:
                continue
            if earlier.chat == chat:
                return await unanswered(conn, earlier.id, await ledger.read(conn, earlier.id), people=people)
    return None


def short(instruction: str | None, limit: int = 80) -> str | None:
    """A task's request as a notice names it: the first line with words on
    it, cut on a word at `limit` characters with `...`."""
    line = next((s.strip() for s in (instruction or "").splitlines() if s.strip()), "")
    if not line:
        return None
    if len(line) <= limit:
        return line
    cut = line[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:.") or line[: limit - 3]
    return cut + "..."


async def headline(conn, task_id: str) -> str | None:
    """The task's request, shortened; None for a task with no Brief (or an
    id that names no task, such as the channel a failed binding falls back
    to), and for a chat session, whose instruction is its opening, not a
    request, and whose notices go to the chat it serves (Wingtip Flowers'
    ended notice, 2026-10-19, quoted "You are in the wingtip team
    chat...")."""
    from core import tasks

    try:
        b = await tasks.brief(conn, task_id)
    except KeyError:
        return None
    return None if b.chat else short(b.instruction)


def lead(head: str | None, sentence: str) -> str:
    """`sentence` opened with the task's request, so Tom knows which work it
    is about without an id; capitalised when there is no request to name."""
    if head:
        return f'On "{head}": {sentence}'
    return sentence[:1].upper() + sentence[1:]


def note(summary: str | None) -> str | None:
    """The note to Tom a turn wrote at the top of `done.md`: its text above
    its first line that is exactly `---`. None when there is no such line or
    nothing above it; the report below is never the note."""
    lines = str(summary or "").splitlines()
    at = next((i for i, line in enumerate(lines) if line.rstrip() == "---"), None)
    if at is None:
        return None
    return "\n".join(lines[:at]).strip() or None


# A check or state, as a report names the step that kept failing.
STEPS = {"test": "its tests", "review": "its review", "docs": "its documentation check"}
# Why a merge that ended the task did not land (`verdicts.merge_failure`;
# a moved target rebases, it never ends one).
MERGE_WHY = {
    "refused": "the merge was refused, and trying again would get the same answer",
    "rules": "GitHub's rules for the repository refused a direct push to its branch, so the project has to "
    'land its work through a pull request (merge = "pr" in its project file)',
    "transient": "the merge kept failing on errors from GitHub or the network",
}


def ended_text(f: machine.Fold, head: str | None, said: dict[str, Any] | None = None) -> str:
    """The report owed when a task ends without merging: why it stopped,
    in Valor's words when the working session decided it, in plain words
    for the kernel's own reasons (the raw error stays on `task.ended`), and
    what was built. A chat session whose steps kept failing on a message
    (`said`, `unanswered`) tells its chat's next session which message went
    unanswered, so that session answers it."""
    entry = f.entry or {}
    p = entry.get("payload") or {}
    built = note((f.delivery or {}).get("summary"))
    kind = p.get("kind") if entry.get("type") == "task.ended" else "rounds"
    parts: list[str | None]
    if kind == "step" and said is not None:
        quoted = short(said.get("text"), 200)
        return (
            f"The session before you in this chat failed {p.get('tries') or 'several'} times in a row on "
            f"message {said.get('message_id')}"
            + (f' ("{quoted}")' if quoted else "")
            + " and sent nothing. It is unanswered: answer it."
        )
    if kind == "decided":
        text = str(p.get("text") or "")
        done = _done(text)
        why = "This is done; nothing needed merging." if done else "I stopped this work without merging it."
        parts = [lead(head, why), text]
    elif kind == "rounds":
        parts = [
            lead(
                head,
                "I stopped this work without merging it: after its last round it still did not "
                "pass its checks.",
            ),
            built and f"What was built: {built}",
        ]
    elif kind == "step":
        what = STEPS.get(p.get("check") or "", "one of its steps")
        parts = [
            lead(head, f"I stopped this work: {what} failed {p.get('tries') or 'several'} times in a row."),
            built and f"What was built before it: {built}",
        ]
    elif kind == "provision":
        parts = [
            lead(
                head,
                "I stopped this work before it began: I could not set up a copy of the project for it "
                f"to work in, after {p.get('tries') or 'several'} tries.",
            ),
        ]
    elif kind == "merge":
        why = MERGE_WHY.get(p.get("why") or "")
        parts = [
            lead(
                head,
                "I stopped this work: it passed its checks, but I could not merge it"
                + (f": {why}." if why else ".")
                + " The work stays on its branch.",
            ),
            built and f"What was built: {built}",
        ]
    else:
        parts = [lead(head, "I stopped this work without merging it."), built and f"What was built: {built}"]
    return "\n\n".join(x for x in parts if x)


async def credential(conn, task_id: str, sha: str, *, missing: bool, said: str = "") -> str | None:
    """Report the push credential a merge needs, once per candidate: the
    one merge failure only Tom can resolve, which wakes the session. `missing` tells a token not
    set up from one GitHub refused, and `said` (the push's error) one that
    lacks the `workflow` scope, since each fix differs. The merge is tried
    again on its own once the credential is in place."""
    from tools.push_branch import WORKFLOW_SCOPE

    if missing:
        why = "no GitHub push token is set up on this machine."
    elif WORKFLOW_SCOPE in said:
        why = (
            "the change touches .github/workflows, and GitHub refuses that from the push token on this "
            "machine, which lacks the `workflow` scope. Tom can add the scope to the token."
        )
    else:
        why = (
            "GitHub refused the push token on this machine; it may have expired or lost access to "
            "this repository."
        )
    text = "\n\n".join(
        [
            lead(await headline(conn, task_id), f"it is ready to merge, but I cannot push it: {why}"),
            "Once a working token is in place I merge it on my own.",
        ]
    )
    return await request(conn, task_id, kind="credential", about_key=f"credential:{sha}", text=text)


async def report(conn, task_id: str, effect: dict[str, Any]) -> str | None:
    """The `report` a merge that landed owes, inside the caller's
    transaction; None for any other effect. Only a chat session sends, and
    it knows what it sent."""
    if effect.get("action_type") != "merge":
        return None
    payload = effect.get("payload") or {}
    f = machine.fold(await ledger.read(conn, task_id))
    branch = payload.get("target_branch") or effect.get("target")
    built = note((f.delivery or {}).get("summary"))
    text = "\n\n".join(
        x for x in (lead(await headline(conn, task_id), f"it is done and merged into {branch}."), built) if x
    )
    return await request(conn, task_id, kind="report", about_key=f"report:{effect['effect_id']}", text=text)


def _unstorable(head: str | None, kind: str) -> str:
    """A report's text when Postgres jsonb refuses the one rendered: kernel
    words only, so the session still hears of it; the row's `unstorable`
    holds Postgres's reason."""
    what = kind.replace("_", " ")
    return lead(
        head,
        f"I had a {what} report about this work that I could not store, so this note "
        "stands in for it. The record of the work holds what it is about.",
    )
