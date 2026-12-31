# persona

Everything that defines Valor as one identity.

## Scope

- Identity, voice, and conduct.
- What acting as Valor means for tone and for what may be sent under Valor's name.
- One persona: `identity.toml`, `turn.md`, `voice.md`, `conduct.md`, `governance.md`, and `delivery.md`. `core/persona.py` renders them at the head of every turn's text, reading nothing outside this directory; a section `ONLY` names ("In a call", "In a 1:1 call", "In a group call", the two team-chat sections) goes only to the kind of turn it is written for (a call's worker, a chat session). `governance.md` holds the governance paragraph and the "Tests are not governance." paragraph in the same words as `CLAUDE.md`. Every fresh session (critique, review, docs) gets a task's persona. A Claude Code subagent gets none of it but the working rules: `governance.md` and the conduct sections `core/persona.py` `WORKER` names (`persona.worker`).
- This README is not rendered.

Every outbound message and PR leaves as Valor. There is no per-space identity and no mode that sends as anyone else.

Governed by [docs/persona.md](../docs/persona.md).

## Imports

- Imports nothing. It holds text, not code.
- Read by: `core/persona.py`, which `core/tasks.py` calls when it renders a turn, and which `core/call.py` calls for the "In a call" section with its 1:1 or group one, and "Live audio", of `conduct.md` in a Live call's instruction (`persona.section`). Nothing else reads these files.

## Effect classes

Holds none. The persona shapes what is said; the broker decides whether it may leave.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.

- Per-channel or per-space personas. There is one.
- Rules that decide what may be sent. Sending is an `act` gated in `core/`.
- Harness-specific prompt plumbing. That is `harnesses/`.
- Skill bodies. Those are `skills/`.
