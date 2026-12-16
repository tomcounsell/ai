# Breadth diff survives non-UTF-8 bytes (ai#3691, VALOR-PT)

Bug fix: one commit with its test; this file is removed in that commit.

**Defect.** `core/judgement_sites.py` `_diff` reads the candidate's diff with
`git.out(..., text=True)`; `git.read_output` decodes it as strict UTF-8, so a
candidate that commits a byte that is not valid UTF-8 (a Latin-1 file, a
binary-ish fixture git treats as text) raises `UnicodeDecodeError` and the
breadth judgement never runs. Observed: 6 Sentry events on Valor the Bald,
2026-12-15, one task retrying the same judgement.

**Fix.** `_diff` calls `git.out(..., text=False)` and decodes the bytes with
`errors="replace"` through `git._text`, the one decoder `git.out` already uses
for stderr. Bad bytes become U+FFFD in the text the judge reads; the rest of
the diff is unchanged. No new check, retry or guard.

**Out of scope.** `read_output`'s strict decoding for other callers (no event
shows them failing); `diff_paths`, whose names git already quotes as ASCII.

**Test** (`tests/test_judgement.py`, a real temp git repo):
- a candidate commits a code file holding `b"caf\xe9\n"`: `_diff` over it
  returns text containing `caf�`, and nothing raises;
- in the same candidate, a valid UTF-8 line (`"naïve"`) comes through intact;
- the same for a test-path file, since breadth diffs tests with the same call;
- the test fails on the unfixed `_diff` with `UnicodeDecodeError`.

Full suite and `ruff check`/`ruff format --check` on changed files.
