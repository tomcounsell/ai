"""Kernel command line: `python -m core <command>`.

migrate [--db NAME]            create the roles, the database, the schema, and
                               the seeded guards, then secure-login
secure-login                   the kernel databases' password file, the kernel's,
                               the owner's, and memory's passwords, and the
                               pg_hba.conf rules; idempotent
memory ingest                  take the ledger rows memory has not taken (run
                               after every turn; by hand, the rollout's backfill
                               or a rebuild)
memory chats [--dsn DSN]       consolidate each chat thread quiet for fifteen
                               minutes into recall's chat facts with muse-ember
                               on OpenRouter (started after a turn that leaves
                               one due; by hand, the rollout's backfill)
facts --project NAME_OR_FILE apply FILE
                               append a JSONL file of fact writes (docs/memory.md,
                               Facts) to the project's facts on this Mac; prints
                               each label's name. A line is keyed by the file's
                               hash and its label, so applying the file again
                               writes only what is not yet written. Run in the
                               kernel job's environment, so the ledger name is
                               the kernel's
facts --project NAME_OR_FILE read [--as-of DATE] [--kind K] [--history FACT]
      [--related NAME [--depth N]] [--sources] [--json]
                               the project's facts, as `valor-record facts`
people loops [--hand]          per repo, the live and closed `owed` and `ask`
                               facts this Mac's ledger wrote; `--hand` closes each
                               handed before with the task, wait or `delivered`
                               fact that names it where it went, then hands the
                               rest, and senders with no page, to the project's
                               chat on whichever Mac serves it (docs/memory.md,
                               People). Run in the kernel job's environment
people closed                  what here names each of another Mac's handed
                               loops (JSON on stdin), for that Mac's `--hand`
memory mark RECORD [--by] [--via]
                               mark a record (`<ledger>/<key>`, as its
                               Remembered label names it) a standard of
                               working, recalled for any client's task
memory move FROM TO            move a project's memory from its old repo to its
                               new one, after its spec's `repo` changed: every
                               row kept under TO, and any taken later for FROM;
                               never by SQL. Run in the kernel job's environment
memory import FILE             append the old memory's lines this Mac serves,
                               and a row re-dating or moving one imported
                               here before (scripts/memory_import_prep.py)
memory bench QUESTIONS DUMP... --out DIR --scratch DSN
                               score recall on private dated questions
                               against `pg_dump -Fc -n memory` files, in the
                               scratch database DSN, never the live store
settings                     every setting, as shell assignments
receive [--lookup]             record the message on stdin (JSON) in this Mac's
                               ledger, in the kernel job's environment: a hand-on
                               from another Mac's session; --lookup prints the
                               received id of the one it names, or null
delegation --since ISO --until ISO
                               this Mac's delegation record (task and turn
                               metadata, each turn's agent tree, no content)
                               for turns started in the window, as one JSON
                               line, in the kernel job's environment; the
                               dashboard's Delegation page reads every Mac's
                               over ssh (core/delegation.py)
health [--fix]                 this Mac's database probe, services and free disk,
                               as JSON, in the kernel job's environment; --fix
                               restarts a curably failing database and starts
                               each service that is not running (core/health.py)
desk add --mac MAC --step STEP --why WHY --link URL [--command CMD]
                               put a step that needs someone at one of Valor's
                               Macs on Tom's Desk's "At Valor's Macs" tab, with the
                               thread that raised it and the command to copy;
                               prints its key (core/desk.py)
desk done KEY                  mark that row done
desk answered                  Tom's answer to an item of this Mac's (JSON on
                               stdin), sent by the main Mac over ssh, in the
                               kernel job's environment (core/desk_answer.py)
desk restart                   retire the cards in Tom's DM, nothing answered, and
                               post the top open item again, its project named, in
                               the kernel job's environment (core/desk_answer.py)
realign                        put this Mac's diverged checkout back on its branch's
                               tip, its own commits kept on a branch pushed to
                               origin, then request an update (rollout.realign)
google-sign-in --what {gcloud,adc,gws} [--account EMAIL] [--configuration NAME]
                               sign that tool in to Google again as Valor's own
                               account or EMAIL, its page answered in that
                               account's own Chrome, no one at the Mac
                               (core/signin.py)
meet-sign-in [--account EMAIL] sign this Mac's call profile in to Google, at the
                               Mac, as Valor's own account or EMAIL, one a
                               project's spec names in `google`
start INSTRUCTION [--ceiling C] [--workspace DIR] [--parent ID]
      [--model SEAT_OR_ID] [--harness-config FILE] [--target-branch B]
      [--by B] [--role-played] [--harness {claude_code,pi}]
                               start a task; prints its id. `--model` takes a
                               seat (frontier, reviewer, light) or a model id.
                               `--parent` starts a child of that task, its
                               ceiling the parent's unless `--ceiling` asks
                               for one at or below it (default without a
                               parent: act).
                               The task starts in judge. The merge lands on
                               `--target-branch` (default: the branch origin's
                               HEAD names) at origin's URL as it is now
start INSTRUCTION --project NAME_OR_FILE [--branch B] [--base SHA] ...
                               provision the task's workspace from a project
                               spec (clone at the base, bare origin, kernel
                               mirror, its own Postgres and Redis, setup), then
                               start it; the merge lands on the spec's
                               merge_url, else on its repo, at the
                               target branch recorded at start
routine NAME [--restart]       run a routine (routines/NAME/routine.toml): the
                               first run registers its objective; stops at once
                               when Tom stopped it; --restart begins a fresh one
routine NAME --plist           print the launchd job for it
routine NAME --finding TEXT --key KEY [--key KEY] [--evidence FILE]
                               start one fix task for a finding under the
                               routine's objective, unless a task holds a key
routines                       every routine, its last run, and its spending
agenda                         the next strategy meeting's open agenda items, as JSON
workspace show TASK_ID         where the kernel provisioned the task
workspace remove TASK_ID       delete a stopped, merged, or ended task's workspace and
                               free its ports
run TASK_ID                    run the task through the state machine until it
                               needs Tom or a stage with no runner; prints one
                               status line. The judge asks the judgement port;
                               a leg pointed at its default endpoint needs its
                               key in the kernel's key file, and a missing one
                               refuses the run, naming it
judgement-keys                 copy Jev's key from the vault .env, and the
                               OpenRouter key chat facts are extracted with
                               from 1Password (settings.openrouter_key_ref),
                               into the kernel's key file (mode 600);
                               prints each name with written, kept, or
                               missing, never a value
openai-key [--name NAME]       copy the vault's NAME (default OPENAI_API_KEY)
                               into the kernel's OpenAI key file (mode 600),
                               replacing the key there; prints written,
                               kept, or missing, never a value
google-key [--ref OP_REF]      read the Gemini key a Meet call speaks and is
                               summarised with, and the judgement fallback
                               asks with, from 1Password (default
                               settings.google_key_ref) into the kernel's
                               key file (mode 600); prints written, kept, or
                               missing, never a value
github-key                     copy GITHUB_PUSH_TOKEN from the vault .env into
                               the kernel's github-keys file (mode 600), the
                               same way
send-check report [--since YYYY-MM-DD]
                               the send check's results per chat and its delay,
                               p50 and p95, on simple messages and on the rest,
                               as JSON (core/send_check.py)
send-check replay CASES.json  the send check on recorded sends; each one's
                               result, problems and delay, as JSON
judgement-agreement [--since YYYY-MM-DD]
                               per judgement site, how often Jev and Gemini
                               agree on the same judgements, as JSON, from
                               the start of that UTC day
calibrate CASES.json
                               both judgement legs alone on every labelled
                               case (at most 50), one
                               calibration task, one judgement.calibrated
                               record on the judgement stream; prints it
answer TASK_ID TEXT [--by B] [--role-played]
                               the answer to the task's open question
feedback TASK_ID TEXT [--by B] [--role-played]
                               feedback on a delivery (in merge or merged); the
                               next run patches in the same session. `--by`
                               names who wrote it (default tom); `--role-played`
                               marks a stand-in speaking for Tom
shape TASK_ID (--confirm | --amend TEXT) [--before T | --after T] [--by B] [--role-played]
                               the writer's word on the reconciler's decision
                               (`shape.confirmed`; an amend's text also steers
                               the task), and the task's place in the queue,
                               right before or after open task T (`task.placed`);
                               a placement alone is `shape TASK --before T`
status TASK_ID                 the task as a fold over its ledger: its state,
                               loops, candidate, checks, metered spending, and
                               the attention log (questions, answers, feedback,
                               approvals) and its counts;
                               its parent, its children's reports, the
                               reconciler's decision, the writer's label and
                               placement, the queue line, and the
                               metered spending of its whole subtree; and
                               what came after each merge (feedback after it,
                               its paths, later merges sharing them, whether
                               it was reverted or is still on its branch,
                               used marks) and the used marks of deliveries
used TASK_ID --by B [--delivery EVENT_ID] [--note TEXT] [--via V] [--role-played]
                               record that someone used the task's work:
                               `--by` names who used it; the mark names the
                               delivery its latest merge carried (or the
                               latest delivery, with no merge, or
                               `--delivery`); a role-played mark is listed
                               and not counted as use
ledger TASK_ID                 every ledger row of the task
stop TASK_ID [--reason TEXT]   stop the task and every task under it now,
                               wherever their turns run
correct TEXT [--by] [--via] [--record RECORD] [--replaces N]
                               record Tom's next correction (global, direct);
                               `--record` names the memory record a client
                               fact in another client's Brief came from, which
                               memory then recalls for its own client only;
                               `--replaces` withdraws correction N in its
                               favour
exemplar TEXT [--by] [--via] [--replaces N]
                               record work Tom loved, and why (global,
                               exemplar), numbered with the corrections and
                               rendered after them in every turn
withdraw N [--by] [--via]      withdraw correction or exemplar N: no turn
                               renders it again; its row stays in the ledger
corrections                    every correction and exemplar, in force for
                               every turn
serve [--plist]                the resident kernel: binds Tom's messages, owes
                               notices, and runs every task's next step as
                               rows land, until killed; `--plist` prints its
                               launchd job instead
backup [--plist]               dump the kernel database to the backup disk and
                               keep the newest dumps; `--plist` prints the
                               launchd job instead
update [--wait] [--by B]       ask the resident kernel to roll this Mac to its
                               branch's tip (the update request the room and
                               the update routine make too); prints its id.
                               `--wait` waits up to 15 minutes for it to end
                               or fail, printing from and to and the jobs
                               restarted, and exits 1 on a failure or when it
                               is still open (held, or no kernel)
permissions                    at the Mac, once: build Valor.app, which every
                               launchd job runs through, and ask for the
                               privacy grants it needs (`--probe` is the part
                               that runs inside the app)
restore DUMP [--keep]          restore a dump into a scratch cluster and check
                               it against its manifest

This module is the composition root: `run` and
`calibrate` wire the Claude Code harness, the judgement legs, the runners,
and the workspace performers into the kernel. Nothing else in `core/`
imports outside it.
"""

