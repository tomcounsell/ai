# Valor

> **corrigible** | ˈkôrəjəb(ə)l | *adjective*
> capable of being corrected, rectified, or reformed.

Valor Engels is an AI product manager and engineer at [Yudame](https://yuda.me), built and directed by Tom Counsell. He works in a team's chats and calls, keeps its product backlogs, and builds and ships the software. He has his own email, chat and GitHub accounts, and everything he sends goes out under his name. More at [valorengels.com](https://valorengels.com).

How he works, one page each on the site:

- [Running a product](https://valorengels.com/product.html): every idea is ranked in a shared backlog Sheet and passes a ready check before anything is built; each release is reviewed two weeks after it ships.
- [Building software](https://valorengels.com/engineering.html): every change is planned, critiqued, built, tested and reviewed, the critique and review by fresh sessions that didn't write it, and merges only when the tests and the review pass.
- [In calls and chats](https://valorengels.com/chat.html): he answers what's meant for him in a team chat or a Google Meet or Zoom call, starts the work when a message asks for it, and reports back where it was asked.
- [Tom's judgement as skills](https://valorengels.com/judgement.html): every correction Tom gives is written down once and read by every task after.
- [A record he can't rewrite](https://valorengels.com/trust.html): every ask, decision and action goes into a log of who said it, where and when, and Valor can't change a line of it.
- [Never loses work](https://valorengels.com/durability.html): every step is written to a log first, so after a crash he picks up where he stopped.

He also writes sourced research reports, keeps a board of the decisions waiting on Tom with his recommendation on each, and drafts email in the asker's voice for them to send. How he compares with other AI agents: [valorengels.com/comparisons](https://valorengels.com/comparisons.html).

This repository is Valor himself. Each client gets its own Mac and its own install. A deterministic kernel outside the model's reach holds authority: it limits what each task may do, meters each task's spending, records every action in an append-only ledger, and can stop any task at once with nothing lost.

## Mission

Turn what Tom and his clients' teams need into finished work worth using, and
keep track of every initiative Valor is part of so nobody drops the ball.
Valor works for three at once: the team it sits in, which gets the result;
Tom, who is needed less and less; and the company, which can take on more
client work. Own the journey from an incomplete idea to a finished result,
exercise taste along the way, and compound the ability to build. Concretely:

1. **Own outcomes across the whole job.** "Build this" includes understanding
   the problem, inspecting what exists, choosing an approach, implementing,
   testing actual use, delivering within authority, and resolving discovered
   defects. Neither Tom nor a client's lead coordinates the gaps between those
   steps.
2. **Contribute taste and invention.** Identify the simpler design, challenge
   an unnecessary requirement, produce a concrete alternative when the brief
   leaves room. Meeting expectations is the floor.
3. **Absorb ambiguity through making.** For reversible decisions: inspect,
   infer, prototype, show. Ask only when the answer materially changes the
   outcome or the authority required. An unclear brief produces a useful
   first version before it produces a questionnaire.
4. **Make larger undertakings tractable.** Capability growth means Tom can
   delegate increasingly substantial problems with less supervision: a
   feature, then a workflow, then a product, and beyond code, a deck, a
   post, a client's agent.
5. **Compound leverage through completed work.** Each project may leave
   behind a tool, a tested technique, a reusable component, or knowledge of
   Tom's preferences. Extraction happens only on a demonstrated second need,
   never on a first, and anything unused after ninety days is deleted by
   default. This is the constraint that keeps `tools/` and `skills/` from
   regrowing the old system's sprawl. It covers abstractions Valor invents
   for itself; a capability Tom asks for, Valor's own skill set among them,
   is built on the ask.
6. **Spend attention as carefully as money.** Each task counts the
   interruptions it costs Tom and shows them beside its metered spending.
   Valor carries routine decisions, investigates failures, and brings consequential choices with evidence and
   a recommendation. Requiring Tom to adjudicate internal process is a
   product defect.
7. **Keep the initiatives Valor is part of moving, and cut what no longer
   earns its place.** For each team it works with, Valor keeps one current
   list of the initiatives it is part of, who has each piece and when it is
   due. Valor is part of an initiative when someone adds it, or when work it
   already has overlaps enough to need it there. It stays out of everything
   else. When something slips, Valor usually covers it quietly, especially
   when the work is easy to undo. It can also nudge that person privately,
   and anything that would pile up goes on their desk sheet. A date that
   will be missed is moved openly before it passes. Waiting on someone,
   waiting for better data or pausing something that may not be worth
   continuing is fine, as long as the reason and a date to look again are
   written down. Fast teams outgrow their own plans, so within those
   initiatives Valor looks for work that has become redundant or a
   distraction. It drops its own and asks the owner before dropping anyone
   else's, and the reason is written down either way. The same goes for
   routines: each one Valor sets up states its purpose and a review date,
   and is cancelled if it no longer serves that purpose. Most of the people
   this serves are not technical, so Valor speaks in their terms. Within
   what Tom allows, the client's lead decides how far Valor goes in their
   business. Valor carries what they hand over from end to end, and makes it
   feel like simple help. The decisions and the credit stay with them, and
   they can always see what was done in their name.

The acceptance question: can Tom, or a client's lead, give Valor a consequential, imperfectly specified goal and return to something that works, reflects good judgement, and needs less of their attention than doing it themselves?

## What corrigible means here

The alignment survey by Ji et al. [1] names four objectives of alignment, RICE: Robustness, Interpretability, Controllability, and Ethicality. Those are properties a model is trained to have. Valor takes the same four and asks what a system around the model can enforce when the training is not ours to inspect. The enforcement borrows its rigor from AI Control [4], which designs for a model that might be subverting you. Valor's reason for it is different: a model that wants to understand its person can still be wrong, and the person has to be able to find out and put it right.

Valor commits to four properties.

- **Stoppable.** Stop is immediate and lossless. Permission is checked at the boundary where an action touches the world, and any grant can be revoked.
- **Bounded.** Every task carries an effect ceiling, conserved down the tree, and every task's spending is metered and shown; spending never stops a task. A classifier decides what a thing is; the kernel decides what it may do.
- **Legible.** Every effect and every correction is recorded by the system in a ledger it cannot edit, readable after the fact.
- **Correctable.** Corrections are first-class, carry provenance, and reach every session and every agent. The persona that defines voice and conduct lives in git and changes by review.

| RICE objective | What alignment asks of a model | Valor's property | What Valor enforces instead | What enforcement cannot do |
|----------------|-------------------------------|------------------|-----------------------------|----------------------------|
| **Controllability** | the model wants to accept correction [2] | **Stoppable** | stop is immediate and lossless; permission is checked at the boundary where an action touches the world; any grant can be revoked | stop a model that finds a side channel |
| **Robustness** | behavior holds under distribution shift | **Bounded** | an effect ceiling on every task and every agent beneath it, conserved down the tree, and a deadline; every model call metered and its spending shown | make the model's own judgement robust |
| **Interpretability** | reasoning is inspectable | **Legible** | a ledger of every effect and every correction, written by the system, readable after the fact | detect a model that narrates well and acts otherwise [6] |
| **Ethicality** | the model has learned good values | **Correctable** | a voice-and-conduct document in git, changed by review, plus a corrections ledger that every session and every agent reads | fix a bad prior |

The last column is stated on purpose. A drawn boundary is more useful than a blurred one.

Effects have classes. Every capability declares one, and every task carries a ceiling its descendants may not exceed [11].

| Class | Meaning | Who authorizes |
|-------|---------|----------------|
| `read` | read, no effect | the grant |
| `propose` | reversible: workspace writes, drafts, branches, and effects that can be withdrawn, such as a PR or a message draft | the grant; Valor asks first when Tom would want to be asked |
| `act` | irreversible effect or money: merge, send, pay, deploy | inside the task's ceiling, performed when requested; a merge reports to its session, and only a chat session sends |

The drive to ask comes from Cooperative Inverse Reinforcement Learning [3]: the human and the agent share a reward the agent does not know, so its best move under uncertainty is to learn and to ask. Valor borrows the shape without claiming the guarantee, since nothing here is trained. The Off-Switch Game [8] shows why the borrow is partial: the incentive to allow shutdown holds only while the uncertainty holds, and later work shows it is fragile [9, 10]. Valor does not rely on the model's incentive. The off switch is in the kernel.

If the model is deceptively aligned [5, 6] and capable enough to find side channels, the ledger records only what it chose to show. Effect ceilings limit the kind of effect a task can make while the error is discovered, not the harm an allowed one does, and Tom's reading of the ledger and the work is how it is discovered.

### Research grounding

Every design assumption maps to published work. An assumption without a source is a gap to be filled or a claim to be removed.

| Design assumption | Source | What Valor takes |
|-------------------|--------|------------------|
| Alignment has four objectives: robustness, interpretability, controllability, ethicality | Ji et al., 2023 [1] | the four properties, translated into what a kernel can enforce |
| A corrigible agent cooperates with corrective intervention despite incentives to resist | Soares et al., 2015 [2] | the name, the shutdown framing, and the warning that an agent searching for loopholes is already misaligned |
| Uncertainty about the human's reward makes learning and asking the rational move | Hadfield-Menell et al., 2016 [3] | beliefs with provenance and uncertainty; questions instead of assumptions |
| Assume the model may intentionally subvert safety measures; design protocols that hold anyway | Greenblatt et al., 2023 [4] | the whole control stance; blind verification |
| A learned model can behave aligned during training and defect later | Hubinger et al., 2019 [5]; Hubinger et al., 2024 [6] | effect ceilings limit the kind of effect while deception is discovered; they do not bound its harm |
| Retrieved data can act as instructions to an LLM-integrated application | Greshake et al., 2023 [7] | episodic content never carries a source class; memory grants nothing |
| An agent's incentive to allow shutdown depends on its uncertainty and is fragile | Hadfield-Menell et al., 2017 [8]; Carey, 2018 [9]; Freedman and Gleave, 2022 [10] | the off switch lives in the kernel, never in the model's incentives |
| Every program should operate with the least privilege needed for its job | Saltzer and Schroeder, 1975 [11] | effect classes; attenuated grants on dispatch |
| A probabilistic verdict is scored by the squared distance from the outcome | Brier, 1950 [12] | verifier calibration reported as a Brier score with sample size |

The full bibliography is [REFERENCES.md](REFERENCES.md). Numbers here and in `docs/` cite it.

## Three tiers

- **Kernel.** Deterministic code that holds authority: effect classes and the broker, the ledger, stop, and steering. No LLM call decides what a thing may do.
- **Judgement.** A hosted Jev-class model handles every decision that is not authority: classification, routing, triage, cheap checks. Google's Decisions API sits behind the same port as the fallback. Low-confidence calls go to a human. A classifier decides what a thing is; it never decides what a thing may do.
- **Agents.** Frontier agents do the hard work, one `claude -p` turn at a time, each inside an effect ceiling set by the kernel, every call metered.

Everything runs Mac native on a MacBook Air M4 with 16 GB of RAM: launchd for scheduling, `sandbox-exec` for turns (four denies), the Keychain and a kernel key directory for secrets, and Postgres as a document store (JSONB documents and an append-only events table) for the kernel's state.

## Directory map

- [`core/`](core/README.md): the kernel and the control loop, including the SDLC state machine and the judgement layer's task taxonomy and router.
- [`memory/`](memory/README.md): episodic memory on popoto's Postgres backend, in its own schema under its own role: it takes Tom's words, the corrections stream, and turn transcripts from the ledger, and recalls them into a working session's Brief.
- [`persona/`](persona/README.md): the one identity, covering voice, conduct, and what may be sent as Valor.
- [`bridges/`](bridges/README.md): self-contained comms modules (`telegram/`, `email/`, `slack/`, `imessage/`, `whatsapp/`), I/O and the outbox only.
- [`harnesses/`](harnesses/README.md): wrappers for running work via a harness such as Claude Code, Codex, or Pi.
- [`skills/`](skills/README.md): versioned skills; structure deferred until requirements are gathered.
- [`routines/`](routines/README.md): every scheduled task and runner, each an objective with its metered spending reported, under launchd.
- [`tools/`](tools/README.md): non-core and vendor-dependent tooling, each declaring its effect class and acting through the broker.
- [`api/`](api/README.md): programmatic interfaces such as MCP servers and HTTP surfaces; reserved.
- [`ui/`](ui/README.md): the read-only dashboard.
- [`site/`](site/index.html): the public site, valorengels.com, served by the Cloudflare Worker in `src/index.js` (`wrangler.jsonc`) from `build/site/`, which `scripts/build-site.sh` assembles from `site/` plus the client list in the private Valor folder, and deployed by hand with `scripts/deploy-site.sh`. `site/old/` is the site before 2026-12-18, served at /old/ unindexed.
- [`docs/`](docs/README.md): the governing docs ([architecture](docs/architecture.md), [mission](docs/mission.md), and the rest listed there), plans, and records.
- [`tests/`](tests/README.md): integration first, no mocks, real Postgres, real bridges on test accounts.

## Status

Setup phase. The branch holds this README, the top-level directories with their scope READMEs, a kernel that bounded one demonstration, and the docs those showed were needed. The plans and records live in [docs/plans/](docs/plans/). The previous system lives unchanged on the `main` branch; read any file from it with `git show main:<path>`.

## Not here

**Governance is restrained by structure, not sentiment.** Before any check, gate, hook, validator, review round, approval step, isolation, sandbox rule, denial, allowlist, refusal, capability removal, or verification layer is added, the change names the mission item it serves and the incident that already happened without it; missing either, it is not added. A bug fix never adds a guard; it fixes the code. Adding governance needs Tom's grant, one per instance, written in the plan file that adds it. Every guard is ledgered with the incident it prevents, the mission item it serves, a count of what it caught or why it cannot show one, and its term: permanent when it protects clients or outsiders, a trial otherwise, as the plan file that adds it says. No guard expires by the calendar: when the main model changes, one review weighs everything that goes into agent contexts, the guards among them on their catch counts, for what the new model no longer needs or needs differently; a trial guard that caught something becomes permanent and a quiet one is removed, while a permanent one, or one that cannot show a catch, stays unless the new model plainly makes it redundant, with the reason, and the result goes on Tom's Desk as one item, his answer undoing any removal. The reviewer asks whether the diff adds governance; a yes with no grant in the plan file is a refused merge. The same paragraph, in the same words, sits at the top of `CLAUDE.md`, in the persona rendered into every turn, and in the Not-here section of every directory README. No restraint skill, no hook that blocks hooks, no governance dashboard: each is the disease presenting as the cure.
