# The browser: `look`

Serves Mission item 1 ("testing actual use"). A capability for the turn,
never a gate.

**`look`.** The workspace's `bin/` holds `look`, a shell script written there
at provisioning and before each turn (to a temporary file of its own, then renamed). `look URL [NAME]
[--size WxH] [--wait MS]` takes `--size` only as two positive integers joined by
`x` (anything else, a zero included, is refused) and asks `/usr/bin/curl` for the page's status first and
exits non-zero when nothing answers; on a 5xx it still renders and keeps the
page, prints the status, and exits non-zero. The browser itself exits 0 on
its own error page. It then runs Playwright's
`chrome-headless-shell` twice, once for the screenshot and once for the
serialized DOM, and writes `.valor/screens/NAME.png` and
`.valor/screens/NAME.html` at the root of the clone, wherever in the clone it
runs, and refuses to run outside a git clone. It prints the two paths, the
status, and a `shasum -a 256` line for each file. `.valor/` is excluded from commits, so
screens never enter one. Interaction (clicks, forms, logins) is not part of it.

**Valor's logged-in browser.** `look` is headless and logged in to
nothing. Valor's own browser, logged in to its own accounts, runs on each
machine and is reached through the byob MCP server, which a workspace turn
loads with the operator's user MCP servers ([harnesses.md](harnesses.md),
The Claude Code wrapper). Clicks, forms, and logins go through it.
byob refuses Google's, Microsoft's, and Apple's sign-in hosts unless
its `BYOB_ALLOW_AUTH_DOMAINS` flag is set. Tom lifted that block on
2026-10-17 so Valor can approve its own sign-ins, and again on 2026-12-09
for every Mac and profile: on that day it was still set in only two
profiles, so the Captain's browser could not open Google's sign-in page.
The flag lives in each profile's extension `chrome.storage.local`, survives
a Chrome restart, and is read again when it changes. `python -m core
google-sign-in` ([machine.md](machine.md), Signing in again) sets it in
the profile it signs in from; by hand, `browser_eval` on any byob extension
page, `chrome-extension://<id>/manifest.json`:
`chrome.storage.local.set({BYOB_ALLOW_AUTH_DOMAINS: true})`. The extension
is loaded unpacked, so its `<id>` differs per Mac and is read from the
profile's `Secure Preferences` (`signin.extension_id`). Two more things
hold on Google's sign-in pages: a tab behind another never finishes
drawing the next page, so it is brought to the front (`browser_switch_tab`),
and byob allows five `browser_eval` calls a minute in one tab.

**Which profile.** byob's extension runs in each Chrome profile it is added
to, with a bridge of its own, and byob's MCP server refuses every call
when more than one is live and `BYOB_DEVICE_ID` names none. So every turn
(`core/__main__.py` `_browser_env`, through `core/signin.py` `device`) gets
`BYOB_DEVICE_ID`: the live bridge
of the profile signed in as its project's Google account (the spec's
`google`), else as Valor's own. Chrome's `Local State` gives each
profile's account; byob's `~/.byob/bridges.json` the live bridges; the
device id stored in a profile's extension storage, which bridge is its.
Neither profile running, the turn gets none and byob takes its only
bridge. A client's profile whose window is closed is no bridge; the `chrome`
routine opens it within 5 minutes ([machine.md](machine.md), Everyday Chrome),
and until then its project's turns get Valor's own profile. `python -m core
google-sign-in` uses the same lookup but never falls back: it opens the
account's closed profile itself and waits up to 30 s for its bridge, else
stops and says so. Codex clears
an MCP server's environment, so a Codex turn gets no choice.

**A login form refuses the debugger.** On a page with a login form, the
1Password extension adds `com-1password-button` and
`com-1password-notification`, each holding a frame from its own extension.
Chrome then refuses byob's debugger with "Cannot access a chrome-extension://
URL of different extension". byob reports this as `cdp_attach_failed` and
blames DevTools, which is wrong, and its `browser_eval` fallback returns
`null` on Instagram. The page itself still answers `chrome.scripting`. Run
`browser_eval` on byob's own extension tab
(`chrome-extension://<id>/manifest.json`) and call
`chrome.scripting.executeScript({target: {tabId}, world: 'MAIN', func, args})`.
Values given in `args` don't appear in the transcript. Pages without a
login form, a signed-in Instagram among them, take byob's tools as usual.

**Instagram.** Valor's account is `@valorengels`. Its recovery email is
Valor's personal Gmail, `v*********s@gmail.com`; the work accounts are
`valor@yuda.me` and `someone@client.example`. It's reached through the byob Chrome
on the main Mac, signed in by Tom on 2026-10-26 with "Save login info"
accepted. Its password is in Valor's employee 1Password vault, not in
`Common Login` ([machine.md](machine.md)). A turn uses the open session and
signs in only if it has lapsed. Desktop and mobile web can like, follow and
**Repost** (the reel then appears on the profile's Reposts tab). Neither
can share someone else's reel to a story (checked 2026-10-26): Share offers
only DMs and outside apps. That needs the iPhone app. Reset links go by SMS
to `+66…82`, which reaches Messages on the main Mac
(`~/Library/Messages/chat.db`) only while the iPhone forwards texts. No
text reached it on 2026-10-25.

**The browser.** `settings.browser` (`VALOR_BROWSER`) names one fixed build,
`chromium_headless_shell-1208` in `~/Library/Caches/ms-playwright/`, never the
newest in the cache. A Mac gets it in `rollout.md` step 2, from
Playwright 1.58.0 in its own venv, `~/.local/share/valor-browser` (the
kernel's own Playwright pins a newer build); that venv keeps the build
named, so another Playwright's install does not delete it. A turn that
installs Playwright into its own project sets `PLAYWRIGHT_BROWSERS_PATH` to
a directory in its workspace (a task has no package cache of its own).

**Sandbox.** Chromium's own sandbox cannot start inside a turn's sandbox-exec
profile: the GPU process exits with "sandbox initialization failed: Operation
not permitted" and the browser aborts. `look` runs it with `--no-sandbox`.
The turn's profile denies four paths and the machine cluster on loopback, and nothing else, so the
browser reaches whatever the turn's other tools reach.

**What the kernel records.** When it collects a turn, the kernel moves each
entry in `.valor/screens/` to `.valor/handled/<turn_id>/screens/` first, by
directory descriptor and never through a link, so a later turn does not
record it again, and then opens it there without following a link or
blocking (`core/workspace.py`'s `_file_away` and `open_plain_file`, the same
walk as every other signal). It adds `screens` to `turn.collected`:
`{name, bytes}` (the size from `fstat`; the kernel never reads a screen's
contents, so a sparse screen is sized, not refused) for a regular file with
one link, `{name, refused}` with the reason for anything else (a link, a
hard link, a FIFO, a directory). An entry that cannot be moved is removed
unread and recorded as `{name, refused}`. When a restarted kernel records a
turn a kill left uncollected, it inspects the screens already filed under
`handled/<turn_id>/screens/` the same way, in place, beside those still in
`.valor/screens/`; a screen in both is recorded once, as the copy still in
`.valor/screens/`, which replaces the filed one when it is moved, so the file
recorded is the file kept. `done.md` names a screen by its original name. The turn
quotes the checksums `look` printed in `done.md`; the kernel records no
checksum, and a screen is as editable as `done.md`.
Screens are evidence, never a gate: nothing requires one and no check reads
one.

**Memory.** Peak resident memory of the browser's process tree over five
renders of a Django admin login page: 330 to 372 MB ([machine.md](machine.md)).

Part of the workspace specified in [harnesses.md](harnesses.md).
