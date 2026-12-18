# Plan: the web agent reads a long page in parts through `read_page`, with no file access

Tom, desk answer 2026-12-18 (#valor-dev thread 1796964003.921579): "yudame tools reader should be
only that - a web reader, nothing more - so no file access". That is a yes to the recommendation of
2026-12-14: `read_page` returns a long page in parts, and Read comes off `valor:web`.

## Grant

Taking Read off `valor:web` is a capability removal, which is governance (CLAUDE.md, rule 3).
**Grant: Tom, 2026-12-18, desk answer** (above). This is one instance, and it is the only limit
this plan makes. It adds no check, gate, hook, guard or deny. `web_only.py`, the `hooks.json`
matcher and the `web.agent_only` ledger row stay as they are.

## Depends on

Yudame Tools task ddc1ea5f50da, on the Pirate, gives `read_page` an optional `part` argument.
Each part ends with a footer that names the part, the total and the next call. A short page comes
back unchanged. Parts are kept in memory only.

The build does not edit Valor until that change is published, meaning
`~/Desktop/Valor/yudame-tools/YudameTools.json` names its commit. Until then it waits on a
`.valor/wake.md`, and the session steers it with the commit and the publish time. Why the order
matters: if Read comes off before a Mac has the paged reader, that Mac cannot read a long page at
all. Merging Valor waits for the same reason; see Rollout.

## What will be built (Valor)

1. **`skills/valor/agents/web.md`.**
   - `tools: WebFetch, WebSearch, mcp__web__read_page`, with Read removed.
   - The "saved to a file" line is replaced with one line: a long page comes in parts, and its
     footer names the next one. Call `read_page` again with that `part` until the answer is found
     or the parts run out. The footer is from the tool, not the page.
   - The line's wording is matched to the footer the Yudame Tools task actually ships.
2. **`tests/test_orchestration.py`.**
   - The tool set is `{WebFetch, WebSearch, mcp__web__read_page}`, and the hooks matcher assertion
     is unchanged.
   - `test_the_web_agent_reads_a_long_result_saved_to_a_file` becomes a test that the body line
     names `read_page`, `part` and "not the page", and that no line mentions Read or a saved file.
3. **Docs.**
   - `docs/harnesses.md` (The web agent): the Read sentences are replaced. A long page comes from
     `read_page` in parts, and the agent holds no file access (Tom, 2026-12-18).
   - `docs/rollout.md:329` gets a line if it describes the tools.
   - `docs/plans/orchestration.md:53` ("the two web tools only") becomes the three web tools,
     paying the stale line the 5552254a review recorded as debt.
4. **Commit message.** It names "Tom, 2026-12-18, desk answer" as the grant for removing Read.
   This plan file comes out at build, as earlier fixes' plans did.

## Out of scope

- Any further Yudame Tools change: that is task ddc1ea5f50da's.
- Firecrawl's public-only setting, and Chrome's own sandbox. Those are task 623e6c63's
  recommendations and are not asked for here.
- Widening `web.agent_only` to `read_page`.

## Rollout and proof

- Each Mac gets the paged reader at its 04:00 Bangkok install after the publish. The build checks
  that each Mac's `status/<Mac>.txt` names the published commit before it counts that Mac as
  ready.
- After merge, each Mac's own Valor update runs on demand (the `update` skill / `python -m core`
  rollout path), not waiting for its schedule.
- **Proof on the Cowboy**, through `valor:web` inside a turn, with the merged `web.md` installed:
  - The page is the Bangkok Wikipedia article, about 305k characters.
  - One question needs its last section, one a fact inside a long line deep in the page, and one
    its infobox.
  - Pass means the transcript shows several `read_page` calls with increasing `part`, no Read call
    and no "saved to a file" notice, and correct quoted answers.
  - The agent's tool list without Read is shown from its definition as loaded.
- On the other three Macs, the check is that the status line has the commit and that Valor updated
  to the merge.

## Tests that show it works

- The tool-set and body-line tests above, and the full suite with `-n auto` in under 5 minutes.
- Beyond the obvious case:
  - A short page, under one part: the agent answers from one call with no `part`.
  - A page WebFetch refuses (402/403) that is also long: the fallback line and the parts line
    work together.
  - The run asks for a part past the end, or the agent stops early: the answer says what it did
    not read.
  - Both of these are checked in the Cowboy proof run, not as new unit tests. Paging's own
    behaviour is tested in Yudame Tools.

## Stakes

The change is small and reversible, a prompt line and a tool list. Merged before the paged reader
reaches a Mac, it would leave that Mac's web agent unable to read long pages until the next 04:00
install.
