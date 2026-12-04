# Every chat has a role; Tom's own chats are ops

Tom, #valor-dev, 2026-12-04 11:09–11:10 UTC: "I didn't know that "no role"
was an option." / "I don't think that should be possible. It should be ops."

## Build

1. `core/intake.py` `role()` returns `str`, never `None`, in one chain:
   - a `chat_roles` entry wins as written (no `or None`);
   - Tom's own chat (`_toms_own`) is `DEFAULT_ROLE` (ops), checked before
     the Telegram DM rule so his Telegram DM is ops, not teammate;
   - email: the project's `chat_roles.email`, else `DEFAULT_ROLE`;
   - anything else (taken or not): `TELEGRAM_DM_ROLE` for a Telegram DM,
     else `DEFAULT_ROLE`.
   The `taken is None → None` branch goes. An `""` entry is no longer a
   meaning: like any role name with no file, `role_text` raises and the
   turn fails (the existing rule in projects/README.md). No validation of
   the value is added.
2. `core/tasks.py` is unchanged: keep `if played and fresh in (None,
   "call")` (tasks.py:596); `played` is None for a task with no chat, and
   after this change is set exactly when the task has one.
   `core/workspace.py` docstring (line ~128) and `core/intake.py:462`
   docstring drop "none for an empty one" / "an empty one is none".
3. Tom-specific text stays in the session text, not a second role.
   With no role, Tom's chats got `converse.md` plus `TOMS_OWN_ROOM`
   ("Running the business with Tom, Yudame first; engineering only when he
   starts it"). Rendering `roles/ops.md` there adds one conflict: its
   "In a team chat or a DM" section says engineering starts in the Eng
   group, "never in this one". Fix: that section names *someone's* DM, and
   `converse.md`'s Tom's-own-chat line says engineering he asks for there
   is started from there. Read both texts end to end for any other clash
   (members, room-not-yet-a-project) and settle it the same way.
4. Docs: projects/README.md:82-83, ONTOLOGIES.md:32,
   docs/bridges/telegram.md:430 and :436 ("Tom's own chats have none",
   "an empty entry is no role"). Old plan files stay as written.
5. Specs (private, `~/Desktop/Valor/projects`): back up the folder to
   `~/Desktop/Valor/projects-backup-2026-12-04/` first; drop
   `valor.toml`'s `chat_roles."telegram:-1003890616618" = ""` and its
   comment (the status group then takes ops by default). That is the only
   `""` entry on the Cowboy; grep each Mac's copy too, since iCloud sync
   may lag.

## Tests (tests/test_workspace_dms.py, tests/test_kernel.py)

- Tom's own Slack DM, Telegram DM and the operator chat → `ops`
  (Telegram DM specifically not `teammate`).
- Status group with no entry → `ops`; fixture's `""` entries removed.
- Email with no project and with a project lacking `chat_roles.email`
  → `ops`; with one → that value.
- An unlisted chat (taken by no spec) → a role, never `None`.
- Explicit teammate/engineer entries unchanged; someone's Telegram DM
  still `teammate`.
- Dispatch of Tom's own chat session renders `roles/ops.md` and
  `TOMS_OWN_ROOM`.
- Update the fixtures at test_workspace_dms.py:45,146 and
  test_kernel.py:1989 that use `""`; drop the `""`-entry case rather than
  test that its turn fails (no validation is added).
- test_kernel.py:2003 and :2019 (`role(... OPERATOR ...) is None`) flip
  to `ops`; the loop at :2001-2002 asserting no `# Your role here: ` for
  Tom's own chat asserts the ops text and `TOMS_OWN_ROOM` are present.
  Rename tests and docstrings that say Tom's chats have none
  (`..._toms_own_chat_none`, `..._and_toms_none`, test_workspace_dms.py:130).

## Out of scope

No new role, no validation of role values, no change to rooms, mentions,
or which chats are received.

## Rollout and check

Order matters: with the new code a `""` entry raises in `role_text` and
fails every turn in that chat, while the old code already gives ops to a
listed chat with no entry. So the spec edit (step 5) lands first and is
confirmed in all four Macs' iCloud copies (grep `= ""`) before any Mac
updates. Before the spec edit, snapshot on each Mac `intake.role` over its own
specs' chats, Tom's own chats and email (each Mac resolves only the specs
whose machine it is, so the diff is before/after per Mac, not across
Macs). Then merge; on each of the four Macs run its own update job; then
snapshot again and diff: Tom's chats and the status group go from none to
`ops`, nothing else moves, no chat is left without a role. Post nothing. Report in one or two plain lines.
