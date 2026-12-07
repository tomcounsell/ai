# Named on a group call, never answered (case bc875b01ad8e, 2026-12-02)

A defect fix (hard rule 9): a fix and a test, no new check or guard. Client call: no names or
call content here beyond the spellings of Valor's name.

## What the record shows (observed, the call Mac's ledger, meet.log and the recording)

Hearing worked; each mind turn maps to the line that started it (the gateway row with its id).

| When (UTC) | Name as written | Outcome |
|---|---|---|
| 13:31:24 | "Bala", said to him | No turn: "Bala" not in `MISHEARD` (`core/call.py:1314`). |
| 13:32:41 | "Vala", about him | Turn 5359d179b87d, `''`: right. |
| 13:37:57 | "Valer", about him | Turn 7b8283dd2213, `''`: right. |
| 13:38:14 | "Valer", about him | Turn fe0c7dd1691d, `''`: right. |
| 13:33–13:39 | none (typed chat lines) | 8 turns `''`, 3 dropped: typed lines always go to the mind. |
| 13:42:13 | none; one person left, talking to someone on another app | Turn 4a4777245d72 spoke its own deliberation aloud for about two minutes. |

Two models heard the recording separately: one address to him. The join line was posted, not
spoken. No model error, refusal or 503; no deaf note (the deaf clock never ran).

## What was built

1. **The name with a B.** `MISHEARD` takes `bal(?:a+[hr]?|er|o(?:u?r)?|u?r)`: one l and an
   ending (Bala, Balah, Balar, Baler, Balo, Balor, Balour); "ball", "Bal", "Balla", "Baller",
   "balance", "ballot", "bald", "Balloon", "Balkan" stay out.
2. **The one-person rule's exception.** Reproduced from turn 4a4777245d72's prompt rebuilt from
   the ledger: 16/150 spoke their deliberation (one hedged copy, `low`), 6/150 with two. `medium`
   thinking ended it but took the first word from 7.5 s to 19.4 s median. The cause: "everything
   they say is to you" against the persona's "Speak when addressed" while the one person talked
   to someone else. The exception, "what they plainly say to someone else is not to you", is
   stated in `Call._here` and the persona's "In a call", which `INSTRUCTIONS` now points to rather
   than restating. Final prompt: 0/150 with two copies (as shipped), 3/150 with one, each under 450
   characters against up to 7,458 before; lines said to Valor answered 120/120. Replay script and outputs: the task workspace's
   `evidence/` (not committed: it holds the call's lines).

## Tests

- A replay of the case in made-up words: a line naming "Bala" gets a `NOW_GROUP` turn and is
  answered; three lines about him ("Vala", "Valer") go to the mind; talk with no name, no turn.
- The name test: Bala, Balor, Baler, Balah in; ball, Bal Harbour, balance, ballot, bald,
  Balloon, Baller, Balla, Balkan out.
- The one-person line and the instruction name the exception.

## Ship and prove

Merge; `core update --wait` on the four Macs, the call Mac from detached bc39aaae0 back to main.
On that Mac, a group test Meet with only Valor's devices: a named question answered aloud.
That proves the deployed build answers by name; the replay test is the evidence for "Bala".
