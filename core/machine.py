"""The SDLC state machine: states, verdicts, transitions, loops, the join,
and the merge predicate, as one total fold over a task's ledger rows.

State is never stored. `fold(rows)` reads a task's rows in id order and
applies each row only when it is a transition from the state the task is in;
every other row is listed in `Fold.ignored` with why. It never raises, so
every prefix of every ledger folds to exactly one `State`.

Verdict values are refused at write by Postgres (`constraint_sql`, applied
by `db.migrate`), so the fold never meets a verdict outside its enum from
the kernel; it ignores one anyway.

Pure code: the standard library only, no I/O.
"""

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import PurePosixPath as Path
from typing import Any


class State(StrEnum):
    JUDGE = "judge"
    CLARIFY = "clarify"
    WAITING = "waiting"
    PLAN = "plan"
    CRITIQUE = "critique"
    BUILD = "build"
    CHECKS = "checks"
    PATCH = "patch"
    MERGE = "merge"
    MERGED = "merged"
    ENDED = "ended"
    STOPPED = "stopped"


class Check(StrEnum):
    TEST = "test"
    REVIEW = "review"
    DOCS = "docs"


# The states a turn of the working session runs in.
WORKING = (State.CLARIFY, State.PLAN, State.BUILD, State.PATCH)
# What the fold records as the state of a fresh session's turn: never a
# working state, so its session id is never resumed.
FRESH = "fresh"
# A chat session's `/compact` turn (`core/session.py`): it resumes the
# session, but has acted on no message.
COMPACTION = "compaction"

VERDICTS: dict[State | Check, frozenset[str]] = {
    State.JUDGE: frozenset({"precise", "thin"}),
    State.CLARIFY: frozenset({"asked", "no_material_question", "idle", "failed", "ended"}),
    State.WAITING: frozenset({"answered"}),
    State.PLAN: frozenset({"planned", "asked", "idle", "failed", "ended"}),
    State.CRITIQUE: frozenset({"sound", "revise"}),
    State.BUILD: frozenset({"candidate", "asked", "idle", "failed", "ended"}),
    State.PATCH: frozenset({"candidate", "asked", "ended", "idle", "failed"}),
    State.MERGE: frozenset({"released", "feedback", "rebase"}),
    State.MERGED: frozenset({"feedback"}),
    State.ENDED: frozenset({"feedback"}),
    Check.TEST: frozenset({"pass", "red", "gaps"}),
    Check.REVIEW: frozenset({"pass", "changes"}),
    Check.DOCS: frozenset({"updated", "no_change", "changes"}),
}

TRANSITIONS: dict[tuple[State, str], State] = {
    (State.JUDGE, "precise"): State.PLAN,
    (State.JUDGE, "thin"): State.CLARIFY,
    (State.CLARIFY, "asked"): State.WAITING,
    (State.CLARIFY, "no_material_question"): State.PLAN,
    (State.PLAN, "planned"): State.CRITIQUE,
    (State.PLAN, "asked"): State.WAITING,
    (State.CRITIQUE, "sound"): State.BUILD,
    (State.CRITIQUE, "revise"): State.PLAN,  # while critique rounds remain, else BUILD
    (State.BUILD, "candidate"): State.CHECKS,
    (State.BUILD, "asked"): State.WAITING,
    (State.PATCH, "candidate"): State.CHECKS,
    (State.PATCH, "asked"): State.WAITING,
    (State.CLARIFY, "ended"): State.ENDED,  # Valor stopped the work, or it is done
    (State.PLAN, "ended"): State.ENDED,
    (State.BUILD, "ended"): State.ENDED,
    (State.PATCH, "ended"): State.ENDED,
    (State.MERGE, "released"): State.MERGED,
    (State.MERGE, "feedback"): State.PATCH,
    (State.MERGE, "rebase"): State.PATCH,  # the target moved; spends no round
    (State.MERGED, "feedback"): State.PATCH,
    (State.ENDED, "feedback"): State.PATCH,
}
# CHECKS leaves only through `join`. "answered" returns to the state named on
# the question.asked row. Any state but MERGED goes to ENDED on task.ended.
# Any state goes to STOPPED on task.stopped; nothing leaves STOPPED.

