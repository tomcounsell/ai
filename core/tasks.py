"""The task record, its Brief, stop, and status.

A task is one JSONB document holding its Brief, written once, plus the
events that name it. Its state is `machine.fold` over the events, never a
stored field, so a stop at any instant leaves nothing to reconcile between
the two.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core import corrections, git, ledger, machine, memory, outcomes, persona, record, workspace
from core.settings import EFFORT, resolve_model, settings

EFFECT_RANK = {"read": 0, "propose": 1, "act": 2}

STOP_CHANNEL = "valor_stop"


@dataclass(frozen=True)
class Brief:
    """What the kernel commits to when a task starts.

    `max_effect_class` is the ceiling no effect under this task may exceed.

    `workspace` is the directory a turn works in, `model` the model it runs
    (by default the light seat's pinned id, never an alias),
    `harness_name` the harness that runs it (`claude_code`, `pi` or `codex`), and
    `harness` the harness's own settings for the task (its isolation).
    `target_branch` is the branch a merge
    lands on, `origin_url` the absolute push URL of the workspace's origin
    as it was at start (the merge goes there, whatever the workspace's
    config says later), and `base_sha` the workspace's head at start; all
    three come from `resolve_workspace`, or from `core.workspace` for a task
    the kernel provisioned. For such a task `mirror` is the kernel mirror
    (the bare repository only the kernel writes, which the merge predicate
    and the merge read), `push_url` where `push_branch` goes (the task's own
    bare origin), and `project` the project spec as it was at start, with
    the task's service ports.

    `parent_id` names the task this one is a child of (None for a root; a
    document written before the tree loads as one). A Brief is written
    once, so a node's parent and ceiling never change.

    `routine` names the routine a task belongs to (its objective, its runs,
    and what they start). It makes the task, and every task under it, background work
    (`background`): the kernel runs Tom's tasks first.

    `chat` (`{"channel", "chat_id"}`) makes the task that chat's chat
    session (`core/intake.py`, `core/session.py`).

    `context` is the few lines a chat session wrote for a task it started
    (`task.start`, `tools/chat_tasks.py`): where it came from and what that
    room allows and forbids that bears on the work. Every turn of the task
    renders it as `Context:`.
    """

    instruction: str
    max_effect_class: str = "act"
    workspace: str | None = None
    model: str = resolve_model("frontier")
    harness_name: str = "claude_code"
    harness: dict[str, Any] = field(default_factory=dict)
    effort: str | None = None
    target_branch: str | None = None
    origin_url: str | None = None
    base_sha: str | None = None
    mirror: str | None = None
    push_url: str | None = None
    project: dict[str, Any] | None = None
    parent_id: str | None = None
    routine: str | None = None
    chat: dict[str, str] | None = None
    context: str | None = None
    id: str = field(default_factory=ledger.new_id)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def __post_init__(self):
        if self.max_effect_class not in EFFECT_RANK:
            raise ValueError(f"unknown effect class {self.max_effect_class!r}")

    @classmethod
    def load(cls, body: dict[str, Any]) -> Brief:
        """A stored Brief, from the fields this dataclass has. A document
        written when the Brief had a field it no longer has (`mode`, before
        the judge ran, or the money figure tasks once started with) still
        loads; no document is rewritten."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in body.items() if k in known})


class TaskStopped(RuntimeError):
    pass


class WorkspaceRefused(ValueError):
    pass


def resolve_workspace(workspace: str | None, target_branch: str | None = None) -> dict[str, str | None]:
    """Where a task's merge goes, read once at start, before any turn can
    touch the workspace's config: origin's push URL (absolute), the target
    branch (given, or the branch origin's HEAD names), and the workspace's
    head. A workspace on a detached HEAD is refused; so is an origin whose
    HEAD names no branch when none is given. A directory that is not a git
    repository, or has no origin, gives what it can."""
    try:
        if not git.is_repo(workspace):
            return {}
    except git.GitError as exc:
        raise WorkspaceRefused(str(exc)) from None
    if git.branch(workspace) is None:
        raise WorkspaceRefused(f"{workspace} is on a detached HEAD; check out a branch first")
    found: dict[str, str | None] = {"base_sha": git.head(workspace)}
    try:
        url = git.push_url(workspace)
    except git.GitError:
        return found
    try:
        target = target_branch or git.remote_head(workspace, url)
    except git.GitError as exc:
        raise WorkspaceRefused(f"cannot read origin's HEAD ({url}): {exc}") from None
    if target is None:
        raise WorkspaceRefused(f"origin ({url}) has no HEAD branch; pass --target-branch")
    return {**found, "origin_url": url, "target_branch": target}


class CeilingRefused(ValueError):
    """A child asked for an effect ceiling above its parent's."""


def child_ceiling(parent_ceiling: str, requested: str | None) -> str:
    """A child's effect ceiling: its parent's when none is asked for, the
    one asked for when it ranks at or below the parent's. One above is
    refused in full, never clipped to one that fits."""
    if requested is None:
        return parent_ceiling
    if requested not in EFFECT_RANK:
        raise ValueError(f"unknown effect class {requested!r}")
    if EFFECT_RANK[requested] > EFFECT_RANK[parent_ceiling]:
        raise CeilingRefused(
            f"a child may not have the ceiling {requested}: its parent's ceiling is {parent_ceiling}"
        )
    return requested


async def start(
    conn,
    brief: Brief,
    *,
    marker: dict[str, Any] | None = None,
    by: str = "tom",
    via: str = "the command line",
    role_played: bool = False,
) -> str:
    """Write the task document and its first event in one transaction. The
    task starts in `judge`; the judge runner decides it. A Brief naming a
    parent starts through `start_child`, its ceiling the one asked for.
    `marker` is laid into `task.started` as `start_child`'s is (`{"sdlc": 1}`
    when None); a root with `{"objective": NAME}` is a routine's objective."""
    if brief.parent_id is not None:
        given = asdict(brief)
        parent_id, ceiling = given.pop("parent_id"), given.pop("max_effect_class")
        return await start_child(
            conn, parent_id, ceiling=ceiling, marker=marker, by=by, via=via, role_played=role_played, **given
        )
    marker = {"sdlc": 1} if marker is None else dict(marker)
    async with conn.transaction():
        await _write(conn, brief, marker, ledger.provenance(by, via, role_played))
    return brief.id


async def _write(conn, brief: Brief, marker: dict[str, Any], provenance: dict[str, Any]) -> None:
    """The task document and its `task.started`: the marker's fields, then
    the kernel's, which a marker never overrides."""
    await conn.execute(
        "INSERT INTO documents (kind, id, body) VALUES ('task', %s, %s)",
        (brief.id, Jsonb(asdict(brief))),
    )
    await ledger.append(
        conn,
        brief.id,
        "task.started",
        {
            **marker,
            **({"parent_id": brief.parent_id} if brief.parent_id is not None else {}),
            "instruction": brief.instruction,
            "max_effect_class": brief.max_effect_class,
            "target_branch": brief.target_branch,
            "origin_url": brief.origin_url,
            "base_sha": brief.base_sha,
            "provenance": provenance,
        },
    )


async def start_child(
    conn,
    parent_id: str,
    *,
    ceiling: str | None = None,
    marker: dict[str, Any] | None = None,
    by: str = "tom",
    via: str = "the command line",
    role_played: bool = False,
    **brief_fields: Any,
) -> str:
    """Start a child of `parent_id`, in one transaction under the tree's
    lock. Its ceiling is `child_ceiling(parent's, ceiling)`; its workspace
    and `harness` are what `brief_fields` give, never
    the parent's. `marker` is laid into `task.started` (`{"sdlc": 1}` when
    None, so a child is an SDLC task by default). Refused, with nothing
    written: an unknown parent (`UnknownParent`), a calibration parent or a
    marker carrying `calibration` (`CalibrationTask`: stop cannot walk
    through one), a parent fenced by a stop (`TaskStopped`), and a ceiling
    above the parent's (`CeilingRefused`)."""
    marker = {"sdlc": 1} if marker is None else dict(marker)
    if "calibration" in marker:
        raise CalibrationTask("a calibration task cannot be a child; stop cannot walk through one")
    async with conn.transaction():
        await lock_tree(conn, parent_id)
        try:
            parent = await brief(conn, parent_id)
        except KeyError:
            raise UnknownParent(f"no task {parent_id}") from None
        if await is_calibration(conn, parent_id):
            raise CalibrationTask(f"task {parent_id} is a calibration task; it cannot be a parent")
        fence = await fenced_by(conn, parent_id)
        if fence is not None:
            raise TaskStopped(
                f"task {parent_id} is stopped"
                if fence == parent_id
                else f"task {parent_id} is under stopped task {fence}"
            )
        child = Brief(
            **brief_fields,
            parent_id=parent_id,
            max_effect_class=child_ceiling(parent.max_effect_class, ceiling),
        )
        await _write(conn, child, marker, ledger.provenance(by, via, role_played))
    return child.id


async def start_calibration(
    conn,
    site: str,
    *,
    by: str = "tom",
    via: str = "python -m core calibrate",
    detail: dict[str, Any] | None = None,
) -> str:
    """A calibration task: a document and a `task.started` carrying the site
    its judgement calls are metered on, and no `sdlc` marker. It folds as
    `calibration`, and every SDLC writer refuses it, so it is a task that
    only meters. `detail` is merged into the `task.started` payload (its
    `instruction`, when given, names the task); `via` is the command its
    provenance records."""
    detail = dict(detail or {})
    b = Brief(instruction=detail.pop("instruction", f"calibrate {site}"), max_effect_class="read")
    async with conn.transaction():
        await conn.execute(
            "INSERT INTO documents (kind, id, body) VALUES ('task', %s, %s)", (b.id, Jsonb(asdict(b)))
        )
        await ledger.append(
            conn,
            b.id,
            "task.started",
            {
                **detail,
                "calibration": site,
                "instruction": b.instruction,
                "max_effect_class": "read",
                "provenance": ledger.provenance(by, via, False),
            },
        )
    return b.id


async def is_calibration(conn, task_id: str) -> bool:
    row = await (
        await conn.execute(
            "SELECT payload->>'calibration' FROM events WHERE task_id = %s AND type = 'task.started' LIMIT 1",
            (task_id,),
        )
    ).fetchone()
    return bool(row and row[0])


class UnknownParent(LookupError):
    """A child's start named a parent with no Brief."""


class CalibrationTask(LookupError):
    """An SDLC writer was pointed at a calibration task."""


async def brief(conn, task_id: str) -> Brief:
    row = await (
        await conn.execute("SELECT body FROM documents WHERE kind = 'task' AND id = %s", (task_id,))
    ).fetchone()
    if row is None:
        raise KeyError(task_id)
    body = row[0]
    # A task started by message is provisioned after it starts, by a kernel
    # job; what that made is a row, laid over the document written at start.
    # The latest workspace row wins: a reclaim's removal, or a provisioning.
    made = await (
        await conn.execute(
            "SELECT type, payload->'fields' FROM events WHERE task_id = %s "
            "AND type IN ('workspace.provisioned', 'workspace.removed') ORDER BY id DESC LIMIT 1",
            (task_id,),
        )
    ).fetchone()
    kind, made = made or (None, None)
    if kind == "workspace.removed":
        # Reclaimed: no workspace until the kernel provisions one again.
        body = {k: v for k, v in body.items() if k not in ("workspace", "mirror")}
    elif made is not None:
        # Provisioning remakes `project` from the spec; a key the spec does
        # not own, given at start (`chat`, `tools/chat_tasks.py`), stays.
        project = {**(body.get("project") or {}), **(made.get("project") or {})}
        body = {**body, **made, **({"project": project} if project else {})}
    return Brief.load(body)


def turn_model(b: Brief) -> str:
    """The model a working-session turn of `b` runs: the `chat` seat's for a
    chat session, whatever model its Brief was written with (Tom,
    2026-11-16), else the Brief's own. A call's worker is a fresh turn and
    keeps the Brief's."""
    return resolve_model("chat") if b.chat else b.model


def turn_effort(b: Brief) -> str | None:
    """The effort a working-session turn of `b` runs at: the `chat` entry's
    for a chat session, read each turn as `turn_model` is, else the level
    the task started with. A call's worker keeps the Brief's, as for its
    model."""
    return EFFORT.get("chat") if b.chat else b.effort


def stage_text(state: machine.State | str) -> str | None:
    """The stage file for a state (or a check's name), or None for one no
    turn runs in."""
    name = state.value if isinstance(state, machine.State) else str(state)
    path = Path(settings.stages_dir) / f"{name}.md"
    return path.read_text().strip() if path.is_file() else None


# The project whose repository is Valor's own code (its skills, tools, kernel).
VALOR = "valor"


def repos(name: str | None) -> str | None:
    """The chat's repositories, for a chat session of a project: its own
    first, each project its spec lists in `projects`, and, for any project
    but Valor's own, `VALOR` (when its spec loads), with how `valor-record
    act start --project` chooses one. Valor's code is listed everywhere
    since a room on another project had no route to it: told to land a
    skill fix "on the current main of ~/src/ai", a client project's task
    committed onto a Mac's live checkout, and every update there
    failed for three days (2026-11-21). None for no project, a spec that
    does not load, or a project with nothing beside its own."""
    try:
        own = workspace.Spec.load(name) if name else None
    except workspace.Refused:
        return None
    if own is None:
        return None
    listed = [(p, workspace.Spec.load(p).repo) for p in own.projects]
    valor = None
    if own.name != VALOR and VALOR not in own.projects:
        try:
            valor = workspace.Spec.load(VALOR)
        except workspace.Refused:
            valor = None
    if valor is not None:
        listed.append((VALOR, valor.repo))
    if not listed:
        return None
    found = [f"{own.name} ({own.repo})", *(f"{p} ({repo})" for p, repo in listed)]
    text = (
        "; ".join(found) + f". A task starts under {own.name} unless `valor-record act start --project` "
        "names another of these; pick the one the request is about, and ask in the chat when it is unclear."
    )
    if valor is not None:
        text += (
            f" A change to Valor's own code (its skills, tools or kernel) is a task under `--project {VALOR}`, "
            "whose merge reaches every Mac by its update; never commit in a Mac's live checkout of it "
            "(`~/src/ai`), which stops that Mac's updates."
        )
    return text


def channel_text(offered: list[str], name: str = "channel.md") -> str:
    effects = "\n".join(f"  - {line}" for line in offered) or "  - none"
    return (Path(settings.stages_dir) / name).read_text().strip().replace("{effects}", effects)


def email_cc(name: str | None) -> tuple[str, ...]:
    """The project's `email_cc` but Valor's own address, read now; none for
    no project or a spec that does not load (its send says why,
    `session._copy`)."""
    try:
        listed = workspace.Spec.load(name).email_cc if name else ()
    except workspace.Refused:
        return ()
    return tuple(a for a in listed if a != settings.email_address.lower())


def client_op(name: str | None) -> tuple[str, str] | None:
    """The project's client's own 1Password service account, from
    `op-token.<client>` beside `claude-token` in the kernel key directory:
    the variable a turn has it in, `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>`, and
    the token. None for no project, no client, no file, or a spec that does
    not load. Valor's own `OP_SERVICE_ACCOUNT_TOKEN` is never replaced."""
    try:
        client = workspace.Spec.load(name).client if name else None
    except workspace.Refused:
        return None
    path = Path(settings.claude_token_file).with_name(f"op-token.{client}")
    if not (client and path.is_file()):
        return None
    return client_op_var(client), path.read_text().strip()


def client_op_var(client: str) -> str:
    """The variable a client's own 1Password token is in on its turns."""
    return "OP_SERVICE_ACCOUNT_TOKEN_" + re.sub(r"[^A-Z0-9]", "_", client.upper())


def tool_servers(spec: workspace.Spec | None) -> dict:
    """The MCP servers of the accessory tools the project's spec names
    (`tools`, read live each turn by `_turn_for`): each `tools/<tool>/mcp.json`'s
    `mcpServers`, with `{dir}` its directory, `{op_token}` the variable the
    client's 1Password token is in (`client_op_var`, named whether or not
    the token is there yet), and each of the tool's settings by its name.
    Empty for no spec."""
    servers = {}
    for tool, opts in (spec.tools if spec else {}).items():
        here = workspace.TOOLS_DIR / tool
        fill = {"dir": str(here), "op_token": client_op_var(spec.client or ""), **opts}
        text = (here / "mcp.json").read_text()
        for key, value in fill.items():
            text = text.replace("{" + key + "}", json.dumps(value)[1:-1])
        servers.update(json.loads(text)["mcpServers"])
    return servers


def role_text(name: str) -> str:
    """The guidance of the role Valor plays in a chat (`intake.role`); a
    role with no file raises `FileNotFoundError`."""
    return (Path(settings.stages_dir) / "roles" / f"{name}.md").read_text().strip()


def verdict_text() -> str:
    return (Path(settings.stages_dir) / "verdict.md").read_text().strip()


async def dispatch(
    conn,
    task_id: str,
    state: machine.State | None = None,
    *,
    fresh: str | None = None,
    offered: Sequence[str] = (),
    compaction: bool = False,
) -> dict[str, Any]:
    """The text a turn receives: the persona first (`persona/`, rendered
    now from the kernel's own checkout, never from the workspace), then the
    Brief: the task's commitments (with the `Context:` its starting chat
    session wrote, when it has one, and its project's `Email CC:`, read
    now, when it lists one) plus every
    correction in force, rendered from the ledger now, then what memory
    recalls for it (`core.memory.recall`; none for a fresh session), and the
    memory index of each other chat session of its project (`core.record.memories`) and
    its project's latest nightly summary (`core.record.summary`; neither for a fresh session), never from a copy
    made when the task started, and for a task with a workspace, how the
    turn reaches Tom (`skills/sdlc/channel.md`, listing `offered`, the
    usage lines of the task's own performers) and the stage file for the state the task
    is in (`skills/sdlc/<state>.md`); a chat session gets `skills/sdlc/converse.md`
    in place of both, then its chat's role (`skills/sdlc/roles/<role>.md`)
    when it has one, as a call's worker does its asking chat's. A `fresh` session (critique, review,
    docs: the stage's name) gets the verdict channel
    (`skills/sdlc/verdict.md`) in place of the working session's, offering
    no effect and no question, and its stage's file; the advisor (`advice`)
    gets only its stage file, since it answers in prose, as does a call's
    worker (`call`, `core/call.py`), in its call session's checkout. A working session's
    Brief whose task has children ends with their Children section
    (`children_text`). Returns the text, the
    correction numbers it carries, the text's digest, the usage lines it
    offered, the persona's digest and size, and `subagent`, the worker's
    cut a Claude Code subagent opens with: the Brief's head and the
    corrections from this turn's sections, then the working rules
    (`persona.worker`), none of the persona's voice, delivery, chat-session
    or role text.

    A chat session's working turn (`frozen`) keeps the cache of its whole
    conversation: its text is the Brief its last snapshot rendered, byte
    for byte, and `news` says what changed since then, for the turn's
    prompt. `compaction` marks its `/compact` turn, which takes the
    snapshot and no news. A persona that cannot be
    read (a missing persona file or identity field) raises
    `persona.PersonaUnreadable`; there is no fallback text. The persona is
    rendered for the kind of turn (`persona.ONLY`): a chat session's
    working turn gets the chat sections, a call's worker the call section,
    every other turn neither."""

    b = await brief(conn, task_id)
    rows = await ledger.read(conn, task_id)
    f = machine.fold(rows)
    state = state or f.state
    standing = await corrections.in_force(conn)
    # The persona's chat sections go to a chat session's working turn, its call section to a call's worker.
    kind = "call" if fresh == "call" else "chat" if b.chat and not fresh else "task"
    rendered = persona.render(settings.persona_dir, kind)
    head = f"# Brief\n\nTask: {b.id}\nInstruction: {b.instruction}"
    if b.context:
        head += f"\nContext: {b.context}"
    played = None
    if b.chat:
        from core import call  # call imports tasks
        from core.intake import role, room  # intake imports tasks

        # A call's session has the room and role of the chat that asked for the call.
        chat = ((await call.marker(conn, task_id)) or {}).get("asked_by") or b.chat
        found = room(chat["channel"], chat["chat_id"], (b.project or {}).get("name"), chat.get("chat_kind"))
        played = role(chat["channel"], chat["chat_id"], (b.project or {}).get("name"), chat.get("chat_kind"))
        if found:
            head += f"\nRoom: {found}"
        listed = repos((b.project or {}).get("name"))
        if listed:
            head += f"\nRepos: {listed}"
    cc = email_cc((b.project or {}).get("name"))
    if cc:
        head += (
            f"\nEmail CC: {', '.join(cc)} (the project's email_cc, added to the cc of every email.send "
            "under this project; a draft for someone else to send names them on its Cc line)"
        )
    own_op = client_op((b.project or {}).get("name"))
    if own_op:
        head += (
            f"\n1Password: plain `op` signs in to Valor's vaults; for the client's own, run it with "
            f'OP_SERVICE_ACCOUNT_TOKEN="${own_op[0]}", e.g. '
            f'`OP_SERVICE_ACCOUNT_TOKEN="${own_op[0]}" op run --env-file=.env.tpl -- ...`'
        )
    from bridges.meet.google import Account

    who = Account.of((b.project or {}).get("name"))
    if not who.is_own:
        head += (
            f"\nGoogle: gws is {who.email} here, the project's own Google account (mail read, calendar, "
            f"Sheets, Drive, Docs, Meet); Valor's own, valor's other work and Slides, is "
            f"`GOOGLE_WORKSPACE_CLI_CONFIG_DIR={Account.own().config_dir} gws ...`. Email under this project is "
            f"{who.email}'s: it is received there and every email.send leaves from it"
        )
    head += f"\nEffect ceiling: {b.max_effect_class}"
    if b.workspace and not fresh:
        head += f"\nWorkspace: {b.workspace}"
    if f.plan and state in (machine.State.BUILD, machine.State.PATCH, machine.State.PLAN) and not fresh:
        head += f"\nPlan: {f.plan['path']} at {f.plan['commit']}"
    sections = {"persona": rendered, "brief": head, "corrections": corrections.render(standing)}
    remembered = await memory.recall(conn, task_id, fresh)
    if remembered:
        sections["remembered"] = remembered
    if b.workspace and not fresh:
        shared = await record.memories(conn, task_id)
        if shared:
            sections["memories"] = shared
        stands = await record.summary(conn, task_id)
        if stands:
            sections["summary"] = stands
    lines: list[str] = []
    if fresh:
        if fresh not in ("advice", "call"):  # the advisor and a call's worker answer in prose
            sections["verdict"] = verdict_text()
        stage = stage_text(fresh)
        if stage:
            sections["stage"] = stage
    elif b.workspace and b.chat:
        lines = list(offered)
        sections["channel"] = channel_text(lines, "converse.md")
    elif b.workspace:
        lines = list(offered)
        sections["channel"] = channel_text(lines)
        stage = stage_text(state)
        if stage:
            sections["stage"] = stage
    if played and fresh in (None, "call"):  # a call's worker plays the asking chat's role
        sections["role"] = role_text(played)
    found: list[dict[str, Any]] = []
    if not fresh:
        found = await reports(conn, task_id)
        if found:
            sections["children"] = children_text(found)
    sections = {k: v for k, v in sections.items() if v}
    text = "\n\n".join(sections.values())
    # A subagent's worker's cut: this turn's head and corrections, then the working rules.
    subagent = "\n\n".join(
        [
            *(sections[k] for k in ("brief", "corrections") if k in sections),
            persona.worker(settings.persona_dir),
        ]
    )
    news = ""
    snapshot: dict[str, Any] = {}
    if b.chat and not fresh:
        text, news, snapshot = frozen(rows, f, sections, found, text, compaction)
    return {
        "text": text,
        "subagent": subagent,
        "news": news,
        **snapshot,
        "corrections": [c["number"] for c in standing],
        "sha256": ledger.digest(text),
        "offered": lines,
        "persona_sha256": persona.digest(rendered),
        "persona_bytes": len(rendered.encode()),
    }


# The prompt cache's lifetime: Claude Code writes a turn's cache for an hour.
CACHE_TTL = timedelta(hours=1)
# Sections whose change starts the Brief afresh: Valor's own text, changed
# by a deploy, which a new system prompt reads better than a note.
REFRESHED_BY = ("persona", "channel")
SECTION_NAMES = {"brief": "the Brief's head (instruction, room, repos, ceiling)", "corrections": "Corrections",
                 "remembered": "Remembered", "memories": "other sessions' memory", "summary": "the project summary",
                 "role": "your role"}  # fmt: skip


def _child_facts(c: dict[str, Any]) -> list[Any]:
    return [c["state"], c["tree_spent_usd_micros"], c["last_activity"]]


def frozen(rows, f, sections: dict[str, str], found: list[dict[str, Any]], text: str, compaction: bool):
    """A chat session's working turn: the system prompt it gets, its news,
    and the snapshot to record when it starts afresh.

    The snapshot is the latest `turn.started` carrying `brief_sections` (a
    digest per section) and `brief_children` (each child's state, subtree
    spending and last activity). The turn gets that snapshot's `brief`, byte
    for byte, and news: each section whose digest differs, in full, and a
    line for each child that is new or changed since, with a new child's
    instruction. Measured against the snapshot, so the system prompt and the
    news together always hold every child's current state and instruction.

    It starts afresh, rendering `text` now, when the cache is cold anyway or
    the news would cost more than a rewrite: a new conversation (no session
    to resume), no snapshot, an hour since the last working turn ended, the
    turn after a `/compact`, a change to the persona or the stage file, or
    news past a quarter of the Brief. A `/compact` turn keeps the snapshot
    and gets no news: its prompt is the compaction's instructions."""
    starts = [r for r in rows if r["type"] == "turn.started" and not r["payload"].get("fresh")]
    shot = next((r for r in reversed(starts) if "brief_sections" in r["payload"]), None)
    digests = {k: ledger.digest(v) for k, v in sections.items()}
    kids = {c["task_id"]: _child_facts(c) for c in found}
    afresh = (text, "", {"brief_sections": digests, "brief_children": kids})
    if shot is None or (f.session is None and not compaction):
        return afresh
    p = shot["payload"]
    old, before = p["brief_sections"], p.get("brief_children") or {}
    if compaction:
        return p["brief"], "", {}
    ids = {r["payload"]["turn_id"] for r in starts}
    ended = [r["at"] for r in rows if r["type"] == "turn.ended" and r["payload"].get("turn_id") in ids]
    if starts[-1]["payload"].get("compaction") or not ended or datetime.now(UTC) - max(ended) > CACHE_TTL:
        return afresh
    if any(digests.get(k) != old.get(k) for k in REFRESHED_BY):
        return afresh
    changed = [c for c in found if before.get(c["task_id"]) != _child_facts(c)]
    parts = []
    if changed:
        lines = ["## Your children that are new or changed", ""]
        for c in changed:
            lines.append(f"- {child_line(c)}" + ("" if c["task_id"] in before else ", new:"))
            if c["task_id"] not in before:
                lines += quoted(c["instruction"])
        parts.append("\n".join(lines))
    for k, v in sections.items():
        if k not in ("children", *REFRESHED_BY) and digests[k] != old.get(k):
            parts.append(v)
    gone = [SECTION_NAMES.get(k, k) for k in old if k not in sections and k != "children"]
    if gone:
        parts.append("No longer in your Brief: " + ", ".join(gone) + ".")
    if not parts:
        return p["brief"], "", {}
    when = shot["at"].astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    head = (
        "# Your Brief has changed since it was written\n\n"
        f"Your system prompt holds your Brief as it stood at {when}. What follows is current and wins: "
        "each section below replaces the one of the same heading there, and each child listed here has "
        "the state, spending and last activity given here."
    )
    news = "\n\n".join([head, *parts])
    if len(news) * 4 > len(text):
        return afresh
    return p["brief"], news, {}


async def has_stop_row(conn, task_id: str) -> bool:
    """Whether the task has its own `task.stopped` row."""
    row = await (
        await conn.execute(
            "SELECT 1 FROM events WHERE task_id = %s AND type = 'task.stopped'",
            (task_id,),
        )
    ).fetchone()
    return row is not None


async def ancestors(conn, task_id: str) -> list[str]:
    """The task's parents up to the root, nearest first, read from each
    Brief's `parent_id`; empty for a root or an unknown task."""
    rows = await (
        await conn.execute(
            "WITH RECURSIVE up (id, depth) AS ("
            "  SELECT body->>'parent_id', 1 FROM documents WHERE kind = 'task' AND id = %s"
            "  UNION ALL"
            "  SELECT d.body->>'parent_id', up.depth + 1 FROM documents d"
            "  JOIN up ON d.kind = 'task' AND d.id = up.id"
            ") SELECT id FROM up WHERE id IS NOT NULL ORDER BY depth",
            (task_id,),
        )
    ).fetchall()
    return [r[0] for r in rows]


async def children(conn, task_id: str) -> list[str]:
    """The task's children, in the order they started."""
    rows = await (
        await conn.execute(
            "SELECT task_id FROM events WHERE type = 'task.started' AND payload @> %s ORDER BY id",
            (Jsonb({"parent_id": task_id}),),
        )
    ).fetchall()
    return [r[0] for r in rows]


async def reporting(conn, session_id: str) -> list[str]:
    """The tasks that report to a chat session: its children, then every
    other task whose report is on it (`child.reported` naming a
    `child_id`; a board row and the kernel's own kinds name none) or under
    whose post Tom replied in its chat (`message.steered` `replying_to`),
    each once, in the order they first did."""
    rows = await (
        await conn.execute(
            "SELECT COALESCE(payload->>'child_id', payload->'replying_to'->>'task_id') FROM events "
            "WHERE task_id = %s AND type IN ('child.reported', 'message.steered') ORDER BY id",
            (session_id,),
        )
    ).fetchall()
    return list(dict.fromkeys([*await children(conn, session_id), *(r[0] for r in rows if r[0])]))


async def subtree(conn, task_id: str) -> list[str]:
    """The task's descendants, breadth first, each node's children in start
    order."""
    found: list[str] = []
    queue = [task_id]
    while queue:
        below = await children(conn, queue.pop(0))
        found += below
        queue += below
    return found


async def routine_of(conn, task_id: str) -> str | None:
    """The routine the task's work belongs to: the nearest `Brief.routine`
    on it or an ancestor. None for an unknown task or Tom's own work."""
    row = await (
        await conn.execute(
            "WITH RECURSIVE up (id, depth) AS ("
            "  SELECT %s::text, 0"
            "  UNION ALL"
            "  SELECT d.body->>'parent_id', up.depth + 1 FROM documents d JOIN up ON d.kind = 'task' AND d.id = up.id"
            "  WHERE d.body->>'parent_id' IS NOT NULL"
            ") SELECT d.body->>'routine' FROM documents d JOIN up ON d.kind = 'task' AND d.id = up.id"
            " WHERE d.body->>'routine' IS NOT NULL ORDER BY up.depth LIMIT 1",
            (task_id,),
        )
    ).fetchone()
    return row[0] if row else None


async def background(conn, task_id: str) -> bool:
    """Whether the task is background work: it or an ancestor carries
    `Brief.routine`. An unknown task is foreground."""
    return await routine_of(conn, task_id) is not None


async def urgent(conn, task_id: str) -> bool:
    """Whether the task or an ancestor was started for a `now` finding (a
    live secret, an exploited vulnerability: `findings.start_fix`'s
    `finding.now`), which the scheduler serves as foreground."""
    row = await (
        await conn.execute(
            "WITH RECURSIVE up (id) AS ("
            "  SELECT %s::text"
            "  UNION ALL"
            "  SELECT d.body->>'parent_id' FROM documents d JOIN up ON d.kind = 'task' AND d.id = up.id"
            "  WHERE d.body->>'parent_id' IS NOT NULL"
            ") SELECT 1 FROM events e JOIN up ON e.task_id = up.id"
            " WHERE e.type = 'task.started' AND (e.payload->'finding'->>'now')::boolean LIMIT 1",
            (task_id,),
        )
    ).fetchone()
    return row is not None


# -- the queue (docs/plans/ask-reconciliation.md) ---------------------------------


TERMINAL = (machine.State.MERGED, machine.State.ENDED, machine.State.STOPPED)


def project_name(b: Brief) -> str:
    """The repository a task works in, by its origin's or workspace's name."""
    source = b.origin_url or b.workspace or ""
    return PurePosixPath(source.rstrip("/")).name.removesuffix(".git") or "unknown"


def queue(order: Sequence[str], moves: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Each task's queue position: `order` (the caller's base order), then every move
    (`{"task", "anchor", "where": "before" | "after"}`, in row order) puts
    its task right before or after its anchor, so the latest placement of a
    task wins. A move whose task or anchor is not in `order` is skipped."""
    out = list(order)
    for m in moves:
        task, anchor = m.get("task"), m.get("anchor")
        if task == anchor or task not in out or anchor not in out:
            continue
        out.remove(task)
        out.insert(out.index(anchor) + (m.get("where") == "after"), task)
    return {t: i for i, t in enumerate(out)}


async def moves(conn, open_ids: Sequence[str]) -> list[dict[str, Any]]:
    """The placements of open tasks, in row order: each `task.placed` the
    writer wrote, and the reconciler's proposed placement for a task its
    writer never placed."""
    rows = await (
        await conn.execute(
            "SELECT task_id, type, payload FROM events WHERE type IN ('task.placed', 'reconcile.decided')"
            " AND task_id = ANY(%s) ORDER BY id",
            (list(open_ids),),
        )
    ).fetchall()
    placed = {task_id for task_id, kind, _ in rows if kind == "task.placed"}
    out = []
    for task_id, kind, p in rows:
        if kind == "task.placed":
            out.append({"task": task_id, "anchor": p.get("anchor"), "where": p.get("where")})
        elif task_id not in placed and p.get("placement") and p.get("named"):
            out.append({"task": task_id, "anchor": p["named"], "where": p["placement"]})
    return out


async def open_ids(conn) -> list[tuple[str, list[dict[str, Any]], machine.Fold]]:
    """Every open task in start order, with its rows and fold: started, and
    not merged, ended, stopped, calibration, or legacy."""
    found = await (
        await conn.execute(
            "SELECT t.task_id FROM events t WHERE t.type = 'task.started' AND NOT EXISTS ("
            "SELECT 1 FROM events s WHERE s.task_id = t.task_id AND s.type = 'task.stopped') ORDER BY t.id"
        )
    ).fetchall()
    out = []
    for (task_id,) in found:
        rows = await ledger.read(conn, task_id)
        f = machine.fold(rows)
        if not (f.legacy or f.calibration or f.state in TERMINAL):
            out.append((task_id, rows, f))
    return out


async def lock_tree(conn, task_id: str) -> str:
    """The tree's advisory lock, `tree:<root id>`, taken by the writers that
    change what a tree holds or whether a node may reopen (`start_child`,
    `stop_tree`, `session.feedback`), before any task lock. Returns the
    root's id."""
    root = ([task_id, *await ancestors(conn, task_id)])[-1]
    await ledger.lock(conn, f"tree:{root}")
    return root


async def fenced_by(conn, task_id: str) -> str | None:
    """The nearest of the task and its ancestors with a `task.stopped` row,
    or None: a stop fences the whole subtree under it."""
    path = [task_id, *await ancestors(conn, task_id)]
    rows = await (
        await conn.execute(
            "SELECT task_id FROM events WHERE type = 'task.stopped' AND task_id = ANY(%s)",
            (path,),
        )
    ).fetchall()
    stopped = {r[0] for r in rows}
    return next((node for node in path if node in stopped), None)


async def is_stopped(conn, task_id: str) -> bool:
    """Whether the task is fenced: it or an ancestor is stopped."""
    return await fenced_by(conn, task_id) is not None


async def stop(
    conn,
    task_id: str,
    *,
    reason: str,
    by: str = "tom",
    via: str = "the command line",
    role_played: bool = False,
) -> bool:
    """Stop the task and its subtree (`stop_tree`). Returns False when the
    task already had its own stop row."""
    return await stop_tree(conn, task_id, reason=reason, by=by, via=via, role_played=role_played) > 0


async def stop_tree(
    conn,
    task_id: str,
    *,
    reason: str,
    by: str = "tom",
    via: str = "the command line",
    role_played: bool = False,
) -> int:
    """Fence the task and every descendant, and wake whichever process is
    running each one's turn. Returns how many `task.stopped` rows it wrote:
    0 when the task already has its own.

    The `task.stopped` row is the fence: the gateway refuses every later
    call and the broker every later effect by reading it (on the node or an
    ancestor, `fenced_by`), whether or not the running process ever hears
    the notification. In one transaction, under the tree's lock and then
    the named task's: the named task gets its row whatever its state, then
    the walk goes down in start order. A descendant with its own row is
    passed by with its subtree (walked when it stopped); a merged one keeps
    `merged`, fenced by the ancestor read, and its children are walked; any
    other gets a row carrying `by_stop_of` and its own notification."""
    async with conn.transaction():
        await lock_tree(conn, task_id)
        await ledger.lock(conn, f"task:{task_id}")
        if await is_calibration(conn, task_id):
            raise CalibrationTask(f"task {task_id} is a calibration task; it runs no turn to stop")
        if await has_stop_row(conn, task_id):
            return 0
        provenance = ledger.provenance(by, via, role_played)
        row = {"reason": reason, "by": by, "provenance": provenance}
        await _stop_row(conn, task_id, row)
        written = 1
        queue = await children(conn, task_id)
        while queue:
            node = queue.pop(0)
            if await has_stop_row(conn, node):
                continue
            if machine.fold(await ledger.read(conn, node)).state is not machine.State.MERGED:
                await _stop_row(conn, node, {**row, "by_stop_of": task_id})
                written += 1
            queue += await children(conn, node)
    return written


async def _stop_row(conn, task_id: str, payload: dict[str, Any]) -> None:
    await ledger.append(conn, task_id, "task.stopped", payload)
    await conn.execute("SELECT pg_notify(%s, %s)", (STOP_CHANNEL, task_id))


# Ledgers written before 2026-10-03 open a call with this type; it folds as `gateway.opened`.
LEGACY_OPENED = "gateway.reserved"


def spending(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A task's metered spending, over its rows in id order (rows of other
    types are ignored): `spent_usd_micros` is every charge summed, and
    `open_calls` each call opened and not yet charged, with its worst-case
    estimate; `unpriced_calls` each call charged at a stand-in price because
    the table lacks its model, tool, or stored prompt. Information only:
    nothing refuses on it."""
    spent = 0
    open_calls: dict[str, int] = {}
    unpriced: list[str] = []
    for row in rows:
        kind, p = row["type"], row["payload"]
        if kind in ("gateway.opened", LEGACY_OPENED):
            # A legacy row carries its worst case as `usd_micros`.
            open_calls[p["call_id"]] = p.get("estimate_usd_micros", p.get("usd_micros"))
        elif kind == "gateway.charged":
            open_calls.pop(p["call_id"], None)
            spent += p["usd_micros"]
            if p.get("unpriced"):
                unpriced.append(p["call_id"])
    return {"spent_usd_micros": spent, "open_calls": open_calls, "unpriced_calls": unpriced}


async def tree_spending(conn, task_id: str) -> dict[str, Any]:
    """The metered spending of the task's subtree, itself included, as
    `spending` folds each node: `tree_spent_usd_micros`, every charge
    summed; `tree_open_calls`, each call opened and not yet charged, by
    call id, with its task id and estimate; and `charges`, every
    `gateway.charged` row as `{task_id, call_id, usd_micros, at}` in event
    id order. A report: nothing reads it to decide anything, and a stopped
    node's spending counts like any other."""
    nodes = [task_id, *await subtree(conn, task_id)]
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, task_id, type, payload, at FROM events WHERE task_id = ANY(%s) "
            "AND type IN ('gateway.opened', 'gateway.reserved', 'gateway.charged') ORDER BY id",
            (nodes,),
        )
        rows = await cur.fetchall()
    spent = 0
    open_calls: dict[str, dict[str, Any]] = {}
    for node in nodes:
        own = spending([r for r in rows if r["task_id"] == node])
        spent += own["spent_usd_micros"]
        for call_id, estimate in own["open_calls"].items():
            open_calls[call_id] = {"task_id": node, "estimate_usd_micros": estimate}
    charges = [
        {
            "task_id": r["task_id"],
            "call_id": r["payload"]["call_id"],
            "usd_micros": r["payload"]["usd_micros"],
            "at": r["at"].isoformat(),
        }
        for r in rows
        if r["type"] == "gateway.charged"
    ]
    return {"tree_spent_usd_micros": spent, "tree_open_calls": open_calls, "charges": charges}


