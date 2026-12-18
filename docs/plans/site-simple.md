# valorengels.com as one simple page (task 83e10f09)

Tom, 2026-12-18: the home page is "too heady and dense ... no frame was given
for what the page is for"; "rethink all this content and send a fable agent
to redesign. The simplest solution will be the best." A Fable agent redesigned
the site from scratch; its design is `docs/plans/site-simple-design.md`, and
the build implements it as written.

## What will be built

- **One page.** `site/index.html` rewritten to six short blocks (~220 words),
  no nav, no script: frame line first ("This page introduces Valor Engels to
  the people who work with him, or are thinking about it."), portrait, the
  title "Valor Engels, AI product manager and engineer at Yudame", a
  two-sentence lede and a "Work with Valor" link on the first phone screen;
  then What he does (five lines), What he shipped (the commits graphic,
  markup unchanged), Safe to add to your team (replaces the "Before you
  grant access" box and the trust pages), Who built him, Work with Valor
  (Yudame's contact; no email address anywhere). `404.html` becomes two lines.
- **Pages dropped:** product, chat, engineering, trust, alignment, rules,
  philosophy, durability, comparisons and the five `vs/` pages, plus
  `site.js`, `assets/logos/` and the unused persona portrait.
- **Redirects:** every dropped path, and the eleven existing `MOVED` keys,
  point straight at `/` or an anchor on it (`#work`, `#shipped`, `#trust`),
  no chains. `sitemap.xml` lists only `/`.
- **CSS:** one 40rem column; three small rules added, the rest stripped as
  the design lists.
- **Copy:** every claim is one the live site already makes (checked: the
  unedited log and one-word stop, the two-week release check, March 2024,
  own accounts, research under an hour, calls on Meet and Zoom). The editor
  pass (yudame:writing, then yudame:de-slop) runs on the final copy and may
  tighten words, never add claims; the frame line must still say what the
  page is and who it is for in one plain sentence.

## Out of scope

`/activity.svg` and its code; the og-image artwork (checked only: if it
carries old wording it is named in the delivery, not redrawn); any new
claim, page or feature; Yudame's own site.

## Tests (`tests/test_site.py`, `tests/README.md` item 15)

- The redirect test: every `MOVED` target is `/` or `/#id`; the key set is
  the old eleven plus the fourteen dropped paths; no dropped page's file
  still exists; each anchor is an `id` in `index.html`.
- The top-nav test and its helpers go; in their place one test: the site is
  exactly `index.html` and `404.html`; the first text in `<main>` is the
  frame line; the page has "product manager and engineer", the
  `/activity.svg` object and a `https://yuda.me` link; no page has
  `mailto:` or `<script>`.
- Unchanged and still passing: internal links and anchors land, source
  links name real paths, sitemap equals the pages, nothing private published,
  both activity tests.
- Full suite run; a client-name search over `site/`.

## Ship and check

Merge, `scripts/deploy-site.sh`, then live: `/` at 390px wide (screenshot
kept in the workspace for the report), desktop width, and three old URLs
(`/trust`, `/vs/openclaw`, `/engineering.html`) landing on the right
anchor. The graphic draws live.

No governance is added: no check, gate, hook or review step. The new test
asserts the documented page.
