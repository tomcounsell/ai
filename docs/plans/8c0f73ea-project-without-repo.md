# A project with no repository, and a client's Slack joined on it

Tom, #valor-dev, 2026-12-02 16:03-16:38 UTC: Valor was invited to a client's
own Slack. Join it, take its #operations channel as the PM, and put it under a
new project, `solace`, run on the Bald. The project has no repository. It does
get a product Sheet, a knowledge-base folder, and every DM in that workspace.
Then read the channel's PDF, research the business, and draft the owner's questions
and Valor's introduction for the room's own session to post. The repository is
public, so client names, ids, people, tools and room text stay in
`~/Desktop/Valor/` and the work vault. None of it goes in this repository.

**Premise, checked.** `Spec.from_dict` refuses a spec without `repo`, `kind` and
`suite` (`core/workspace.py:194`). A chat session's workspace is a clone of
`spec.repo` (`serve._provision`, `workspace._provision`), and memory keys every
record by `spec.repo` (`core/memory.py`). No spec or doc describes a project
without a repository, so the code cannot express one yet. A DM catch-all is
already expressible: `slack:<team>/*` is in the spec, the bridge and intake. The
two-workspace bridge already serves a second workspace from a `__<LABEL>` token
pair. The Bald serves Yudame alone today, so this one makes two, inside the
63-byte connection-name gap. Build checks this.

## What is built (code, merged)

1. **`core/workspace.py`.** A spec without `repo` is a project with no
   repository. `from_dict` requires only `name`. Without `repo`:
   - `kind` defaults to `plain`, `suite` to `true` and `branch` to `main`;
   - `repo` becomes the path of the project's own empty repository,
     `<tasks root>/empty/<name>.git`.

   `_cache` makes that repository (bare, one empty commit on `main`) the first
   time it is fetched and reuses it after that. One value serves everywhere: the
   clone, memory's project key, the Brief and the `Repos:` line. Nothing else
   changes. A spec that names `repo` loads exactly as before, `suite` still
   required.
2. **Docs.** `projects/README.md` (Scope) and the `Spec` docstring get one
   bullet each. A project with no repository has an empty workspace and nothing
   to merge. Its material lives in its knowledge base, its Sheet and the record.
3. **No check, gate or guard is added.** The change removes a refusal for one
   case.

## Tests (`tests/test_workspace.py` style, made-up names)

- A spec with only `name`, chats and rooms loads as `plain`/`true`/`main`, with
  `repo` ending in `empty/<name>.git`. Two such specs get different paths.
- A spec with `repo` but no `suite` is still refused. Existing specs load
  unchanged (the current suite).
- Provisioning a chat session for a repo-less spec gives a git workspace with
  one commit on a `valor/` branch. A second provisioning reuses the same empty
  repository and makes no second root commit.
- A spec naming `repo` provisions from it as before (existing tests).

## Operations (after merge; private, none of it in this repository)

1. **Join.** Find the invite in valor@yuda.me (gws) and accept it in Valor's
   Chrome as Valor Engels. A captcha, phone code or admin approval is the one
   stop: name it and where. Join #operations and note its id, topic, purpose,
   members and recent history. Make the Bald's internal app from `python -m
   bridges.slack manifest` and install it on Valor's account. If the workspace
   requires approval, that click is the owner's or Tom's: say so. Make the app
   token, put the pair in the vault as `..._VALOR_THE_BALD__SOLACE`, and add
   Tom's `<team>/<user>` to the Bald's `VALOR_OPERATOR_SLACK_IDS`, as for
   Mastery.
2. **Spec**, `~/Desktop/Valor/projects/solace.toml`. No `repo`.
   `machine = "Valor the Bald"`, `client = "solace"`,
   `knowledge_base = "Solace"`. Its chats:
   - **#operations:** in `mentions` (team chats wait to be mentioned; Tom,
     2026-10-17 and 2026-11-03), with the `intake.addressed` check like the
     other team rooms. Role `product`: Tom's "as a PM" mapped to `product` for
     Mastery's #admin-tools (2026-11-16), and the Sheet he asked for is the one
     that role keeps.
   - **`slack:<team>/*`:** every DM and group DM, role `teammate`, answered
     with no mention, as Mastery's DMs are.

   Add dated comments quoting Tom. Each room's text comes from what the channel
   shows and names the Sheet. With no dev room, anything to build goes to Tom
   in #valor-dev. Load the spec with `Spec.load` on a turn, and the diff goes in
   the report.
3. **Not bare.** A Sheet from `sheet.py new "Solace" --share tom@yuda.me` (the
   product-sheet skill's onboarding, as valor@yuda.me). On the Bald,
   `~/work-vault/Solace/` gets `README.md`, `CLAUDE.md` and `TODO.md`, as
   Mastery's has.
4. **Live on the Bald.** Run `/update` on the Bald so `keys` copies the pair and
   the Slack job reloads. The update must show both workspaces connected. Proof
   is read-only, through the Bald's kernel, not by loading the spec over ssh
   (which cannot read the folder):
   - the Bald lists #operations as a `solace` chat with its role;
   - the next message anyone posts there binds on the Bald's ledger to a
     `solace` session;
   - a DM id in that team resolves to `solace` (`intake` ownership), with
     nothing sent.

   Nothing is posted in that Slack and no one there is messaged.
5. **Report material** goes in the private `~/Desktop/Valor/projects/solace/`,
   with text in the delivery:
   - the PDF's data connections and abilities, covering the three tools Tom
     named, each with its source, what exists, what is missing and a coarse
     size;
   - a sourced business brief from the `valor:web` agent, each claim tagged
     observed or assumed;
   - the owner's questions, most load-bearing first;
   - the introduction draft;
   - the facts for the Solace session to record. This task's record is
     `valor`'s, so the facts are not recorded here.

## Out of scope

Building any connector or ability. Posting or DMing in the client's Slack.
Product rooms or other channels. A dedicated Google account in the client's
domain (the owner's call; `google` stays unset). A third workspace on any Mac.

## Not verified by design

Whether a reply is posted. A DM's live receipt, unless someone there DMs Valor.
