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
2. `core/tasks.py`: `played` is always set for a chat; drop the
   `if played` guard on rendering the role (keep the `fresh` condition).
   `core/workspace.py` docstring (line ~128) drops "none for an empty one".
3. Tom-specific text stays in the session text, not a second role.
   With no role, Tom's chats got `converse.md` plus `TOMS_OWN_ROOM`
   ("Running the business with Tom, Yudame first; engineering only when he
   starts it"). Rendering `roles/ops.md` there adds one conflict: its
   "In a team chat or a DM" section says engineering starts in the Eng
   group, "never in this one". Fix: that section names *someone's* DM, and
   `converse.md`'s Tom's-own-chat line says engineering he asks for there
   is started from there. Read both texts end to end for any other clash
   (members, room-not-yet-a-project) and settle it the same way.
4. Docs: projects/README.md, ONTOLOGIES.md, docs/bridges/telegram.md
   (lines ~429–436, "Tom's own chats have none", "an empty entry is no
   role"), docs/persona.md if it says the same; grep `no role`,
   `have none`, `empty entry`.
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
  test_kernel.py:1989 that use `""`.

## Out of scope

No new role, no validation of role values, no change to rooms, mentions,
or which chats are received.

## Rollout and check

Merge; on each of the four Macs run its own update job; then on each Mac
resolve every listed chat's role, Tom's own chats and email
(`intake.role` over every spec's chats) and diff against the Cowboy:
expected all non-empty, Tom's chats `ops`, status group `ops`, nothing
else moved. Post nothing. Report in one or two plain lines.
