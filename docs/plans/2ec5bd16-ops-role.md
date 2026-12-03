# One ops role (P-054)

Tom, #valor-product, 2026-12-03 (03:54, 11:41, 11:48; read-back drew no
change): one ops role that does everything except engineering in git repos,
its skilled work through subagents made per kind of job; the teammate role
becomes a Q&A teammate. Rooms today split by area: `product` can only hand
work to engineering, `business` is paperwork, and a client's WordPress
company site sits in a team room no role can edit.

## What is built

1. **`skills/sdlc/roles/ops.md`** replaces `product.md` and `business.md`
   (deleted after the specs move, item 5). It carries product.md's text (Sheet, readiness review,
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
   project's ops room, or its Eng chat (`act start --in` as today). A
   project with no ops room (three today have only team rooms) starts
   non-engineering work as a task under the project (`act start`, no
   `--in`), which runs as ops would; what only Tom holds goes to Tom. The
   chat is told where the work went.
3. **Two agents in `skills/valor/agents/`**, each with `memory: user` like
   the others:
   - **`wordpress.md`** (Bash, Read, Write, the BYOB browser tools). It
     edits the site the caller names in wp-admin through the BYOB browser,
     logged in with the 1Password item the caller names (`op`). The REST
     API with an application password is used only where the site offers
     one (WordPress offers them only over HTTPS), never by changing the
     site's environment type. It reads the page before
     changing it and changes only what was asked. It leaves a draft
     unless the caller says the asker said publish. It returns what
     changed, the links, and how to undo it (the WordPress revision).
   - **`marketing.md`** (Read, Write, Bash, Skill). It makes one piece (a
     post, page copy, an email, a campaign brief) from the project's
     knowledge base and what the caller passes. It runs de-slop, plus
     authenticity-pass on a social post. It returns the file. It never
     publishes and has no web tools; the caller brings research from
     `valor:web`.
   - **`web.md`'s description** stops claiming to be the only agent that
     reaches the web: it is the one with search and page reading;
     `valor:wordpress` drives a browser on a site it is told to edit.
4. **Wording follows.** `persona/voice.md` defines the hat once: deputy who
   runs ops. conduct.md's three "project's manager" lines say "the
   project's ops lead". Mirrored in `docs/persona.md`. Also updated:
   `core/session.py` WAITS ("in a room with a Sheet"), the
   `tools/chat_tasks.py` docstring, `routines/summary/runner.py` SYSTEM,
   `ONTOLOGIES.md` Role, `skills/README.md`, `projects/README.md`,
   `docs/bridges/slack.md`, `docs/harnesses.md:355`, engineer.md's
   "product room" (now "ops room"), the `product-sheet` skill (a room
   with a Sheet; it points at `roles/ops.md`), the public site
   (`site/index.html`, `product.html`, `chat.html`: the link to
   `roles/ops.md` and "ops lead"), and the `test_live_meet.py:284`
   comment. `core/agenda.py`'s `business` is a business slug, not a role,
   so it stays.
5. **Rollout (no repo change).** Eleven room entries move in the iCloud specs
   (one edit reaches every Mac). Every `product` and `business` entry
   becomes `ops`, emails included, and the company-site team room goes
   from `teammate` to `ops`. Its line is changed to scope it to the
   company site, naming the site and its 1Password item. This covers the
   Cowboy, the Bald, the Captain and the Pirate. Order, with no window
   where a room has no role file: the merge carries `ops.md` beside the
   old two files; trigger each Mac's own update job and confirm it is at
   the merge; edit the specs; on each Mac run `intake.role` and
   `tasks.role_text` for every `chat_roles` entry (none may raise); then a
   follow-up commit deletes `product.md` and `business.md` and narrows the
   role-set test, rolled out the same way.

**WordPress access.** The admin login is in Valor's client vault (made
2026-11-17; the password is to be changed at first login). The site
answers only on a bare IP over plain HTTP, and the public domain is a
holding page. So there is no staging, and that copy is the site. Plain
HTTP means WordPress offers no application password, so this site is
edited in wp-admin through the browser. At first login the builder
changes the password and keeps it in that item. Credentials crossing plain HTTP is a
product note for the site's owner, not ours to fix.

## Not here

No new approval step, check or guard; no second ranking system; no change to
engineering's flow; engineer and customer-service unchanged; no client name
in the repo. Governance: this adds none, so no grant is needed.

## Tests

- The role set includes ops and each file renders; the example spec names
  only roles that exist. After the follow-up commit the set is exactly
  {engineer, teammate, customer-service, ops}.
- ops.md keeps the Sheet and readiness review, the dev-chat approval
  steps, and business's "decisions only Tom holds". It names scope from
  the room's line and pointing elsewhere, parts sent to site or marketing,
  and the agents by name.
- teammate.md is Q&A: no work runs in the chat, and work is sent to the
  ops or Eng room, or with no ops room a task under the project. Its
  "How you sound here" stays, and ops has none.
- Existing tests that use `product` move to `ops`
  (`test_kernel.py`, `test_meet.py`, `test_act.py`'s prompts tuple):
  an email entry of `ops`, and a
  call worker plays the asking chat's `ops` role. The `test_call.py`
  persona lines follow the new wording.
- Both agents' frontmatter parses, with name, description and tools. The
  marketing agent has no WebFetch or WebSearch, and the WordPress agent's
  text says it drafts unless told to publish and works in wp-admin
  where the site offers no application password. web.md no longer
  says it is the only agent on the web. `test_site.py` passes with the
  new link.
- Full suite under 5 minutes.

## Acceptance (after merge)

Every product and business room answers as ops on its Mac. A team chat
answers and sends work on. One real WordPress change on the client's company
site and one marketing piece go through the agents, each on the asker's
say-so. Then Tom uses it on real work.
