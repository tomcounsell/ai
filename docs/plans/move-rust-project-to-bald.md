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
no reply can reach a task of the project left on the Pirate. So no open task stays
there once the edit is made.

1. **Bald setup.** Install rustup with the stable and nightly toolchains,
   which the Pirate has, plus `cargo-nextest` and `dx` as the Pirate has
   them. Postgres 18, pgvector and bash 4 are already present. Confirm `jq`.
   Confirm the Bald's `pg_config --sharedir` and bin dir for postgresql@18
   match the spec's `[env]` (its share-dir comment was taken on the Pirate;
   fix the spec if they differ). Clone the repo to `~/src/<project>` with
   Valor's GitHub access on the Bald, and run `cargo fetch` to prove any
   private git dependencies resolve.
2. **Capture, then stop, just before the edit.** Run this right before
   step 3, so the Pirate has no window to take a new message for the project.
   - First, before any stop (`record.waits` hides stopped tasks and their
     sessions' post wakes), save on the Pirate into this workspace:
     `valor-record waits --json` for the project, and, per chat, the last
     30 messages and Valor's posts from the Pirate's ledger
     (`message.received` and send outcomes), as a short digest.
   - dc9150c1b157 (clarify, waiting on its question): copy its question
     verbatim, with who it asked, when, and the post it was told in. Stop
     it (`core stop`). It is not restarted: a fresh task would re-run its
     clarify turn and could post the question to the client again.
   - 51a39bd81822 (build, running): if it has merged or ended, nothing
     carries. If it is still open, stop it at a step boundary (between
     turns), and record its branch, plan path and head; bundle the branch
     out of the Pirate workspace if it is not on GitHub. It is restarted
     in step 4.
3. **Chats.** Boot out the Bald's telegram and slack bridges. Set
   `machine = "Valor the Bald"` and fix the header comment. Check
   `intake.owned` on both Macs. Set the Bald's seen entries from the
   Pirate's (rollout step 5). Bootstrap the bridges again. Email follows
   the spec. Read, without posting, the Slack threads that got replies
   during the pause. Then stop each of the Pirate's chat sessions for the
   project's chats (`core stop`), since the Pirate's serve loop would
   otherwise still step their wakes and could post from the Pirate.
   Rerun `tasks.open_ids` on the Pirate: no task of the project, sessions
   included. Remove the stopped task workspaces with `core workspace
   remove`.
4. **Carry over, after the edit.** For each chat, get the Bald's session
   with `intake.session_for`, which starts one when there is none, now
   that the Bald takes the chat.
   - Hand each session one carry-over record on the Bald with `python -m
     core receive`, shaped as `tools/chat_tasks.py` `hand_on` builds it
     (`handed_on` by Valor, nothing posted). It holds the chat's digest,
     each of its waits from the capture (post or message id, person,
     since-date, note), and for dc9150c1b157 its question verbatim and the
     old task id. Its note asks the session to post nothing to the chat
     and to end its turn with a `wake.md` per wait, naming that post with
     its note, so the wait keeps its post and its person. When the client
     answers the carried question, the session starts the work with the
     question and the answer.
   - If 51a39bd81822 was stopped, start it again on the Bald as a child of
     the Bald's session for the chat it reported to (`core start --project
     <spec> --branch <its branch> --parent <bald session id>`), with the
     same Brief and plan, so that session's answers and steers reach it.
     Record both ids.
5. **Proof.** Valor starts one task of the project on the Bald from the CLI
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
- Each wait in the saved Pirate capture shows in the Bald's `valor-record
  waits` on the same chat's session, naming the same post and person,
  including dc9150c1b157's question. dc9150c1b157 shows `stopped` on the
  Pirate.
- No carry-over turn posted to a client chat (its ledger has no send
  effect for these chats).
- If 51a39bd81822 was carried, `tasks.reporting(<bald session>)` lists its
  new id, and its `core status` on the Bald shows its branch.
- After step 3, `tasks.open_ids` on the Pirate lists no task or chat session of the project, so
  nothing there can grow the project's `target/` again. The same holds at the
  end of the build.
- The proof task posted nothing to any of the project's chats (its ledger
  has no send effect) and pushed nothing.
- The fresh task's `status` shows its workspace on the Bald, and the
  suite's exit code and output are kept.
- `df -h` on both Macs at the end.
