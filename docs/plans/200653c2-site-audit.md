# valorengels.com audit, its obvious fixes, and the repo README (task 200653c2)

Tom, #valor-product, 2026-12-21 14:41 UTC: audit every live page for consistency
and layout on desktop and phone. 14:43 UTC: "once finished. make the obvious
recommended improvements. and then also update the readme and descripiton at
https://github.com/tomcounsell/ai".

**Audit (done in the plan turn).** All 8 live pages + /alignment + 404 were
loaded uncached in Chrome at 1440 px and 390 px (also 360 px for the header).
Full-page and close-up screenshots and computed metrics are in
`~/Desktop/Valor/projects/valorengels-site/2026-12-21-audit/before/` (with the
script that made them). Findings, worst for a first-time visitor first;
**F** = fix in this task, **R** = recommendation only (changes message or structure):

1. F Home, phone: the commits graphic is cut off on the right (title, legend, date hidden behind a sideways scroll with no cue): `figure.activity object { min-width: 600px }`. Scaling it to fit is no fix: the worker's SVG is 760×150, so at 342 px its labels fall to ~5 px. Fix here = a visible scroll cue; a phone-drawn SVG from the worker is R.
2. Disagreement, not a fix: the six ability pages open "Without a system AI agents tend to…" before saying what Valor does. That opening is Tom's 2026-12-18 decision (`tests/test_site.py:195-197`), and the h1 already names the ability. The PDF cites the decision and puts "Valor's sentence first, problem second" for a strategy meeting with Tom.
3. F Header differs: home nav has Clients, inner pages don't; on the six pages "How he works" is never marked current.
4. F Same thing, two names: kicker "How Valor works" vs nav and home section "How he works".
5. F Bottom links: "All six · Next" on six pages vs "Home · How he works" on comparisons; "All six" is vague.
6. F Type scale: h2 is 23.2 px on home, 20.8 px on comparisons (`main.ability section > h2 { 1.3rem }`, which also styles the six ability pages).
7. F Comparisons: the lede sits 6 px under the h1 with no gap.
8. F Footer, all pages: links 13.6 px with tap targets down to 9×15 px (X); on phone the line wraps leaving a "·" at the start of line 2.
9. F Home nav and link pills, phone: tap targets 23 px tall.
10. F Inner header at 360 px wraps unevenly (will wrap at 390 px too once Clients is added).
11. R Home graphic, desktop: labels render ~10 px; headline says "last 30 days", grid "last 26 weeks".
12. R Home "Open source" numbers dated 18 Dec while the graphic says 21 Dec.
13. R "Tom's judgement as skills" is the one page title a CEO won't parse.
14. R Home intro's "aligned and corrigible" paragraph is jargon for CEOs; Tom asked for the intro word for word, so it stays.

**Build.**
- `site/assets/site.css`: on ≤640 px keep the graphic's 600 px width and add a visible cue that it scrolls (a right-edge fade on `figure.activity` and a "swipe for the rest" line under it, phone only); delete `main.ability section > h2 { font-size: 1.3rem }` so one h2 size (1.45rem) holds; `h1 + .lede` margin; footer links 0.85rem with padding for a ≥32 px tap height and a line break before the links on phone; nav links padded to ≥44 px tall on phone; on ≤640 px the inner header puts nav on its own row.
- Six ability pages + comparisons: nav = How he works · Clients (`index.html#clients`) · Comparisons; `aria-current="page"` on How he works on the six pages; kicker "How he works"; bottom "All six" → "How he works". Footer markup gets the break span if CSS needs it.
- Home intro text untouched (Tom). No copy rewrites beyond the labels named.
- `README.md` top section (valorengels has push, so this is in reach): say plainly what Valor is today, in the site's terms (AI product manager and engineer at Yudame), with the six abilities as one line each linking to their pages; drop claims the site no longer makes ("can stop any task at once") only where they contradict the trust page; no client names (public repo). The GitHub description needs admin, which valorengels lacks (`permissions.admin: false`), so the exact sentence goes on Tom's Desk (toms-desk skill) for Tom to set, and in the delivery.
- Deploy with `scripts/deploy-site.sh` after the merge; check every page uncached at 1440 and 390 px; after-shots of all eight pages (home, six ability pages, comparisons) to `…/2026-12-21-audit/after/`. Item 1 is marked fixed only if the 390 px after-shot shows the cue and, scrolled, the title, legend and date legible; otherwise it is reported as a recommendation.
- PDF (Letter): findings table marked fixed/recommended, before/after images for 1, 3, 8; to the Desktop folder and the workspace.

**Out of scope.** The worker-drawn SVG (`src/index.js`), page messages and titles (R items), /old/, the home intro.

**Tests** (`tests/test_site.py`, documented behaviour, not governance): every page except home and 404 has the same three nav links in the same order, and the six ability pages mark How he works current; no page carries the "How Valor works" kicker or an "All six" link; the phone media query gives `figure.activity` its scroll cue and the home page carries the swipe line; README's top section links each of the six pages. Client names are checked by a search before commit, not by a test. Full suite, then live checks above.

**Stakes.** A public brand page Tom shares; every change is CSS or label text and a redeploy undoes it. Critique 0, review 1 (public README and live deploy).