import argparse
import asyncio
import contextlib
import dataclasses
import functools
import json
import os
import plistlib
import resource
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from core import (
    agenda,
    backup,
    broker,
    checks,
    corrections,
    credentials,
    db,
    findings,
    fresh,
    git,
    intake,
    judgement,
    judgement_sites,
    ledger,
    machine,
    memory,
    notices,
    outcomes,
    router,
    routines,
    sentry,
    session,
    tasks,
    workspace,
)
from core.machine import Check, State
from core.settings import (
    EFFORT,
    EFFORTS,
    GEMINI_DECISIONS_URL,
    JEV_KEY,
    JEV_URL,
    VALOR_FOLDER,
    resolve_model,
    resolve_seat,
    settings,
)


def _performers(b: tasks.Brief) -> broker.Performers:
    """The task's own performers, built from its Brief, and for a chat
    session every channel's declared send (`core/bridge.py`): only a chat
    session speaks as Valor. push_branch goes to the task's own bare
    origin; the merge pushes to the Brief's origin URL, from the kernel mirror
    with the GitHub credential when the kernel provisioned the task, and from
    the workspace with none otherwise, or, when the project's spec as it
    reads now sets `merge = "pr"`, lands through the task's pull request. A
    declared send sizes its files in the session's workspace or a reporting task's. A chat session also starts, answers and stops its
    tasks (`tools/chat_tasks.py`), and a group chat's asks Valor into a
    Meet call (`tools/meet.py`)."""
    from core import binaries
    from core.bridge import declared_performers
    from tools import chat_tasks, meet
    from tools.push_branch import Merge, PullRequestMerge, PushBranch

    kernel = []
    if b.workspace:
        repo, credential = b.mirror or b.workspace, settings.github_keyfile if b.mirror else None
        merge = Merge(repo, url=b.origin_url, branch=b.target_branch, credential=credential)
        if b.project:
            # How the merge lands is read live, so a running task follows its
            # spec; a spec that is gone or does not load leaves the Brief's copy.
            mode = b.project.get("merge")
            with contextlib.suppress(workspace.Refused):
                mode = workspace.Spec.load(b.project["name"]).merge
            if mode == "pr":
                merge = PullRequestMerge(
                    repo, url=b.origin_url, branch=b.target_branch, task_id=b.id,
                    credential=credential, gh=binaries.which("gh"),
                )  # fmt: skip
        kernel = [PushBranch(b.workspace, url=b.push_url or b.origin_url, protected=b.target_branch), merge]
    # Only a chat session sends (Tom's grant of 2026-11-01, guard `send.sessions_only`).
    sends = declared_performers(b.workspace, b.id) if b.chat else []
    return broker.Performers(*kernel, *chat_tasks.performers(b), *meet.performers(b), *sends)


def _harnesses() -> dict:
    from harnesses import claude_code, codex, pi

    return {"claude_code": claude_code, "pi": pi, "codex": codex}


def _turn_for(prompt: str, resume: str | None, b: tasks.Brief):
    harness = {**b.harness, "env": {**b.harness.get("env", {}), **_browser_env(b)}}
    if b.mirror:
        lay = workspace.Layout(Path(b.mirror).parent)
        if "tmpdir" not in harness:
            # A task provisioned before its harness named a TMPDIR gets its own.
            harness = {**harness, "tmpdir": str(lay.tmp)}
        # Each turn gets the current workspace tools and its chat, so a
        # session provisioned before either changed has them too.
        workspace.install_tools(lay.root.parent / "bin")
        harness = {**harness, "env": {**harness.get("env", {}), **_reading_env(b)}}
    if b.project:
        # The spec read live: its accessory tools and its plugins (the onboarding
        # ones while its `plugins` line is there); none for a spec that does not load.
        try:
            spec = workspace.Spec.load(b.project["name"])
        except workspace.Refused:
            spec = None
        harness = {**harness, "env": {**harness.get("env", {}), **_client_env(b)},
                   "mcp_servers": tasks.tool_servers(spec), "plugin_dirs": spec.plugins if spec else ()}  # fmt: skip
        # The project's specialist memory, linked on every turn, so a task or
        # chat session provisioned before it existed has it too.
        if harness.get("claude_config_dir"):
            workspace.specialist_memory(harness["claude_config_dir"], b.project.get("name"))
    if b.chat:
        harness = {**harness, "chat_channel": b.chat["channel"]}
    if b.effort:
        harness = {**harness, "effort": b.effort}
    return _harnesses()[b.harness_name].workspace_turn(
        prompt, cwd=b.workspace, resume=resume, model=b.model, harness=harness
    )


def _reading_env(b: tasks.Brief) -> dict[str, str]:
    """What `valor-telegram read`, `valor-slack read` and a spoken reply
    need: the bridges' read ports, `VALOR_CHAT` (the session's own chat,
    else the chat whose session started the task, else the project's first), `VALOR_SEND_CHECK`
    in a chat session's turn while the send check is on, and the voice the present skill's `tts.py`
    speaks in, the call's (`YUDAME_TTS_VOICE`), with `KOKORO_MODELS_DIR` for its fallback."""
    env = {"VALOR_TELEGRAM_READ_PORT": str(settings.telegram_read_port),
           "VALOR_SLACK_READ_PORT": str(settings.slack_read_port),
           "KOKORO_MODELS_DIR": str(Path(settings.tts_model_dir).expanduser()),
           "YUDAME_TTS_VOICE": settings.call_voice}  # fmt: skip
    if b.chat:
        # The send check's hook runs only in a chat session's turn (core/send_check.py).
        check = {"VALOR_SEND_CHECK": "1"} if settings.send_check else {}
        return {**env, **check, "VALOR_CHAT": f"{b.chat['channel']}:{b.chat['chat_id']}"}
    if (b.project or {}).get("chat"):
        return {**env, "VALOR_CHAT": b.project["chat"]}
    try:
        chats = workspace.Spec.load(b.project["name"]).chats if b.project else ()
    except workspace.Refused:
        chats = ()
    return {**env, "VALOR_CHAT": chats[0]} if chats else env


def _browser_env(b: tasks.Brief) -> dict[str, str]:
    """`BYOB_DEVICE_ID`, which byob's MCP server needs when more than one
    Chrome profile runs its extension: the live bridge of the profile
    signed in as the project's Google account (`Account.of`), else of
    Valor's own (`signin.device`). Nothing when neither profile has one,
    so byob takes its only bridge, or says none is running."""
    from bridges.meet.google import Account
    from core import signin

    for account in (Account.of((b.project or {}).get("name")), Account.own()):
        if found := signin.device(account.email):
            return {"BYOB_DEVICE_ID": found}
    return {}


def _client_env(b: tasks.Brief) -> dict[str, str]:
    """The project's client's own 1Password token as
    `OP_SERVICE_ACCOUNT_TOKEN_<CLIENT>` (`tasks.client_op`), beside Valor's
    own; read each turn, never recorded. And the Google account the
    project's spec names (`google.Account.of`): gws as that account, its
    folder in `GOOGLE_WORKSPACE_CLI_CONFIG_DIR`; nothing for Valor's own."""
    from bridges.meet.google import Account

    own = tasks.client_op(b.project["name"])
    return {**(dict([own]) if own else {}), **Account.of(b.project["name"]).env}


