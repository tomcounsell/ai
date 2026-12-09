# Valor signs itself in to Google again, on every Mac, with no one at it

**Request.** Tom, 2026-12-09 03:43–03:45 UTC: a lapsed Google Cloud sign-in blocked a client project
again, and "Valor needs to have complete control of his computer so he can login"; the passkey in
1Password waits on a fingerprint, for Google and GitHub alike. A capability Tom asked for that removes a
limit (hard rules 2, 3). It adds no check, gate or guard.

**Found (observed 2026-12-09, read through each Mac's Valor.app session, which has Full Disk Access).**
- `gcloud` is lapsed on all four Macs, every account, and so is each Mac's application-default login:
  `print-access-token` → "Reauthentication failed. cannot prompt during non-interactive execution". The
  Captain's client account is the reported block. Cause: both Workspaces' Google Cloud session control
  (about 16 h) applies to gcloud's own OAuth client, which is not a Trusted app.
- byob's sign-in-page block (`BYOB_ALLOW_AUTH_DOMAINS`, browser.md) is off only in the Cowboy's and the
  Pirate's `Default` profile. It is on in every profile on the Captain (the client account's profile
  included) and the Bald, and in every other profile. That is why the Captain's browser "can't open
  Google's sign-in page".
- `gws` works on every Mac, own and client (durable refresh token, no Cloud scopes).
- The passkey route needs 1Password unlocked, by Touch ID or the account password; that password is in no
  vault the service account reads. But `m-valor` (read by the service account, no unlock) holds password
  plus authenticator code for Valor's Google account, the client's, and GitHub. Google's "Try another way"
  reaches them, and `bridges/meet/google.py` `renew` already walks that headless for the call profiles,
  which renew themselves today. So the unattended route skips the passkey instead of unlocking it.

**Build.**
1. `python -m core google-sign-in [--account EMAIL] [--gcloud [--configuration NAME]] [--adc] [--gws]`
   (`core/signin.py`, reusing `bridges/meet`'s `Page` and `google.renew`). It starts the tool's own login
   (`gcloud auth login EMAIL`, `gcloud auth application-default login`, `gws auth login --scopes <the
   account's list>`) with `BROWSER` set to a stub so the tool prints its URL and keeps its localhost
   listener; opens the URL headless on the account's call profile; walks sign-in with `renew` and the
   consent pages (account chooser, Continue, Select all, Allow) until Google redirects to localhost; waits
   for the tool to exit 0. gws ends with the plain-file export of rollout step 6. Works with the screen
   locked. Prints what it renewed, or the Google page it stopped on. No secret is printed or stored.
2. `google.renew` learns the OAuth consent paths (`/signin/oauth/...`, `consentsummary`): one more branch
   in `_answer`, no new walker.
3. The gws scope lists move from rollout prose to one constant each (own; client), used by the command and
   by `tests/test_live_mail.py`'s scope check, so there is one list.
4. A turn learns it in one sentence in `persona/turn.md`: a lapsed Google sign-in (gcloud reauth,
   gws `invalid_grant`) is renewed with that command, then the work goes on. Site logins (GitHub and any
   `m-valor` item) go through byob, each value put on the clipboard from `op` and pasted (⌘V), then the
   clipboard cleared, so no value enters a transcript.
5. On each Mac, `BYOB_ALLOW_AUTH_DOMAINS` set in every Chrome profile running byob (browser.md's
   one-liner), Valor's and the client's.
6. Docs: machine.md (gcloud and ADC beside gws, the command, the passkey finding), rollout.md step 6
   (the flag in every byob profile; signing in afresh is the command, not hand steps), browser.md.

**Out of scope.** Any Workspace admin setting or Tom's account: the optional admin clicks go in the report
for each Workspace (trust Google Cloud SDK `32555940559.apps.googleusercontent.com` and the ADC client
`764086051850-6qr4p6gpi6hn506pt8ejuq83di341hur.apps.googleusercontent.com` under API controls; Exempt
Trusted apps under Google Cloud session control), labelled unverified that a first-party client can be
trusted. Unlocking 1Password or driving its extension's passkey prompt: not possible unattended without
storing Valor's 1Password account password, which the report names as Tom's choice. A routine renewing
gcloud before it lapses: a turn that hits the lapse renews in about a minute. No client name in any commit.

**Tests.** `_answer` on each consent path and on a passkey page (Try another way), with a fake page; the
URL taken from each tool's real output shape (gcloud, ADC, gws); the command lines built per account
(own gws never Cloud scopes, Gmail read-only; client list; `--configuration` passed); a tool that exits
non-zero or a walk that stops is reported with the page, not as success; the scope check in
`test_live_mail` against the constant. Live (`VALOR_LIVE=1`): one gcloud renewal. Proof on each Mac, as a
one-off job in its session with no one at it: every gcloud account and ADC renewed, `print-access-token`
ok; one gws re-login per account; byob opens `accounts.google.com` in every profile; a GitHub web sign-in
through byob on one Mac.
