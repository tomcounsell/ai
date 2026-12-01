# Invites: a spec may name a teammate's in-house address

**Ask.** Tom, valor team chat, 2026-12-01 16:06 UTC: a call he organized with
two client-project teammates went to `valor`. Make invites like it route to
that client project.

**Cause (observed 2026-11-30, the invite read with `gws`).** Organizer
Tom's `@yuda.me` address; attendees the two teammates' `@yuda.me`
addresses, Tom's, and Valor's. `routines/invites/runner.py` `match` drops every
address whose domain is in `_own` (`@yuda.me`) before matching, so nothing on
the invite could match any spec. A spec listing those two addresses in
`invites` would still match nothing: the spec cannot express it, so this is a code change.

## Change

1. `match`: an address dropped only because of its in-house domain is kept
   as a **teammate** address when some spec's `invites` names it exactly.
   Valor's addresses and Tom's (`_own`'s exact entries) are never kept.
2. Teammate addresses decide only when the client people decide nothing:
   order is client address, then client domain, then teammate address. One
   project found wins; two is `valor` with the existing "matched the projects"
   line. So a client's call that a teammate attends still goes to the client's project.
3. Private spec (`~/Desktop/Valor/projects/`, not in the repo): the
   client project's `invites` gains **one** teammate's address, its PM's,
   with a comment citing Tom's 2026-12-01 answer. No other spec line changes.
   Chosen over listing both teammates: the second teammate also runs
   another client's site with Tom (that client's private spec says so), so
   an in-house call of Tom and her alone would be claimed wrongly. Calendar
   read 2026-09-01 to 2026-12-31: every call with her also had the PM or the
   client's own domain, so Monday's case still matches. The PM is that
   client's PM only; an in-house call of Tom and the PM alone now goes to the
   client (today `valor`, which is no better). Checked: no other spec names
   the PM's address in any field.
4. Docs: the runner's docstring, `docs/routines.md` (invites), and
   `projects/README.md` (`invites`) say an in-house address counts only when
   a spec names it, and only after client people.

## Tests (`tests/test_invites.py`, made-up names)

A fixture spec names `pat@yuda.me`:
- An all-in-house invite (Tom organizes, `pat@yuda.me` attends, Valor
  invited) matches that spec: the replay of Monday's case.
- The same with a client address of another spec (`jo@globex.com`) goes to
  globex: the client wins over the teammate.
- An in-house address no spec names (`ops@yuda.me`) still matches nothing
  (the existing tests stay as they are).
- A spec naming Valor's or Tom's address in `invites` never matches by it.
- Two specs naming the same teammate: `valor`, saying both.

## Live and proven

After the merge, `core update --wait` on the four Macs (each runs invites;
the client project is placed on the Captain). Read-only proof on the
Captain: replay Monday's event (fetched with `gws events get`, not
accepted, not patched) through `match` with `Spec.all()`, and show the client
project. Then synthetic events through the same call, each result shown: Tom with
Valor only (`valor`); Tom with another client's domain attendee plus the PM
(that client's project); Tom with the second teammate only (`valor`, the
case the choice above protects); Tom with the PM only (the client). Nothing is accepted and no one is contacted.

## Out of scope

No new check or guard. Matching by event title. Any change to how the
email routing treats in-house addresses. Re-routing the past call.

## Known edge

An in-house call of Tom and the second teammate about this client goes to
`valor`, as today; the report names it. If the PM's address is later named
by a second spec, all-in-house calls with the PM go to `valor` with the
"matched the projects" line, the existing ambiguous-match behavior.

Critique rounds 0, review rounds 0: a few lines in one function, reversible
by one spec line, covered by its tests.
