# Chrome is updated or restarted only by a path that brings it all the way back

**Job:** browser control (byob) never waits on someone at the Mac to pick a
Chrome profile (Tom, Slack DM 2026-12-18 09:00 UTC). **Appetite:** medium.
**Grant:** none: nothing blocks or refuses; the routine opens and relaunches.

## What touches Chrome today (observed 2026-12-18)

- **Vault nightly brew** (`brew-nightly-update.sh`, `--greedy-auto-updates`):
  quit, swap and `open -a` Chrome on all four Macs on 12-10 and on three on
  12-17; on the Cowboy on 12-17 the quit hung 2.5 min and the cask was skipped.
- **Google's updater** (`GoogleUpdater`, keystone agents) stages updates on
  disk and does not relaunch: the Cowboy's runs 159.0.8154.59 (`Last
  Version`) with .112 installed by it.
- **`com.valor.chrome`** (`open -g -a`, at login) after the 12-17 weekly
  restart. The Captain's Chrome started 14:16:32, its bridges 14:19:47: the
  3-minute gap fits someone picking a profile. The Bald's bridge came 7 s after Chrome.
- **Unexplained:** the Pirate's Chrome relaunched itself (`--restart`) at
  12-18 06:23 +07. The build finds its cause.
- **Yudame Tools' nightly:** Homebrew Updates is off; it reads `frozen.txt`.

## What is built

1. **Brew stops touching Chrome:** `permissions.ensure` appends
   `google-chrome` to `~/.config/brew-status/frozen.txt` when it is
   missing, keeping every other line. It does this at every update, so a
   new Mac gets it too. Both nightlies read that list, so Tom's script
   stays unchanged. Chrome stays in the Brewfile, so a new Mac still
   installs it.
2. **No profile picker on any relaunch:** `permissions.ensure` writes
   `defaults write com.google.Chrome ProfilePickerOnStartupAvailability
   -int 1` (disabled), the same user-level key as the `RestoreOnStartup=1`
   the brew script already sets. Chrome then reopens its last profiles with
   their tabs on every path, its own or macOS's included. It is a setting,
   not a gate.
3. **`core/chrome.py` + `routines/chrome/`** (interval 300 s, `act`).
   - **Replaces `com.valor.chrome`:** `permissions.ensure` boots it out and
     deletes it, so there is one mechanism. The routine's plist gets
     `RunAtLoad`, so Chrome opens at login as before.
   - **Reuses** `signin._profiles` and `extension_id`. `signin._open` is
     fixed to open `/Applications/Google Chrome.app` by path, never by app
     name (the reason is in `permissions.chrome`).
   - **Needed profiles:** every profile holding byob's extension.
   - **Bring back:** when Chrome is down, or a needed profile has no live
     bridge, the routine opens that profile once by path with
     `--profile-directory=`, and waits up to 30 s for its bridge.
     - A profile still without a bridge is not opened again until its
       bridge comes back or everyday Chrome's pid changes.
     - That incident is kept in the ledger (`chrome.opened`, keyed
       profile + Chrome pid), and the same key carries its one notice.
   - **Update:** when the installed version differs from `Last Version`,
     between 06:00 and 07:00 local, no call is live (`call.in_progress`)
     and no restart request is open (`restart.open_request`). The window
     clears both brew nightlies (04:00, the Cowboy's from 05:00) and the
     weekly restart's slot; a reboot loads the staged version anyway.
     1. Snapshot each bridge's tabs (byob `browser_list_tabs`) to
        `~/.config/valor/chrome-tabs.json`.
     2. SIGTERM the everyday Chrome's main process (no `--user-data-dir`):
        a clean exit, where AppleScript's quit hung on the Cowboy.
     3. Wait 60 s; if Chrome is still running, leave it and record that.
     4. Open the needed profiles. `RestoreOnStartup=1` restores tabs.
     5. Wait for the bridges, list the tabs again and compare with the snapshot.
   - **Records:** `chrome.relaunched` in the ledger (versions, profiles,
     bridges, missing tabs). Each incident gets one `notices.request`.
4. **Weekly restart:** the runner writes the same snapshot file just before
   `authrestart`. The file sits in `~/.config/valor/`, so it survives the
   reboot. The routine's first firing after the boot compares the tabs
   against it, then deletes it.
5. **The Pirate's 06:23 `--restart`:** the build reads that Mac's Chrome,
   GoogleUpdater and unified logs to find its cause.
   - If Chrome relaunched itself to apply an update, the build says so and
     corrects the premise on Google's updater in docs and in the delivery.
   - Items 2 and 3 cover that path either way.
   - Stopping Chrome's own relaunch is not in this build: none is known
     to have left the picker.
6. **Now (Do 3):** the build reads each Mac's needed profiles and bridges
   through Valor.app's context, since ssh cannot read `Local State`, and
   brings back any profile that is missing. Anything that needs a hand
   goes on the "At the office" Sheet.
7. **Docs:**
   - `docs/machine.md`: "Everyday Chrome at login" becomes the routine,
     with the frozen line and the two Chrome keys.
   - `docs/browser.md`.
   - `core/health.py`'s docstring, which names Chrome at login.

**Out of scope:**
- Uninstalling or disabling Google's updater, since it stages the updates.
- Chrome policies beyond the two user-level keys.
- The call's Chrome (`--user-data-dir`), which is never touched.
- A drain before the 06:00 relaunch: a browsing turn running then may lose
  byob for about 30 s.

## Tests (stubs for ps, open, kill, bridges.json, byob, clock)

- Needed profiles: only the ones with byob's extension; none means nothing opened.
- Bring back:
  - Chrome down opens every needed profile.
  - Running with no bridges (the picker) opens them all.
  - One missing opens only that one.
  - All live does nothing.
  - A profile still without a bridge after one open is not reopened on the
    next firing; it is once Chrome's pid changes.
  - `open`'s argv names `/Applications/Google Chrome.app` (sign-in's too).
- Update: same version, outside 06:00-07:00, a live call, or an open
  restart request: no kill.
  Inside the window: snapshot, then TERM to the everyday pid only, never a
  `--user-data-dir` one, then open, bridges and tab diff.
- Failures: Chrome not exiting means no open and a record. No bridge after
  30 s, or a tab missing, gives one notice, not repeated on the next firing.
- `ensure`:
  - removes `com.valor.chrome`;
  - appends `google-chrome` to `frozen.txt` once, keeping the other lines;
  - creates the file when it is absent;
  - writes both Chrome keys.

  The existing permissions tests are updated.
- The routine's plist has `RunAtLoad`.
- The weekly restart writes the snapshot to `~/.config/valor/` before
  `authrestart`. The first firing after the boot compares it, then
  deletes it.
- **Live, on one Mac:** force a relaunch and show every needed profile
  open, no picker, tabs back and bridges live.
