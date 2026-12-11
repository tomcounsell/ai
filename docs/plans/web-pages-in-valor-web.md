# Valor's web agent reads blocked pages with Yudame Tools' Web Pages

Tom, #valor-dev thread 1796964003.921579, 2026-12-11 07:44-07:45 UTC: "valor
should be using yudame tools instead of duplicating modules". Yudame Tools'
Web Pages (yudame-tools 08acf60 + 159712e, on its main) reads one page with
Firecrawl Local and the Mac's Chrome, as `read_page` from the `web` MCP server
(`yudame-tools web mcp`). Valor's side is wiring, not code.

## What was found (plan stage, observed 2026-12-11)

- **How a copy reaches Valor's Macs.** Not the public release (Sparkle; the
  `release` skill, a teammate release Tom decides). Valor's Macs install from
  Valor's own vault: `~/Desktop/Valor/yudame-tools/publish.sh` builds
  origin/main, signs it with the Developer ID and writes `YudameTools.zip` +
  `.json`; `com.valor.brew-nightly` installs it on each Mac at 04:00 ICT
  (21:00 UTC). Its README: Valor publishes, after the merge, "on the Pirate"
  (the one Mac with the Developer ID). Yudame Tools tasks run on the Pirate
  (`machine = "Valor the Pirate"` in its spec), and a task there published
  ffe71f3 at 08:17 UTC today. So it waits on no person: it waits on a
  Yudame Tools task on the Pirate running publish.sh, then on 04:00.
- **Not from here.** On the Cowboy this turn has no Developer ID; over ssh the
  Pirate's codesign fails (`errSecInternalComponent`, keychain locked).
- **Now:** vault zip = ffe71f3 (before Web Pages). Status files: Cowboy,
  Captain, Bald on 3fe06c1 (0.3.0), Pirate on ffe71f3. None has `web`.
- **Chrome inside a turn.** A Claude Code turn starts its MCP servers inside
  the turn's sandbox, so the server cannot "run outside it". The tool handles
  it instead: when `sandbox_check` says the reader is sandboxed it starts
  Chrome with `--no-sandbox`. Task 99a2628fc0de saw `read_page` render a
  TikTok profile through Chrome from a sandboxed `claude -p`. To re-see here.
- **How turns get MCP servers.** Every turn loads the operator's user-scope
  servers from `~/.claude.json` (docs/harnesses.md); Slack's `yudame-tools
  slack mcp` is there that way. Web Pages' own Add (Settings > Web Pages)
  runs `claude mcp add --scope user web -- ~/.local/bin/yudame-tools web mcp`.
  That is the one mechanism; no plugin `.mcp.json`, no code in Valor.

## Build

1. `skills/valor/agents/web.md`: `tools:` gains `mcp__web__read_page`; one
   body line: when WebFetch returns 402 or 403, or an empty or shell page, try
   `read_page` on the same URL.
2. `tests/test_orchestration.py`: the web agent's tools are WebFetch,
   WebSearch and `mcp__web__read_page`, and its text sends 402, 403 and empty
   pages to `read_page`.
3. `docs/rollout.md` step 9, Yudame Tools paragraph: the `web` server line,
   as Slack's server is set.
4. Publish: start a Yudame Tools task (`valor-record act start --project
   yudame-tools`, runs on the Pirate) to run publish.sh on its main, before
   21:00 UTC. If the act is refused, the delivery names it for the session.

## After the merge (each Mac, from this task)

5. Update job brings web.md (`update`, each Mac's own; head checked).
6. After the 04:00 install (status file shows a commit with Web Pages), add
   the `web` server to that Mac's `~/.claude.json` with the Add command
   (ssh for Pirate/Captain/Bald; locally on the Cowboy). Measure the idle
   `web mcp` process's memory, since every turn starts one.
7. Proof on each Mac through valor:web: an x.com post or TikTok profile that
   WebFetch fails on, read by `read_page` with Chrome (`browser: always`).
   On the Cowboy from inside this turn (sandboxed); elsewhere the closest
   path the Mac allows (ssh `claude -p` with Valor's plugin), named as such.
   No Chrome or firecrawl-local left running after.

## Not in scope

- Widening the `web.agent_only` guard to `read_page` (other agents could call
  it directly): that widens a guard, which needs Tom's grant. Not added.
- A public teammate release of Yudame Tools: Tom's word, not this task.
- Any change in Yudame Tools; Firecrawl cloud stays off; nothing paid.

## Tests that show it works

- The two tests above (documented behaviour of web.md).
- Live, per Mac: blocked page read through valor:web; Chrome page in a turn;
  a Mac before install (no `web` server) still reads with WebFetch, the agent
  saying `read_page` is unavailable; nothing left running.

Stakes: agent text and a per-Mac MCP entry, undone by reverting one file and
`claude mcp remove --scope user web`.