# The verdict row of each stage whose verdict is its own row.
VERDICT_ROWS: dict[str, State | Check] = {
    "judge.decided": State.JUDGE,
    "critique.decided": State.CRITIQUE,
    "test.decided": Check.TEST,
    "review.decided": Check.REVIEW,
    "docs.decided": Check.DOCS,
}
CHECK_ROWS = {"test.decided": Check.TEST, "review.decided": Check.REVIEW, "docs.decided": Check.DOCS}

ROUNDS = (0, 1, 2)
# After the plan's rounds are spent, the one round Valor may still give a
# task that has not passed (join row 5).
LAST_ROUNDS = 1
# Review sends work back at most once: a plan or a critique raise of 2 is
# read as 1, never refused (docs/sdlc-state-machine.md, Loops).
REVIEW_MAX = 1

# The guards each redirect fires under (core/guards.py seeds them).
GUARD_JUDGE = "intake.underspecified"
GUARD_BREADTH = "checks.test.breadth"
GUARD_CRITIQUE = "critique.loop"
GUARD_REVIEW = "review.loop"
GUARD_RESTATED = "build.restated"


def _session_id(value: Any) -> str | None:
    """A session id the next turn may resume: a UUID, or None. The kernel
    passes it to `--resume` and names a transcript file by it."""
    try:
        return value if isinstance(value, str) and str(uuid.UUID(value)) == value else None
    except ValueError:
        return None


def _in(expr: str, values) -> str:
    return f"coalesce({expr}, '') IN ({', '.join(repr(v) for v in sorted(values))})"


VERDICT = "payload->>'verdict'"


def constraint_sql() -> str:
    """The `CHECK` expression that refuses a verdict outside its enum, built
    from `VERDICTS` so the enum lives in one place. Every branch is a
    boolean, never NULL, since a CHECK passes on NULL."""
    rounds = [str(n) for n in ROUNDS]
    branches = []
    for type_, stage in sorted(VERDICT_ROWS.items()):
        test = _in(VERDICT, VERDICTS[stage])
        if type_ == "critique.decided":
            for count in ("critique_rounds", "review_rounds"):
                raised = f"payload->'raised'->>'{count}'"
                test += f" AND ({raised} IS NULL OR {_in(raised, rounds)})"
        branches.append(f"WHEN '{type_}' THEN {test}")
    per_state = " ".join(f"WHEN '{s.value}' THEN {_in(VERDICT, VERDICTS[s])}" for s in WORKING)
    branches.append(
        "WHEN 'turn.collected' THEN ((payload->>'state') IS NULL AND (payload->>'verdict') IS NULL) "
        f"OR coalesce(CASE payload->>'state' {per_state} ELSE false END, false)"
    )
    branches.append(
        "WHEN 'plan.written' THEN "
        f"{_in("payload->>'critique_rounds'", rounds)} AND "
        f"{_in("payload->>'review_rounds'", rounds)}"
    )
    return "coalesce(CASE type " + " ".join(branches) + " ELSE true END, false)"


