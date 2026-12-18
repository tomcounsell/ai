# Three Sentry bug fixes: #3692, #3693, #3694 (task 59d10e70)

Three defects, three commits, each with its test and "Closes #N". No guard,
check or retry is added. The last fix commit deletes this plan file.

## 1. #3692 [VALOR-PX]: a line break in an email header crashes the send's sizing

`core/mail.email_message` sets `msg["Subject"]` straight from the payload;
`email` raises `ValueError` on CR/LF, reached from `bridge._size_refusal`.
Fix: in `email_message`, every header value taken from the payload (subject,
each `to`/`cc` address, `in_reply_to`, each `references` id) has each run of
CR/LF replaced by one space (`re.sub(r"[\r\n]+", " ", s)`), via one small
local helper. Other whitespace is left as is. The docstring's "unchanged"
becomes "with line breaks as spaces".
Tests (`tests/test_email_cc.py` or a sibling mail test): subject `"a\nb"`
builds and serializes with `Subject: a b`; `"a\r\nb"` gives the same;
`_size_refusal` on such a payload returns without raising (sizes it); a
reference and a cc holding `\n` also build. Fails on current code.

## 2. #3693 [VALOR-PW]: non-UTF-8 bytes in a diff crash `removed_definitions`

`core/git.read_output(text=True)` wraps the bytes in `io.TextIOWrapper` with
the locale's encoding and strict errors. It is the one place every text-mode
git call decodes stdout (`git._git` line 263; also `rollout.py:511`,
`workspace.py:1209`), so the fix goes there:
`io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace")`,
keeping universal newlines as `subprocess` does. `"replace"` matches
`git._text` and the #3691 fix; a diff is read, never written back, so
surrogateescape's round trip buys nothing.
With that, `judgement_sites._diff`'s own handling (`text=False` then
`git._text`) is redundant: per one mechanism per concern it goes back to a
plain `git.out(..., text=True)`; the #3691 test stays and must still pass
(it then guards the shared path). The only behavioural difference is that
`\r\n` in a diff reads as `\n` for the judge, which is harmless.
Tests (`tests/test_checks.py` or the file holding merge-check tests): a real
temp repo where a commit adds a file containing `b"\xe2\x28"` plus a valid
`"naïve"` line; `removed_definitions` returns without raising. A unit test of
`read_output(f, True)` on `b"a\xe2\x28b"` returns `"a\ufffd(b"`. Existing
`tests/test_judgement.py` passes unchanged.

## 3. #3694 [VALOR-PV]: `task.answer` naming a missing task returns 500

`TaskAnswer._child` catches the base class's `ValueError("no task <id>")`,
and when `board.answers` or `call.settles` holds it calls `tasks.brief`,
which raises `KeyError` for a missing row; `refuse` catches only
`ValueError`. Fix: in that fallback, a `KeyError` from `tasks.brief`
re-raises the original `ValueError`. Tests (`tests/test_board.py` or
`tests/test_meet.py`, beside the existing `task.answer` tests): a request
naming a nonexistent id, in the case that reaches the fallback, is refused
with `"no task <id>"`; an existing reporting task still answers; an existing
non-reporting task with no board/call cover is still refused "does not report
to this chat". The builder first reproduces which of `board.answers` /
`call.settles` returns true for the missing id; if neither can, the test
drives the fallback by making one of them true for that id as the gateway's
record does.

## Out of scope

`git._text` itself; `diff_paths` (git quotes odd names as ASCII); any other
mail header not taken from the payload; Sentry state (the routine resolves).

## Stakes and loops

Three small reversible fixes in well-tested code; a mistake costs one bad
decode or one wrong refusal string, undone by a revert. Critique 0, review 0.
