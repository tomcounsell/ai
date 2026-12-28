# The web agent on Sonnet, quoting pages (trial)

Tom, #valor-dev thread 1798041512.183639, 2026-12-28 12:54 UTC: "2 and 3 are
approved"; item 3: "try Sonnet for my web agent, quoting pages word for word,
instead of Haiku summarizing them." Case (observed, task b5d2641ecf97,
2026-12-23): the 5.6 review's benchmark numbers came back from `valor:web`
summarized and had to be flagged unverified; the guide search (task
8c7e67d09f7e) never opened anthropic.com/news.

## Grant

Tom, 2026-12-28, thread 1798041512.183639: changing the agent behind guard
`web.agent_only` (core/guards.py). The guard's mechanism, the hook
`skills/valor/hooks/web_only.py`, is unchanged: no check, gate or limit is
added or widened. Every commit touching the agent or its ledger names the
grant in those words.

## Measure first (before any merge)

Six real past web asks from the record (`valor-record memory`, the tasks
named above): the 5.6 release notes and their benchmark table; the guide
search ("how to use Claude", anthropic.com/news); a long Wikipedia page read
in parts (task 623e6c637e28's case); a 402/403 or JS page (task
99a2628fc0de's case); two more ordinary asks from distinct projects. Each run
is `claude -p --agent valor:web --output-format json` with the plugin loaded,
so cost and wall time come from Claude Code's own result. Arms:

- A, before: today's text on `claude-haiku-5-5`.
- B: new text on `claude-haiku-5-5` (separates the prompt from the model).
- C, D: new text on `claude-sonnet-5-5` and `claude-sonnet-5-6` (same price).

Per answer: facts reported; facts correct against the source page, read
whole through `read_page` by the builder; facts carrying a quote and URL; the
share of quotes found verbatim in the page (whitespace-normalized match);
cost; time. Results table in this file, with the raw JSON kept outside the
repo under the task folder.

**Keep rule.** Sonnet is kept when its arm beats A on correct facts and on
quoted facts, with no fact wrong that A got right, at a median under $0.50
and 3 minutes per ask. Between C and D: the more correct; on a tie, the
cheaper and faster, else 5-5 (no persona drift risk). If no Sonnet arm
passes, the model stays Haiku; B's text is merged alone if it beats A,
otherwise nothing merges and the task ends with `stop.md` saying so plainly.

## Build (if kept)

1. `skills/valor/agents/web.md`: `model:` the chosen id. Body: every fact
   reported comes with its quoted passage and that page's URL; where the
   exact words or numbers matter (figures, tables, dates, names), read the
   page with `read_page`, all parts needed, not WebFetch's summary, since
   WebFetch answers through its own small summarizing model whatever the
   agent's model; say which facts rest on a summary only. Existing lines on
   402/403 and parts stay.
2. `core/guards.py`: the `web.agent_only` entry gains `amended`, one item:
   at 2026-12-28, by tom, via this plan's Grant, note naming the model move
   and quoting Tom. `seed` writes a `guard.amended` row per amendment the
   ledger lacks (keyed guard_id + at, same advisory lock; the one-grant row
   is append-only and is not touched, and `seeded_payload` leaves `amended`
   out of it). Expiry stays 2027-01-14: the trial is reviewed when the guard
   is.
3. Docs: `docs/harnesses.md`, The web agent, names the model and the quoting
   rule; `core/guards.py` docstring one line.

## Tests (tests/test_orchestration.py)

- The agent's `model:` is the chosen exact id; tools unchanged.
- The body asks for a quote and URL for every fact, and sends exact words
  and numbers to `read_page` rather than WebFetch's summary.
- The ledger: one `guard.amended` row for `web.agent_only` with Tom's
  2026-12-28 grant and thread; the grant row's expiry still 2027-01-14;
  `seed` twice writes no second row; a guard with no amendment gets none.
- Existing 402/403, parts and no-Read tests still pass.

## Results (2026-12-28, the Cowboy)

Production path: an Opus 5.5 `claude -p` turn starting `valor:web` through
the Agent tool, Valor's plugin and the `web` MCP server loaded (a first batch
without the server was discarded); no guard denial in any run. Asks: the
5.6 announcement's prices and benchmarks; the post-5.6 prompting guide via
anthropic.com/news; Bangkok's infobox and partner cities (Wikipedia, in
parts); Jamf and Fleet per-Mac prices; the Firecrawl Local docs; OpenAI's
dot plans and prices (403-prone). Graded blind: four answers per ask under
shuffled labels, each grader reading the sources itself with `read_page`.
Cost and time are the web agent's own (its models' charges, its
`totalDurationMs`).

| Arm | Correct / facts | Wrong | Omitted | Facts quoted (excl. the 38-city list) | Quotes verbatim | Cost median (6 asks) | Time median |
|---|---|---|---|---|---|---|---|
| A Haiku, old text | 143/145 | 0 | 15 | 37% | 38/40 | $0.025 ($0.14) | 27 s |
| B Haiku, new text | 138/141 | 1 | 17 | 59% | 60/60 | $0.035 ($0.18) | 27 s |
| C Sonnet 5.5 | 158/158 | 0 | 10 | 49% | 55/55 | $0.124 ($0.66) | 17 s |
| D Sonnet 5.6 | 157/157 | 0 | 8 | 83% | 77/78 | $0.138 ($1.03) | 33 s |

Both Sonnet arms pass the keep rule; C is kept (more correct by one, cheaper,
faster). The two models bill at the same per-token rates in the runs' own
charges (observed). Raw runs, grades and the blind key are in the task's
`trial/` folder.

## Rollout and report

After the kernel merges: each of the four Macs updates through its own update
job; confirm on each that its checkout holds the merge and its ledger the
`guard.amended` row (migrate on update), and one real ask through
`valor:web` on one Mac. Report: two plain lines for thread
1798041512.183639 with before/after accuracy, quotes, cost and time.

## Not here

No change to the hook, its matcher, or who may use the web; no Read for the
agent (Tom, 2026-12-18); no other agent's model; no expiry renewal.
