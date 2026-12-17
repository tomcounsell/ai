# valorengels.com: December refresh

**Ask.** Tom, #valor-dev thread 1797498630.981709, 2026-12-17: refresh the
site from task 1c84dfa6409a's ranked list. "This site represents you … it
should be honest, it should also simply highlight the best parts and not try
to be comprehensive documentation or expose minor limitations." Items 1–5 and
the strongest of 6–8, as highlights. Title stays "product manager and
engineer". The repo is public: no client, person, channel or private repo.

**Appetite.** Small: one build turn, copy only (site/*.html, site/vs/*.html).
No change to `src/index.js`, the activity graphic or its caption (task
1b4623dd64cc owns them; rebase on it if it lands first).

## What changes, by page

Every claim is checked against the code at build time; a highlight is kept
only when the ledger or record shows it in use.

1. **False claims (item 1).**
   - `index.html`: "No model runs on them" goes; say the Macs also run local
     models for transcription, speech and the web reader.
   - `rules.html:55`, `alignment.html:111`, `trust.html`: drop the guard
     count (it drifts; a count is documentation). Alignment's "a page's text
     never reaches a working agent's context" is reworded to what is true:
     web search and pages go through one dedicated web agent.
   - `trust.html` and the five `vs/` pages: "Model calls go to Anthropic"
     becomes the true list (Anthropic for the work, OpenAI as the second
     reviewer, Google for calls), as `core/settings.py` sets it.
2. **Pull requests (item 2).** `engineering.html:49` lede, the home site-map
   line and alignment's flow: work lands as commits on the target branch,
   merged by the kernel when tests and review pass; a project can ask for a
   pull request instead. One sentence in the engineering merge section, no
   more. Line 126 gets a clause separating the developer plugin's PR flow.
3. **Channels and calls (item 3).** Home, durability, trust, comparisons and
   `vs/`: Telegram, Slack, email, iMessage and WhatsApp. Product calls
   section: Google Meet and Zoom, joins from a calendar invite, answers aloud
   in one voice.
4. **Ops role (item 4).** `product.html` and home: approved work goes to
   engineering, a company site or marketing; a business-model sheet per
   product; shipped work comes back to the asker; Valor drafts the product
   goal from what the owners said (fixes lines 58, 70, 78).
5. **Trust (item 5).** Weekly security and dependency reviews; signs himself
   back into Google with no one at the Mac.
6. **Strongest of 6–8.** `chat.html`: team-chat roles corrected (lines 76–79
   are false now); routines show the weekly reviews, calendar calls and the
   nightly Sentry review, not a full list. `durability.html`: a peer Mac
   repairs a failed update; bridges list as in 3. `comparisons.html`: the
   "fixed pipeline" line becomes loops set by the stakes.
7. **Cut.** On each page touched, remove documentation-style detail and
   minor caveats a visitor does not need (internal numbers, edge-case
   behaviour, what does not work yet). Footers on changed pages: "updated
   2026-12-17".
8. **Editor pass.** `yudame:writing` then `yudame:de-slop` over all changed
   copy before commit.

## Out of scope

The activity graphic and its caption; the weekly Mac restart (not yet run);
usage-limit waits, the "At the office" list and other limitations; new pages;
`src/index.js`; any new check or guard.

## Tests and verification

- `tests/test_site.py`: links and anchors land, source links name files in
  this checkout, sitemap, redirects, nothing private. No current assertion
  names page copy; any that does after the rebase is updated.
- Grep after the edit: no "pull request" outside the graphic/caption and the
  plugin clause, no "six guards", no "No model runs", no "go to Anthropic"
  alone, no client or person names (the list removed in 903a9b978).
- Full suite and `ruff`. Deploy with `scripts/deploy-site.sh`; fetch every
  changed page live and confirm the new copy and that the graphic still
  renders.

## Delivery

Two plain lines for thread 1797498630.981709 in yudame/#valor-dev naming
the pages changed.
