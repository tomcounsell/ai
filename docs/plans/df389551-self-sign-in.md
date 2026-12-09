# Valor signs itself in to Google again, on every Mac, with no one at it

**Request.** Tom, 2026-12-09 03:43–03:52 UTC: a lapsed Google Cloud sign-in blocked a client project
again; "Valor needs to have complete control of his computer so he can login"; the passkey in 1Password
waits on a fingerprint, for Google and GitHub alike. A capability Tom asked for that removes a limit
(hard rules 2, 3). It adds no check, gate or guard.

**Found (observed 2026-12-09; each Mac read through its Valor.app session, which has Full Disk Access).**
- `gcloud` and application-default (ADC) logins are lapsed on all four Macs, every account
  ("Reauthentication failed. cannot prompt during non-interactive execution"); the Captain's client
  account is the reported block. Cause: both Workspaces' Google Cloud session control (~16 h) applies to
  gcloud's own clients, which are not Trusted. `gws` works everywhere (no Cloud scopes).
- byob's sign-in-page block (`BYOB_ALLOW_AUTH_DOMAINS`) is off only in the Cowboy's and the Pirate's
  `Default` profile; on in every profile on the Captain (the client account's included) and the Bald.
- **Headless sign-in fails.** A fresh profile: Google's "Couldn't sign you in" (`/v3/signin/rejected`).
  The client's call profile through `bridges.meet.Page`: password accepted, then the authenticator code
  answered with a Google 500 page, twice (04:00 and 04:06 UTC). So renewal goes through the real Chrome.
- **The real Chrome works.** 04:13 UTC, Cowboy: `gcloud auth application-default login
  --client-id-file=~/.config/valor-gws-client.json` (Yudame's Trusted, exempt "Valor Desktop Client"),
  URL opened in byob Chrome already signed in as valor@yuda.me, one Allow click, token works. No
  password, no code, no passkey. Whether it now outlives 16 h is checked at 20:15 UTC or later.
- byob's debugger fails on Google's sign-in pages (1Password frames, browser.md); `chrome.scripting`
  from byob's extension tab works. A value typed before Google draws its field lands in the wrong one:
  at 04:09 UTC the client account's password went into the email field and was submitted, to Google only.
- Passkey: 1Password's unlock needs Touch ID or Valor's 1Password account password, which no vault the
  service account reads holds. The sign-ins above never need it: a signed-in Chrome asks only consent,
  and a signed-out one takes password plus authenticator code from `m-valor` via "Try another way".

**Build.**
1. **Trusted clients first.** gcloud and ADC sign in through the account's Workspace's own Internal
   OAuth client: Yudame's for valor@yuda.me (`~/.config/valor-gws-client.json`), the client's (its gws
   `client_secret.json`, kept in `m-valor`) for a client account. ADC with `--client-id-file`; the CLI
   with each configuration's `auth/client_id` and `auth/client_secret` properties. The builder first
   checks that `gcloud auth login` honours them; if not, the CLI stays on its own client and the
   renewal below is its path. Yudame's client is Trusted and exempt, so it should stop lapsing; a
   client's stops only if that Workspace's admin trusts it (the clicks, in the report, optional).
2. **`python -m core google-sign-in --account EMAIL --what gcloud|adc|gws [--configuration NAME]`**
   (`core/signin.py`): starts that tool's login with `BROWSER` a stub that writes the URL to a file
   (gcloud keeps its localhost listener, gws exports to plain `credentials.json` as rollout step 6);
   prints the URL; waits for the tool and says renewed, or the tool's error. One tool per run, so a
   code is never asked twice in a run.
3. **The browser half, by the turn, through byob** in the Chrome profile signed in as that account
   (`_browser_env` already picks it): open the URL, then on byob's extension tab, `chrome.scripting`,
   which reads the page after each step and acts only on a recognised one: account chooser, Continue,
   Allow (Select all on gws), "Try another way" on a passkey page, then password, then code. A value
   is entered only into its field once that field is visible. Values come from `python -m core
   google-sign-in --secret password|otp`: a one-request server on 127.0.0.1, random port and path,
   60 s, fetched by the extension tab and passed as a script argument, so it never enters a transcript.
   Any page it does not recognise (an unverified-app warning, a phone prompt): stop and report the
   page. The recipe goes in browser.md; `persona/turn.md` gets one line: a lapsed Google sign-in is
   renewed with that command and recipe, then the work goes on. GitHub's web sign-in uses the same
   recipe with `--item GitHub`.
4. **Each Mac:** the byob flag set in every profile running byob; gcloud configurations and ADC moved to
   the trusted clients; one real renewal per account, run there with no one at it (a session on that
   Mac, so its byob bridges are local).
5. **Docs:** machine.md (gcloud and ADC beside gws, the clients, the headless finding), rollout.md step 6
   (the flag in every byob profile; signing in afresh is this command), browser.md (the recipe).
6. **Last:** once the Captain's client account renews, hand on to the client project's room that its
   Google Cloud access is back (not retyped), and report the time: if before 08:00 UTC, Tom's
   fallback sign-in at that Mac comes off his list (answer of 2026-12-09). The report names the
   client's OAuth client ID for the optional admin clicks. No password change (same answer).

**Out of scope.** Workspace admin settings and Tom's accounts (named in the report). Unlocking 1Password
or its passkey prompt: needs Valor's 1Password password stored, Tom's call. A routine renewing ahead of
the lapse. No client name in any commit.

**Tests.** Each tool's login command per account and configuration (trusted client passed; gws never
Cloud scopes, Gmail read-only, one constant per list shared with `test_live_mail`); the URL read from
each tool's real output; a tool exiting non-zero reported as such; the secret server answers once, only
on its path, then exits, and times out unanswered; the page recogniser: each known path maps to its
action, an unknown or warning page to stop, a field not yet visible to wait. Live: the ADC token from
04:13 still refreshes after 16 h; one renewal per Mac per account.