def constraint_name() -> str:
    """The constraint's name carries a digest of its SQL, so `migrate` can
    tell whether the one in place is current without comparing Postgres's
    deparsed text."""
    return "events_verdict_in_enum_" + hashlib.sha256(constraint_sql().encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Candidate:
    sha: str
    turn_id: str


@dataclass(frozen=True)
class Finding:
    source: str
    kind: str
    text: str


@dataclass(frozen=True)
class CheckVerdict:
    check: Check
    candidate: Candidate
    verdict: str
    findings: tuple[Finding, ...]
    event_id: int
    payload: dict[str, Any]


@dataclass(frozen=True)
class Loops:
    critique_rounds: int
    review_rounds: int


@dataclass(frozen=True)
class JoinResult:
    row: int  # the join table's row, 1 to 6
    target: State
    outcome: str | None  # for MERGE: passed, gaps; for ENDED: did_not_pass
    spends: str | None  # "round" (the plan's) or "last" (Valor's one more) for a send-back
    findings: tuple[Finding, ...]


FRESH_COUNTS = {"critique_revisions": 0, "review_rounds": 0, "last_rounds": 0, "rebases": 0}


@dataclass
class Fold:
    state: State = State.JUDGE
    legacy: bool = False
    # A calibration task (`python -m core calibrate`): metered judgement
    # calls and nothing else. No SDLC row applies; every SDLC writer refuses it.
    calibration: bool = False
    return_to: State | None = None
    open_question: str | None = None
    plan: dict[str, Any] | None = None
    raised: dict[str, int] = field(default_factory=lambda: {"critique_rounds": 0, "review_rounds": 0})
    # The builder's restatement of the stakes, when valid: it can only add
    # the review round (`raised` holds the count).
    restated: dict[str, Any] | None = None
    candidate: Candidate | None = None
    checks: dict[Check, CheckVerdict] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=lambda: dict(FRESH_COUNTS))
    entry: dict[str, Any] | None = None
    entry_finished: bool = False
    join: JoinResult | None = None
    delivery: dict[str, Any] | None = None
    merge_effect: dict[str, Any] | None = None
    # `verdicts.carried` rows applied, oldest first: each moved the verified
    # candidate onto a moved target's new tip.
    carried: list[dict[str, Any]] = field(default_factory=list)
    # The target's tip the latest `rebase.requested` names: what the
    # candidate's own diff starts from after it (`git.fork_point`).
    rebase_tip: str | None = None
    session: str | None = None
    last_collected: dict[str, Any] | None = None
    turn_states: dict[str, str] = field(default_factory=dict)
    ignored: list[dict[str, Any]] = field(default_factory=list)
    # Steering: `message.steered` rows by id, and the last row the prompt
    # of the last working-session turn that finished read (its
    # `read_upto`, else its `turn.started`). Only such a turn renders
    # `next_prompt`, so only it spends steering; it also spends what it
    # took mid-turn (`message.delivered`), which its session, the one the
    # next turn resumes, holds.
    steered: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    steer_since: int = 0
    turn_rows: dict[str, int] = field(default_factory=dict)
    taken: dict[str, set[int]] = field(default_factory=dict)
    spent: set[int] = field(default_factory=set)

    @property
    def steering(self) -> list[dict[str, Any]]:
        """What Tom wrote after the prompt of the last working turn that
        finished without an error, and that no such turn took mid-turn,
        oldest first: the next working turn reads it."""
        return [p for i, p in self.steered if i > self.steer_since and i not in self.spent]

    @property
    def loops(self) -> Loops:
        plan = self.plan or {}
        return Loops(
            max(int(plan.get("critique_rounds", 0)), self.raised["critique_rounds"]),
            min(REVIEW_MAX, max(int(plan.get("review_rounds", 0)), self.raised["review_rounds"])),
        )

    def summary(self) -> dict[str, Any]:
        """The fold as `status` shows it: plain JSON."""
        return {
            "state": self.state.value,
            "legacy": self.legacy,
            "calibration": self.calibration,
            "return_to": self.return_to.value if self.return_to else None,
            "plan": self.plan,
            "loops": {
                "critique_rounds": self.loops.critique_rounds,
                "review_rounds": self.loops.review_rounds,
            },
            "counts": dict(self.counts),
            "candidate": {"sha": self.candidate.sha, "turn_id": self.candidate.turn_id}
            if self.candidate
            else None,
            "checks": {
                c.value: {"verdict": v.verdict, "event_id": v.event_id} for c, v in self.checks.items()
            },
            "join": {"row": self.join.row, "goes_to": self.join.target.value, "outcome": self.join.outcome}
            if self.join
            else None,
            "merge_effect": self.merge_effect,
            "carried": [{k: c.get(k) for k in ("from", "to", "tip", "verdicts")} for c in self.carried],
            "ignored": len(self.ignored),
        }


