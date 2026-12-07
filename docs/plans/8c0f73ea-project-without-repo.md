# A project with no repository, and a client's Slack joined on it

Tom, #valor-dev, 2026-12-02 16:03-16:38 UTC: Valor was invited to a client's
own Slack. Join it, take its #operations channel as the PM, and put it under a
new project, `<client>`, run on Mac C. The project has no repository. It does
get a product Sheet, a knowledge-base folder, and every DM in that workspace.
Then read the channel's PDF, research the business, and draft the owner's
questions and Valor's introduction. The repository is public, so client names,
ids, people, tools and room text stay in `~/Desktop/Valor/` and the work vault.
None of it goes in this repository.

**Premise, checked (revised after critique).** The code can already express a
project with no repository. A spec's `repo` may be a local path (`_cache`,
`core/workspace.py:685`, which tests already exercise with a local repo).
Provisioning, memory's project key, the conditions routine (no decisions file
means none) and `tasks.repos` all take that path as they take a URL. So `repo`
names an empty bare repository made once on Mac C, with `kind = "plain"` and
`suite = "true"`. This needs **no code change**.

Two alternatives were rejected:

- Defaulting `repo` in `from_dict` would make spec loading depend on the
  environment, for one project.
- Pointing at `work-vault`, as the business specs do, would put Yudame's own
  vault in a client's sessions.

The cost is that the path is per-Mac in an iCloud-synced spec. Only Mac C
fetches it, because only Mac C's kernel serves the project. Other Macs only
load the spec, which reads no path. A real repository added later changes the
memory key: records under the old path go out of reach. That is acceptable for a
project starting empty, and the README bullet says so.

DMs already work. `slack:<team>/*` is in the spec, the bridge and intake. The
two-workspace bridge serves a second workspace from a `__<LABEL>` token pair.
Mac C serves Yudame alone today, so this makes two, inside the 63-byte
connection-name gap.

## What is built (repository: docs only, merged)

1. **`projects/README.md`** (Scope) gets one bullet: *A project with no
   repository.* Its `repo` is a local empty bare repository on its Mac
   (`git init --bare` plus one empty commit on `main`), with `kind = "plain"`
   and `suite = "true"`. Its work products go to its knowledge base, its Sheet
   and the record. A task "merged" under it shipped nothing. A real repository
   added later re-keys its memory.
2. **No code, no new test, no check, gate or guard.** Tests already cover
   provisioning from a local repository.

## Operations (after merge; private)

1. **Join.** Find the invite in valor@yuda.me (gws) and accept it in Valor's
   Chrome as Valor Engels. A captcha, phone code or admin approval is the one
   stop: name it and where. Join #operations and note its id, topic, purpose,
   members and recent history.

   Make Mac C's internal app from `python -m bridges.slack manifest` and
   install it on Valor's account. If the workspace requires approval, that
   click is the owner's or Tom's. Make the app token and put the pair in the
   vault as `..._<MAC>__<CLIENT>`. Add Tom's `<team>/<user>` to
   Mac C's `VALOR_OPERATOR_SLACK_IDS`, as for another client project (he is a member: he sent
   the invite).
2. **Empty repository** on Mac C: `~/src/<client>.git`, bare, one empty commit
   on `main` (`git commit-tree` of the empty tree, then `update-ref`).
3. **Spec**, `~/Desktop/Valor/projects/<client>.toml`. `repo` names the empty
   repository on Mac C, with `kind = "plain"`, `suite = "true"` and
   `branch = "main"`. Also `machine = "Mac C"`, `client = "<client>"`
   and `knowledge_base = "<Client>"`. Its chats:
   - **#operations:** in `mentions` (team chats wait to be mentioned; Tom,
     2026-10-17 and 2026-11-03), with the `intake.addressed` check like the
     other team rooms. Role `product`: Tom's "as a PM" mapped to `product` for
     another client project's #admin-tools (2026-11-16), and the Sheet he asked for is the one
     that role keeps.
   - **`slack:<team>/*`:** every DM and group DM, role `teammate`, answered
     with no mention, as another client project's DMs are.

   Add dated comments quoting Tom. Each room's text comes from what the channel
   shows and names the Sheet. With no dev room, anything to build goes to Tom
   in #valor-dev. Load the spec with `Spec.load` on a turn, and the diff goes in
   the report.
4. **Not bare.** A Sheet from `sheet.py new "<Client>" --share tom@yuda.me` (the
   product-sheet skill's onboarding, as valor@yuda.me). On Mac C,
   `~/work-vault/<Client>/` gets `README.md`, `CLAUDE.md` and `TODO.md`, as
   another client project's has.
5. **Live on Mac C.** Run `/update` on Mac C, so `keys` copies the pair
   and the Slack job reloads. Proof, read-only through Mac C's kernel:
   - the update shows both workspaces connected;
   - Mac C lists #operations as a `<client>` chat with its role;
   - a DM id in that team resolves to `<client>` (intake ownership), with
     nothing sent;
   - if someone posts in #operations during the task, it binds on Mac C's
     ledger to a `<client>` session.

   If no one posts, the report says the first three points hold and names live
   receipt as open. The task does not wait for it. Nothing is posted in that
   Slack and no one there is messaged.
6. **Report material** goes in the private `~/Desktop/Valor/projects/<client>/`,
   with text in the delivery:
   - the PDF's data connections and abilities, covering the three tools Tom
     named, each with its source, what exists, what is missing and a coarse
     size;
   - a sourced business brief from the `valor:web` agent, each claim tagged
     observed or assumed;
   - the owner's questions, most load-bearing first;
   - the introduction draft;
   - the facts for the client's session to record. This task's record is
     `valor`'s, so the facts are not recorded here.

## How the introduction gets posted

#operations is mentions-only, and this task may not post there. The delivery
carries the draft, and the session it reports to (#valor-dev) gets Tom's go.
That session hands the go and the draft on with `valor-record act steer --in
slack:<team>/<operations>` (`tools/chat_tasks.py` `TaskSteer`, over ssh to
Mac C). A handed-on message wakes the room's session in any room, mentions or
not (`intake._handed_on`), and that session posts it. The delivery names this
step for the session, with the chat id.

## Out of scope

Building any connector or ability. Posting or DMing in the client's Slack.
Product rooms or other channels. A dedicated Google account in the client's
domain (the owner's call; `google` stays unset). A third workspace on any Mac.

## Not verified by design

The introduction posted. A DM's live receipt. A message's live receipt in
#operations, if no one posts during the task.
