# A session reads a person's desk: roll out, prove; Tom's canvas rule before a desk is sent

Task 83e35af2, 2026-12-29 (revised 2026-12-30 after critique).

## The fix is merged (observed)

Task f73248a6 built the cause's fix and the kernel merged it to `main` as
`b74f3167c` on 2026-12-29 17:01 UTC (its record: effect.outcome done,
rollout.ended on this Mac; `git ls-remote` of GitHub main shows it). This
task's origin still sits at `27828b848`.

- Cause: a turn's sandbox denies the kernel's Postgres (`core/workspace.py`);
  every `valor-record` verb reaches kernel data through the gateway's record
  route (`core/gateway.py` -> `core/record.py`), but `python -m core desk
  rows|open` called `db.connect()` itself.
- Fix: `valor-record desk rows NAME` and `valor-record desk open NAME
  --folder F --email E`, served by the record for the turn's own project's
  client; `core desk rows/open` removed; empty `VALOR_PGPORT` is unset.
  Its tests drive both verbs through a live record connection with no
  database (turn-shaped), including no other client's rows.

So this branch rebases onto `b74f3167c` (fetched from GitHub main) and
carries no copy of that fix: no cherry-pick, nothing duplicated (rule 4).
If the build cannot fetch it, it asks in `.valor/question.md` rather than
build on a base without the fix.

## What this task builds

1. **Tom's rule, word for word** (wording only, one commit with a test),
   quoted with its date: Tom, #valor-dev, 2026-12-29 16:32 UTC: "you
   shouldn't send any desk sheets to anyone unless you've built the canvas
   using Gemini for it and checked its a close enough match to our ideal
   canvas". Pointing at `docs/desk-standard.md`, sections "Making a desk"
   (the Gemini steps) and "Checklist" (the ideal canvas). Placed at every
   place a session is told to open, share or send a desk sheet:
   - `skills/valor/skills/toms-desk/SKILL.md`, Someone else's desk: the
     rule stated once in full, at the head of the "See it before sharing"
     / "Open it" bullets (both lead to sharing).
   - `skills/sdlc/roles/ops.md`: the chat line "they're on your desk sheet"
     with the link (124), the morning brief's "one line that the rest are
     on their desk sheet" (171), and the end-of-day sweep's "the others on
     their desk sheet" (182): each gets a short clause pointing at the rule
     in the skill (no link until its canvas passes).
   - `persona/voice.md:76` ("the rest go on the person's desk sheet") and
     ops.md:143 ("put anything that would pile up on their desk sheet")
     tell a session to put items on the sheet, not to send it; they stay
     as they are. README.md:66 and docs/mission.md:87 are the mission's
     wording, not session instructions; unchanged.
   It replaces nothing and adds no check: it is a rule a session reads.
2. **Roll out** to the four Macs (`docs/rollout.md`): this Mac already
   rolled `b74f3167c`; the Bald, Captain and Pirate run `python -m core
   update` over ssh in the kernel job's environment, each checked for the
   merged commit and a restarted kernel. This task's own merge then rolls
   the same way.
3. **Prove on the Bald.** The reported command no longer exists (`core
   desk rows` is removed; run now it fails as an unknown command). Its
   successor is `valor-record desk rows NAME`, the person from the
   observed case, from that client project's session environment (record
   URL and that project's turn token). The proof is that output on the
   Bald with no Postgres error. If this task cannot run it in that
   environment, the delivery names the command change and the successor,
   asks the Valor session to steer that client room to run that one
   command and post nothing, and says plainly the proof is **open, not
   done**.

## Out of scope

Opening any desk; sending any desk link; building any canvas; posting
anything. No sandbox change; no new check.

## Tests

- New: the toms-desk skill carries Tom's sentence verbatim with its date
  and the two desk-standard section names; ops.md's three send lines
  (chat, morning brief, sweep) each point at it.
- f73248a6's tests on the rebased base; full suite under 5 minutes.

Stakes: low; wording plus rollout of a merged, reviewed fix, reversible
by a revert and `core update`.