def _restate(f: Fold, r: Any) -> None:
    """Fold the builder's restated stakes: valid only as an object with a
    string `stakes` and a `review_rounds` in `ROUNDS` that does not lower
    the count; anything else is ignored, never an error."""
    if not isinstance(r, dict) or not isinstance(r.get("stakes"), str):
        return
    n = r.get("review_rounds")
    if not isinstance(n, int) or isinstance(n, bool) or n not in ROUNDS:
        return
    n = min(REVIEW_MAX, n)
    if n < f.loops.review_rounds:
        return
    raised = n > f.loops.review_rounds
    f.raised["review_rounds"] = max(f.raised["review_rounds"], n)
    f.restated = {"stakes": r["stakes"], "raised": raised or bool(f.restated and f.restated["raised"])}


def _candidate(value: Any) -> Candidate:
    return Candidate(str(value["sha"]), str(value["turn_id"]))


def _findings(source: str, payload: dict[str, Any]) -> tuple[Finding, ...]:
    out = []
    for f in payload.get("findings") or []:
        if isinstance(f, dict):
            out.append(Finding(source, str(f.get("kind", "finding")), str(f.get("text", ""))))
        else:
            out.append(Finding(source, "finding", str(f)))
    return tuple(out)


def join(
    checks: dict[Check, CheckVerdict], loops: Loops, counts: dict[str, int], steered: bool = False
) -> JoinResult:
    """The join table, read in its order, first match wins. A join that
    would merge while Tom's steering waits unread (`steered`) goes to
    `patch` instead, spending nothing (row 2), so what he wrote during
    the build reaches the builder before anything merges. The docs verdict holds no row: docs run, and their
    findings go on the delivery. One round count: a review `changes`, a
    red test, and test gaps each send the work back inside the plan's
    `review_rounds` (row 3). Once those are spent, gaps alone merge with
    the gaps listed (row 4); anything else gets one more round, in which
    Valor decides to patch or stop (row 5), and after it the task ends
    (row 6)."""
    r, t = (checks[c].verdict for c in (Check.REVIEW, Check.TEST))
    found = tuple(f for c in (Check.TEST, Check.REVIEW, Check.DOCS) for f in checks[c].findings)
    if r == "pass" and t == "pass":
        return (
            JoinResult(2, State.PATCH, None, None, found)
            if steered
            else JoinResult(1, State.MERGE, "passed", None, found)
        )
    if counts["review_rounds"] < loops.review_rounds:
        return JoinResult(3, State.PATCH, None, "round", found)
    if r == "pass" and t == "gaps":
        return (
            JoinResult(2, State.PATCH, None, None, found)
            if steered
            else JoinResult(4, State.MERGE, "gaps", None, found)
        )
    if counts["last_rounds"] < LAST_ROUNDS:
        return JoinResult(5, State.PATCH, None, "last", found)
    return JoinResult(6, State.ENDED, "did_not_pass", None, found)


def fold(rows: list[dict[str, Any]]) -> Fold:
    """The task's state from its rows, in id order. Total: never raises."""
    rows = [r for r in rows if isinstance(r, dict)]
    start = next((r for r in rows if r.get("type") == "task.started"), None)
    payload = start.get("payload") if start is not None else None
    if isinstance(payload, dict) and payload.get("calibration"):
        return Fold(calibration=True)
    sdlc = isinstance(payload, dict) and payload.get("sdlc") == 1
    if not sdlc:
        return _legacy(rows)
    f = Fold()
    started = False
    for row in rows:
        try:
            why = _apply(f, row, started)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            why = f"malformed: {exc!r}"
        if row.get("type") == "task.started" and not started:
            started = True
        if why:
            f.ignored.append({"id": row.get("id"), "type": row.get("type"), "why": why})
    return f


def _enter(f: Fold, state: State, entry: dict[str, Any]) -> None:
    f.state = state
    f.entry = entry
    f.entry_finished = False