def _fresh_for(prompt: str, checkout: str, model: str, harness: dict, harness_name: str = "claude_code"):
    return _harnesses()[harness_name].workspace_turn(prompt, cwd=checkout, model=model, harness=harness)


async def _working(ctx: router.Context) -> dict:
    return await session.run(
        ctx.gateway,
        ctx.task_id,
        _turn_for,
        dsn=ctx.dsn,
        alive=ctx.alive,
        performers=ctx.performers,
        advise=fresh.advise(_fresh_for),
    )


def port(keyfile: str | None = None, google_keyfile: str | None = None) -> judgement.JudgementPort:
    """The judgement port with both legs. A leg at its default endpoint
    reads its key from the kernel's key file (Gemini's is the Meet key,
    `google-key`), and a missing key raises
    `credentials.MissingKey` naming it, so the run refuses to start; a leg
    pointed at a loopback endpoint (tests) gets
    a placeholder and needs no key; any other endpoint is refused."""
    from core.call import GOOGLE_KEY
    from tools.gemini_decisions import GeminiDecisions
    from tools.jev import Jev

    keyfile = keyfile or settings.judgement_keyfile
    jev_key = judgement.endpoint_key(
        settings.jev_url, JEV_URL, lambda: credentials.read_key(keyfile, JEV_KEY)
    )
    gemini_key = judgement.endpoint_key(
        settings.gemini_url,
        GEMINI_DECISIONS_URL,
        lambda: credentials.read_key(google_keyfile or settings.google_keyfile, GOOGLE_KEY, "google-key"),
    )
    return judgement.JudgementPort(
        {"jev": Jev(settings.jev_url, jev_key), "gemini": GeminiDecisions(settings.gemini_url, gemini_key)}
    )


def runners(judgement_port: judgement.JudgementPort | None) -> dict:
    """The runner for each state and check this kernel can run. The judge
    and test (breadth) ask through `judgement_port`."""
    return {
        State.JUDGE: judgement_sites.judge_runner(judgement_port),
        State.CLARIFY: _working,
        State.PLAN: _working,
        State.BUILD: _working,
        State.PATCH: _working,
        State.CRITIQUE: fresh.critique_runner(_fresh_for),
        Check.TEST: checks.test_runner(judgement_port),
        Check.REVIEW: fresh.review_runner(_fresh_for),
        Check.DOCS: fresh.docs_runner(_fresh_for),
    }


async def _facts(conn, args) -> None:
    """`facts apply` and `facts read`, through the port a turn's
    `valor-record` writes and reads with."""
    import hashlib

    try:
        spec = workspace.Spec.load(args.project)
    except workspace.Refused as exc:
        raise SystemExit(str(exc)) from None
    try:
        if args.facts_command == "apply":
            data = Path(args.file).read_bytes()
            digest = hashlib.sha256(data).hexdigest()[:16]
            writes = []
            for n, line in enumerate(data.decode().splitlines(), 1):
                if line.strip():
                    w = json.loads(line)
                    writes.append(
                        {
                            **w,
                            "as": str(w.get("as") or n),
                            "key": w.get("key") or f"{digest}:{w.get('as') or n}",
                        }
                    )
            print(json.dumps(await memory.fact_write(conn, spec, writes), indent=1))
            return
        query = {"as_of": args.as_of, "kind": args.kind, "history": args.history,
                 "related": args.related, "depth": args.depth, "sources": args.sources}  # fmt: skip
        out = await memory.facts_read(conn, spec, {k: v for k, v in query.items() if v})
    except memory.Refused as exc:
        print(json.dumps(exc.names, indent=1))
        raise SystemExit(f"facts refused: {exc}") from None
    except (memory.Unavailable, ValueError) as exc:
        raise SystemExit(f"facts: {exc}") from None
    if args.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return
    for x in out.get("sources", []):
        print(
            f"{x['channel']}: last read {x['last_ok']}, last tried {x['last_tried']}, up to {x['upto'] or '-'}"
        )
    for x in out.get("links", []):
        print(f"link {x['kind']}: {x['a']} - {x['b']}")
    for x in out.get("facts", []) + out.get("related", []):
        print(x["entry"])


def _usd(micros: int) -> str:
    return f"${micros / 1_000_000:.4f}"


def _status_line(task_id: str, out: dict) -> str:
    state = out.get("state") or {}
    spent = f"metered spending: {_usd(state.get('spent_usd_micros', 0))}"
    if state.get("unpriced_calls"):
        spent += f", {len(state['unpriced_calls'])} calls at a stand-in price"
    status = out["status"]
    if status == "waiting":
        q = next(a for a in state["attention"] if a["kind"] == "question" and a["answer"] is None)
        return (
            f"QUESTION for Tom (task {task_id}, question {q['question_id']}; {spent}):\n\n{q['question']}\n\n"
            f'answer with: python -m core answer {task_id} "..."'
        )
    if status == "delivered":
        d = state.get("delivery") or {}
        lines = [
            f"DELIVERED, {d.get('outcome', 'delivered')} (task {task_id}; {spent}):\n\n{state['delivered']}"
        ]
        for f in d.get("findings") or []:
            lines.append(f"- [{f['source']}, {f['kind']}] {f['text']}")
        return "\n".join(lines)
    if status == "calibration task":
        return f"CALIBRATION TASK (task {task_id}): a calibration task runs no stage"
    if status == "no runner":
        missing = out["missing"]
        stage = state.get("state")
        return f"NO RUNNER (task {task_id}, in {stage}; {spent}): no runner for {', '.join(missing)}"
    turn = out.get("turn") or {}
    detail = {
        "stopped": "stopped",
        "merged": "merged",
        "ended": "ended without merging; Tom has its report",
        "parked": "its merge waits: git could not say, its push has no answer yet, or its next try is not due",
        "legacy": "this task predates the state machine; it is read-only",
        "already running": "another run of this task is in progress",
        "lock lost": "the run's lock connection died; run again",
        "failed": f"the turn failed: {turn.get('result')}"
        + (f"; its stderr is in {turn['stderr']}" if turn.get("stderr") else "")
        + (
            f"; recorded as step.failed, row {state['failed_step']['row']}"
            if state.get("failed_step")
            else ""
        ),
    }[status]
    return f"{status.upper()} (task {task_id}; {spent}): {detail}"


async def _serve() -> None:
    sentry.init("kernel")
    from core import serve

    try:
        judgement_port = port()
    except (credentials.MissingKey, ValueError) as exc:
        raise SystemExit(f"serve refused: {exc}") from None
    from core import permissions, rollout

    setup = functools.partial(permissions.ensure, serve.LABEL)
    try:
        await serve.serve(runners(judgement_port), _performers, setup=setup, judgement_port=judgement_port)
    except rollout.Restart as exc:
        raise SystemExit(str(exc)) from None  # status 1: launchd starts the merged code
    finally:
        await judgement_port.drain()


async def _run_task(task_id: str) -> str:
    from core.gateway import ClaudeLogin, Gateway, OpenAIKey

    async with await db.connect() as conn:
        await tasks.brief(conn, task_id)  # KeyError for an unknown task
    from harnesses import claude_code

    try:
        judgement_port = port()
    except (credentials.MissingKey, ValueError) as exc:
        raise SystemExit(f"run refused: {exc}") from None
    gateway = Gateway(credential=ClaudeLogin(), openai_credential=OpenAIKey(), performers=_performers)
    await gateway.start()
    try:
        out = await router.run(gateway, task_id, runners(judgement_port), performers=_performers)
    except claude_code.Unsandboxed as exc:
        raise SystemExit(f"task {task_id}: {exc}") from None
    finally:
        await judgement_port.drain()
        await gateway.close()
    return _status_line(task_id, out)


def _page(info: dict):
    """The call's page: Zoom's for a Zoom link, else Meet's, on the account's call profile."""
    from bridges import meet, zoom
    from core import call, persona

    who = call.call_account(info)
    if zoom.is_zoom(info["url"]):
        return zoom.Page(who.profile, account=who, name=persona.identity(settings.persona_dir)["name"])
    return meet.Page(who.profile, account=who)


