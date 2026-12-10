# Remote control of Valor's iPhone (P-059)

**Why.** Tom, 2026-12-09: "the iphone stays permanently plugged into usb of pirate machine. so you can plan
some remote control ability". The same day, linking WhatsApp to the main Mac needed Tom holding the phone: both
pairing codes came back "Couldn't link device" and only a QR scanned from the phone linked
([whatsapp.md](../bridges/whatsapp.md)). WhatsApp also logs a linked device out after about 14 days with the
phone offline, and iMessage, two-factor codes and app sign-ins live on the same phone. Under rule 2 this is a
capability Tom asked for, built now. Appetite small (a day), plus one in-person step.

**What is there** (probed over ssh, 2026-12-09). Pirate: macOS 27.2.1, Xcode installed, a logged-in console
session, iPhone Mirroring.app present, one codesigning identity "Developer ID Application: Yudame, Inc.
(8BPCM64MX5)" (Developer ID only signs Mac apps). The phone: iPhone 12 mini, iOS 27.2.1, UDID
`00008101-00022C383C50001E`; `xcrun devicectl list devices` shows it "available (paired)". **Developer Mode is
off**, so nothing can be installed or run on it yet.

**Reuse, not write** (rule 10). WebDriverAgent (Appium's XCUITest runner, BSD) is the standard way to drive a
real iPhone over USB: screenshots, taps, swipes, typing, launching apps, pressing home, over a local HTTP API on
port 8100. It starts with `xcodebuild ... -scheme WebDriverAgentRunner test -allowProvisioningUpdates` on a Mac
with Xcode, or with go-ios `runwda` plus `ios forward 8100 8100`. `mobile-next/mobile-mcp` is an MCP server
built on it, so a turn gets the phone as tools the same way a developer's Claude Code would (rule 1). **Not
chosen:** driving iPhone Mirroring with screen clicks on Pirate. It needs both devices on the same Apple
account, stops when the phone is unlocked or in use, and turns every action into screenshot-and-click guessing.

**Build.**
1. **People step, once, Tom at the phone:** Settings > Privacy & Security > Developer Mode on, restart, confirm.
   Display & Brightness > Auto-Lock: Never. The phone stays on charge on Pirate's USB.
2. **Signing on Pirate:** Xcode signed in to the Yudame team (8BPCM64MX5) so it can make an Apple Development
   certificate and a provisioning profile for `com.yudame.WebDriverAgentRunner`. Paid team: no 7-day
   re-signing.
3. **WebDriverAgent** from Appium's repo at a pinned tag, built once with `build-for-testing`, then run as a
   launchd job on Pirate, `com.valor.iphone`, with `test-without-building`. It restarts if WDA exits and is
   loaded by `core/permissions.py` only on a Mac where `devicectl` sees a paired iPhone, the same way the
   WhatsApp job is loaded only where a `whatsapp:` chat is listed. No new setting.
4. **Reach from every Mac:** WDA listens on Pirate's localhost:8100. A turn on another Mac reaches it with
   `ssh -L 8100:localhost:8100 valor-the-pirate`. mobile-mcp is added to the turn's MCP config pointed at that
   port. Whether mobile-mcp takes a remote WDA URL is the first thing the build checks. If it doesn't, turns
   use WDA's HTTP API directly with curl, documented in a new `docs/iphone.md`, with no wrapper of our own.
5. **Docs:** `docs/iphone.md` (the job, the people step, what breaks it); `docs/bridges/whatsapp.md` and
   `docs/rollout.md` point relinking at it.

**Governance.** None added: no allowlist of apps or actions, no confirmation step. The phone is Valor's own,
like its accounts.

**Rabbit holes.** Unlocking from a passcode screen (keep Auto-Lock off instead). Xcode updates that break WDA
(pin both, rebuild on a bump; reported for Xcode 26.4, which raised WDA's minimum iOS). Video streaming
(screenshots are enough).

**Tests.** The launchd job's plist and its placement, like `tests/test_whatsapp.py`'s job tests. Nothing that
needs the phone runs in the suite.

**Acceptance (live, Tom, rule 5).** A turn on the main Mac, with no one at the phone, takes a screenshot of the
iPhone, opens WhatsApp > Linked devices, and relinks the main Mac from a fresh `pair --qr`, then Tom messages
Valor on WhatsApp and gets a reply. Recorded here with the date.

**Tom's answers, 2026-12-09.** Developer Mode is on and the phone restarted (`devicectl`: "Enabled", unlocked
since boot). The phone has a passcode. It is kept on Pirate in the kernel key directory, `iphone-passcode`
(mode 600), never in the repo, so a turn can unlock the phone from its keypad after a restart. Signing is by the
phone's main Apple ID, valor.engels@pm.me, which only Tom can sign in to: Tom signs Xcode on Pirate in to it
once (Xcode > Settings > Accounts). Done 2026-12-09, but the first build failed with "No Account for Team
8BPCM64MX5": the account had only a personal team. Tom chose to add valor.engels@pm.me to the Yudame team
rather than re-sign every 7 days. The build runs in Pirate's GUI session as a one-shot launchd job, because over
ssh the keychain holding Xcode's account token is locked.