def _apply(f: Fold, row: dict[str, Any], started: bool) -> str | None:
    kind, p = row["type"], row["payload"]
    if not isinstance(p, dict):
        return "payload is not an object"
    if f.state is State.STOPPED:
        return "the task is stopped"
    if kind == "task.started":
        if started:
            return "a second task.started"
        _enter(f, State.JUDGE, {"type": kind, "id": row.get("id"), "payload": p})
        return None
    if kind == "task.stopped":
        _enter(f, State.STOPPED, {"type": kind, "id": row.get("id"), "payload": p})
        return None
    entry = {"type": kind, "id": row.get("id"), "payload": p}
    s = f.state
    if kind == "turn.started":
        f.turn_states[str(p["turn_id"])] = (
            FRESH if p.get("fresh") else COMPACTION if p.get("compaction") else str(p.get("state"))
        )
        f.turn_rows[str(p["turn_id"])] = int(p["read_upto"] if "read_upto" in p else row.get("id") or 0)
        return None
    if kind == "workspace.removed":
        # The session's transcript was in the workspace: the next turn is a new session.
        f.session = None
        return None
    if kind == "message.steered":
        f.steered.append((int(row.get("id") or 0), p))
        return None
    if kind == "message.delivered":
        f.taken.setdefault(str(p["turn_id"]), set()).add(int(p["steered_id"]))
        return None
    if kind == "turn.ended":
        turn_id = str(p["turn_id"])  # read before anything changes, so a malformed row changes nothing
        result = p.get("result") or {}
        if not isinstance(result, dict):
            return "turn.ended result is not an object"
        # Only the working session's turns name the session the next
        # clarify, plan, build, or patch turn resumes; a fresh session's
        # (critique, review, docs) never does.
        if _session_id(result.get("session_id")) and f.turn_states.get(turn_id) != FRESH:
            f.session = result["session_id"]
        # A turn that ended in an error has not acted on the steering, so it
        # stays for the next turn, even what it took mid-turn.
        if (
            p.get("outcome") == "done"
            and not result.get("is_error")
            and turn_id in f.turn_states
            and f.turn_states[turn_id] not in (FRESH, COMPACTION)
        ):
            f.steer_since = max(f.steer_since, f.turn_rows.get(turn_id, 0))
            f.spent |= f.taken.get(turn_id, set())
        if (
            p.get("outcome") == "done"
            and not result.get("is_error")
            and f.turn_states.get(turn_id) == s.value
        ):
            f.entry_finished = True
        return None
    if kind == "judge.decided":
        if s is not State.JUDGE:
            return f"judge verdict in {s}"
        verdict = p["verdict"]
        if verdict not in VERDICTS[State.JUDGE]:
            return "verdict outside its enum"
        _enter(f, TRANSITIONS[(State.JUDGE, verdict)], entry)
        return None
    if kind == "turn.collected":
        f.last_collected = p
        state, verdict = p.get("state"), p.get("verdict")
        if state is None:
            return "a turn.collected without a state"
        if state != s.value:
            return f"collected in {state}, the task is in {s}"
        if verdict not in VERDICTS[s]:
            return "verdict outside its enum"
        if verdict == "no_material_question":
            _enter(f, State.PLAN, entry)
        elif verdict == "candidate":
            f.candidate = _candidate(p["candidate"])
            _restate(f, p.get("restated"))
            f.checks = {}
            f.join = None
            f.merge_effect = None
            _enter(f, State.CHECKS, entry)
        # `asked`, `planned`, and `ended` move on their own rows, written with this one.
        return None
    if kind == "question.asked":
        asked_in = p.get("state", s.value)
        if s not in WORKING or asked_in != s.value:
            return f"question asked in {asked_in}, the task is in {s}"
        # Read before anything changes, so a malformed row changes nothing.
        question_id = p["question_id"]
        if not isinstance(question_id, str):
            # Its answer could never name it: an answer's id is compared as written.
            return "malformed: question_id is not a string"
        f.return_to = s
        f.open_question = question_id
        _enter(f, State.WAITING, entry)
        return None
    if kind == "question.answered":
        if s is not State.WAITING or p.get("question_id") != f.open_question:
            return "no open question with that id"
        back = f.return_to or State.BUILD
        f.return_to = None
        f.open_question = None
        _enter(f, back, entry)
        return None
    if kind == "plan.written":
        if s is not State.PLAN:
            return f"plan written in {s}"
        if int(p["critique_rounds"]) not in ROUNDS or int(p["review_rounds"]) not in ROUNDS:
            return "loop counts outside 0..2"
        f.plan = {k: p.get(k) for k in ("path", "commit", "sha256", "stakes", "critique_rounds",
                                          "review_rounds", "scope")}  # fmt: skip
        _enter(f, State.CRITIQUE, entry)
        return None
    if kind == "critique.decided":
        if s is not State.CRITIQUE:
            return f"critique verdict in {s}"
        if not f.plan or p.get("plan_sha256") != f.plan.get("sha256"):
            return "critique of a plan that is not the current one"
        verdict = p["verdict"]
        if verdict not in VERDICTS[State.CRITIQUE]:
            return "verdict outside its enum"
        raised = p.get("raised") or {}
        if not isinstance(raised, dict) or any(
            k in f.raised and (not isinstance(v, int) or isinstance(v, bool) or v not in ROUNDS)
            for k, v in raised.items()
        ):
            return "raised counts outside 0..2"
        # Validated whole, then applied, so a row never half-applies.
        for k, v in raised.items():
            if k in f.raised:
                f.raised[k] = max(f.raised[k], v)
        if verdict == "revise" and f.counts["critique_revisions"] < f.loops.critique_rounds:
            f.counts["critique_revisions"] += 1
            _enter(f, State.PLAN, entry)
        else:
            _enter(f, State.BUILD, entry)
        return None
    if kind in CHECK_ROWS:
        check = CHECK_ROWS[kind]
        if s is not State.CHECKS:
            return f"{check} verdict in {s}"
        candidate = _candidate(p["candidate"])
        if candidate != f.candidate:
            return "stale: keyed to a candidate that is not the current one"
        if p["verdict"] not in VERDICTS[check]:
            return "verdict outside its enum"
        f.checks[check] = CheckVerdict(
            check, candidate, p["verdict"], _findings(check.value, p), row.get("id") or 0, p
        )
        if len(f.checks) == 3:
            result = join(f.checks, f.loops, f.counts, steered=bool(f.steering))
            f.join = result
            if result.spends == "round":
                f.counts["review_rounds"] += 1
            elif result.spends == "last":
                f.counts["last_rounds"] += 1
            _enter(
                f,
                result.target,
                {
                    "type": "join",
                    "id": row.get("id"),
                    "payload": {"row": result.row, "outcome": result.outcome},
                },
            )
        return None
    if kind == "task.delivered":
        f.delivery = p
        return None
    if kind == "feedback.given":
        if s not in (State.MERGE, State.MERGED, State.ENDED):
            return f"feedback in {s}"
        f.counts = dict(FRESH_COUNTS)
        _enter(f, State.PATCH, entry)
        return None
    if kind == "task.ended":
        # Valor ended the work (the kernel writes it: a decision to stop, a
        # step or provisioning that kept failing, a merge that cannot land).
        if s in (State.MERGED, State.ENDED):
            return f"task ended in {s}"
        _enter(f, State.ENDED, entry)
        return None
    if kind == "rebase.requested":
        # The merge's push was rejected because the target moved and the
        # kernel could not carry the candidate onto it (`_carry`): the
        # working session rebases onto it. Spends no round.
        if s is not State.MERGE:
            return f"rebase requested in {s}"
        f.counts["rebases"] += 1
        f.rebase_tip = p.get("tip") or f.rebase_tip
        _enter(f, State.PATCH, entry)
        return None
    if kind == "checks.failed":
        # The merge's pull request's own checks failed (a red CI,
        # `verdicts._checks_failed`): the working session fixes them.
        # Spends no round.
        if s is not State.MERGE:
            return f"checks failed in {s}"
        _enter(f, State.PATCH, entry)
        return None
    if kind == "verdicts.carried":
        return _carry(f, p)
    if kind in ("effect.held", "effect.intent", "effect.outcome", "effect.refused"):
        return _merge_effect(f, kind, p, entry)
    return None