async def child_report(conn, child_id: str) -> dict[str, Any]:
    """A child as its parent sees it: id, instruction, state, the time of
    its latest row (`last_activity`), its subtree's metered spending, and
    its latest delivery (`summary`, `outcome`) or
    None."""
    rows = await ledger.read(conn, child_id)
    f = machine.fold(rows)
    delivery = f.delivery
    return {
        "task_id": child_id,
        "instruction": (await brief(conn, child_id)).instruction,
        "state": f.state.value,
        "last_activity": rows[-1]["at"].astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if rows else None,
        "tree_spent_usd_micros": (await tree_spending(conn, child_id))["tree_spent_usd_micros"],
        "delivery": {"summary": delivery.get("summary"), "outcome": delivery.get("outcome")}
        if delivery
        else None,
    }


async def reports(conn, task_id: str) -> list[dict[str, Any]]:
    """`child_report` for each direct child, in start order."""
    return [await child_report(conn, c) for c in await children(conn, task_id)]


def usd(micros: int) -> str:
    """Micro-dollars as dollars to the micro-dollar, from integers only."""
    return f"${micros // 1_000_000}.{micros % 1_000_000:06d}"


def quoted(text: str | None, indent: str = "  ") -> list[str]:
    """Each line of `text` quoted under a bullet."""
    return [f"{indent}> {line}".rstrip() for line in (text or "").splitlines() or [""]]


