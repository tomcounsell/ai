# Slack gap fill takes the DMs and group DMs a workspace's `/*` catches

Task fccec04ceeea, from Tom in #valor-dev (2026-12-03 02:41 UTC): "what happened to 'anyone in that workspace can DM me'?"

## What was found (observed 2026-12-03, read-only, on the Mac that runs the client workspace)

- A person's two DMs to Valor in a newly joined client workspace (2026-12-02 16:21 and 19:57 UTC) were never received. Both were sent before that Mac's bridge first connected to the workspace (20:02:59 UTC). Slack does not replay events from before a socket connects.
- Gap fill could not recover them. `SlackBridge.fill` walks `intake.owned("slack")`, and `owned` drops `/*` entries, so a caught DM or group DM is "received live only" (`docs/bridges/slack.md`, Who is received). A DM sent while the bridge is down, restarting or not yet connected is lost.
- The workspace's listed channel works: the introduction was posted (20:42 UTC on 2 Dec) and three later channel messages were received and answered (03:25–03:27 UTC on 3 Dec). The user token carries `im:history`, `im:read`, `mpim:history` and `mpim:read`.
- No DM has arrived there since the bridge connected, so live `message.im` delivery is unproven.

## Build (bug: fix plus tests, one commit)

1. **`SlackWire.conversations()`**: the workspace's open DMs and group DMs (`conversations.list`, `types=im,mpim`, `exclude_archived`, paged), as `(chat, channel)` pairs. A DM's chat is `<team>/<user>`, with the other person's id; a group DM's is `<team>/<channel>`. Valor's own self-DM and Slackbot's DM are left out.
2. **`intake.catching(channel)`** lists the Slack teams that a spec on this Mac covers with `/*`. It is exposed on the port `Kernel`.
3. **`SlackBridge.fill(team)`**: after the listed chats, if the team is in `catching`, it fills the workspace's caught conversations in rounds. A conversation is caught when `owns(..., catchable=True)` takes it and it is not in `owned`.
   - A round starts by listing the conversations once (`conversations.list`, one `budget.take("list")` per page). It then fills each caught chat not yet done in that round.
   - A chat that completes is marked done for the round. On the next tick after an `OutOfBudget`, the round resumes with the chats not yet done, so the same tail DMs are never starved.
   - When every chat is done, the round ends and the next tick lists again.
   - The listed chats still go first, so the shared `gap.Budget` never starves them.
   - IMs with `is_user_deleted` are dropped.
4. **Where a caught chat starts:** a caught chat with no seen entry starts from the workspace's catch mark, `seen["<team>/*"]`, whether or not the ledger has rows for it. A chat already received live therefore does not re-read its history from its lowest recorded `ts`. The first catch pass in a workspace sets the mark to now. A DM opened while the bridge is down is still taken, and turning this on in the workspaces that already have `/*` (two other Macs) ingests nothing from before the rollout. Listed chats keep their present start (seen, else lowest row, else newest).
5. **Docs:** in `docs/bridges/slack.md`, "A caught chat is received live only" becomes how caught chats are gap-filled and where the mark sits. The bridge's docstring gets the same change.

## Rollout and live proof (operational, ids kept in the private folder)

- Before the fixed bridge's first pass on that Mac, set its catch mark for the client workspace to just before the first missed DM (16:20 UTC, 2 Dec). This makes the first pass recover both DMs, and the workspace's DM session answers the sender once: what Valor can do for them (project communication tracking, scheduling, organisation, as they asked), pointing to the channel thread where that work has already started. The sender's real DM is the job, not a test (the reporting session, 2026-12-03). Nothing else is sent there. The delivery says plainly that Tom sent no DM in that workspace and that the one reply went to the person who did, so Tom sees it.
- Read the app's Event Subscriptions on api.slack.com and confirm that `message.im` and `message.mpim` are subscribed; fix them if not.
- Merge, then roll out to that Mac. The ledger shows `message.received` for the two DMs and the session's send outcome.
- The delivery asks Tom to send Valor one DM in that workspace. Its live receipt is the remaining proof.

## Tests (`tests/test_slack_workspaces.py`, fake wire and kernel)

- A caught DM with no seen entry and no rows is filled from the catch mark: a message after the mark is received, one before it is not.
- A caught DM with ledger rows and no seen entry also starts at the mark: a message before the mark and absent from the ledger is not received, and one after it is.
- A round that runs out of budget resumes on the next tick with the caught DMs it had not done, not from the first. A deleted user's IM is not filled.
- The first catch pass sets the mark to now and receives nothing older.
- A team with no `/*` does not list conversations.
- A DM listed by id, Valor's self-DM and Slackbot's DM are not filled through the catch path. A DM another Mac's spec lists is not filled, because `owns` refuses it.
- A group DM is filled under its channel id as a group chat. A DM is filled under the person's id as a DM.
- `conversations()` pages through `conversations.list` and drops Valor's self-DM and Slackbot's DM.

## Out of scope

- Slack Connect DMs (the user's home team differs, so no `/*` takes them), reactions while the bridge is down, and the quiet-thread gap. These are as documented.
- No new check or guard. This fixes a missing read in existing gap fill.

Stakes: a Slack bridge change on every Mac with a `/*` workspace. If it goes wrong, the result is missed or duplicate DMs in client chats, and reverting the commit undoes it.
