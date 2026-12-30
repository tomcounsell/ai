# Login fixes upstream in django-project-template

Tom, 2026-12-30: the recent security reviews of two projects started from
`tomcounsell/django-project-template` found login bugs; fix the same ones in
the template. The template is public: no project names, people or data in its
commits, PR or tests. The bug-by-bug mapping to those projects is kept outside
this repo, in the task directory's `findings.md`.

Work happens in a clone of the template (task dir `src/django-project-template`),
on branch `valor/login-fixes`, from main 55fe62c. One PR from valorengels.
The repo's practice is that valorengels merges its own PRs (#14–#29 all merged
by valorengels): merge once its CI is green.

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
   Tests: 4 failures then the right password signs in; 5 failures then the
   right password is refused; the lock lifts after 15 minutes (time moved,
   cache entry expiry); success clears the count; one username's lock leaves
   another username alone; admin login locked the same way; unknown username
   locks with the same message; reset clears it.

Docs: the template's matching doc in `docs/` gets the current behaviour
(one short section), per its CLAUDE.md.

## Not in the template (project code the template never had)

Sign-up taking over an existing account; invite links any member could mint;
short guessable sign-in codes; sign-up revealing which emails have accounts;
an unauthenticated checkout that provisions accounts; provisioning by email
lookup (the template's Stripe webhook already prefers the user id);
client IP from a client-set header; open OAuth redirects; inbound mail acting
for an unauthenticated sender. The template has no sign-up, invites, sign-in
codes, checkout view, OAuth server or inbound mail; its team add/role/remove
views are already owner/admin-gated.

## Out of scope

New sign-up or magic-link features; IP-based limits; a migration; changing
`PASSWORD_RESET_TIMEOUT`; the open Dependabot PR #30.

## Verification

The three new test files plus the full `DJANGO_SETTINGS_MODULE=settings pytest`
run on local Postgres, before and after; failures that exist on 55fe62c are
listed separately. `black`, `isort`, `flake8` via pre-commit. A local
`runserver` check of the settings page and the login lock in a browser.
