# The call profile survives a Chrome started over ssh; a renewal that fails says why

Task 25c8663ad281, 2026-12-02. A bug fix (defects with a case), planned because the stage asks for one.

## The case (observed)

- 11:29 UTC call fac6be4f62db joined on the Captain signed in (the 2026-11-18 13:40 renewal held 13 d 22 h).
- 11:35 task 62a8c47662a8 started a rejoin from plain ssh. There the login keychain is locked, so
  Chrome (launched with the real keychain: `Page.launch` ignores Playwright's `--use-mock-keychain`) could
  not decrypt the profile's cookies and dropped them: the profile was left with no Google `SID`.
- The join then tried `Page.renew`. Over ssh `~/Desktop/Valor/.env` is unreadable (TCC: "operation not
  permitted"), so `op` had no service-account token, `secret("password")` was None, and `renew` returned
  False with no reason. `joined()` reported "Google wants Valor's sign-in ... verified again", which was
  not true: Google asked nothing.
- `meet-sign-in` over ssh hit the same 1Password miss, then opened a plain Chrome for a person and waited.
  Its `print`s go to a pipe and are block-buffered, so it showed nothing.
- The same ssh cookie drop signed the Captain out on 2026-11-03 (task 4f9ad4f69979). A warning in
  `docs/rollout.md` did not prevent today's.
- Today 11:52 UTC, as a launchd job in the Captain's own session (Valor.app's `valor-run`, the
  kernel's environment), the existing renewal walked identifier → pwd → pk/presend → selection → totp
  and reached Meet home. The test join of Valor's own Meet at 11:59 entered with "Join now". The Pirate, the
  Bald and the Cowboy reached Meet home signed in, with no renewal needed.

## What will be built

1. **Cookies independent of the login keychain.** `Page.launch` stops ignoring `--use-mock-keychain`.
   `sign_in`'s plain Chrome gets the same flag, because both must use one key or neither can read the
   other's cookies. Chrome on the call profile then reads its cookies the same way over ssh, in launchd
   and at the Mac. This is a fix at the cause, with no check added. Security: the cookies are protected by
   a fixed key instead of the keychain. That is no weaker than today, since the 1Password token that gives
   the password and one-time code already sits in a plain file the same user can read.
2. **A renewal that fails says why.** `google.renew` returns None when it succeeds, else a reason:
   "Valor's Google login could not be read from 1Password on <machine>", or "Google's sign-in stopped at
   <path> (<page title>)" for a page Valor cannot answer, such as a phone prompt or a captcha.
   `Page.renew`, `settled`, `joined()` and `sign_in` carry that reason. The thread hears it, together
   with the command, in place of the blanket "Google wants ... verified again". That wording is kept
   only for a stop on Google's verify page.
3. **`meet-sign-in` speaks at once**: its output is flushed, and the renewal's reason is printed before
   any Chrome opens.
4. **Docs**: the ssh warning in `docs/rollout.md` step 9 and `docs/bridges/meet.md` is replaced by the new
   behaviour and a one-time re-sign-in at rollout.

## Out of scope

- Copying the 1Password token out of the Desktop so that renewal works over ssh. That would widen
  where the vault token lives, and calls run in the kernel's session, where renewal works (proven today).
- The deaf-call fix (task 62a8c47662a8), and any Workspace admin change.

## Tests (each replays a case)

- A join whose profile has no `SID` and whose 1Password login cannot be read (`op` fails, as over ssh)
  ends with the 1Password reason and the machine, not "verified again" (fac6be4f62db, 11:35).
- A renewal stuck on an unanswerable Google page (`challenge/ipp`, `challenge/dp`) returns that page as
  its reason; the call's thread text names it.
- A renewal that passes, then joins: `joined()` returns None. The existing renew tests keep passing with the
  new return value.
- `Page.launch` and `sign_in` start Chrome with `--use-mock-keychain`, and neither ignores it.
- `sign_in` with no 1Password login prints the reason, flushed, before it opens Chrome.
- Live, at rollout, per Mac and never during a call: renew in the Mac's own session (the one-off
  launchd job used today) under the new key. Then **over plain ssh** start the call profile headless and
  confirm Meet home is still signed in with the `SID` kept. That is the incident replayed for real. Then one
  test join of Valor's own Meet on the Captain.
- After 14:30 UTC today, check over ssh (now safe) whether the Pirate and the Bald, signed in on 18 Nov
  at about 14:00 and 14:21 UTC, still reach Meet home. That settles whether yuda.me has a 14-day session
  limit; renewal clears one either way.

## Rollout

Full suite, merge, then on each Mac with no call running: `core update --wait` in the kernel job's
environment, then the live steps above, one Mac at a time so that Google sees no burst of sign-ins.
