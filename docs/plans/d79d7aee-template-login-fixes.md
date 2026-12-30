# Login fixes upstream in django-project-template

Tom, 2026-12-30: the recent security reviews of two projects started from
`tomcounsell/django-project-template` found login bugs; fix the same ones in
the template. The template is public: no project names, people or data in its
commits, PR or tests. The bug-by-bug mapping to those projects is kept outside
this repo, in the task directory's `findings.md`.

Work happens in a clone of the template (task dir `src/django-project-template`),
on branch `valor/login-fixes`, from main 55fe62c. One PR from valorengels.
The repo's practice is that valorengels merges its own PRs (#14–#29 all merged
by valorengels). Because this is auth code in a public template, the build only
opens the PR; it is merged after this task's review round passes, with CI green.

## Present in the template, fixed here (each its own commit with a test)

1. **The profile form lets a POST change the account email.**
   `apps/public/views/account.py` `UserSettingsForm` greys the email out only
   with a widget `disabled` attribute; the field still accepts posted data
   (the existing test `test_account_settings_form.py:66` asserts the email
   changes). Fix: mark the form field `disabled` in `__init__`, so Django keeps
   the instance's value. Update that test; add one that posts a different
   email and sees it unchanged while names save.
2. **A deactivated user still gets in.** `HasUserAPIKey` sets `request.user`
   to a key's user without checking `is_active`; `EmailAuthBackend.authenticate`
   skips `user_can_authenticate`. Neither is wired by default, but both are
   offered for projects to use. Fix: `HasUserAPIKey` refuses a key whose user
   is inactive; `EmailAuthBackend` returns the user only if
   `user_can_authenticate(user)` and treats more than one account with that
   email as no match (`MultipleObjectsReturned` today is a 500).
   Tests: inactive user's key refused, active one accepted; backend refuses
   an inactive user, a wrong password, an unknown and a duplicated email.
3. **Password sign-in has no failed-attempt limit.** `LoginView` and the
   admin login use Django defaults. Fix, as one of the projects did and Tom
   asked for there: five wrong passwords for one username lock password sign-in
   for that username for 15 minutes; a correct sign-in clears the count.
   Counted in Django's cache (`user_login_failed` / `user_logged_in` signals,
   key on the lower-cased username), so no migration is needed (the template's
   CLAUDE.md asks for none without the owner). The lock is checked in a form
   mixin on `AuthenticationForm` (LoginView `form_class`) and on the admin's
   login form, before authenticating, with a neutral message pointing to
   password reset. Unknown usernames count the same as known ones, so the lock
   reveals nothing about which accounts exist. A password reset clears the
   lock (`SetPasswordForm.save` path in the reset-confirm view).
   Doc trade-offs, stated in the doc section: the limit holds across
   processes only with a shared cache (Redis via `REDIS_URL`); the LocMemCache
   fallback in `settings/database.py` counts per process, so the effective
   limit is 5 × workers. A per-username lock lets anyone who knows a username
   block its password sign-in for 15 minutes; accepted, and a password reset
   lifts it.
   Tests: 4 failures then the right password signs in; 5 failures then the
   right password is refused; the lock lifts after 15 minutes (time moved,
   cache entry expiry); success clears the count; one username's lock leaves
   another username alone; admin login locked the same way; unknown username
   locks with the same message; reset clears it. Every new test clears the
   cache in setUp (an autouse fixture in the root `conftest.py`
   clears it for all tests, so no test inherits counts from another), and the
   existing login and admin tests that post wrong passwords are re-run to
   confirm none trips the lock.
4. **The emailed sign-in code is short and guessable.**
   `User.four_digit_login_code` (`apps/common/models/user.py:118`) is the last
   4 digits of an unkeyed MD5 of id, email and last login, so anyone knowing
   those computes it, and 1 in 10^4 guesses it; every `@example.com` account
   gets the fixed `1234`. `get_login_url` puts it in a `?code=` link and
   `send_login_code_email` (Loops) mails it. Nothing in the template accepts
   the code yet, but a project that wires it in inherits the hole. Fix, reusing
   `django.core.signing`: `login_code` is a `TimestampSigner`-signed token
   (salt `login-link`, keyed by `SECRET_KEY`) over the user's id and last-login
   time; `User.check_login_code(code, max_age=...)` returns True only for this
   user's unexpired token whose last-login still matches, so a link stops
   working once the user signs in and after 24 hours by default. The fixed
   `1234` is removed. `get_login_url` uses the new code. The two existing
   `four_digit_login_code` tests are replaced.
   Tests: a code checks true for its user; false for another user, a tampered
   or truncated code, a 4-digit code, after expiry, and after the user signs
   in (last_login moves); a code made under another `SECRET_KEY` is refused;
   an `@example.com` account gets a real token, not `1234`; the URL carries it.

Docs: the template's matching doc in `docs/` gets the current behaviour
(one short section), per its CLAUDE.md.

## Not in the template (project code the template never had)

Sign-up taking over an existing account; invite links any member could mint;
sign-up revealing which emails have accounts;
an unauthenticated checkout that provisions accounts; provisioning by email
lookup (the template's Stripe webhook already prefers the user id);
client IP from a client-set header; open OAuth redirects; inbound mail acting
for an unauthenticated sender. The template has no sign-up, invites, checkout view, OAuth server or inbound mail; its team add/role/remove
views are already owner/admin-gated.

## Out of scope

New sign-up or magic-link features; IP-based limits; a migration; changing
`PASSWORD_RESET_TIMEOUT`; the open Dependabot PR #30.

## Verification

The three new test files plus the full `DJANGO_SETTINGS_MODULE=settings pytest`
run on local Postgres, before and after; failures that exist on 55fe62c are
listed separately. `black`, `isort`, `flake8` via pre-commit. A local
`runserver` check of the settings page and the login lock in a browser.