def children_text(found: list[dict[str, Any]]) -> str:
    """The Brief's Children section: kernel facts only (id, state, subtree
    spending, last activity, the instruction Tom or kernel code gave), never
    a child's own words."""
    lines = ["# Children", ""]
    for c in found:
        lines.append(f"- {child_line(c)}")
        lines += quoted(c["instruction"])
    return "\n".join(lines)


def child_line(c: dict[str, Any]) -> str:
    """A child's id, state, subtree spending and last activity, on one line."""
    when = f", last activity {c['last_activity']}" if c.get("last_activity") else ""
    return f"{c['task_id']} ({c['state']}, metered spending {usd(c['tree_spent_usd_micros'])}{when})"


# Every kind of attention entry, in the order `attention_counts` lists them.
# A verdict is a `leg: manual` row already in a ledger, a person's.
ATTENTION_KINDS = ("question", "feedback", "approval", "verdict")


async def status(conn, task_id: str) -> dict[str, Any]:
    """The task as a fold over its ledger.

    The state machine's fold (`machine.Fold.summary`: `state`, `legacy`,
    `return_to`, `plan`, `loops`, `counts`, `candidate`, `checks`, `join`,
    `merge_effect`, `carried`), its metered spending, every turn and effect, and
    the attention log. `attention` lists every point where Tom acted on the
    task, in ledger order, each labelled by `kind`: a question with his
    answer, feedback on a delivery, an approval of a held effect, a manual
    verdict (an older row), each with the
    provenance it was recorded with (see `provenance`). `attention_counts`
    counts each kind, with how many were role-played and how many are
    unknown (rows that recorded no `role_played`). A question not yet
    answered is listed and not counted. `failed_step` is the latest `step.failed`,
    which the kernel tries again, or None. `delivered` is the latest delivery's
    summary.

    The tree: `parent_id`, `fenced_by` (the nearest stopped node on the
    path to the root, or None), `children` (`reports`), and the subtree's
    `tree_spent_usd_micros` and `tree_open_calls` beside the task's own."""
    rows = await ledger.read(conn, task_id)
    f = machine.fold(rows)
    turns, effects, attention = _digest(rows)
    return {
        "task_id": task_id,
        **f.summary(),
        **spending(rows),
        "turns": turns,
        "effects": effects,
        "attention": attention,
        "attention_counts": _counts(attention),
        "failed_step": failed_step(rows),
        "delivered": (f.delivery or {}).get("summary"),
        "delivery": f.delivery,
        "parent_id": next(iter(await ancestors(conn, task_id)), None),
        "fenced_by": await fenced_by(conn, task_id),
        "children": await reports(conn, task_id),
        **{key: _latest(rows, kind) for key, kind in SHAPE_ROWS.items()},
        **{k: v for k, v in (await tree_spending(conn, task_id)).items() if k != "charges"},
    }