def _carry(f: Fold, p: dict[str, Any]) -> str | None:
    """The kernel replayed the verified candidate and its docs head onto a
    moved target's new tip with an identical patch (`verdicts._carry`):
    the replayed sha becomes the current candidate, carrying the test,
    review, and docs verdicts (the docs head the replayed one) and the
    delivery, so the merge predicate reads them for it. The task stays in `merge` with no merge
    effect for the new sha; it spends no rebase."""
    if f.state is not State.MERGE:
        return f"verdicts carried in {f.state}"
    old, new = p["from"], p["to"]
    if f.candidate is None or _candidate(old) != f.candidate or len(f.checks) != 3:
        return "carried from a candidate that is not the current verified one"
    if f.checks[Check.DOCS].payload.get("head") != old["head"]:
        return "carried from a docs head that is not the current one"
    moved, head = _candidate(new), str(new["head"])
    named = {"sha": moved.sha, "turn_id": moved.turn_id}
    f.checks = {
        c: replace(
            v,
            candidate=moved,
            payload={**v.payload, "candidate": named, **({"head": head} if c is Check.DOCS else {})},
        )
        for c, v in f.checks.items()
    }
    f.candidate = moved
    if f.delivery is not None and f.delivery.get("candidate") == {
        "sha": old["sha"],
        "turn_id": old["turn_id"],
    }:
        f.delivery = {**f.delivery, "candidate": named}
    f.merge_effect = None
    f.carried.append(p)
    return None