async def _call(session_id: str) -> str:
    """A Meet call's process (`core/call.py`), spawned by `meet.join`: the
    page (`bridges/meet`), its Gemini ears, mind and voice (the key from
    `python -m core google-key`), and the worker, on the call's own
    gateway. It holds `meet:call:<session>` and `run:<session>` while it
    lives, the holder of its metered Gemini calls."""
    sentry.init("call")

    from bridges.meet import Socket
    from core import call, runs
    from core.gateway import ClaudeLogin, Gateway

    dsn = settings.dsn()
    held = db.Held(dsn, [f"meet:call:{session_id}", f"run:{session_id}"],
                   application_name=f"valor-call@{session_id}")  # fmt: skip
    try:
        if (key := await held.take()) is not None:
            return f"another process holds {key}"
        holder = held.conn
        b = await tasks.brief(holder, session_id)
        info = await call.marker(holder, session_id)
        rows = await ledger.read(holder, session_id)
        if info is None or any(r["type"] == "call.ended" for r in rows):
            return "this call has ended"
        await ledger.append(holder, session_id, "call.started", {"machine": settings.machine})
        from core import spending

        spending.HOLDER.set(f"run:{session_id}")  # its Gemini calls are this run's
        try:
            key = credentials.read_key(settings.google_keyfile, call.GOOGLE_KEY, "google-key")
            judge = port()  # whether a line Live answers was said to Valor (`call.addressed`, `Call._judge`)
        except credentials.MissingKey as exc:
            await call.end(holder, session_id, f"Valor's call process could not start: {exc}")
            return str(exc)
        gateway = Gateway(credential=ClaudeLogin(), performers=_performers)
        await gateway.start()
        asked = {k: info["asked_by"][k] for k in ("channel", "chat_id")}
        resume: str | None = None

        async def worker(question: str) -> str:
            return await turn(
                f"Asked in the call: {question}\n\nAnswer exactly that, with the specific it asks for (the "
                "example, the number, the rule) and where it is recorded, or say plainly it is not known. When "
                "the call so far already answered it, give what that answer lacked (an example, another angle, "
                "the next level down), never the same answer.\n\n"
                "The call so far:\n" + "\n".join(the.lines[-40:])
            )

        async def read_up() -> str:
            where = f"{asked['channel']}:{asked['chat_id']}, thread {info['asked_by'].get('reply_to')}"
            return await turn(call.READ_UP.format(where=where))

        async def turn(prompt: str) -> str:
            nonlocal resume
            while True:
                async with await db.connect(dsn) as conn:
                    now = await tasks.brief(conn, session_id)
                if now.workspace:
                    break
                await asyncio.sleep(5)
            if resume is None:
                prompt += f"\n\nWhy the call was asked for, from the notes before it:\n{info.get('prep') or '(none)'}"
            ended = await runs.run_turn(gateway, session_id,
                                        _turn_for(prompt, resume, dataclasses.replace(now, chat=asked)),
                                        dsn=dsn, fresh="call")  # fmt: skip
            result = ended["result"]
            if ended["outcome"] != "done" or result.get("is_error") or not (result.get("text") or "").strip():
                raise RuntimeError(f"the worker's turn ended {ended['outcome']}")
            resume = result.get("session_id") or resume
            return result["text"].strip()

        async def ready() -> bool:
            async with await db.connect(dsn) as conn:
                return bool((await tasks.brief(conn, session_id)).workspace)

        the = call.Call(
            session_id, info, _page(info), dsn=dsn, gemini=call.Gemini(key),
            worker=worker, worker_ready=ready, reader=read_up, project=(b.project or {}).get("name"), held=held,
            judge=judge,
        )  # fmt: skip
        socket = Socket(the.hear, the.chat, the.people)
        the.socket = socket
        await socket.start()
        try:
            return await the.run()
        finally:
            with contextlib.suppress(Exception):
                await the.page.close()
            await socket.close()
            await gateway.close()
            await judge.drain()
    finally:
        await held.close()


async def _provision(task_id: str, spec, ports: dict[str, int], base: str | None):
    """`workspace.provision` in `git.threaded`, with no time limit on its
    git calls or setup commands. An interrupt of `start` (Ctrl-C, or
    SIGTERM or SIGHUP of the kernel while it provisions) cancels it, which
    interrupts them, and the thread is waited for, so `provision:<task>` is
    held until its cleanup is done; a second signal or cancel during that
    cleanup waits for it too. The handlers stay until then: without them a
    second signal would end the kernel with the cleanup half done."""
    loop = asyncio.get_running_loop()
    me = asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        loop.add_signal_handler(sig, me.cancel)
    try:
        return await git.threaded(workspace.provision, task_id, spec, ports, base=base)
    finally:
        for sig in (signal.SIGTERM, signal.SIGHUP):
            loop.remove_signal_handler(sig)


# What refuses a start, each answered `start refused:` with its reason.
START_REFUSED = (ValueError, tasks.UnknownParent, tasks.TaskStopped, tasks.CalibrationTask)


async def _start_task(conn, args, **fields) -> str:
    """Start a root, or with `--parent` a child (`tasks.start_child`).
    `marker` is laid into `task.started`."""
    marker = fields.pop("marker", None)
    if args.parent:
        return await tasks.start_child(
            conn,
            args.parent,
            ceiling=args.ceiling,
            marker=marker,
            by=args.by,
            role_played=args.role_played,
            **fields,
        )
    brief = tasks.Brief(max_effect_class=args.ceiling or "act", **fields)
    return await tasks.start(conn, brief, marker=marker, by=args.by, role_played=args.role_played)


async def _start_project(conn, args) -> str:
    """Provision the task's workspace from its project spec, then start it.
    The `workspace:ports` lock is held only while the ports are chosen and
    recorded in the task's directory; the provisioning itself (clone,
    cluster, setup) holds `provision:<task>`, which tells a sweep that the
    directory, with no task row yet, is not an orphan."""
    if args.workspace or args.harness_config or args.target_branch:
        raise SystemExit(
            "--project provisions the workspace; it takes no --workspace, --harness-config, or --target-branch"
        )
    try:
        spec = workspace.Spec.load(args.project)
        if args.branch:
            spec = dataclasses.replace(spec, branch=args.branch, target_branch=args.branch)
    except workspace.Refused as exc:
        raise SystemExit(f"start refused: {exc}") from None
    task_id = ledger.new_id()
    lock = f"provision:{task_id}"
    await conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (lock,))
    try:
        await conn.execute("SELECT pg_advisory_lock(hashtextextended('workspace:ports', 0))")
        try:
            taken = await workspace.taken_ports(conn)
            ports: dict[str, int] = {}
            if "postgres" in spec.services:
                ports["postgres"] = workspace.choose_port(settings.pg_ports, taken)
            if "redis" in spec.services:
                ports["redis"] = workspace.choose_port(settings.redis_ports, taken)
            workspace.reserve(task_id, ports)
        except workspace.Refused as exc:
            raise SystemExit(f"start refused: {exc}") from None
        finally:
            await conn.execute("SELECT pg_advisory_unlock(hashtextextended('workspace:ports', 0))")
        try:
            made = await _provision(task_id, spec, ports, args.base)
        except workspace.Refused as exc:
            raise SystemExit(f"start refused: {exc}") from None
        try:
            return await _start_task(
                conn,
                args,
                id=task_id,
                instruction=args.instruction,
                model=resolve_model(args.model),
                harness_name=args.harness or resolve_seat(args.model)[0],
                effort=getattr(args, "effort", None),
                **made.brief_fields(),
                **getattr(args, "extra", {}),
            )
        except BaseException as exc:
            await git.threaded(workspace.remove, task_id)
            if isinstance(exc, START_REFUSED):
                raise SystemExit(f"start refused: {exc}") from None
            raise
    finally:
        await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (lock,))


async def _routine_project(
    conn, *, parent, instruction, routine, ceiling, model, project, branch, marker
) -> str:
    """A routine run's task on a provisioned workspace: the same start as
    `start --project`, a child of the routine's objective."""
    args = argparse.Namespace(
        parent=parent,
        ceiling=ceiling,
        by="routine",
        role_played=False,
        project=project,
        branch=branch,
        base=None,
        workspace=None,
        harness_config=None,
        target_branch=None,
        instruction=instruction,
        model=model,
        harness=None,
        extra={"routine": routine, "marker": marker},
    )
    return await _start_project(conn, args)


def _routine_runners() -> dict:
    from routines.audit import runner as audit
    from routines.chrome import runner as chrome
    from routines.conditions import runner as conditions
    from routines.hours import runner as hours
    from routines.invites import runner as invites
    from routines.pages import runner as pages
    from routines.review import runner as review
    from routines.summary import runner as summary
    from routines.verify import runner as verify
    from routines.watch import runner as watch
    from routines.weekly_restart import runner as restart

    # No business data source is granted yet (Stripe, Google Analytics), so
    # the conditions runner has no adapters and records each condition unread.
    # It fetches each business's repository as Valor's GitHub account, so a
    # private repository that account can read is read.
    return {
        routines.EXPIRY_RUNNER: routines.expiry_runner,
        "audit": audit.runner(),
        "chrome": chrome.runner(),
        "conditions": conditions.runner({}, credential=settings.github_keyfile),
        "verify": verify.run,
        "hours": hours.runner(),
        "invites": invites.runner(),
        "pages": pages.runner(),
        "restart": restart.runner(),
        "review": review.runner(),
        "summary": summary.runner(),
        "update": update_runner,
        "watch": watch.runner(),
        "task": routines.task_runner,
    }