# What `status` shows of the reconciler and the writer: each kind's latest payload.
SHAPE_ROWS = {"reconcile": "reconcile.decided", "shape": "shape.confirmed", "placed": "task.placed"}


def _latest(rows: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    return next((r["payload"] for r in reversed(rows) if r["type"] == kind), None)


def failed_step(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The task's latest failed step, which the kernel tries again
    (`router.retry_due`): its payload, row id and time, while it is the
    latest row but for quiet rows (`ledger.quiet`); else None."""
    last = next((r for r in reversed(rows) if not ledger.quiet(r)), None)
    if last is None or last["type"] != "step.failed":
        return None
    return {**last["payload"], "row": last["id"], "at": str(last.get("at"))}


def _digest(rows: list[dict[str, Any]]) -> tuple[dict[str, str | None], dict[str, str], list[dict[str, Any]]]:
    """The turns (each with its outcome, None while open), the effects (each
    with its state), and the attention log of one task's rows."""
    turns: dict[str, str | None] = {}
    effects: dict[str, str] = {}
    attention: list[dict[str, Any]] = []
    for row in rows:
        kind, p = row["type"], row["payload"]
        if kind == "turn.started":
            turns[p["turn_id"]] = None
        elif kind == "turn.ended":
            turns[p["turn_id"]] = p["outcome"]
        elif kind == "effect.held":
            effects[p["effect_id"]] = "released"
        elif kind == "effect.intent":
            effects[p["effect_id"]] = "in_flight"
        elif kind == "effect.outcome":
            effects[p["effect_id"]] = p["kind"]
        elif kind == "effect.refused":
            effects[p["effect_id"]] = "refused"
        elif kind == "question.asked":
            attention.append(
                {"kind": "question", "question_id": p["question_id"], "question": p["text"], "answer": None}
            )
        elif kind == "question.answered":
            for q in attention:
                if q.get("question_id") == p["question_id"]:
                    q["answer"] = p["text"]
                    q["provenance"] = provenance(row)
        elif kind == "feedback.given":
            attention.append(
                {
                    "kind": "feedback",
                    "feedback_id": p["feedback_id"],
                    "on_delivery": p["on_delivery"],
                    "feedback": p["text"],
                    "provenance": provenance(row),
                }
            )
        elif kind == "approval.granted":
            attention.append(
                {
                    "kind": "approval",
                    "approval_id": p["approval_id"],
                    "effect_id": p["effect_id"],
                    "note": p.get("note"),
                    "provenance": provenance(row),
                }
            )
        elif kind in machine.VERDICT_ROWS and p.get("leg") == "manual":
            attention.append(
                {
                    "kind": "verdict",
                    "stage": machine.VERDICT_ROWS[kind].value,
                    "verdict": p.get("verdict"),
                    "provenance": provenance(row),
                }
            )
    return turns, effects, attention


def provenance(row: dict[str, Any]) -> dict[str, Any]:
    """A row's provenance (`by`, `via`, `at`, `role_played`) as recorded.
    A field the row does not carry reads as None, never as a default:
    answers and feedback written before `role_played` existed say nothing
    about it, and approvals written before approvals carried provenance hold
    only a top-level `by` (unreliable: a driver's approvals may say
    `tom`), so their `at` is the row's own time. No row is rewritten."""
    p = row["payload"]
    recorded = p.get("provenance") or {"by": p.get("by")}
    at = recorded.get("at")
    if at is None and row.get("at") is not None:
        at = row["at"].isoformat()
    return {
        "by": recorded.get("by"),
        "via": recorded.get("via"),
        "at": at,
        "role_played": recorded.get("role_played"),
    }


def _counts(attention: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    counts = {k: {"total": 0, "role_played": 0, "unknown": 0} for k in ATTENTION_KINDS}
    for entry in attention:
        if "provenance" not in entry:
            continue  # a question asked and not yet answered
        c = counts[entry["kind"]]
        c["total"] += 1
        played = entry["provenance"]["role_played"]
        if played is None:
            c["unknown"] += 1
        elif played:
            c["role_played"] += 1
    return counts


async def index(conn) -> list[dict[str, Any]]:
    """Every task, newest first: its id, instruction, state, parent, the
    Brief's `project` name, `chat`, `routine`, `harness_name`, `model` and
    `created_at`, metered spending, attention counts, the text of each
    question not yet answered (`open_questions`), whether a turn is running
    (`turn_open`), whether its latest step failed (`failed_step`), what came
    after its merges (`outcomes.summary`: `merges`, `feedback_after`,
    `used`, `reworked`), and the time of its last row. The status page's
    task list; it runs no git."""
    done = await outcomes.done_merges(conn)
    ids = await (
        await conn.execute(
            "SELECT id, body->>'instruction', body->>'parent_id', body->'project'->>'name', body->'chat', "
            "body->>'routine', body->>'harness_name', body->>'model', created_at "
            "FROM documents WHERE kind = 'task'"
        )
    ).fetchall()
    found = []
    for task_id, instruction, parent_id, project, chat, routine, harness_name, model, created_at in ids:
        rows = await ledger.read(conn, task_id)
        turns, _, attention = _digest(rows)
        found.append(
            {
                "task_id": task_id,
                "instruction": instruction,
                "parent_id": parent_id,
                "project": project,
                "chat": chat,
                "routine": routine,
                "harness_name": harness_name,
                "model": model,
                "created_at": created_at,
                "state": machine.label(rows),
                "spent_usd_micros": spending(rows)["spent_usd_micros"],
                "attention_counts": _counts(attention),
                "open_questions": [
                    a["question"] for a in attention if a["kind"] == "question" and a["answer"] is None
                ],
                "turn_open": None in turns.values(),
                "failed_step": failed_step(rows) is not None,
                **outcomes.summary(rows, done),
                "last_at": max((r["at"] for r in rows if r.get("at")), default=None),
            }
        )
    return sorted(found, key=lambda t: t["last_at"] or datetime.min.replace(tzinfo=UTC), reverse=True)


async def attention_log(conn) -> list[dict[str, Any]]:
    """Every task's attention entries in time order, each with its task id
    and the row time it was recorded at (an unanswered question carries the
    time it was asked)."""
    entries = []
    for (task_id,) in await (await conn.execute("SELECT id FROM documents WHERE kind = 'task'")).fetchall():
        rows = await ledger.read(conn, task_id)
        _, _, attention = _digest(rows)
        asked = {r["payload"].get("question_id"): r["at"] for r in rows if r["type"] == "question.asked"}
        for entry in attention:
            at = (entry.get("provenance") or {}).get("at") or asked.get(entry.get("question_id"))
            entries.append(
                {"task_id": task_id, "at": at.isoformat() if hasattr(at, "isoformat") else at, **entry}
            )
    return sorted(entries, key=lambda e: e["at"] or "")
