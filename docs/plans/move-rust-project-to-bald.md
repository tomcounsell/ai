# Move the Rust client project from the Pirate to the Bald

Task 3eea6a46. Valor's decision, product room, 2026-12-31; a two-way door
(moving back is the spec's `machine` line). The project's name, chats and
people live in its private spec (`~/Desktop/Valor/projects/`), not here.

**Why.** Observed (task 9ce8c9c1): the Pirate's disk filled twice on 30 Dec
(Postgres crash-looping, then write errors and a failed step). The cause was
this project's Rust tasks, which keep 3-6 GB of `target/` each (one reached
8.3 GB). The Bald had 35 GB free at planning. No cap and no shared build
folder: a cap is a new limit, and the shared folder was tried and reverted.

**Stakes.** Live client chats change Macs. A wrong step drops a client's
message, answers one twice, or leaves a Rust build filling the Pirate.

## Already done at planning (observed, 2026-12-30 23:0x UTC)

- Pirate: 6.7 GB free. No cargo was running. The one large workspace
  belonged to an ended task (5d557c4b7821, 8.4 GB). It was removed with
  `python -m core workspace remove`, leaving 15 GB free. Nothing on the
  never-delete list was touched.
- Open tasks of the project in the Pirate's ledger: 51a39bd81822 (build,
  running) and dc9150c1b157 (clarify, its question waiting since 30 Dec
  about 08:00 UTC).
- No routine is specific to this project (`routines/*` names none). The
  shared routines read each spec's `machine`, so they follow the edit.
- The Pirate has no `op-token.<client>` and the clone has no `.env`, so
  no client credential moves. Valor's GitHub, Slack and Telegram keys are
  already on the Bald.

## Steps (build), in docs/rollout.md's "Moving a project" order

1. **Bald setup.** Install rustup with the stable and nightly toolchains,
   which the Pirate has, plus `cargo-nextest` and `dx` as the Pirate has
   them. Postgres 18, pgvector and bash 4 are already present. Confirm `jq`
   and the `[env]` paths. Clone the repo to `~/src/<project>`.
2. **Tasks.** 51a39bd81822 finishes on the Pirate, because a running task
   finishes where it started (rollout step 1). The 15 GB free covers one
   build. Default for dc9150c1b157: leave it where it is, since it builds
   nothing until it is answered. Then carry its open question to the
   Bald's chat session as a wait, using the hand-on route
   (`handed_on.machine`), so an answer reaches the task. If the build
   finds that route cannot reach a task on another Mac, stop the task
   instead and restart it on the Bald with the same Brief and its question,
   recording old and new ids in the delivery.
3. **Chats.** Boot out the Bald's telegram and slack bridges. Set
   `machine = "Valor the Bald"`. Check `intake.owned` on both Macs. Set
   the Bald's seen entries from the Pirate's (rollout step 5). Bootstrap
   the bridges again. Email follows the spec. Read, without posting, the
   Slack threads that got replies during the pause.
4. **Waits.** Run `valor-record waits` on the Pirate for the project's chat
   sessions and hand each open wait on to the Bald's session for that chat.
5. **Proof.** Run one real turn of the project on the Bald (a fresh task
   provisioned there), and run its suite on the Bald (exit 0, or 77 for
   the Linux-only crates, as the spec says). The Pirate's `intake.owned`
   lists none of the project's chats. Record `df` on both Macs.

## Out of scope

No code or check in this repo, no cap, and nothing deleted beyond ended
task workspaces through `workspace remove`. Nothing is sent to the client's
people. No pushes to the client repo beyond what its own tasks do.

## Tests (operational evidence; there is no code to unit-test)

- `intake.owned('telegram'|'slack')` on the Bald lists all four chat ids;
  on the Pirate it lists none of them.
- The seen entries on the Bald are at least the Pirate's newest
  `message.received` for each chat, so no message is replayed or missed.
- A message arriving after the edit is recorded only in the Bald's ledger.
- Each wait from the Pirate shows in the Bald's `valor-record waits`.
- The fresh task's `status` shows its workspace on the Bald, and the
  suite's exit code and output are kept.
- `df -h` on both Macs; the Pirate does not fall below its free space
  after step 2 once 51a39bd81822 ends.
