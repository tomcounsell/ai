# Persona hard-rules line without the line count (task 105c2636)

Tom approved on his Desk, 2026-12-29. CLAUDE.md rule 8: "No line count is a
bar (Tom, 2026-10-16) ... The full suite runs in under 5 minutes on one Mac."
The persona's hard-rules line still says "the suite stays under 5 minutes and
under the production line count".

## Build

- `persona/governance.md` line 16-17: "the suite stays under 5 minutes and
  under the production line count" becomes "the suite stays under 5 minutes,
  and no line count is a bar". Reflow the paragraph; nothing else changes.
- `git grep` found no other place in persona, code, docs or site stating the
  old wording (site/old/rules.html already quotes rule 8 as it stands), and no
  test asserting it.
- Test: in `tests/test_kernel.py::test_the_working_rules_are_governance_and_the_conduct_of_doing_work`,
  assert the rendered rules contain "no line count is a bar" and do not
  contain "production line count".
- One commit, full suite, merge, roll out to the four Macs through each
  kernel job's launchctl environment (`core update --wait` as a one-off
  launchd job where a plain kick of com.valor.routine.update does not roll),
  confirm each `~/src/ai` head contains the commit.

## Out of scope

CLAUDE.md (already right), old plan files, any other persona wording. No new
check, gate or hook.

## Tests

The assertion above, over `persona.worker` (what every turn renders); the
existing test's block-in-render loop covers the full persona. Full suite
under 5 minutes.
