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
   (`core/signin.py`), the whole sign-in, with no model in the loop, so a turn or someone over ssh
   runs it and it acts the same each time. It starts that tool's login with `BROWSER` a stub that
   writes the URL to a file (gcloud keeps its localhost listener; gws exports to plain
   `credentials.json` as rollout step 6), drives the browser half (3), waits for the tool and prints
   renewed, or the tool's error, or the Google page it stopped on. One tool per run, so a code is
   never asked twice in a run.
3. **The browser half, in the real Chrome, through byob.**
   - *Which profile:* `_browser_env`'s lookup (`core/__main__.py:339`) becomes `device(account)`,
     used by both: the live bridge of the profile whose `Local State` account is `--account`. When
     that profile has none (its window closed), the command opens it, `open -na 'Google Chrome'
     --args --profile-directory=<its dir>`, and waits up to 30 s for its bridge in
     `~/.byob/bridges.json`; still none, it stops and says so. It never falls back to another
     account's profile. A turn's own fallback to Valor's profile is unchanged.
   - *Driving it:* the command starts byob's own MCP server (the `byob` entry in `~/.claude.json`)
     with `BYOB_DEVICE_ID` set and calls its tools through the official `mcp` Python SDK's stdio
     client (a new dependency; reuse, no protocol code of ours): `browser_navigate` to the URL, then
     `browser_eval` on byob's extension tab running `chrome.scripting` on the sign-in tab, since
     byob's debugger fails there (browser.md).
   - *One recogniser:* `_answer`'s path-to-action rules (`bridges/meet/google.py`) become a pure
     function, `google.step(path, passed, visible) -> Step`, that both the Playwright walker
     (`_answer`, behaviour unchanged) and this driver call: confirmidentifier → Next; accountchooser
     → the account; identifier → email; challenge/pwd → password; challenge/totp → code;
     challenge/selection → password then Authenticator; any other `/challenge/` → Try another way;
     added: the OAuth consent pages (`/signin/oauth/…`) → Continue, Select all (gws), Allow. Any other
     page, an unverified-app warning included → stop with its path. A fill step whose field is not
     visible yet → wait (`renew`'s stuck counter ends it). The page side is one fixed file,
     `bridges/meet/google_page.js`: `read()` returns path and visible fields and buttons; `act(step,
     secretUrl)` fills or clicks only what the step names. Python decides, the file acts.
   - *The extension tab:* the command reads byob's extension id from the chosen profile's
     `Secure Preferences` (else `Preferences`), the `extensions.settings` entry whose `path` is under
     `~/.byob/packages/extension` (the id differs per Mac, browser.md), and opens
     `chrome-extension://<id>/manifest.json` in that profile with `browser_navigate` when no tab of it
     is open. Not found, it stops and says so.
   - *Secrets:* `secret(field, account)` as today, served once by a one-request server on
     127.0.0.1 (random port and path, 60 s). The extension tab's own `browser_eval` code fetches it
     (an extension page may; the sign-in page may not, CSP and Private Network Access: a fetch from
     that page hung at 04:08 UTC, the extension tab's worked at 04:09) and hands the value to
     `chrome.scripting.executeScript` as `args`, in the ISOLATED world, so Google's page scripts never
     see the variable and nothing of it is in a tool call, byob's eval audit log, a transcript or a
     log. `google_page.js` makes no network request.
   `persona/turn.md` gets one line: a lapsed Google sign-in (gcloud reauth, gws `invalid_grant`) is
   renewed with that command, then the work goes on.
4. **Each Mac:** the byob flag set in every profile running byob; gcloud configurations and ADC moved to
   the trusted clients; one real renewal per account, run there with no one at it (a session on that
   Mac, so its byob bridges are local).
5. **Docs:** machine.md (gcloud and ADC beside gws, the clients, the headless finding), rollout.md step 6
   (the flag in every byob profile; signing in afresh is this command), browser.md (profile choice).
6. **Last:** once the Captain's client account renews, hand on to the client project's room that its
   Google Cloud access is back (not retyped), and report the time: if before 08:00 UTC, Tom's
   fallback sign-in at that Mac comes off his list (answer of 2026-12-09). The report names the
   client's OAuth client ID for the optional admin clicks. No password change (same answer).

**Out of scope.** GitHub's web sign-in (no lapse recorded; `gh` uses its token; its password and
code are in `m-valor` for a later task, named in the report). Workspace admin settings and Tom's accounts (named in the report). Unlocking 1Password
or its passkey prompt: needs Valor's 1Password password stored, Tom's call. A routine renewing ahead of
the lapse. No client name in any commit.

**Tests.** Each tool's login command per account and configuration (trusted client passed; gws never
Cloud scopes, Gmail read-only, one constant per list shared with `test_live_mail`); the URL read from
each tool's real output; a tool exiting non-zero reported as such. `google.step` on every path above, an
unknown and a warning page (stop), and a field not yet visible (wait); `_answer`'s existing tests pass
unchanged. `google_page.js` in Playwright against fake Google pages (routed `accounts.google.com`
paths): the email page drawing its field late gets the email only once it shows, never in another
field; the password goes only into `Passwd`; consent clicks Allow. `device()`: the account's live
bridge chosen over Valor's; no bridge opens that profile; still none stops, never another profile.
The secret server answers once, only on its path, then exits, and times out unanswered;
`google_page.js` run in Playwright makes no request of its own (requests recorded). The extension id
read from a fake `Secure Preferences`, `Preferences` as fallback, and none found stops. Live: the
ADC token from 04:13 still refreshes after 16 h; one renewal per Mac per account, the Captain's client
account with its window closed first.
