# Sentry events stop carrying chat messages

**Finding.** Weekly security review, 2026-12-09, key
`security:tomcounsell/ai:config:sentry-local-variables`. `core/sentry.py`
calls `sentry_sdk.init` without `include_local_variables`, and sentry-sdk
2.73 defaults it to True. Each stack frame's local variables go into the
event. VALOR-PG (JSONDecodeError in the WhatsApp bridge, 2026-12-09, one
event) stored a whole inbound message: the sender's number, name and text.
Any error raised while a bridge holds a message sends that message the same
way. The SDK's default scrubbing only covers passwords and tokens.

**This is a defect fix (rule 9), not governance.** It changes one setting
in the existing init. It adds no check, gate or filter. A `before_send`
scrubber would be a second mechanism, and no case calls for one.

**Build.**
1. `core/sentry.py`: pass `include_local_variables=False` to
   `sentry_sdk.init`. Add a docstring line saying why: frames hold chat
   messages.
2. `tests/test_sentry.py`:
   - extend `test_init_with_a_dsn_passes_it_and_tags_the_component` to
     assert `include_local_variables is False`;
   - add a test that runs the real `sentry.init` (DSN set to a dummy
     `https://key@example.invalid/1`, `sentry_sdk.init` wrapped to add
     `default_integrations=False` and a transport that collects envelopes
     instead of sending). It captures an exception raised in a function
     holding a local built at runtime (`uuid4().hex`), kept out of the
     exception message: source context puts the test's own source lines in
     each frame, so a literal would show up regardless of the setting. The
     test asserts the event still has its stack frames, no frame has
     `vars`, and the runtime marker appears nowhere in the serialized
     event. Teardown closes the client and sets it to None, so later tests
     see no live client and nothing reaches production Sentry (ai#3687's
     failure). With default integrations off, nothing process-wide stays
     installed.
3. Delete the stored issue VALOR-PG (id 7890505674) and its one event:
   `DELETE https://sentry.io/api/0/organizations/<org>/issues/7890505674/`
   with the token and org from `~/.sentryclirc`. Before deleting, re-read
   the issue to confirm it is the WhatsApp JSONDecodeError. Afterwards,
   confirm a GET returns 404. If the token lacks the scope, say so in the
   delivery; the fix still lands. The token never appears in a commit,
   log or note.

**Out of scope.** Breadcrumbs and exception messages, which could also
carry text; no case has shown it yet. Other Sentry issues; the nightly
sentry routine triages those. `send_default_pii` is already off by
default.

**Done when.** The suite passes (`tests/test_sentry.py`, full run under
5 minutes, `tests/test_bloat.py`). `ruff check` is clean. VALOR-PG
returns 404.
