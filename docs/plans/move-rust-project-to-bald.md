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

A task stays in the ledger of the Mac it started on. Answers, steers and
hand-ons reach a chat's session on the Mac the spec's `machine` names
(`tools/chat_tasks.py` `hand_on`, `intake._spec_machine`), so after the edit
no reply can reach a gato-os task left on the Pirate. So no open task stays
there once the edit is made.

1. **Bald setup.** Install rustup with the stable and nightly toolchains,
   which the Pirate has, plus `cargo-nextest` and `dx` as the Pirate has
   them. Postgres 18, pgvector and bash 4 are already present. Confirm `jq`.
   Confirm the Bald's `pg_config --sharedir` and bin dir for postgresql@18
   match the spec's `[env]` (its share-dir comment was taken on the Pirate;
   fix the spec if they differ). Clone the repo to `~/src/<project>` with
   Valor's GitHub access on the Bald, and run `cargo fetch` to prove any
   private git dependencies resolve.
2. **Tasks.** No open gato-os task is left in the Pirate's ledger before
   the edit.
   - dc9150c1b157 (clarify, waiting on its question): stop it on the
     Pirate (`core stop`), then start it again on the Bald from the spec
     (`core start --project`) with the same Brief, the same reporting
     session for its chat, and its open question carried in, so it waits
     on the same question. No new post to the client's people unless the
     restarted task asks again. Record the old and new ids.
   - 51a39bd81822 (build, running): let it run while step 1 is done. If it
     has merged or ended by then, nothing carries. If it is still open,
     stop it at a step boundary (between turns), bundle its branch from
     the Pirate workspace unless the branch is already on GitHub, and
     start it again on the Bald from that branch (`--branch`) with the
     same Brief, reporting session and plan. Record both ids.
   - Then remove both stopped workspaces on the Pirate with
     `core workspace remove`.
3. **Chats.** Boot out the Bald's telegram and slack bridges. Set
   `machine = "Valor the Bald"` and fix the header comment. Check
   `intake.owned` on both Macs. Set the Bald's seen entries from the
   Pirate's (rollout step 5). Bootstrap the bridges again. Email follows
   the spec. Read, without posting, the Slack threads that got replies
   during the pause.
4. **Waits.** Run `valor-record waits` on the Pirate for the project's chat
   sessions. Record each open wait in the Bald's session for that chat,
   with its person, since-date and what it waits for.
5. **Proof.** Valor starts one gato-os task on the Bald from the CLI
   (`core start --project`), not from any of the project's chats, so it
   reports to the operator session. Its instruction is read-only: run the
   suite on `main`, push nothing and open no pull request. It runs a turn
   and the suite (exit 0, or 77 for the Linux-only crates, as the spec
   says). It is then stopped and its workspace removed. Record `df` on
   both Macs.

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
- The restarted clarify task's `core status` on the Bald shows it waiting,
  with the same question. Its Pirate copy shows `stopped`.
- After step 2, `tasks.open_ids` on the Pirate lists no gato-os task, so
  nothing there can grow a gato-os `target/` again. The same holds at the
  end of the build.
- The proof task posted nothing to any of the project's chats (its ledger
  has no send effect) and pushed nothing.
- The fresh task's `status` shows its workspace on the Bald, and the
  suite's exit code and output are kept.
- `df -h` on both Macs; the Pirate does not fall below its free space
  after step 2 once 51a39bd81822 ends.
