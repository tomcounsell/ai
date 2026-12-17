# valorengels.com: a page for each reader

**Ask.** Tom, #valor-dev thread 1797498630.981709, 2026-12-17 12:12 UTC: "send
some deep research subagents to think like a marketer and improve the site in
various ways to suite the different desires of the target readers". Standing
direction from 09:22: personal brand, best light, honest, not documentation, no
minor limitations. Keep the title "product manager and engineer" and the
engineering commits graphic. The repo is public: no client, person or private repo.

**Readers.** I had no analytics (the deploy token can't read analytics), so I
chose readers from the routes in: the repo's homepage link, Valor's
LinkedIn/X/GitHub, Tom's shares, the shareable `vs/` pages, and people Valor
meets in a client's chat or call.
1. **Founder or exec** weighing an AI PM/engineer (Yudame's buyer).
2. **Engineer or AI builder** judging how it's built.
3. **New collaborator**: a client's teammate who just met Valor in a chat or call.
4. **Trust checker**: a CTO or security lead before granting access.

A marketer subagent per reader (marketing-council plus web evidence: Lindy,
11x, Sierra, Aider, OpenHands, Devin and Cursor security pages, Ema) agreed on
the first screen. It doesn't say Valor is an AI, the H1 isn't his title, there's
no next step, and plumbing sits before the work.

**Checked against code.** Mail is read only from listed senders
(docs/bridges/email.md:123), and invites are accepted only for a project's
addresses (docs/routines.md:146-164). So the public call to action never says
"email Valor" or "invite him to any call". Prospects go to Yudame (yuda.me);
collaborators "ask him in your team's chat". Any added claim must be confirmed
in the code by the builder.

## Build (copy and order only; site/*.html, existing CSS)

1. **Nav, every page:** Product and projects · Engineering · Trust and safety
   · How he's built (index.html#architecture) · Work with Valor
   (index.html#contact). Comparisons leaves the top nav and stays in the
   site map and footer. Same order on each page's topnav.
2. **Home first screen (index.html:43-61):**
   - H1 "Valor Engels, AI product manager and engineer at Yudame".
   - Lede: an AI teammate who keeps backlogs, joins calls, researches, and
     builds and ships code, on his own accounts; Tom built him and directs him.
   - Link row: Work with Valor · See what he shipped (engineering.html) · Read
     the code (repo).
   - Safety box becomes "Before you grant access": he reaches only what you
     invite his accounts into; merges and sends go through code outside the
     model that records each one and refuses what's above the task's limit;
     Tom can stop any task with one word. Link to trust.
   - Card role "AI product manager and engineer · Yudame". The card's
     `mailto:valor@yuda.me` row (index.html:59) goes: a stranger's mail is
     never read. Replace it with "Work with Valor" → index.html#contact.
   - Meta/OG description: what he does, not "this site explains".
3. **Home order:**
   - Hero.
   - "What to ask him for": backlog and readiness, a call with answers aloud
     and a summary after, a sourced research report, an email draft in your
     voice, building and shipping the code.
   - A "Shipped, live" strip with the existing activity.svg object.
   - Who built him: Provenance, opening "Valor is an AI…".
   - How he's built: the architecture plus tech stack, moved down. Its
     "local models transcribe voice notes" line stays: checked true
     (docs/local-models.md:22, tools/voice.py:75, Parakeet on all four Macs).
   - "Ideas worth taking": the `.dir` rows linking schema.sql, broker,
     fresh.py, the merge predicate and memory.
   - New #contact "Work with Valor": prospects talk to Yudame (yuda.me);
     teammates mention him in the team chat; builders read the code.
   - Site map, last.
4. **product.html:** lift the "anyone in a team chat can ask" line into the
   lede; close with the Work with Valor line in place of a bare "Next".
5. **engineering.html:** a lede that walks from the graphic to the flow. One
   line under the graphic pointing to the public `do-*` skills.
6. **trust.html:**
   - Lede names the four worries: what he can touch, what he can't do alone,
     where data goes, who stops him.
   - Access opener: added like a new hire, reach is what you grant.
   - Line 60: cut "Spending … never stops a task"; reword the approval line
     to "within that limit he works without waiting; every irreversible
     action is reported to Tom".
   - Data section titled "Where your data goes", as a who-sees-what list.
   - Steering (instructions in files aren't followed) copied from alignment.
   - "How a new limit is added" moves to rules.html.
   - Close with contact (Yudame/Tom) in place of the pointer to known limits.
   - No training/retention or certification claim.
7. **vs/openclaw.html:68,74:** drop "I did not confirm…" and the conceding
   opener. Every vs/ page ends with a line linking how Valor is built.
8. **Editor pass:** yudame:writing then yudame:de-slop on all new copy
   before commit. Footers "updated 2026-12-17".

## Out of scope

New pages, new CSS components, `src/index.js`, the activity graphic itself,
testimonials or numbers, client names, any check or guard. Alignment's "Known
limits" stays (Tom kept the safety model; trust stops pointing to it).

## Tests

- `uv run pytest tests/test_site.py`: links and anchors land, including the new
  #contact and #architecture targets from every page; sources name real files;
  sitemap; nothing private.
- No copy assertions exist today. Add one that every page's topnav carries the
  same five links in order, comparing hrefs normalized to the site root (root
  pages write `index.html#architecture`, vs/ and 404 write
  `/index.html#architecture`), not raw HTML. aria-current, where present,
  is on the link to the page itself; comparisons.html and vs/ carry none in the
  topnav. No other copy assertions. A test, not a guard.
- Full suite. Grep the site for any `mailto:` and any "email valor@yuda.me"
  call to action (expect none), and for client names.
- Screenshots at desktop and phone width: home, product, trust.
- After `scripts/deploy-site.sh`, fetch the changed pages live and check the
  new H1, nav and #contact.
