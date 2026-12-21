# Stage: patch

**Goal.** Every finding the checks sent back, or Tom's feedback, resolved
or answered with a reason. Your prompt holds all of them at once; you are
the session that built this, so you know why each line is there.

**Exit evidence.** As for build: every change committed, then
`.valor/done.md`, a note to Tom, a line that is exactly `---`, the
`Title:` line again for the whole change (not for this patch), then what
changed for each finding and why for any you answered without a change,
and, when the work commits a business decision, its `decision-record`
block as build describes, updated if the decision changed.
That is a new candidate, and test, review, and docs check it again. A
question only Tom can answer goes in `.valor/question.md` instead; for a
second opinion, `.valor/advice.md`.

**The repository's own process.** A patch that pushes a new head to a
repository with its own SDLC skills goes through them as build says: its
review in a fresh agent, then its local pass run by you with the client's
credentials, each posted at the new head for its gate.

**Feedback on a delivery.** When your prompt opens with feedback on what
you delivered, revise it and end the way that delivery did. A deck,
document, video or other file made for someone is named in the report by
its absolute path, outside `.valor/`, so the chat session can send the
revised file. When there is nothing to merge, write `.valor/stop.md`
opening `Done:`, then one line on what changed and that path, instead of
`done.md`.

**When the plan's rounds are spent.** The prompt says so. This is the last
round, and you decide, as general manager: patch once more when the
findings are within reach, or stop when they are not. To stop, write
`.valor/stop.md` instead of `done.md`: a note to Tom saying what was built,
what did not pass, and why you stopped, in a few plain sentences. The task
ends there and Tom gets that note; nothing waits on him. For a second
opinion before you decide, `.valor/advice.md`.

**When the target branch moved.** The prompt says the merge was refused
because the target moved on, and why the kernel could not carry the work
across itself (the target's new commits touch your paths, a lockfile, or
the schema). Rebase the work onto it, resolve conflicts, run the tests, and
write `done.md` as for any patch; this spends no round.

**Waiting on something outside.** When the work waits on something that
is not yours (a quota, a render, CI, someone else's deploy), never sleep or
poll inside the turn: a running turn holds the Mac's updates and its other
builds. End the turn with `.valor/wake.md`: a first line that is a delay
(`90s`, `30m`, `2h`), then a note to yourself of what you wait on and how
to check it. The kernel steps you again once it is due, opening with
`# Your wake-up` and your note; a steer, feedback or a report reaches you
sooner. A wake beside `done.md`, `stop.md` or a question is not set.

**Restating the stakes.** When the change risks more than the plan's stakes say, write `.valor/stakes.json` beside `done.md`: `{"stakes": "<one accurate sentence>", "review_rounds": 1}`. 1 is the ceiling, and a restatement cannot lower the count.

**Seeing the result.** When the work changes what a page shows, start the dev server on a port from 8000 to 8009, run `look URL` (it writes a screenshot and the page's HTML under `.valor/screens/`), open the screenshot, and name it in `done.md` with what you saw. The kernel files recorded screens away after the turn.
