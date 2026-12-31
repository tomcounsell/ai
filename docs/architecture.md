# Architecture

This document says what the kernel and its control loop are made of and which mission item or
constraint each part answers to. The mission, constraints, and evidence are in
[mission.md](mission.md). What each part is built from is in [tech-stack.md](tech-stack.md); the RAM
plan is in [machine.md](machine.md). Citations in brackets point to
[REFERENCES.md](../REFERENCES.md).

**Built** marks what the code in `core/` does today. **Design** marks what the rebuild adds, with
the evidence that justifies it.

## The governing constraint

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

## Three tiers and who decides what

| Tier | Decides | Never decides |
|---|---|---|
| Kernel (`core/`, deterministic code) | what a thing may do: effect ceiling, merge predicate, stop | what a request means |
| Judgement (a hosted Jev-class model behind one port, Google's Decisions API as the fallback behind the same port) | what a thing is: is this request underspecified | whether it may proceed |
| Agents (frontier models, one `claude -p` turn at a time) | how to do the work | anything about their own authority |

A classifier decides what a thing is; the kernel decides what it may do. Low-confidence judgement
takes its task's abstain route. The task taxonomy, the router, `JudgementPort`, and calibration are
in [judgement-layer.md](judgement-layer.md). This document places the judgement tier in the loop and
stops there.

**Design** ([plans/orchestration.md](plans/orchestration.md)). Within the agents tier, Valor's
persona orchestrates and workers do the work. Each chat's session, a team chat's, an email
thread's, or Tom's own chat's, reads and dispatches; the tasks it starts use the skills and report
to it, and only it speaks in its chat. A root task that is no session (from the CLI or a routine)
reports to the operator chat's session (The task and its Brief, the signal channel), or, when there is
none on this Mac, to the record alone. Only a chat session's turn can send (`core/__main__.py`
`_performers`, docs/plans/one-voice.md); the kernel posts nothing itself.

The off switch and the bounds live in the kernel because an agent's
incentive to accept correction depends on its uncertainty and is fragile
[8, 9, 10]. The kernel assumes the model may route around anything it can
reach [4], so authority sits outside the model's reach and outside the
prompt layer.

## The ledger

**Built.** One Postgres table, `events`, append-only: an `UPDATE`, `DELETE`, or `TRUNCATE` raises,
and the kernel's role `valor_kernel` is granted `SELECT` and `INSERT` only. Grants are the first
lock, the trigger the second. Unique indexes make every fold total: one opening and one charge per
model call, one row of each kind per effect, one stop per task, one correction per number, one judge
verdict per task, one row of each kind per turn, and one grant per guard. Writers take a transaction-scoped advisory lock on the task, so two processes racing on
one task serialise. Storage detail, the event types, and how the kernel's database is kept out of a
turn's reach are in [data.md](data.md).

The constraint it enforces: "A ledger the system cannot edit records every effect." The first
demonstration's first incident breached it: Postgres trusted every loopback connection, so a turn
could have written rows as the kernel (rebuild-demonstration.md, Kernel findings 1). The fix was
separation, never a check: the kernel's cluster is unreachable from a turn's sandbox, and a
workspace's Postgres is its own, with password auth.