async def update_runner(ctx: routines.Context) -> routines.Ran:
    """The overnight update: one request, which the resident kernel rolls;
    no task. It also starts a prune of uv's shared cache (19.5 GiB on a
    Mac, 2026-10-22), left to run on its own, since `uv cache prune`
    waits for every uv process using the cache (tasks share it); tells Tom
    once a week while its call profile is not signed in (a Mac was first
    asked mid-call, 2026-11-02). On the Mac with `snapshot_dir` it copies the
    Valor folder into the vault (`core/snapshot.py`) and tells Tom once a day
    when that commits nothing for a reason. It pulls this Mac's projects'
    plugin checkouts (`pull_plugins`)."""
    request_id = await intake.request_update(ctx.conn, by="routine", via="routine")
    await asyncio.to_thread(pull_plugins, workspace.Spec.here())
    await asyncio.to_thread(subprocess.Popen, [settings.uv, "cache", "prune"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)  # fmt: skip
    free = shutil.disk_usage(Path.home()).free / 1e9
    from bridges.meet import google

    for who in google.Account.here():
        if who.ready() or google.secret("password", who):
            continue
        await notices.request(
            ctx.conn,
            intake.UPDATES,
            kind="rollout",
            about_key=f"meet-profile:{settings.machine}{'' if who.is_own else ':' + who.email}:{ctx.now:%G-W%V}",
            text=f"{settings.machine} cannot join a Google Meet call as {who.email} until its call profile is "
            f"signed in to Google as {who.email}, once, at that Mac: {who.sign_in}. The Chrome window may be left "
            "open; the next call quits it.",
        )
    summary = f"update {request_id} requested; uv cache prune started; {free:.0f} GB free"
    if settings.snapshot_dir:
        from core import snapshot

        try:
            summary += "; snapshot " + await asyncio.to_thread(
                snapshot.run, VALOR_FOLDER, Path(settings.snapshot_dir), ctx.now.astimezone().date()
            )
        except snapshot.Failed as exc:
            summary += f"; snapshot failed: {exc}"
            await notices.request(
                ctx.conn,
                intake.UPDATES,
                kind="rollout",
                about_key=f"snapshot:{ctx.now:%Y-%m-%d}",
                text=f"Tonight's copy of the Valor folder into the work vault committed nothing: {exc}",
            )
    return routines.Ran(None, "started", summary)


def pull_plugins(specs) -> list[subprocess.Popen]:
    """Start a fast-forward of each project's `plugins` directory that sits in
    a git checkout (the onboarding plugin's repo, cloned on the project's Mac
    by its setup run), left to run on its own, so its skills stay current;
    nothing else pulls one. A pull that cannot fast-forward, or a directory in
    no checkout, changes nothing."""
    return [
        subprocess.Popen(
            ["git", "-C", d, "pull", "--ff-only", "-q"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for d in sorted({d for s in specs for d in s.plugins})
        if os.path.isdir(d)
    ]


# How long `update --wait` waits for its request to end or fail.
UPDATE_WAIT_S = 900.0


async def _update(conn, args) -> None:
    """`python -m core update [--wait]`: print the request's id; with
    `--wait`, poll the `updates` stream until the request's latest held,
    failed, restarting or ended row is ended or failed (a request joined
    after an earlier failure may since be held or restarting), and exit 1
    on a failure or after `UPDATE_WAIT_S`."""
    request_id = await intake.request_update(conn, by=args.by, via="the command line")
    print(f"update {request_id} requested")
    if not args.wait:
        return
    deadline = time.monotonic() + UPDATE_WAIT_S
    while time.monotonic() < deadline:
        found = await (
            await conn.execute(
                "SELECT type, payload FROM events WHERE task_id = %s "
                "AND type IN ('rollout.ended', 'rollout.failed', 'rollout.restarting', 'rollout.held') "
                "AND payload->>'effect_id' = %s ORDER BY id",
                (intake.UPDATES, request_id),
            )
        ).fetchall()
        rows = dict(found[::-1])  # the first of each type
        latest = found[-1][0] if found else None
        ended = rows.get("rollout.ended") if latest == "rollout.ended" else None
        failed = found[-1][1] if latest == "rollout.failed" else None
        if ended is not None:
            start = ended.get("from") or (rows.get("rollout.restarting") or {}).get("from")
            if ended.get("outcome") == "up_to_date":
                print(f"up to date at {ended['sha']}")
            else:
                print(f"{ended.get('outcome')}: from {start} to {ended.get('head')}")
            for label in sorted(ended.get("restarted") or {}):
                print(f"restarted {label}")
            for label, why in sorted((ended.get("restart_failed") or {}).items()):
                print(f"not restarted {label}: {why}")
            for line in (ended.get("setup") or {}).get("failed", []):
                print(f"setup failed: {line}")
            for name, state in sorted((ended.get("bridges") or {}).items()):
                print(f"{name} {state}")
            return
        if failed is not None:
            raise SystemExit(f"failed at {failed['step']}: {failed['reason']}")
        await asyncio.sleep(2)
    raise SystemExit(f"still open after {UPDATE_WAIT_S:g} s: held, or no kernel")


async def _workspace(conn, args) -> str:
    """`workspace show TASK` prints where the kernel provisioned it;
    `workspace remove TASK` (Tom's) deletes it, only once the task is
    stopped, merged, or ended, and frees its ports. It also deletes the directory
    a provisioning that died left for a task with no workspace
    (`_unfinished`)."""
    try:
        b = await tasks.brief(conn, args.task_id)
    except KeyError:
        return await _orphan(conn, args)
    if not b.mirror:
        if args.workspace_command == "remove" and os.path.lexists(workspace.layout(args.task_id).root):
            return await _unfinished(conn, args)
        raise SystemExit(f"task {args.task_id} has no workspace the kernel provisioned")
    if args.workspace_command == "show":
        keys = (
            "workspace",
            "mirror",
            "push_url",
            "origin_url",
            "target_branch",
            "base_sha",
            "harness",
            "project",
        )
        return json.dumps({k: getattr(b, k) for k in keys}, indent=2)
    if not await workspace.reclaim(conn, args.task_id, by=args.by, via=args.via):
        f = machine.fold(await ledger.read(conn, args.task_id))
        raise SystemExit(
            f"task {args.task_id} is in {f.state}; only a stopped, merged, or ended task's workspace is removed"
        )
    return f"removed the workspace of task {args.task_id}"


async def _unfinished(conn, args) -> str:
    """The directory of a task whose provisioning died before its
    `workspace.provisioned` row: removed once the task is stopped or
    merged, and its provisioning is not live, with what it left running."""
    lay = workspace.layout(args.task_id)
    key = f"provision:{args.task_id}"
    async with conn.transaction():
        await ledger.lock(conn, f"task:{args.task_id}")
        f = machine.fold(await ledger.read(conn, args.task_id))
        if f.state not in (State.STOPPED, State.MERGED, State.ENDED):
            raise SystemExit(
                f"task {args.task_id} is in {f.state}; only a stopped, merged, or ended task's workspace is removed"
            )
        got = await (
            await conn.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
        ).fetchone()
        if not got[0]:
            raise SystemExit(f"{lay.root} is being provisioned now")
        await git.threaded(workspace.remove, args.task_id, lay)
        await ledger.append(
            conn,
            args.task_id,
            "workspace.removed",
            {"path": str(lay.root), "provenance": ledger.provenance(args.by, args.via, False)},
        )
    return f"removed the unfinished workspace of task {args.task_id}"


async def _orphan(conn, args, *, after_lock=None) -> str:
    """A task directory with no task row: a provisioning that died before
    its start. `remove` deletes it once its provisioning is not live."""
    try:
        lay = workspace.layout(args.task_id)
    except workspace.Refused as exc:
        raise SystemExit(str(exc)) from None
    if not lay.root.is_dir():
        raise SystemExit(f"no task {args.task_id}")
    if args.workspace_command == "show":
        return json.dumps({"orphan": str(lay.root)}, indent=2)
    key = f"provision:{args.task_id}"
    got = await (
        await conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (key,))
    ).fetchone()
    if not got[0]:
        raise SystemExit(f"{lay.root} is being provisioned now")
    try:
        if after_lock is not None:
            await after_lock()  # tests drive the window in which a task row can appear
        if await (
            await conn.execute("SELECT 1 FROM documents WHERE kind = 'task' AND id = %s", (args.task_id,))
        ).fetchone():
            raise SystemExit(
                f"{args.task_id} became a task; remove it as one once it is stopped, merged, or ended"
            )
        await git.threaded(workspace.remove, args.task_id, lay)
    finally:
        await conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
    return f"removed {lay.root}, which no task row names"


async def _run(args) -> None:
    if args.command == "run":
        print(await _run_task(args.task_id))
        return
    if args.command == "call":
        print(await _call(args.session_id))
        return
    if args.command == "serve":
        await _serve()
        return
    if args.command == "judgement-agreement":
        print(json.dumps(await judgement_sites.agreement(settings.dsn(), args.since), indent=1))
        return
    if args.command == "send-check":
        from core import send_check

        if args.send_check_command == "report":
            async with await db.connect() as conn:
                print(json.dumps(await send_check.report(conn, args.since), indent=1))
        else:
            cases = json.loads(Path(args.cases).read_text())
            print(json.dumps(await send_check.replay(cases, port().legs), indent=1))
        return
    if args.command == "calibrate":
        try:
            judgement_sites.check_calibration(args.cases)
        except ValueError as exc:
            raise SystemExit(f"calibrate refused: {exc}") from None
        elsewhere = [
            url for url, default in ((settings.jev_url, JEV_URL), (settings.gemini_url, GEMINI_DECISIONS_URL))
            if url != default
        ]  # fmt: skip
        if elsewhere:
            # A record is what a judgement task lands on: only the providers make one.
            raise SystemExit(
                f"calibrate refused: a calibration asks the providers, not {', '.join(elsewhere)}"
            )
        try:
            judgement_port = port()
        except (credentials.MissingKey, ValueError) as exc:
            raise SystemExit(f"calibrate refused: {exc}") from None
        try:
            record = await judgement_sites.calibrate(judgement_port, settings.dsn(), args.cases)
        except ValueError as exc:
            raise SystemExit(f"calibrate refused: {exc}") from None
        print(json.dumps(record, indent=2))
        return
    if args.command == "routine" and args.finding is None and (args.key or args.evidence):
        raise SystemExit("routine refused: --key and --evidence go with --finding")
    if args.command == "routine" and args.finding is not None:
        if not args.finding.strip():
            raise SystemExit("routine refused: --finding is empty")
        if not args.key:
            raise SystemExit("routine refused: --finding takes at least one --key")
        if not all(k.strip() for k in args.key):
            raise SystemExit("routine refused: a --key is empty")
        try:
            evidence = Path(args.evidence).read_text(errors="replace") if args.evidence else ""
        except OSError as exc:
            raise SystemExit(f"routine refused: --evidence {args.evidence}: {exc.strerror}") from None
        finding = findings.Finding(keys=tuple(args.key), text=args.finding, evidence=evidence)
        async with await db.connect() as conn:
            try:
                said, task = await findings.start_by_hand(
                    conn, args.name, finding, start_project=_routine_project
                )
            except routines.Refused as exc:
                raise SystemExit(f"routine refused: {exc}") from None
            print(said)
            print(task)
            print(await router.queue_line(conn, task))
        return
    if args.command == "routine":
        async with await db.connect() as conn:
            try:
                print(
                    await routines.run(
                        conn,
                        args.name,
                        _routine_runners(),
                        restart=args.restart,
                        start_project=_routine_project,
                        dsn=settings.dsn(),
                    )
                )
            except routines.Refused as exc:
                raise SystemExit(f"routine refused: {exc}") from None
        return
    if args.command == "start" and not args.effort:
        # A seat's level, when it names one; a bare model id names none.
        args.effort = EFFORT.get(args.model)
    async with await db.connect() as conn:
        if args.command == "routines":
            for rep in await routines.reports(conn):
                print(routines.listing(rep))
        elif args.command == "agenda":
            print(json.dumps(await agenda.open_items(conn), indent=2, default=str))
        elif args.command == "start" and args.project:
            started = await _start_project(conn, args)
            print(started)
            print(await router.queue_line(conn, started))
        elif args.command == "start":
            harness = json.loads(Path(args.harness_config).read_text()) if args.harness_config else {}
            workspace = str(Path(args.workspace).resolve()) if args.workspace else None
            try:
                where = tasks.resolve_workspace(workspace, args.target_branch)
            except tasks.WorkspaceRefused as exc:
                raise SystemExit(str(exc)) from None
            try:
                started = await _start_task(
                    conn,
                    args,
                    instruction=args.instruction,
                    workspace=workspace,
                    model=resolve_model(args.model),
                    harness_name=args.harness or resolve_seat(args.model)[0],
                    effort=args.effort,
                    harness=harness,
                    **where,
                )
            except START_REFUSED as exc:
                raise SystemExit(f"start refused: {exc}") from None
            print(started)
            print(await router.queue_line(conn, started))
        elif args.command == "workspace":
            print(await _workspace(conn, args))
        elif args.command == "answer":
            try:
                question_id = await session.answer(
                    conn, args.task_id, args.text, by=args.by, role_played=args.role_played
                )
            except LookupError as exc:
                raise SystemExit(str(exc.args[0])) from None
            print(f"answered question {question_id}; continue with: python -m core run {args.task_id}")
        elif args.command == "shape":
            try:
                written = await session.shape(
                    conn,
                    args.task_id,
                    confirm=args.confirm,
                    amend=args.amend,
                    before=args.before,
                    after=args.after,
                    by=args.by,
                    role_played=args.role_played,
                )
            except (LookupError, ValueError) as exc:
                raise SystemExit(f"shape refused: {exc.args[0]}") from None
            print(f"{', '.join(written)} recorded on task {args.task_id}")
            print(await router.queue_line(conn, args.task_id))
        elif args.command == "feedback":
            try:
                feedback_id = await session.feedback(
                    conn, args.task_id, args.text, by=args.by, role_played=args.role_played
                )
            except LookupError as exc:
                raise SystemExit(str(exc.args[0])) from None
            print(f"feedback {feedback_id} recorded; continue with: python -m core run {args.task_id}")
        elif args.command == "memory" and args.memory_command == "mark":
            try:
                row = await memory.mark(conn, args.record, by=args.by, via=args.via)
            except ValueError as exc:
                raise SystemExit(str(exc)) from None
            print(f"{args.record} marked a standard of working, ledger row {row}")
        elif args.command == "memory" and args.memory_command == "move":
            try:
                print(json.dumps(await memory.move(conn, args.old, args.new)))
            except ValueError as exc:
                raise SystemExit(str(exc)) from None
        elif args.command == "memory" and args.memory_command == "import":
            lines = Path(args.file).read_text().splitlines()
            print(json.dumps(await memory.import_old(conn, lines)))
        elif args.command == "memory":
            print(json.dumps(await memory.ingest(conn)))
        elif args.command == "facts":
            await _facts(conn, args)
        elif args.command == "people":
            try:
                print(json.dumps(await memory.loops(conn, hand=args.hand), indent=1))
            except memory.Unavailable as exc:
                raise SystemExit(str(exc)) from None
        elif args.command == "status":
            state = await tasks.status(conn, args.task_id)
            state["metered_spending"] = _usd(state["spent_usd_micros"])
            state["tree_metered_spending"] = _usd(state["tree_spent_usd_micros"])
            try:
                b = await tasks.brief(conn, args.task_id)
            except KeyError:
                raise SystemExit(f"no task {args.task_id}") from None
            state.update(await outcomes.after_merge(conn, b, await ledger.read(conn, args.task_id)))
            state["queue"] = await router.queue_line(conn, args.task_id)
            print(json.dumps(state, indent=2))
        elif args.command == "used":
            try:
                used_id = await outcomes.mark_used(
                    conn,
                    args.task_id,
                    by=args.by,
                    via=args.via,
                    role_played=args.role_played,
                    note=args.note,
                    delivery=args.delivery,
                )
            except LookupError as exc:
                raise SystemExit(str(exc.args[0])) from None
            print(f"used {used_id} recorded on task {args.task_id}")
        elif args.command == "ledger":
            print(ledger.render(await ledger.read(conn, args.task_id)))
        elif args.command == "stop":
            try:
                written = await tasks.stop_tree(conn, args.task_id, reason=args.reason)
            except tasks.CalibrationTask as exc:
                raise SystemExit(str(exc)) from None
            if not written:
                print("already stopped")
            else:
                print("stopped" + (f" (and {written - 1} descendants)" if written > 1 else ""))
        elif args.command == "correct":
            try:
                c = await corrections.record(
                    conn, args.text, by=args.by, via=args.via, record=args.record, replaces=args.replaces
                )
            except ValueError as exc:
                raise SystemExit(f"correct refused: {exc}") from None
            print(f"correction {c['number']} recorded, ledger row {c['event_id']}")
        elif args.command == "exemplar":
            try:
                c = await corrections.record(
                    conn, args.text, by=args.by, via=args.via, source_class="exemplar", replaces=args.replaces
                )
            except ValueError as exc:
                raise SystemExit(f"exemplar refused: {exc}") from None
            print(f"exemplar {c['number']} recorded, ledger row {c['event_id']}")
        elif args.command == "withdraw":
            try:
                event_id = await corrections.withdraw(conn, args.number, by=args.by, via=args.via)
            except ValueError as exc:
                raise SystemExit(f"withdraw refused: {exc}") from None
            print(f"{args.number} withdrawn, ledger row {event_id}")
        elif args.command == "corrections":
            print(corrections.render(await corrections.in_force(conn)))
        elif args.command == "update":
            await _update(conn, args)


def _secure_login() -> dict:
    return credentials.secure_login(
        host=settings.pghost,
        port=settings.pgport,
        passfile=settings.pg_passfile,
        databases=[settings.database, settings.test_database],
        owner=settings.owner_role,
        kernel_role=settings.kernel_role,
        memory_role=settings.memory_role,
    )


def _kernel_env() -> None:
    """Run this command again in the kernel job's environment when it is not
    in it: over ssh a peer runs `health` or `receive` with none of this
    Mac's settings, so the kernel plist's are taken."""
    from core import health, serve

    plist = health.AGENTS / f"{serve.LABEL}.plist"
    env = plistlib.loads(plist.read_bytes()).get("EnvironmentVariables", {}) if plist.exists() else {}
    if any(os.environ.get(k) != v for k, v in env.items()):
        os.execve(sys.executable, [sys.executable, "-m", "core", *sys.argv[1:]], {**os.environ, **env})


def _realign() -> None:
    """`python -m core realign`, run by the watch's repair task on a Mac
    whose update fails on a diverged checkout: `rollout.realign` on the
    kernel's checkout; what it kept is a `rollout.realigned` row, which the
    watch reads in this Mac's health and gives a task to land or drop; then
    an update is requested. Prints what it did as JSON."""
    from core import rollout, serve

    _kernel_env()
    kept = rollout.realign(serve.ROOT, settings.github_keyfile, settings.machine)

    async def go() -> str:
        async with await db.connect() as conn:
            if kept is not None:
                await ledger.append(conn, intake.UPDATES, "rollout.realigned", kept)
            return await intake.request_update(conn, by="valor", via="python -m core realign")

    print(json.dumps({"kept": kept, "update": asyncio.run(go())}))


def _delegation(since: str, until: str) -> None:
    """`python -m core delegation` (`core/delegation.py`), in the kernel job's environment."""
    from datetime import datetime

    from core import delegation

    _kernel_env()

    async def go() -> dict:
        async with await db.connect() as conn:
            return await delegation.facts(conn, datetime.fromisoformat(since), datetime.fromisoformat(until))

    print(json.dumps(asyncio.run(go())))


def _health(fix: bool) -> None:
    """`python -m core health [--fix]` (`core/health.py`), in the kernel job's environment."""
    from core import health

    _kernel_env()
    health.main(fix)


def _receive(lookup: bool) -> None:
    """`python -m core receive [--lookup]`, in the kernel job's environment:
    the `intake.Inbound` on stdin as JSON, recorded in this Mac's ledger
    (a message another Mac's session handed on, `tools/chat_tasks.py`),
    printing `{"received_id": ...}`; with `--lookup`, the received id of
    the record the JSON's channel, chat and message id name, or null, and
    nothing written. The kernel binds it on its next wake."""
    _kernel_env()
    given = json.loads(sys.stdin.read())

    async def go():
        async with await db.connect() as conn:
            if lookup:
                return await intake.handed(conn, given["channel"], given["chat_id"], given["message_id"])
            return (await intake.receive(conn, intake.Inbound(**given))).received_id

    print(json.dumps({"received_id": asyncio.run(go())}))


def _closed() -> None:
    """`python -m core people closed`, in the kernel job's environment: on
    stdin `{"specs": [...], "names": [...]}`, the specs as the asking Mac
    read them (over ssh this one cannot read its projects folder) and its
    open loops handed here (`memory.loops`); prints `{"cited": ...}`, what
    here names each (`memory.cited`)."""
    _kernel_env()
    given = json.loads(sys.stdin.read())
    specs = [workspace.Spec.from_dict(raw) for raw in given["specs"]]

    async def go():
        async with await db.connect() as conn:
            return await memory.cited(conn, specs, given["names"])

    print(json.dumps({"cited": asyncio.run(go())}, default=str))


def _desk_answered() -> None:
    """`python -m core desk answered`, in the kernel job's environment:
    Tom's answer to an item of this Mac's (JSON on stdin), sent by the main
    Mac (`core/desk_answer.py`). This Mac's Slack bridge passes it on."""
    from core import desk_answer

    _kernel_env()
    given = json.loads(sys.stdin.read())

    async def go():
        async with await db.connect() as conn:
            await desk_answer.hand_in(conn, given)

    asyncio.run(go())


def _desk_restart() -> None:
    """`python -m core desk restart`, in the kernel job's environment."""
    from core import desk_answer

    _kernel_env()

    async def go():
        async with await db.connect() as conn:
            await desk_answer.restart(conn)

    asyncio.run(go())


def _review_relay() -> None:
    """`python -m core review-relay`, in the kernel job's environment: an
    item another Mac's nightly review relayed (JSON on stdin), reported to
    this project's first chat's session (`routines/review`)."""
    from routines.review import runner as review

    _kernel_env()
    given = json.loads(sys.stdin.read())

    async def go():
        async with await db.connect() as conn:
            return await review.relayed(conn, given)

    print(json.dumps({"about_key": asyncio.run(go())}))


def _sync(args) -> bool:
    """The commands that need no event loop. Returns whether it ran one."""
    if args.command == "migrate":
        print(db.migrate(args.db))
        print(json.dumps(_secure_login()))
    elif args.command == "secure-login":
        print(json.dumps(_secure_login()))
    elif args.command == "settings":
        print(settings.as_shell())
    elif args.command == "memory" and args.memory_command == "bench":
        print(json.dumps(memory.bench(args.questions, args.dumps, args.out, args.scratch), indent=1))
    elif args.command == "memory" and args.memory_command == "chats":

        async def go():
            async with await db.connect(args.dsn, application_name="valor memory chats") as conn:
                return await memory.chats(conn)

        print(json.dumps(asyncio.run(go())))
    elif args.command == "google-sign-in":
        from bridges.meet.google import Account
        from core import signin

        who = Account(args.account.lower()) if args.account else Account.own()
        raise SystemExit(signin.sign_in(who, args.what, args.configuration))
    elif args.command == "meet-sign-in":
        from bridges.meet.google import Account
        from core import call

        raise SystemExit(call.sign_in(Account(args.account.lower()) if args.account else None))
    elif args.command == "judgement-keys":
        try:
            status = credentials.copy_keys(settings.vault_env, settings.judgement_keyfile, [JEV_KEY])
            key = credentials.op_read(settings.openrouter_key_ref, settings.vault_env)
            status |= credentials.store_keys(settings.judgement_keyfile, {memory.OPENROUTER_KEY: key})
        except FileNotFoundError:
            raise SystemExit(f"no vault .env at {settings.vault_env}") from None
        for name, what in status.items():
            print(f"{name}: {what}")
    elif args.command == "openai-key":
        from core.gateway import OPENAI_KEY_NAME

        try:
            status = credentials.copy_keys(
                settings.vault_env, settings.openai_keyfile, [OPENAI_KEY_NAME], {OPENAI_KEY_NAME: args.name}
            )
        except FileNotFoundError:
            raise SystemExit(f"no vault .env at {settings.vault_env}") from None
        print(f"{OPENAI_KEY_NAME} (from {args.name}): {status[OPENAI_KEY_NAME]}")
    elif args.command == "google-key":
        from core.call import GOOGLE_KEY

        key = credentials.op_read(args.ref, settings.vault_env)
        status = credentials.store_keys(settings.google_keyfile, {GOOGLE_KEY: key})
        print(f"{GOOGLE_KEY} (from {args.ref}): {status[GOOGLE_KEY]}")
    elif args.command == "github-key":
        try:
            status = credentials.copy_keys(
                settings.vault_env, settings.github_keyfile, [credentials.GITHUB_KEY]
            )
        except FileNotFoundError:
            raise SystemExit(f"no vault .env at {settings.vault_env}") from None
        for name, what in status.items():
            print(f"{name}: {what}")
    elif args.command == "health":
        _health(args.fix)
    elif args.command == "delegation":
        _delegation(args.since, args.until)
    elif args.command == "receive":
        _receive(args.lookup)
    elif args.command == "people" and args.people_command == "closed":
        _closed()
    elif args.command == "realign":
        _realign()
    elif args.command == "review-relay":
        _review_relay()
    elif args.command == "desk":
        from datetime import date

        from core import desk

        if args.desk_command == "add":
            print(asyncio.run(desk.add(args.mac, args.step, args.why, args.link, date.today(), cmd=args.cmd)))
        elif args.desk_command == "answered":
            _desk_answered()
        elif args.desk_command == "restart":
            _desk_restart()
        elif not asyncio.run(desk.done(args.key, date.today())):
            raise SystemExit(f"no open row {args.key} on {desk.URL}")
    elif args.command == "backup":
        if args.plist:
            print(backup.plist().decode(), end="")
            return True
        try:
            path, manifest, pruned = backup.dump()
        except backup.BackupError as exc:
            raise SystemExit(f"backup failed: {exc}") from None
        print(
            f"dumped {manifest['events']['rows']} events (max id {manifest['events']['max_id']}), "
            f"{manifest['documents']['rows']} documents, {manifest['dump_bytes']} bytes to {path}; "
            f"pruned {len(pruned)} files"
        )
    elif args.command == "routine" and args.plist:
        try:
            print(routines.plist(routines.load(args.name)).decode(), end="")
        except routines.Refused as exc:
            raise SystemExit(f"routine refused: {exc}") from None
    elif args.command == "serve" and args.plist:
        from core import serve

        print(serve.plist().decode(), end="")
    elif args.command == "permissions":
        from core import permissions

        raise SystemExit(permissions.probe() if args.probe else permissions.run())
    elif args.command == "restore":
        try:
            print(json.dumps(backup.restore(args.dump, keep=args.keep)))
        except backup.BackupError as exc:
            raise SystemExit(f"restore failed: {exc}") from None
    else:
        return False
    return True


class _Parser(argparse.ArgumentParser):
    """No abbreviated options: a removed flag (`--mode`) must be an error,
    not a prefix of another (`--model`)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)


OPEN_MAX = 10240


def _raise_open_files() -> None:
    """The soft open-file limit to the hard one, so a fan-out of judgement
    calls (a socket each) is not refused by launchd's soft 256. Where the
    hard limit is unlimited and the system refuses that, setrlimit(2)'s own
    rule: `min(OPEN_MAX, rlim_max)`, `OPEN_MAX` 10240 (`sys/syslimits.h`).
    Never lowered."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    for want in (hard, min(OPEN_MAX, hard)):
        if want <= soft:
            return
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
            return
        except ValueError, OSError:
            continue


def main() -> None:
    _raise_open_files()
    parser = _Parser(
        prog="python -m core", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    sub.add_parser("migrate").add_argument("--db")
    start = sub.add_parser("start")
    start.add_argument("instruction")
    start.add_argument("--ceiling", choices=list(tasks.EFFECT_RANK))
    start.add_argument("--parent", help="start a child of this task, at or below its ceiling")
    start.add_argument("--workspace")
    start.add_argument("--model", default="frontier")
    start.add_argument(
        "--effort", choices=EFFORTS, help="the task's own turns' effort (default: the --model seat's, if any)"
    )
    start.add_argument("--harness", choices=("claude_code", "pi", "codex"))
    start.add_argument("--harness-config")
    start.add_argument("--target-branch")
    start.add_argument(
        "--project", help="a project spec's name (in projects_dir) or path: provision the workspace"
    )
    start.add_argument("--base", help="with --project: the base commit (default: the branch's head)")
    start.add_argument("--branch", help="with --project: the branch to start from and merge onto")
    start.add_argument("--by", default="tom")
    start.add_argument("--role-played", action="store_true")
    sub.add_parser("run").add_argument("task_id")
    sub.add_parser("call").add_argument("session_id")
    for name in ("answer", "feedback"):
        reply = sub.add_parser(name)
        reply.add_argument("task_id")
        reply.add_argument("text")
        reply.add_argument("--by", default="tom")
        reply.add_argument("--role-played", action="store_true")
    shape = sub.add_parser("shape")
    shape.add_argument("task_id")
    label = shape.add_mutually_exclusive_group()
    label.add_argument("--confirm", action="store_true", help="the reconciler's decision stands")
    label.add_argument("--amend", help="the decision is wrong or partial: this text says how")
    place = shape.add_mutually_exclusive_group()
    place.add_argument("--before", metavar="T", help="run right before open task T")
    place.add_argument("--after", metavar="T", help="run right after open task T")
    shape.add_argument("--by", default="tom")
    shape.add_argument("--role-played", action="store_true")
    ws_cmd = sub.add_parser("workspace").add_subparsers(dest="workspace_command", required=True)
    ws_cmd.add_parser("show").add_argument("task_id")
    remove = ws_cmd.add_parser("remove")
    remove.add_argument("task_id")
    remove.add_argument("--by", default="tom")
    remove.add_argument("--via", default="the command line")
    sub.add_parser("status").add_argument("task_id")
    used = sub.add_parser("used")
    used.add_argument("task_id")
    used.add_argument("--by", required=True, help="who used the work")
    used.add_argument("--delivery", type=int, help="the task.delivered row's event id")
    used.add_argument("--note")
    used.add_argument("--via", default="the command line")
    used.add_argument("--role-played", action="store_true")
    sub.add_parser("ledger").add_argument("task_id")
    stop = sub.add_parser("stop")
    stop.add_argument("task_id")
    stop.add_argument("--reason", default="stopped from the command line")
    correct = sub.add_parser("correct")
    correct.add_argument("text")
    correct.add_argument("--by", default="tom")
    correct.add_argument("--via", default="the command line")
    correct.add_argument("--record", help="the memory record (<ledger>/<key>) the correction confines")
    correct.add_argument("--replaces", type=int, help="the correction this one withdraws")
    exemplar = sub.add_parser("exemplar")
    exemplar.add_argument("text")
    exemplar.add_argument("--by", default="tom")
    exemplar.add_argument("--via", default="the command line")
    exemplar.add_argument("--replaces", type=int, help="the exemplar this one withdraws")
    withdraw = sub.add_parser("withdraw")
    withdraw.add_argument("number", type=int)
    withdraw.add_argument("--by", default="tom")
    withdraw.add_argument("--via", default="the command line")
    sub.add_parser("corrections")
    sub.add_parser("secure-login")
    google_sign_in = sub.add_parser("google-sign-in")
    google_sign_in.add_argument("--what", required=True, choices=("gcloud", "adc", "gws"))
    google_sign_in.add_argument("--account", help="one a project's spec names; Valor's own by default")
    google_sign_in.add_argument("--configuration", help="gcloud's configuration to sign in")
    sub.add_parser("meet-sign-in").add_argument(
        "--account",
        help="the Google account to sign in as, one a project's spec names; Valor's own by default",
    )
    memory_cmd = sub.add_parser("memory").add_subparsers(dest="memory_command", required=True)
    memory_cmd.add_parser("ingest")
    memory_cmd.add_parser("chats").add_argument("--dsn")
    mark = memory_cmd.add_parser("mark")
    mark.add_argument("record")
    mark.add_argument("--by", default="valor")
    mark.add_argument("--via", default="the command line")
    move = memory_cmd.add_parser("move")
    move.add_argument("old", metavar="FROM")
    move.add_argument("new", metavar="TO")
    memory_cmd.add_parser("import").add_argument("file")
    bench = memory_cmd.add_parser("bench")
    bench.add_argument("questions")
    bench.add_argument("dumps", nargs="+")
    bench.add_argument("--out", required=True)
    bench.add_argument("--scratch", required=True)
    facts = sub.add_parser("facts")
    facts.add_argument("--project", required=True, help="a project spec's name, or a spec file")
    facts_cmd = facts.add_subparsers(dest="facts_command", required=True)
    facts_cmd.add_parser("apply").add_argument("file")
    facts_read = facts_cmd.add_parser("read")
    facts_read.add_argument("--as-of")
    facts_read.add_argument("--kind")
    facts_read.add_argument("--history")
    facts_read.add_argument("--related")
    facts_read.add_argument("--depth", type=int)
    facts_read.add_argument("--sources", action="store_true")
    facts_read.add_argument("--json", action="store_true")
    people_cmd = sub.add_parser("people").add_subparsers(dest="people_command", required=True)
    people_cmd.add_parser("loops").add_argument("--hand", action="store_true")
    people_cmd.add_parser("closed")
    sub.add_parser("settings")
    sub.add_parser("judgement-keys")
    sub.add_parser("openai-key").add_argument("--name", default="OPENAI_API_KEY")
    sub.add_parser("google-key").add_argument("--ref", default=settings.google_key_ref)
    sub.add_parser("github-key")
    sub.add_parser("judgement-agreement").add_argument("--since", help="a day, read in UTC")
    send_cmd = sub.add_parser("send-check").add_subparsers(dest="send_check_command", required=True)
    send_cmd.add_parser("report").add_argument("--since", help="a day, read in UTC")
    send_cmd.add_parser("replay").add_argument("cases")
    calibrate = sub.add_parser("calibrate")
    calibrate.add_argument("cases")
    routine = sub.add_parser("routine")
    routine.add_argument("name")
    routine.add_argument("--plist", action="store_true", help="print the launchd job and exit")
    routine.add_argument("--restart", action="store_true", help="begin a fresh objective after a stop")
    routine.add_argument("--finding", help="start one fix task from this text (the backlog's path)")
    routine.add_argument(
        "--key", action="append", default=[], help="a dedupe key of the finding (repeatable)"
    )
    routine.add_argument("--evidence", help="a file whose text is the finding's evidence")
    sub.add_parser("routines")
    sub.add_parser("agenda")
    sub.add_parser("backup").add_argument("--plist", action="store_true")
    sub.add_parser("serve").add_argument("--plist", action="store_true")
    sub.add_parser("health").add_argument("--fix", action="store_true")
    delegation_cmd = sub.add_parser("delegation")
    delegation_cmd.add_argument("--since", required=True)
    delegation_cmd.add_argument("--until", required=True)
    sub.add_parser("receive").add_argument("--lookup", action="store_true")
    sub.add_parser("realign")
    sub.add_parser("review-relay")
    desk_cmd = sub.add_parser("desk").add_subparsers(dest="desk_command", required=True)
    desk_add = desk_cmd.add_parser("add")
    for flag in ("--mac", "--step", "--why", "--link"):
        desk_add.add_argument(flag, required=True)
    desk_add.add_argument("--command", dest="cmd", default="")
    desk_cmd.add_parser("done").add_argument("key")
    desk_cmd.add_parser("answered")
    desk_cmd.add_parser("restart")
    sub.add_parser("permissions").add_argument("--probe", action="store_true")
    update = sub.add_parser("update")
    update.add_argument("--wait", action="store_true", help="wait for it to end or fail")
    update.add_argument("--by", default="tom")
    restore = sub.add_parser("restore")
    restore.add_argument("dump")
    restore.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if not _sync(args):
        asyncio.run(_run(args))


if __name__ == "__main__":
    main()