def _merge_effect(f: Fold, kind: str, p: dict[str, Any], entry: dict[str, Any]) -> str | None:
    """A merge effect registers from the row that first carries its action:
    `effect.refused`, `effect.intent` (a merge the broker performed at
    once), or `effect.held` (a ledger's merge held for an approval the
    kernel no longer takes)."""
    fresh = not f.merge_effect or p.get("effect_id") != f.merge_effect["effect_id"]
    if kind in ("effect.held", "effect.refused") or (kind == "effect.intent" and fresh):
        if p.get("action_type") != "merge":
            return None
        named = _candidate((p.get("payload") or {})["candidate"])
        if named != f.candidate:
            return "a merge effect for a candidate that is not the current one"
        state = {"effect.held": "held", "effect.refused": "refused", "effect.intent": "in_flight"}[kind]
        f.merge_effect = {
            "effect_id": p["effect_id"],
            "state": state,
            "candidate": {"sha": named.sha, "turn_id": named.turn_id},
            "payload_sha256": p.get("payload_sha256"),
            **({"at": p["at"]} if kind == "effect.refused" and p.get("at") else {}),
        }
        return None
    if fresh:
        return None
    if kind == "effect.intent":
        f.merge_effect = {**f.merge_effect, "state": "in_flight"}
        return None
    f.merge_effect = {**f.merge_effect, "state": p.get("kind")}
    if p.get("kind") == "done" and f.state is State.MERGE:
        _enter(f, State.MERGED, entry)
    return None


def label(rows: list[dict[str, Any]]) -> str:
    """The task's state as the status page and the project's record show it:
    `calibration`, `stopped` (a `task.stopped` on the task itself), `node`
    for a task the state machine does not drive (a routine's run, an
    objective, a task from before it), else its state."""
    f = fold(rows)
    if f.calibration:
        return "calibration"
    if any(isinstance(r, dict) and r.get("type") == "task.stopped" for r in rows):
        return "stopped"
    return "node" if f.legacy else f.state.value


