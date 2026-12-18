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

1. **Brew stops touching Chrome:** add `google-chrome` to each Mac's
   `~/.config/brew-status/frozen.txt`. Both nightlies read that list, so
   Tom's script itself stays unchanged. Chrome stays in the Brewfile, so a
   new Mac still installs it.
2. **`core/chrome.py` + `routines/chrome/`** (interval 300 s, `act`). It
   replaces `com.valor.chrome`, which `permissions.ensure` boots out and
   deletes (one mechanism). It reuses `signin._profiles`, `extension_id` and
   `_open`. Each firing:
   - **Needed profiles:** every profile holding byob's extension.
   - **Bring back:** when Chrome is down, or a needed profile has no live
     bridge (the picker case), open each such profile with `open -na …
     --profile-directory=`, which never shows the picker. Wait up to 30 s
     for its bridge.
   - **Update:** when the installed version differs from `Last Version`,
     between 04:30 and 05:30 local, and no call is live (`call.in_progress`):
     1. snapshot each bridge's tabs (byob `browser_list_tabs`);
     2. SIGTERM the everyday Chrome's main process (no `--user-data-dir`;
        it is a clean exit, and AppleScript's quit hung on the Cowboy);
     3. wait 60 s, else leave it running and record it;
     4. open the needed profiles; `RestoreOnStartup=1` restores each one's tabs;
     5. wait for the bridges, list the tabs again and compare.
   - **Records:** `chrome.opened` / `chrome.relaunched` in the ledger
     (versions, profiles, bridges, missing tabs). A profile with no bridge
     after 30 s, or missing tabs, gives one `notices.request` per incident.
3. **Weekly restart:** the runner snapshots tabs just before `authrestart`.
   The routine's first bring-back after the boot compares against that snapshot.
4. **Now (Do 3):** read each Mac's needed profiles and bridges through
   Valor.app's context (ssh cannot read `Local State`), and bring back any
   that are missing. Anything needing a hand goes on the "At the office" Sheet.
5. **Docs:** `docs/machine.md`, `docs/browser.md`. Every brew line touched
   is quoted in the delivery.

**Out of scope:** uninstalling or disabling Google's updater (it is the one
that stages updates), Chrome policies, the call's Chrome
(`--user-data-dir`, never touched), and health's existing "Chrome is not
open" wording. A browsing turn running at 04:30 may lose byob for about 30 s;
there is no drain.

## Tests (stubs for ps, open, kill, bridges.json, byob, clock)

- Needed profiles: only the ones with byob's extension; none means nothing opened.
- Bring back: Chrome down opens every needed profile; running with no
  bridges (picker) opens them all; one missing opens only that one; all
  live does nothing.
- Update: same version, outside the window, or a live call: no kill.
  Inside the window: snapshot, then TERM to the everyday pid only, never a
  `--user-data-dir` one, then open, bridges and tab diff.
- Failures: Chrome not exiting means no open and a record. No bridge after
  30 s, or a tab missing, gives one notice, not repeated on the next firing.
- `ensure` removes `com.valor.chrome`; the existing permissions tests are
  updated. Weekly restart snapshots before `authrestart`.
- **Live, on one Mac:** force a relaunch and show every needed profile
  open, no picker, tabs back and bridges live.
