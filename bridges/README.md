# bridges

Self-contained comms modules.

## Scope

- One module per channel: `telegram/`, `email/`, `slack/`, `imessage/`, `whatsapp/`, `local/`, and later others; `meet/`
  is a Google Meet call's page, driven by the call's own process (`core/call.py`), not a resident
  bridge, and `zoom/` is a Zoom meeting's page for the same call, built on `meet/`'s Chrome and
  socket.
- Each does I/O and the outbox only: receive, normalize, hand to `core/`; take an outbound message the broker released and deliver it.
- Each conforms to one port in `core/`, so a bridge can be replaced without touching anything else.
- Test accounts are configured per bridge for `tests/`.

Each bridge holds its lock on a connection named `valor-<channel>@<commit>`, the commit it started at; a kernel start that ends a rollout restarts each bridge whose code that rollout changed (`launchctl kickstart -k`, `core.serve.restart_bridges`, [docs/machine.md](../docs/machine.md)).

Entry points: `python -m bridges.telegram run | login | keys | --plist`, `python -m bridges.email run | keys | --plist`, `python -m bridges.slack run | keys | manifest | --plist`, `python -m bridges.imessage run | --plist`, `python -m bridges.whatsapp run | pair | install | --plist`, and `python -m bridges.local run | open | --plist`.

Governed by [docs/bridges/telegram.md](../docs/bridges/telegram.md), which owns the bridge port, [docs/bridges/email.md](../docs/bridges/email.md), [docs/bridges/slack.md](../docs/bridges/slack.md), [docs/bridges/imessage.md](../docs/bridges/imessage.md), [docs/bridges/whatsapp.md](../docs/bridges/whatsapp.md), [docs/bridges/local.md](../docs/bridges/local.md), [docs/bridges/meet.md](../docs/bridges/meet.md), and [docs/bridges/zoom.md](../docs/bridges/zoom.md).

## Imports

- May import: `core/` ports only.
- Imported by: nothing except the process that starts it and `tests/`. Bridges never import each other, but for `zoom/` on `meet/`'s call page (one call, one mechanism); `rpc.py` is the one stdio child mechanism `imessage/` and `whatsapp/` both run on.

## Effect classes

- Inbound receipt is `read`.
- Delivering a message is `act` (send). A bridge delivers only what the broker released on the ledger (`release.requested`); it never decides that a message may go. The one exception is Tom's Desk cards in his own Slack DM (`bridges/slack/cards.py`; Tom, 2026-12-29).
- Posting a withdrawable draft where the channel allows it is `propose`.
- A bridge declares, per operation, which class it performs, and reaches the world only through the broker.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Routing, triage, and judgement about what a message means or who handles it. That is `core/`.
- Session creation, queueing, and turn execution. That is `core/` and `harnesses/`.
- Persona rendering or text rewriting before send. That is `persona/` through `core/`.
- Retry policies that resend without a new request.
- Dashboards or status pages. That is `ui/`.