def _legacy(rows: list[dict[str, Any]]) -> Fold:
    """A task started before the state machine, folded with the old kernel's
    own precedence: stopped; a delivery not reopened by feedback; an
    unanswered question; feedback after a delivery; any turn; nothing."""
    f = Fold(legacy=True)
    stopped = delivered = reopened = turns = False
    asked: dict[str, bool] = {}
    fresh: set[str] = set()
    for row in rows:
        try:
            kind, p = row["type"], row["payload"]
            if kind == "task.stopped":
                stopped = True
            elif kind == "task.delivered":
                delivered, reopened = True, False
                f.delivery = p
            elif kind == "feedback.given":
                reopened = True
            elif kind == "question.asked":
                asked[str(p["question_id"])] = False
            elif kind == "question.answered":
                asked[str(p["question_id"])] = True
            elif kind == "turn.started":
                turns = True
                if p.get("fresh"):
                    fresh.add(str(p["turn_id"]))
            elif kind == "turn.ended":
                result = p.get("result") or {}
                if str(p["turn_id"]) not in fresh:
                    f.session = _session_id(result.get("session_id")) or f.session
        except (KeyError, TypeError, AttributeError) as exc:
            f.ignored.append({"id": row.get("id"), "type": row.get("type"), "why": f"malformed: {exc!r}"})
    if stopped:
        f.state = State.STOPPED
    elif delivered and not reopened:
        f.state = State.MERGE
    elif not all(asked.values()):
        f.state, f.return_to = State.WAITING, State.BUILD
        f.open_question = next(q for q, done in asked.items() if not done)
    elif delivered and reopened:
        f.state = State.PATCH
    elif turns:
        f.state = State.BUILD
    return f


# Markdown that is instruction, not description: rendered into a turn's
# Brief or read by a harness as its standing orders. A docs commit never
# touches these; changing them is the builder's work, under review.
# Compared casefolded: this Mac's file system ignores case, so `claude.md`
# or `Skills/build.md` is read as `CLAUDE.md` or `skills/` on a clone.
INSTRUCTION_FILES = ("claude.md", "claude.local.md", "agents.md", "agents.override.md")
INSTRUCTION_DIRS = ("skills", "persona", ".claude")


def is_doc_path(path: str) -> bool:
    """Whether a docs commit may touch this path: a Markdown file, and not
    one that instructs a turn (`INSTRUCTION_FILES` anywhere, anything under
    `INSTRUCTION_DIRS` at any depth), whatever the case of any part. A plan
    cannot widen this."""
    parts = [part.casefold() for part in Path(path).parts]
    if not parts or not parts[-1].endswith(".md"):
        return False
    if parts[-1] in INSTRUCTION_FILES:
        return False
    return not any(part in INSTRUCTION_DIRS for part in parts[:-1])


def merge_predicate(f: Fold, payload: dict[str, Any]) -> list[str]:
    """The three terms of the merge predicate over a merge effect's payload.
    Returns each term that does not hold, named; empty means the merge may
    be performed. The docs verdict is no term: docs run, and the merge
    lands the head they kept, or the candidate when they kept none. A
    candidate the kernel carried onto a moved target (`verdicts.carried`)
    is the current one, its verdicts and docs head the carried ones."""
    failed = []
    named = payload.get("candidate") or {}
    current = f.candidate
    checks = f.checks
    docs = checks.get(Check.DOCS)
    head = (docs.payload.get("head") if docs else None) or (current.sha if current else None)
    if (
        f.state is not State.MERGE
        or current is None
        or named != {"sha": current.sha, "turn_id": current.turn_id}
        or len(checks) != 3
        or payload.get("head_sha") != head
    ):
        failed.append("1: one current candidate with its checks decided, named by this merge")
    test = checks.get(Check.TEST)
    gaps_ok = (
        test is not None
        and test.verdict == "gaps"
        and f.counts["review_rounds"] >= f.loops.review_rounds
        and (f.delivery or {}).get("outcome") == "gaps"
    )
    if test is None or not (test.verdict == "pass" or gaps_ok):
        failed.append("2: test passed, or gaps with the plan's rounds spent and the gaps on the delivery")
    review = checks.get(Check.REVIEW)
    if review is None or review.verdict != "pass":
        failed.append("3: review passed")
    return failed
