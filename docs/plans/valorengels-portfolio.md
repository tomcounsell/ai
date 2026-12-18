# valorengels.com: profile, portfolio, six ability pages, and /old/ (task 748083f7)

Tom approved the map in #valor-dev on 2026-12-18 ("go ahead and build and publish") and asked
for the site as it was before today at /old/ "so it's easy to compare from the browser".
Readers: CEOs and managers who hire Valor and Tom together. Plain words, one idea per screen,
readable on a phone.

## What gets built

**Home (`site/index.html`)**, top: the hedcut portrait (`assets/valor-hedcut-persona.png`,
restored from 3109fa8cc), name, "product manager and engineer", the two intro paragraphs
word for word from 3109fa8cc's index (lines 44 and 46), and links: github.com/valorengels,
x.com/valorengels, linkedin.com/in/valorengels (not /in/valor-engels, a 404), t.me/valorengels,
valor@yuda.me as plain text (no mailto, as the current test requires). Lower half, portfolio:
- Open source, numbers read live the day of the build (`gh api`, pypistats): tomcounsell/ai
  (stars, forks, commits), popoto (PyPI version, monthly downloads), yudame/skills, and two
  or three starter kits. Each number says "as of 2026-12-18".
- The commits graphic (`/activity.svg`) under open source.
- Clients, as yuda.me names them and with what yuda.me says was achieved, framed as work done
  with Tom and Yudame: Mastery, Cyndra AI, PsyOptimal, Fuse, Official (acquired by Bumble Inc),
  Simplenight. The builder reads yuda.me and /track-record/ live and copies its claims, no more.
- Six cards linking the ability pages.

**Client names stay out of this public repository** (the public-repo rule; 903a9b978).
The clients list is one HTML fragment in the private folder,
`~/Desktop/Valor/projects/valorengels-site/clients.html`. `site/index.html` carries one
marker, `<!-- clients -->`. `scripts/deploy-site.sh` copies `site/` to a build directory,
puts the fragment in place of the marker, and deploys. The build directory is `build/site/`
(gitignored); `wrangler.jsonc`'s `assets.directory` points at it and keeps its binding and
`run_worker_first`, so no `--assets` flag replaces the block. The script runs
`wrangler deploy --dry-run` before the real deploy. A missing fragment fails the deploy by
`set -e`; no new check.

**Six ability pages**, each: one line naming the problem, one inline SVG figure (vertical flow,
`viewBox` about 360 wide so it reads on a phone without zoom, `role="img"` with an
`aria-label`, text in the SVG at 14px or more), two or three short paragraphs, a link back home.
Copy is drawn from the 0c8960476 pages named, rewritten for a CEO.
1. `product.html` Running a product: idea, rated, ready check, built, shipped, reviewed.
2. `engineering.html` Building software: request, plan, critique, build, test, review by a
   fresh reviewer, live.
3. `chat.html` In calls and chats: heard, meant for me?, answer or start the work, open
   questions to Tom's desk.
4. `judgement.html` Tom's judgement as skills: Tom corrects once, a written rule or skill,
   in every turn after.
5. `trust.html` Who can stop him: what he does alone, what waits for Tom, the stop outside the AI.
6. `durability.html` Never loses work: every step logged, a crash picks up on any of four Macs.

Shared header (name, small portrait, Home) and footer. `site.css` extended; no script.

**Redirects (`src/index.js` MOVED):** /rules, /philosophy, /reflections, /memory to
/judgement; /alignment to /trust; /pipeline, /codebase to /engineering; /work to /product;
/runtime to /durability; /comparisons, /vs/* and /research/* to /. The six live pages leave MOVED.

**/old/:** `site/old/` holds every HTML page and asset of `site/` at 0c8960476 (= 5d2717574^,
the 1c2a1ee61 marketing pass, live 2026-12-18 03:28 UTC) byte for byte, except robots.txt and
sitemap.xml, which are not copied, with one rewrite: 98 references there are root-absolute
(`href="/engineering.html"`, `src="/assets/site.js"`, mostly in 404 and vs/*), so every
`href="/`, `src="/` and `data="/` becomes `="/old/`, except `data="/activity.svg"`, the live
graphic, which stays. Absolute `https://valorengels.com/...` canonical and og URLs stay.
`scripts/archive-old-site.sh` does the copy and rewrite once; its output is committed. The
Worker adds `X-Robots-Tag: noindex` to every /old/ response.
The old LinkedIn link stays as it was (it is the archive).

`sitemap.xml` lists home and the six pages. Editor pass (yudame:writing, de-slop) on all new copy.

## Out of scope

Any change to /activity.svg, the comparisons content, analytics, client details beyond
yuda.me's own words, a new design system. No new check or gate.

## Tests (`tests/test_site.py`)

- Links: every internal link and anchor lands, /old/ pages included, and every internal link
  in an /old/ page resolves to a file under site/old/ (except /activity.svg). The source-link
  test skips /old/ (an archive may name files since removed).
- The site's pages outside site/old/ are exactly index, 404 and the six; each ability page has one `<svg`
  with `role="img"` and an `aria-label`, and links home.
- Home: the two intro paragraphs as in 3109fa8cc, the five profile links, the LinkedIn URL
  is /in/valorengels and /in/valor-engels appears nowhere outside /old/, `/activity.svg`,
  the `<!-- clients -->` marker exactly once, no mailto or script outside /old/.
- No client name from yuda.me's list appears anywhere in the repo's site/ or tests
  (names read from the private fragment when present; skipped when it is absent).
- MOVED: each removed path maps to its new page, every target exists, none of the six is moved.
- /old/: every file equals `git show 0c8960476:site/<path>` with the same rewrite applied; the Worker answers /old/ paths
  with `X-Robots-Tag: noindex` and others without it (node, as the activity tests run it).
- deploy-site.sh's build step: with a made-up fragment, the built index carries it in place
  of the marker, and `build/site/old/` is present; `wrangler.jsonc` keeps binding ASSETS and
  `run_worker_first` with directory `./build/site`.
- Sitemap lists exactly the new pages, none under /old/.

## Ship

Merge; run `scripts/deploy-site.sh`; load home, the six pages, a redirect, /old/ and an
/old/ page with `?v=<time>`; phone-width (390 px) screenshots of the home first screen and
`engineering.html`, saved to `~/Desktop/Valor/projects/valorengels-site/2026-12-18/`.
Report for thread 1797498630.981709: what's live, new vs /old/ for a CEO, the screenshots,
and that /old/ is 0c8960476.
