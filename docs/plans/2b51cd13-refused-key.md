# A refused Gemini key is said as one, in a call and in tts.py

Two defects from the 2026-11-30 spend-cap outage (task 1c02fb298d4b's report).
Bug fixes: a commit with a test each, no new check, gate or guard. This file is
removed in the last commit, as the earlier fixes did.

**Refused** means one of these:
- HTTP 402. Observed: "prepayment credits are depleted" on another vault key, 2026-11-30.
- An error whose text says "spending cap". This is the observed body, verbatim
  from meet.log on 2026-11-30, as a 429 RESOURCE_EXHAUSTED and as the Live 1011:
  "Your project has exceeded its monthly spending cap. Please go to AI Studio at
  https://ai.studio/spend ...".
- A RESOURCE_EXHAUSTED quota error with no RetryInfo `retryDelay`, whose quotaId
  names a per-day or per-month limit.

Anything else is transient and keeps the retries it has now. That includes
Gemini's ordinary per-minute 429 ("You exceeded your current quota, please check
your plan and billing details", with a PerMinute quotaId and a `retryDelay`).
Its words "quota" and "billing" do not make it a refusal.

## 1. The call (`core/call.py`)

**Case (observed, call 963b41414886, the Cowboy, 2026-11-30 02:58 UTC,
meet.log:450-454).** The transcriber failed to open twice with
`APIError('1011 None. Your project has exceeded its monthly spending cap...')`.
The acknowledgements got `ClientError('429 ... RESOURCE_EXHAUSTED')` with the
same message. `listen` posted `LOST_LINE`, which promises a summary, and left
with the reason "Valor lost its hearing connection".

**Fix.**
- `key_refused(exc) -> bool` reads the exception's code and text as defined
  above. It is named apart from `bridges.meet.Refused`, which `run` imports. No new branch in any caller except the three below.
- `REFUSED_LINE`, posted in the Meet chat: "Google has refused my Gemini key
  (over its spending cap, quota or billing), so I can't hear or speak, and no
  summary can be made. Leaving; whoever owns the key can clear it at
  https://ai.studio/spend." `REFUSED_REASON` is the plain reason given to
  `leave()`. It lands in `call.ended` and in the ended report's "The call …
  ended: {reason}." line.
- `listen`: when the open that reaches `RECONNECTS` failed as `key_refused`, it
  posts `REFUSED_LINE` and leaves with `REFUSED_REASON`. Otherwise it posts
  `LOST_LINE` as before.
- A turn whose mind or voice is `key_refused` (the `except` at the turn's end) posts
  the same line and leaves the same way, once. `Gemini.think` does not retry a
  `key_refused` 429. Today a cap reached mid-call leaves a silent call until the
  transcriber's next reopen, up to 9 minutes later.
- `summarise`: its error already carries Google's message (`str(exc)[:300]`).
  The one change: a `key_refused` failure's error opens with "Google refused
  Valor's Gemini key (cleared at https://ai.studio/spend)" before that text.
- `end`'s no-summary line asks the chat session to say that no summary was
  made **and why the call ended**, in one line. Today the session is told only
  "say so".

**Tests (`tests/test_call.py`):**
- the replayed case: two opens refused with the 1011 cap message → one
  `REFUSED_LINE`, no `LOST_LINE`, reason `REFUSED_REASON`, and an ended report
  that names ai.studio/spend and promises no summary;
- a 1011 that is not a cap (a plain drop) still gives `LOST_LINE`;
- a mind turn raising a 429 RESOURCE_EXHAUSTED cap error → the line once, the
  call leaves, and the mind is not retried;
- Gemini's real per-minute 429 body (the "current quota … plan and billing
  details" message, a PerMinute quotaId, a RetryInfo `retryDelay`) on the mind
  is retried, and the call does not leave;
- a 402 on the voice → the line;
- the summary refused → the report's wording.

The existing `test_two_failed_opens…` keeps its assertions.

## 2. tts.py (yudame/skills, `plugins/yudame/skills/present/tts.py`)

**Case (observed 2026-11-30, task 24bc6d5d4b5a).** A key over its cap gave
three retries of a 429, then the exit "gemini TTS failed after 3 tries
(HTTP 429)". Kokoro was never tried.

**Fix.**
- `Gemini.wav` raises `Refused` (a new exception class) on a reply refused
  by the definition at the top (the same three rules, on the HTTP code and body),
  without retrying. A plain 429 or 5xx keeps `GEMINI_TRIES`. Other 4xx still
  exit at once, as now ("API key not valid" stays an exit).
- `main`, under `--engine auto`: on `Refused`, the stderr line "tts: gemini
  refused the key (…), falling back" is printed. The engine is chosen again
  from the auto list without Gemini (Kokoro, then say, each with its own
  default voice), and the whole clip or every scene is spoken again with it.
  So one video never mixes two voices. The JSON or manifest names that
  engine and voice.
- `--engine gemini`: `Refused` exits, saying Google refused the key and why.

**Tests (`tests/check_tts_engine.py`):**
- a 429 with the spend-cap body verbatim from meet.log under auto → one request, Kokoro speaks, JSON says
  kokoro/am_michael;
- a 402 under auto → the same;
- scenes refused on the second scene → all scenes respoken by Kokoro, and the
  manifest says kokoro;
- with no Kokoro, it falls through to say;
- Gemini's real per-minute 429 body (as in the call's test) → retried after its
  `retryDelay`, then Gemini speaks, with no fallback;
- `--engine gemini` with a cap 429 → exits with the message, one request.

The existing checks keep passing.

PR on yudame/skills from Valor's account, merged as #12 and #13 were. The repo
is public: no client or person names in the code, tests or PR text.

## Rollout

- **This repo:** the kernel merges. Then each of the four Macs is updated to the
  merged main (the `update` skill / `valor-machine`, as P-046 did), and the call
  process picks it up on its next call. No call is restarted mid-call.
- **Plugin:** `claude plugin marketplace update yudame` under the turns' config
  on all four Macs, as 24bc6d5d did. Each Mac is checked for the new `Refused`
  in its `tts.py`.
- **Live check on this Mac:** a fake-refused run is not possible against
  Google, so the live check is `tts.py` speaking normally with the key, plus the
  unit replay. Named as such in the delivery.

## Out of scope

- The acknowledgements' own error handling; the turn and the transcriber carry
  the line.
- The Decisions classifier's silent degradation (Jev carries it).
- A separate test key or project (Tom's call, in the report).
- Raising or watching the cap.

## Report

Plain lines for #valor-dev thread 1796007238.632559, written in `.valor/done.md`
for the chat session: what a person on a call now sees, and what a voice note
does.
