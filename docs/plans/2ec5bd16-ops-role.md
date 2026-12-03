# One ops role (P-054)

Tom, #valor-product, 2026-12-03 (03:54, 11:41, 11:48; read-back drew no
change): one ops role that does everything except engineering in git repos,
its skilled work through subagents made per kind of job; the teammate role
becomes a Q&A teammate. Rooms today split by area: `product` can only hand
work to engineering, `business` is paperwork, and a client's WordPress
company site sits in a team room no role can edit.

## What is built

1. **`skills/sdlc/roles/ops.md`** replaces `product.md` and `business.md`
   (both deleted). It carries product.md's text (Sheet, readiness review,
   approving into the dev chat) and business.md's (a business folder's
   documents, deadlines, what only Tom signs). It adds:
   - **Scope from the room's own line.** When the room's line in the spec
     names one area (product, business paperwork, a company site,
     marketing), take up what fits it and point the rest to the room
     that owns it. When the line names no area, cover them all.
   - **An approved item can go to more than engineering.** Each part goes
     to whoever does it. Engineering goes as now, a new dev-chat thread
     and `act start --in`. A site or marketing part starts a task under the
     project, or `--in` the room that owns that area, through the same
     command. No second mechanism.
   - **Skilled work through subagents.** The task's worker starts the
     agent for the job (`valor:wordpress`, `valor:marketing`, `valor:web`,
     `valor:researcher`). Anything public goes out on the asker's say-so,
     under the existing rule for sends to outside people.
2. **`teammate.md` becomes a Q&A teammate.** It keeps "How you sound here"
   and "Who you are talking to". It answers, researches, synthesises and
   recommends. Real work is sent on to the room that does it: the
   project's ops room, or its Eng chat (`act start --in` as today). The
   chat is told where the work went.
3. **Two agents in `skills/valor/agents/`**, each with `memory: user` like
   the others:
   - **`wordpress.md`** (Bash, Read, Write, the BYOB browser tools). It
     edits the WordPress site the caller names through the REST API
     (`/wp-json/wp/v2`, curl), using an application password read with
     `op` from the 1Password item the caller names. wp-admin in the
     browser is only for what the API lacks. It reads the page before
     changing it and changes only what was asked. It leaves a draft
     unless the caller says the asker said publish. It returns what
     changed, the links, and how to undo it (the WordPress revision).
   - **`marketing.md`** (Read, Write, Bash, Skill). It makes one piece (a
     post, page copy, an email, a campaign brief) from the project's
     knowledge base and what the caller passes. It runs de-slop, plus
     authenticity-pass on a social post. It returns the file. It never
     publishes and has no web tools; the caller brings research from
     `valor:web`.
4. **Wording follows.** `persona/voice.md` defines the hat once: deputy who
   runs ops. conduct.md's three "project's manager" lines say "the
   project's ops lead". Mirrored in `docs/persona.md`. Also updated:
   `core/session.py` WAITS ("in a room with a Sheet"), the
   `tools/chat_tasks.py` docstring, `routines/summary/runner.py` SYSTEM,
   `ONTOLOGIES.md` Role, `skills/README.md`, `projects/README.md`,
   `docs/bridges/slack.md`, and engineer.md's "product room" (now "ops
   room"). `core/agenda.py`'s `business` is a business slug, not a role,
   so it stays.
5. **Rollout (no repo change).** Eleven room entries move in the iCloud specs
   (one edit reaches every Mac). Every `product` and `business` entry
   becomes `ops`, emails included, and the company-site team room goes
   from `teammate` to `ops`. Its line is changed to scope it to the
   company site, naming the site and its 1Password item. This covers the
   Cowboy, the Bald, the Captain and the Pirate. Order: trigger each Mac's
   own update job, confirm it is at the merge, then edit the specs right
   away. In the minutes between, a turn in a moved room fails on the
   missing role file. That window is accepted: a two-way door, and a
   compatibility alias would be a second mechanism. Afterwards, on each
   Mac, `intake.role` and `tasks.role_text` are run for every
   `chat_roles` entry, and none may raise.

**WordPress access.** The admin login is in Valor's client vault (made
2026-11-17; the password is to be changed at first login). The site
answers only on a bare IP over plain HTTP, and the public domain is a
holding page. So there is no staging, and that copy is the site. At
first use the builder changes the password and makes an application
password, both kept in that item. Credentials crossing plain HTTP is a
product note for the site's owner, not ours to fix.

## Not here

No new approval step, check or guard; no second ranking system; no change to
engineering's flow; engineer and customer-service unchanged; no client name
in the repo. Governance: this adds none, so no grant is needed.

## Tests

- The role set is exactly {engineer, teammate, customer-service, ops}. The
  example spec names only those, and each file renders.
- ops.md keeps the Sheet and readiness review, the dev-chat approval
  steps, and business's "decisions only Tom holds". It names scope from
  the room's line and pointing elsewhere, parts sent to site or marketing,
  and the agents by name.
- teammate.md is Q&A: no work runs in the chat, and work is sent to the
  ops or Eng room. Its "How you sound here" stays, and ops has none.
- Existing tests that use `product` move to `ops`
  (`test_kernel.py`, `test_meet.py`): an email entry of `ops`, and a
  call worker plays the asking chat's `ops` role. The `test_call.py`
  persona lines follow the new wording.
- Both agents' frontmatter parses, with name, description and tools. The
  marketing agent has no WebFetch or WebSearch, and the WordPress agent's
  text says it drafts unless told to publish.
- Full suite under 5 minutes.

## Acceptance (after merge)

Every product and business room answers as ops on its Mac. A team chat
answers and sends work on. One real WordPress change on the client's company
site and one marketing piece go through the agents, each on the asker's
say-so. Then Tom uses it on real work.