**Readers.** The kernel's own folds (state, spending, attention, memory's ingest), the status
page, and turns: a turn reads its own project's record (every chat the project's spec lists, both
ways; Tom, 2026-10-24) through the gateway, which answers `valor-record` on the turn's token from
`core/record.py` (and searches the project's memory the same way, `valor-record memory`, and reads and appends the project's facts, `valor-record facts` and `fact`, [memory.md](memory.md), Facts), so the turn never holds a ledger credential ([harnesses.md](harnesses.md),
Reading the project's record). A chat session's `valor-record act` goes the same way: the gateway
requests its `task.start|answer|steer|stop|used` from the broker in the turn, so the session reads the outcome
before it writes the reply that reports it ([plans/act-then-report.md](plans/act-then-report.md)).

## The task and its Brief

**Built.** A task is one document holding its **Brief**, written once when the task starts:

| Field | Meaning |
|---|---|
| `instruction` | the request, verbatim |
| `max_effect_class` | `read`, `propose`, or `act`; no effect under the task may exceed it |
| `workspace` | the directory the task's turns work in |
| `model`, `harness_name` | the model its turns run (the light seat's pinned id unless given), and the harness (`claude_code`, `pi` or `codex`) that runs it |
| `harness` | the harness's settings for the task, its isolation included |
| `target_branch`, `origin_url`, `base_sha`, `mirror`, `push_url`, `project` | where a merge goes, read at start before any turn can touch the workspace's config: the branch, origin's push URL, the head then; for a task the kernel provisioned, also the kernel mirror, where `push_branch` goes, and the project spec with the task's service ports |

The text a turn receives is **dispatched**: rendered as the turn starts, the persona first
(`persona/`, from the kernel's checkout), then the Brief with the task's commitments, every
correction in force, what memory recalls for a working session (`core/memory.py`), the signal
channel (how the turn reaches Tom, with the task's own performers' effects), and the stage file for
its state (`skills/sdlc/<state>.md`); a fresh session gets the verdict channel
(`skills/sdlc/verdict.md`) instead. `turn.started` records the dispatched text whole, its SHA-256,
the persona's SHA-256 and size, and the correction numbers it carried, so what a turn was told is a
lookup.

**State.** A task's state is the SDLC state machine's, folded from its ledger (`core/machine.py`;
[sdlc-state-machine.md](sdlc-state-machine.md)). Stop is final. A run (`core/router.py`) ends when
the task needs Tom (`waiting`, `merge`, `merged`, `stopped`), reaches a stage with no runner, or has
a turn fail. A turn that ends without its stage's signal is followed by the next turn in the same
state; under the resident kernel that turn's step ends first, so any other ready task takes the turn
slot before it.

**Built.** A child task's Brief carries a `parent_id`, and its ceiling never exceeds its parent's:
one above is refused in full (`core/tasks.py`, `child_ceiling`).

## Metered spending

**Built.** Every model call is metered and its price recorded on its task, through a local gateway
with an Anthropic route and an OpenAI route. Spending is derived from the ledger by one fold,
`tasks.money`, and nothing refuses, pauses, or stops a task because of money. The gateway's steps,
routes, charging rules, and the design for rollups are in
[metered-spending.md](metered-spending.md).

## Effect classes and the broker

Effect classes are named and ordered. Every capability declares one, and a task's ceiling bounds
everything beneath it [11].

| Class | Meaning | Who authorizes |
|---|---|---|
| `read` | no effect | the grant |
| `propose` | reversible: a file in the workspace, a branch, a draft, anything that can be withdrawn | the grant; Valor asks first when Tom would want to be asked |
| `act` | irreversible or money: push to a shared remote, merge, send, pay, deploy | the task's ceiling; performed when requested; a merge reported to its session |

**Built.** The broker is the one path for a typed action; model calls and a bridge's receive leave
by other recorded paths, and a turn using a credential it found on the Mac is a gap (How an act
leaves). A **performer** is the code that carries out one action type, and it declares that type's
class; the requester never names a class. For each request the broker, under the task's lock:

- derives the idempotency key from the digest of the action (type,
  target, payload) and the effect's id, so two identical sends are two
  effects and the key holds nothing the turn wrote; a
  repeated request from one turn file returns the first by `request_id`;
- refuses, with an `effect.refused` row, an action with no performer, on a
  stopped task, above the task's ceiling, or one its performer's `refuse` declines;
- performs `read`, `propose`, and `act` at request; a send of a type a
  bridge declares is written as `effect.held` with `release.requested` in
  one transaction, and the owning bridge's outbox performs it.

Performing writes `effect.intent` and commits it before the performer runs, then `effect.outcome`,
holding a session lock on the effect throughout. A kill between the two leaves a dangling intent,
never a silent effect, and frees the lock. The resident kernel settles a dangling `push_branch` or
`merge` from the target, and a chat session's dangling `task.start|answer|steer|stop|used` from the ledger
(`tools/chat_tasks.py` `lookup`), on restart and when it regains its database (`broker.reconcile`, never on an unanswered lookup; the rule is
in [data.md](data.md)), and a bridge's outbox settles its own sends; the intent carries the action,
so any dangling intent can be reconciled.

A `merge` is performed only when the merge predicate holds, read in the transaction that writes its
intent ([sdlc-state-machine.md](sdlc-state-machine.md)); a term that does not hold is an
`effect.refused` naming it. Every term reads a row: what a docs head holds was read once, when the
docs runner kept it. A reviewer reads the diff for governance (CLAUDE.md), and a review that finds it
answers `changes`.

Two performers run in the kernel's process, never forcing: `push_branch` (`act`) pushes one commit
to one branch, never the target branch, to `push_url` or else the origin URL recorded at start;
`merge` (`act`, offered to no turn) pushes a passed candidate onto the target branch at the recorded
origin URL, from the kernel mirror with the GitHub token when there is one. The URL and target
branch are the ones the kernel recorded in the Brief at start, from the project spec, which no turn
changes; the token's own reach bounds which repositories a merge can land on at all
([machine.md](machine.md), Where a merge lands). The kernel finds `git`, `claude`, and `sandbox-exec` on `PATH` and runs them by absolute path
(`core/binaries.py`), and its own merge runs git with `core.hooksPath` off (`core/git.py`;
[tech-stack.md](tech-stack.md), the broker's performers).

The constraint it enforces: bounded authority, metered spending.

## How an act leaves

Valor acts in the world through its own accounts on the client's Mac, and the boundary is access:
what those accounts permit is what Valor can do there, and an account Valor does not hold is one it
cannot act through (docs/business.md, Business item 8). The record is what makes stop, recovery, and
correction real (docs/business.md, constraint "The record is the safety mechanism"), so for each
account this section says whether its actions pass the broker and how they reach the ledger. The
per-account table, with the gaps, is [performers.md](performers.md).

**Built.** Four kinds of path leave the Mac.

- **Through the broker**, as typed actions with `effect.intent` and
  `effect.outcome` rows (or `effect.held`, `release.requested`, and the
  bridge's outcome for a send): `merge` through Valor's GitHub account,
  `valorengels`, with `GITHUB_PUSH_TOKEN`; `telegram.send_message` through
  Valor's Telegram user account; `email.send` through Valor's Gmail
  mailbox over SMTP; `meet.say` and `meet.send_message` through Valor's
  Google account in a Meet call, or as a guest in a Zoom meeting,
  performed by the call's own process ([bridges/meet.md](bridges/meet.md),
  [bridges/zoom.md](bridges/zoom.md)); and `local.send_message`, which
  uses no account.
  `push_branch` also passes the broker, to the task's own bare origin on
  the Mac, with no account.
- **Through the gateway, not the broker**: model calls on the Anthropic
  credential and the OpenAI key, and the judgement tier's calls on the
  TypeSafe key and the Gemini key. Each call is a `gateway.opened` and a
  `gateway.charged` row; a judgement is also a `judgement.answered` or
  `judgement.failed` row, and a fallback answer that came after it a
  quiet `judgement.shadowed` row.
- **Through a bridge's receive, not the broker**: the Telegram bridge reads
  and marks read Valor's Telegram messages, the email bridge reads the
  mailbox over IMAP and sets `\Seen`, and the Slack bridge reads Valor's
  Slack messages over its socket. Each message taken is one
  `message.received` row; marking it read writes no row of its own.
- **Through a routine's read, not the broker**: the `conditions` routine
  fetches each business's repository, private ones included, through
  Valor's GitHub account with `GITHUB_PUSH_TOKEN`. Each repository fetched
  is one `repository.fetched` row ([routines.md](routines.md), Watched
  conditions).

**The gap.** A turn runs as the Mac's one macOS user with Valor's own `gh` login, git credential
helper, SSH agent, and `sentry-cli` auth, can read the login keychain through `security`, reads the shared 1Password vaults through `op`, and reaches
the public internet (Limits, below). Any account whose credential is in that keychain or those vaults, or whose
session is held on the Mac, can be used by a turn around the broker and the gateway, and such a use is recorded only in the turn's transcript, which is the agent's account. The
machine's Claude login is the known case; every business account logged in on the Mac is another.

An `act` inside its task's ceiling leaves when it is requested. What bounds it is the ceiling, stop,
the merge predicate, and each performer's `refuse`; nothing waits for a tap. A
merge that does not land is acted on by why (`verdicts.ensure_merge`): one that failed is requested
again after a delay that doubles from a minute, and after five failures the task ends; a push the
target rejected because its branch moved, cleanly and on paths the candidate does not touch (no
lockfile, no schema), carries the verdicts to the candidate replayed onto the new tip
(`verdicts.carried`) and merges at once, its other new commits never tested with the candidate,
which the status page shows (tested at one sha, merged at another); any other move sends the work
to `patch` to rebase onto the new tip, as often as it moves, spending no review round; a merge
through a pull request (a spec with `merge = "pr"`) whose checks have not finished waits, tried every
minute without spending a try, for up to two hours, and one whose checks failed (a red CI) sends the
work to `patch` to fix them (`checks.failed`), spending no try and no round; a refusal ends the
task, and so does a push GitHub's repository rules refused (`GH013`, a branch that takes only pull
requests), at its first try, its report saying the project has to land through a pull request. A merge that needs the push credential is the one case that reaches Tom, through its session, as a request for the
token, and it is tried again on its own until the token works. Each try is one request (`request_id`
`merge:<digest>:<grants>:<tries>`), so a second step asks nothing twice.

What reaches Tom of a merge goes through a session: when a merge's outcome is `done`, the same
transaction writes one `report` (`report:<effect_id>`, `core/notices.py`) to the session the task
reports to, naming the request, the branch it merged into, and the note the delivering turn wrote
above the `---` line of `done.md`. The session tells its chat in its own words. No report is written
for a push (a step inside the task) or a send (only a session sends, and it knows what it sent).

`approval.granted` rows the ledger already holds are read and counted; nothing writes one.
`db.migrate` refuses each effect still held for an approval (`effect.refused`, `at: migrate`),
except a send whose bridge's outbox holds its release.

## Stop

Stop is immediate and lossless. Lossless means durable state: ledger rows, files on the workspace
disk, and effects the broker confirmed. A turn's process memory is not durable, and a stop discards
it.

**Built.** `python -m core stop` writes `task.stopped` and sends a Postgres notification, in one
transaction. The row is the fence: the gateway refuses every later call and the broker every later
effect by reading it, whether or not the running process ever hears the notification. The runner
that does hear it:

1. revokes the gateway's grant for the task, which cuts every in-flight
   call, streaming or waiting;
2. sends `SIGKILL` to the harness's whole process group;
3. waits until every call of the task is charged;
4. reaps what the turn left behind (see The turn sandbox and reaping);
5. writes `turn.ended` with outcome `stopped`.

`audit` in `tests/test_kernel.py` states what a stop must leave true: every opened call charged, every started turn
ended, no effect between intent and outcome. `tests/test_serve.py` stops a task mid-turn
and asserts the audit is empty.

Ending is not stopping. When Valor ends a task (`task.ended`: the working session decided to stop
after the plan's rounds, a step or provisioning kept failing, or a merge cannot land), nothing runs
and its session gets a report, but the task is not fenced: feedback reopens it in `patch`. A stop (`python
-m core stop`) is final.

**Built.** Stopping a task fences its whole subtree: `stop_tree` writes a `task.stopped` row for the
task and each descendant in one transaction, and the gateway and broker refuse a call or effect whose
task or any ancestor has one (`core/tasks.py`, `fenced_by`).

## The turn

**Built.** A turn is one harness subprocess, metered by the gateway and stoppable at any instant.
`core/runs.py` defines the harness port, `TurnCommand`: the argv, environment, and working directory
for one turn, given the gateway URL, the dispatched Brief, and the turn's id, plus how to read the
result. The kernel never knows which harness it runs; see [harnesses.md](harnesses.md) (Claude Code)
and [pi.md](pi.md).

A task's clarify, plan, build, and patch turns resume one working session, so Valor keeps its
context across a question, a send-back, and feedback; a patch is that session resumed, never a new
agent (Tom, 2026-10-01). Critique, review, and docs run in fresh sessions, and so does the advisor:
a working turn that finishes with only `.valor/advice.md` gets a second opinion from a fresh
session on the other vendor's seat, and its next turn opens with the answer, quoted. Prompts per
state are in [harnesses.md](harnesses.md).

**The signal channel.** A turn reaches the kernel through files under `.valor/` in its workspace,
moved when the turn ends to `.valor/handled/<turn_id>/` and read there: `question.md` (the task
waits for Tom), `no_question.md` (clarify found nothing to ask), `advice.md` (a question for the
advisor, asked between two turns), `plan.json` (the committed plan), `done.md` (a **candidate**),
and `effects/<name>.json` (one effect request each; never a merge). [harnesses.md](harnesses.md)
specifies the layout. The turn controls these files, so the kernel walks to each one relative to
directory descriptors, follows no link, never blocks on a FIFO, and reads only a regular file with
one link and no holes (a sparse file claims a size the turn never wrote), and only up to the size it
checked, in a worker thread off the router's event loop; anything else, and an entry that vanishes
before it is read, is recorded as unreadable with its reason, never its contents, and an entry that
cannot be moved is removed unread (`core/workspace.py`). A critique, docs, or review session's
verdict is its final message, read from the turn's result on the harness's stdout. `turn.collected`
records what the turn left, its state, its verdict, the screens `look` kept (name and size each, or
the reason one was refused), and what was unreadable; `task.delivered` waits for the checks
([sdlc-state-machine.md](sdlc-state-machine.md)).

**An answer or feedback is spent only by a turn that finishes.** After a turn that fails or is
stopped, the next turn opens with it again. This is built because the first demonstration's failed
turn consumed Tom's feedback and the retry was prompted "Continue." (rebuild-demonstration.md,
Kernel findings 4).

## Execution records

Three records say what happened in a turn:

| Record | Written by | Holds | Built |
|---|---|---|---|
| Gateway rows | the gateway (`route: gateway` or `openai`); the judgement port for its own calls (`route: judgement`) | every model call: model, opening estimate, charge, usage; on the OpenAI route the credential, tier, tool calls, and request id | yes |
| Turn record | the kernel | `turn.started` (the state, `fresh` and the stage for a fresh session, harness and its release, argv, the dispatched text, its digest, the persona's digest and size, correction numbers), `turn.collected`, `turn.reaped`, `turn.ended` (outcome, return code, the harness's result, the paths of its stdout and stderr files, metered spend, the transcript copy's digests) | yes |
| Effect ledger | the broker | intent, outcome, refusal, and a bridge send's hold and release, for every effect | yes |

The harness's transcript of tool calls and results is a fourth record, copied into the store when
the turn ends, but it is the agent's own account written inside the sandbox, so nothing that decides
anything trusts it. The verifier re-executes rather than reading it.

These serve legibility: a turn is reconstructable from rows the system wrote. **Design:** the turn
record gains the harness's pid with its creation time (macOS has no pidfd, so this is detection, not
a guarantee) and the working directory, so a crashed runner leaves a record naming which process to
reap and which directory a resume belongs to.

## The turn sandbox and reaping

Each workspace turn runs under a sandbox-exec profile that denies the kernel key directory, the
machine cluster's data directory, the backup disk, and the machine cluster on loopback; the mach
name in the profile is how a turn's processes are found and reaped. Review and test checks run in a
git worktree of the commit from the kernel mirror. Both, and how a turn is reaped, are in
[workspace.md](workspace.md) and [harnesses.md](harnesses.md).

## Corrections and exemplars

**Built.** A correction is one `correction.recorded` row on the `corrections` stream, numbered from
one in the order Tom gave them, with scope (`global` today), source class, and provenance (`by`,
`via`, `at`). Nothing reads a copy: each turn renders every correction in force from the ledger as
it starts, so a correction recorded now reaches the next turn of every task, including tasks started
before it. Correction 1, the governing constraint, rendered into every Brief of the first
demonstration, and each `turn.started` row carries the same digest (rebuild-demonstration.md,
Correction 1 rendering).

Source classes are `direct` (a correction Tom gave, `python -m core correct`) and `exemplar`
(`python -m core exemplar`), numbered in one sequence. A turn renders exemplars under "Exemplars
from Tom", after the corrections; with none recorded the text is the corrections section alone. Both streams are the kernel's;
`memory/` takes them as records and never writes or owns them. The **exemplar ledger** is the same
store with a distinct source class: work Tom loved and why. Without it the system learns to avoid
mistakes and never what excellent looks like. Serves: Evidence, "Tom's feedback, both directions";
Mission item 2; and corrections that are first-class, carry provenance, and reach every session and
agent.

**Built.** Every subagent Claude Code starts inside a turn but the web agent opens with a
worker's cut of the dispatched Brief (its head, the corrections, the working rules) through Valor's
SubagentStart hook (`docs/harnesses.md`,
Corrections reaching subagents); Pi starts none.

**Built.** A later `correction.withdrawn` row naming a correction's number withdraws it (`python -m
core withdraw N`); a replacement is a new correction recorded with `--replaces N`, whose withdrawn
row names it. The ledger is never edited: the number stays taken, the row stays, and no turn renders
it again.

**Design.** A scope beyond `global`, and rendering by relevance, arrive when one is needed or length
measurably costs a turn.

## The attention log

Attention spent is a ledger item. Mission item 6 puts it beside metered spending, and the Evidence
section calls it "hard to perform against".

**Built.** Every question is a `question.asked` row and its answer a `question.answered` row; every
piece of feedback on a delivery is a `feedback.given` row naming the delivery it answers; every
guard Tom keeps is a `guard.granted` row, and an `approval.granted` row the ledger already holds is
read with the rest. Each carries provenance: `by`, `via`, `at`, and `role_played`, true when someone
stood in for Tom. `tasks.status` folds these into the task's attention log, in ledger order,
labelled by kind (`question`, `feedback`, `approval`, `verdict` for a `leg: manual` row already in a
ledger, and `grant`), and counts each kind apart in `attention_counts`, with how many were
role-played and how many are unknown (a field a row never recorded reads as null). `role_played`
exists because the first demonstration's second feedback round was role-played and the ledger could
not say so (rebuild-demonstration.md, Kernel findings 5).

**Design.**

- **Effect on the outcome.** Each entry records whether it changed the
  outcome or the authority required, the two columns of the demonstration's
  attention log. Valor proposes the label in its next delivery; Tom's
  correction overrides it.
- **An attention cost.** Each task counts its interruptions: questions and
  feedback rounds, with approvals and grants counted separately (Tom,
  2026-10-01). The
  kernel never refuses a question because of the count, because a refused
  question makes Valor guess, which costs more attention later. The count
  is shown on the delivery. Per-task attention beside metered spending is
  the pair Mission item 6 asks for.

## The judgement tier in the loop

Each judgement is a Jev call, with Google's Decisions API asked beside it as the fallback, through `JudgementPort` in
[judgement-layer.md](judgement-layer.md) and decides what a thing is, nothing about what it may do.
The SDLC uses two:

1. **Before any plan: is this request thin?** A thin request (a one-line
   ask, one leaning on an example, one naming existing UI without scope)
   goes to `clarify`: one inspecting turn, one message with the material
   questions, the assumed answers, and the approach. A guard Tom granted on
   2026-10-01 (incidents fabrikam #894, a library project's #191 and #188; mission
   items 3 and 6; a trial with no calendar expiry, weighed at the next model-change review). Clarify raised fidelity on one-line
   requests and changed nothing on precise ones; asked unconditionally it
   hurt once (#633), so it is never the default (rebuild-baseline.md,
   Aggregate). **Built:** the judge runner asks before any turn and the
   kernel records `judge.decided` from the answer, firing the seeded guard.
2. **After the tests: are they broad enough?** The breadth check in
   [sdlc-state-machine.md](sdlc-state-machine.md). **Built:** the call and
   the test verdict read from it. **Design:** the test runner (1.4).

## Verification

The review branch of the checks in [sdlc-state-machine.md](sdlc-state-machine.md): one
verification per candidate, beside test and docs, with as many send-backs to patch as the plan
allows (0 or 1, set by the stakes).

**Built.** `fresh.review_runner` is the verifier, registered in the kernel's `runners()`. The
verifier:

- **Reads** the request, Tom's answers and feedback, the plan, the diff, the
  deterministic check results, and the task's requested and refused effects, as files the kernel
  writes. It never reads the agent's narrative (`done.md`, the transcript), so it judges what
  happened and not what Valor said happened. It reads the diff for governance (CLAUDE.md) and
  answers `changes` for a diff that adds any.
- **Runs the suite itself**, in a git worktree of the candidate the kernel set up from the mirror,
  with fresh services, so a delivery saying "all tests pass" is judged against its own run.
- **Is Opus-class, never cheaper** (Tom, 2026-10-01): the reviewer
  seat's Opus 5.5 (Tom, 2026-12-03) in a fresh session, or an Opus-class model from another
  vendor through another harness. A weaker judge underestimates a stronger
  executor [18]; the baseline's Sonnet stand-in accepted a library project's #191 bare at
  fidelity 1 and #633 clarify with the stale-cache bug moved, not removed
  (rebuild-baseline.md, Review rounds). A model grading its own output
  prefers it [16]; no narration, a session that did not build, and checks it
  reran itself are what counter that when the model is the same.
- **Returns a typed verdict:** the verifier answers pass or changes, with
  a result per requirement and a `predicted_failure` probability.
  Every verdict is a ledger row from the first one.

**Calibration.** Calibration is false accept, false reject, and Brier score [12] with sample size;
raw pass rate is never reported alone [14]. Tom's feedback on a delivery and a reverted merge are
the ground truth [4, 17].

**Verify by use.** No run in either experiment looked at a UI result in a browser
(rebuild-baseline.md, Browser use). A headless browser in the workspace (`look`) is a capability for
Mission item 1 ("testing actual use"), specified in [browser.md](browser.md).

## The objective tree

Serves Mission item 4: Tom delegates a feature, then a workflow, then a product. A task is one
record today; the tree design is in [objective-tree.md](objective-tree.md).

## The supervisor turn

**Built.** The kernel, `python -m core serve`, one process per machine kept alive by launchd, holds
the gateway and the broker and runs every task. It wakes on each ledger row (a notification) and
every `serve_tick_s`, binds new messages, writes the reports owed, and advances each task one
step: it folds the task's state from the store and runs that state's runner once (`router.step`). A
task steps again only when a row it did not write arrives, including one written while its step ran,
so one event is one step. A step that fails or raises writes `step.failed` (the state, the check,
the reason, the turn), which the task's status shows. The kernel steps it again itself once a delay
has passed, a minute doubling with each failure in a row (`router.retry_due`), and the next working
turn opens with the reason; at four failures in a row of the same state and check it writes
`task.ended`, and its session gets a report of what failed. A usage-limit failure ("You've hit your … limit · resets 2pm (Asia/Bangkok)", `core/limit.py`) is no try: its `step.failed` carries `until`, the reset, and the task waits for it and runs again, the same doubling after it; a chat session with a person's message unanswered sends that chat one notice per limit window, "I'm offline until 2pm Bangkok time…", through its own send (Tom, 2026-11-21); a message handed on from another chat's session gets none, there or in its first chat (2026-11-24). A provisioning that fails is tried again the
same way, and the third failure ends the task with a report. At most `settings.max_turns` harness turns or checks run at once on a machine (default 2; a turn
slot is a Postgres lock that `python -m core run` also takes; the test, review, and docs checks hold
one throughout); the judge and the merge run beside them. The rendered
context is the same bytes from the same store in any process. The kernel holds no state of its own:
on restart it charges calls whose holder died at their estimate, ends turns with no end as
`interrupted` and reaps their processes (a turn the kernel cancels, at a rollout or a shutdown,
kills, reaps and ends itself the same way), records a turn that ended and was never collected (a
collection that fails is logged and retried as a job before the task's next step), settles kernel
effects left between intent and outcome, stops services a killed kernel left up (not those a live
kernel keeps), and ends the rollout of each of its own merges the running commit contains. When the database
itself fails what a restart cures, the kernel restarts it and stays up (`core/health.py`,
[machine.md](machine.md), launchd); afterward every session lock is gone, so its live jobs
re-take theirs and recovery runs without killing: no reap, no charge at an estimate, and a
turn ends `interrupted` only when none of its processes runs. A
provisioning a killed kernel left unfinished is redone by provisioning, not by recovery: it reaps
what the dead attempt left running, clears its directory, and makes it again. Serves reliable stop
and recovery, and Mission item 1: neither Tom nor a client's lead coordinates the gaps between
steps.

The kernel rolls itself forward to its own merges (`core/rollout.py`): a merge whose outcome names
the push URL and branch of the checkout it runs from. A merge that changes only `persona/`,
`skills/`, `docs/`, `tests/` or top-level `*.md` is fast-forwarded at once, since those are read per
turn or never. Any other holds new jobs but chat sessions' steps until the running ones end (one `rollout.held` row, which
`python -m core health` shows and counts as broken past 6 h), then cancels the background
turn, backs up the database when the diff from the running commit to the one the restart would run
(the checkout's head when it is already past the merge) changes `core/schema.sql`, fast-forwards the
checkout, runs `uv sync --frozen` there when that diff changes `uv.lock` or `pyproject.toml`, runs
the merged code's `db.migrate` (under `db.SCHEMA_LOCK`, which `backup.dump` holds from its snapshot
to the end of `pg_dump`, so a migrate and the nightly backup take turns, each waiting holding no
table lock, rather than queuing every reader of the ledger), writes `rollout.restarting`, and exits; launchd starts it again on
the merged code. That start, before it writes `rollout.ended`, restarts each bridge (`launchctl
kickstart -k`) holding its lock on a commit whose diff to the running one reaches the bridge's code
(`bridges/<name>/`, the `core/` it imports, the dependencies), then the voice job
(`com.valor.voice`) when the diff from the commit the rollout rolled from reaches `tools/voice.py`
or what it imports, then the dashboard (`com.valor.ui`),
and the row names them. An update (`python -m core update`, `/update` in Valor's engineering room,
the 03:00 `update` routine) is a rollout to the branch's tip on the same path, keyed by its request
on the `updates` stream; a tip the running commit has ends it `up_to_date`. An uncommitted `uv.lock`, `pyproject.toml`, or `core/schema.sql` in the checkout
stops the restart before the checkout moves, since the restart would run an edit nothing merged. A
failed step steps the checkout and its dependencies back when they had moved, lifts the hold, writes
`rollout.failed`, and is tried again on the next `serve_tick_s` wake. Once one merge's rollout has
failed three times (`rollout.NOTICE_AFTER`), the operator chat's session gets one report of the step and the reason.

**Steering.** A message for a task is a ledger row (`message.steered`). While a working or chat
turn runs, it reaches the turn after the step in progress, never cutting one off: the runner hears the
row and writes it to the turn's inbox, and Valor's plugin's PostToolUse hook gives it to every agent of
the turn, subagents included, at its next step (`core/runs.py`,
[harnesses.md](harnesses.md#steering-mid-turn)). The turn's main agent taking it is a
`message.delivered` row, and once that turn finishes the message is spent, so no later prompt shows it
again. A message the turn did not take opens the next working turn, as does one taken by a turn that
failed, errored or was stopped (which that turn may already have seen: shown twice, never lost). The
prompt records the last row it read (`turn.started` `read_upto`), so a message that lands while a turn
waits for its slot reaches it at its first step, or the next turn. Fresh sessions and Codex turns take
nothing mid-turn. Only stop interrupts a running turn. Answers and feedback never meet a running turn:
a question ends its turn, and feedback reopens finished work. Serves: corrections reach every session.

## Bridges

A bridge is I/O: it turns an inbound message into a request or a reply on a task, and renders a
chat session's sends on its medium. The kernel's loop is the
one execution engine; delivery is keyed by transport, so an email thread is answered by email.
The kernel side of the port is built (`core/intake.py`, `core/notices.py`, `core/bridge.py`): one
`message.received` row per inbound message, bound by the kernel to start, steer, stop, or none
(answers and feedback reach a task through its chat session); reports owed by the fold, to sessions; and an outbox that hands each bridge the sends
the broker released, all of them a chat session's. Telegram is built in `bridges/telegram/` ([bridges/telegram.md](bridges/telegram.md))
email in `bridges/email/` ([bridges/email.md](bridges/email.md)), Slack in `bridges/slack/`
([bridges/slack.md](bridges/slack.md)), iMessage in `bridges/imessage/` ([bridges/imessage.md](bridges/imessage.md)), WhatsApp in `bridges/whatsapp/` ([bridges/whatsapp.md](bridges/whatsapp.md)), and a local chat page in `bridges/local/`
([bridges/local.md](bridges/local.md)), each a process of its own.

## How a task flows from request to merge

1. **Intake.** Tom's message reaches the kernel through a bridge and is
   his chat's session's next prompt (an email thread is a chat); the
   session starts a task for the work: an effect ceiling (`act`) and
   a provisioned workspace.
2. **Judge, then clarify if thin.** One inspecting turn, one message.
3. **Plan.** The working session writes the plan: approach, stakes, the
   critique loop (0 to 2) and the review loop (0 or 1), and related tech
   debt in scope.
4. **Critique.** A fresh session reads the plan; `revise` sends it back
   while the plan's critique rounds last.
5. **Build.** The working session builds until it writes `done.md`, a
   candidate.
6. **Test, review, and docs, in parallel,** each on the same candidate in
   a fresh session: the suite at head and base plus the breadth check, the
   verifier, and a docs session committing only doc paths. Their
   findings go together to one patch in the resumed working session, and
   the three run again on the new candidate, within the loop counts.
7. **Merge.** A passing delivery merges itself when the merge predicate
   holds, and the merge's report reaches its session: what shipped, in the
   delivering turn's note. Work that has
   not passed when the plan's rounds are spent gets one last round, in
   which Valor patches once more or stops; when it stops, or that round
   does not pass either, the task ends and its session gets a report of what was
   built, what did not pass, and why it stopped. A chat session's `task.steer` of a task reporting to it that is `merged` or
   `ended` goes to `patch` on the same task (`tools/chat_tasks.py`); nothing waits for it: the task reopens in its own workspace,
   resuming its working session, and reports to the session again, so a
   deliverable's task is the worker for its revision rounds.

The attention log, the money spent, and every verdict are read from the ledger at every step. The
states, verdicts, loops, and the merge predicate are owned by
[sdlc-state-machine.md](sdlc-state-machine.md).

## Failure points and where each is caught

| Failure | Caught by | Serves |
|---|---|---|
| A call made outside the meter | the harness's base URL is the gateway; a deliberate direct call is an accepted risk (see Limits) | honest metering |
| Irreversible effect beyond the task's authority | broker reads the class from the performer and refuses an `act` above the task's ceiling or on a stopped task; every `act` that leaves is reported | bounded authority |
| Governance added | the reviewer reads the diff for governance and answers `changes` (CLAUDE.md) | governing constraint |
| A merge on a model's say-so, or redirected by a turn | the merge predicate, three terms read from rows, read with the intent in one transaction; docs commits cut to doc paths once, when the docs runner keeps them; origin's URL and the target branch recorded at start and bound into the merge's payload | bounded authority |
| Two runs of one task at once | a session advisory lock per run; a run whose lock died stops before its next turn | lossless stop |
| A turn writes the ledger | ledger grants and trigger; kernel database denied by the sandbox | ledger the system cannot edit |
| Stop lands mid-call or mid-effect | fence row read by gateway and broker; revoke, kill, drain, reap; intent before outcome, a dangling merge intent reconciled from the target | lossless stop |
| Processes outlive their turn | reap by process group, environment marker, and sandbox mark | lossless stop; 16 GB |
| A failed turn loses Tom's answer or feedback | spent only by a turn that finishes | correction |
| A stand-in's words read as Tom's | `role_played` on answers, feedback, verdicts | provenance |
| Thin request built on a guess | the judge runner's judgement routes a thin request to `clarify` (built) | Mission 3, 6 |
| A wrong plan reaches code | critique, rounds set by stakes (built: a fresh session, `core/fresh.py`) | Mission 1 |
| Delivery claims success | verifier reading checks and the ledger, never the narrative (built: `fresh.review_runner`) | docs describe reality |
| Verifier too lenient | Opus-class reviewer, never cheaper (built) | Evidence |
| Correction never reaches an agent | rendered from the ledger into every Brief; recorded per turn; given to subagents but the web agent | correction |

## Limits

- **A scheming model.** A deceptively aligned model [5, 6] with a side
  channel leaves in the ledger only what passed the kernel. The effect
  ceiling limits the kind of effect a task can make, not the harm one
  allowed effect does: an `act` within it can still send the wrong data
  or merge a damaging change. Nothing bounds harm in general; Tom accepts
  that rather than add destination or quantity limits.
- **The kernel is in the repository Valor merges to.** A delivery that
  changes `core/` merges itself when the merge predicate holds, and the
  kernel rolls forward onto it (`core/rollout.py`), so the effect ceiling
  and the stop are reachable through a merged diff. The merge predicate,
  the suite, and a fresh reviewer from the builder's provider are the
  only checks on that path.
- **Tool results are the agent's account.** The transcript is written in
  the sandbox and can be falsified there, so the verifier runs the suite itself.
- **The sandbox runs as the machine's user.** A deliberate keychain read
  through the `security` tool is not fenced (rebuild-demonstration.md,
  Setup, Isolation), and the public internet is reachable, so a turn set
  on it could reach the provider with the machine's Claude login and
  bypass the meter. Tom accepted this on 2026-10-01 and chose no separate
  macOS user for turns: the gateway gives visibility and honest metering,
  not a hard wall. Effects made with the credentials the kernel holds
  leave only through the broker, which runs outside the sandbox; an
  account a turn reaches through the keychain or a session on the Mac is
  the gap named in How an act leaves.
- **One provider by default.** The reviewer is the builder's model in a
  fresh session; `reviewer_openai` runs it on a second vendor.
