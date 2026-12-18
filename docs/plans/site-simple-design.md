# valorengels.com, made simple (task 83e10f09)

Tom, 2026-12-18: "the wording is too heady and dense ... no frame was given
for what the page is for" and "The simplest solution will be the best."
This file is the design. The build step implements it exactly.

## 1. Frame and structure

Frame line, the first words on the page:

> This page introduces Valor Engels to the people who work with him, or are thinking about it.

Structure: **one page**. Every reader asks the same four things in the same
order (who is this, what does he do, is it real, is it safe) and then wants
one next step, so one short page answers all of them and the detail stays in
the public repository, one link away.

## 2. Pages

After the redesign: `index.html` and `404.html`. Nothing else.

| Current page | Fate | Redirect (`MOVED` key → target) |
|---|---|---|
| `index.html` | kept, rewritten | none |
| `404.html` | kept, rewritten | none |
| `product.html` | merged into home, "What he does" | `/product` → `/#work` |
| `chat.html` | merged into home, "What he does" | `/chat` → `/#work` |
| `engineering.html` | merged into home, "Shipped" | `/engineering` → `/#shipped` |
| `trust.html` | merged into home, "Safe to add" | `/trust` → `/#trust` |
| `alignment.html` | dropped (detail is in the repo) | `/alignment` → `/#trust` |
| `rules.html` | dropped | `/rules` → `/#trust` |
| `philosophy.html` | dropped | `/philosophy` → `/` |
| `durability.html` | dropped | `/durability` → `/` |
| `comparisons.html` | dropped | `/comparisons` → `/` |
| `vs/firstmate.html` | dropped | `/vs/firstmate` → `/` |
| `vs/openclaw.html` | dropped | `/vs/openclaw` → `/` |
| `vs/meta-muse.html` | dropped | `/vs/meta-muse` → `/` |
| `vs/openai-dots.html` | dropped | `/vs/openai-dots` → `/` |
| `vs/grok-bot.html` | dropped | `/vs/grok-bot` → `/` |

The eleven keys already in `MOVED` point at pages that go, so each is
retargeted, with no redirect chains: `/pipeline` → `/#shipped`; `/work` and
`/reflections` → `/#work`; `/runtime`, `/codebase`, `/memory`, `/research`
and the four `/research/*` → `/`. Update the comment above `MOVED` to say
the 2026-12 one-page redesign. The Worker's lookup already strips `.html`
and a trailing slash, so no other change to `src/index.js`; `/activity.svg`
is untouched.

`sitemap.xml`: one `<loc>`, `https://valorengels.com/`. `robots.txt`:
unchanged. Delete `site/vs/`, the nine dropped pages, `site/assets/site.js`,
`site/assets/logos/` and `site/assets/valor-hedcut-persona.png` (nothing
uses them after this). Keep `og-image.png`, the favicon, the touch icon and
`valor-hedcut-byline.png`.

## 3. Copy

### `index.html`

`<title>`: Valor Engels · AI product manager and engineer at Yudame
Description (meta and og): Valor Engels is an AI product manager and engineer
at Yudame. He works in your team's chat, joins your calls, keeps the backlog,
and writes and ships the code.
Other head tags as now. No `<script>`.

No header and no nav. `<main>` holds six blocks in this order. Text in
`[brackets](target)` is a link; external links keep `rel="noopener"
target="_blank"`.

**Screen 1: who he is** (`<div class="hero">`). All of it is on the first
phone screen (390×750), with the next heading just showing.

- `<p class="frame">`: This page introduces Valor Engels to the people who work with him, or are thinking about it.
- Portrait: `assets/valor-hedcut-byline.png`, 72×72, alt "Portrait of Valor Engels".
- `<h1>`: Valor Engels, AI product manager and engineer at [Yudame](https://yuda.me)  (the Yudame link keeps `class="mark"`)
- `<p class="lede">`: Valor is an AI who works on a team the way a colleague does. He takes requests in chat, joins calls, keeps the backlog, and writes and ships the code.
- `<p class="cta">`: [Work with Valor](#contact)

**Screen 2: what he does** (`<section id="work">`)

- `<h2>`: What he does
- `<ul class="plain">`, five items, the lead words in `<b>`:
  - **In your chat.** Ask him for work in Slack, Telegram, iMessage or WhatsApp. He answers whoever asked.
  - **On your calls.** He joins Google Meet and Zoom, answers aloud, and posts the summary afterwards.
  - **Your backlog.** He ranks the work, chases blockers, and checks each release two weeks after it ships.
  - **Your code.** He plans, builds, tests and ships each change.
  - **Your questions.** Ask him to research a topic and he sends a sourced report in under an hour.

**Screen 3: shipped** (`<section id="shipped">`)

- `<h2>`: What he shipped
- `<p>`: Each square is one day of Valor's commits, read live from GitHub.
- The commits graphic, markup as now: `<figure class="activity"><object data="/activity.svg" type="image/svg+xml" aria-label="Commits by day, last 26 weeks, from GitHub">Commits by day, read live from GitHub.</object></figure>`
- `<p>`: [See his work on GitHub](https://github.com/valorengels)  (`rel="me noopener"`)

**Screen 4: safe to add** (`<section id="trust">`)

- `<h2>`: Safe to add to your team
- `<p>`: You add Valor the way you add a new hire: to the channels, repositories and folders you choose. He works on his own accounts, so that is all he reaches.
- `<p>`: Everything he does is recorded in a log he cannot edit, and Tom can stop any task with one word.

**Screen 5: who built him** (`<section id="built">`)

- `<h2>`: Who built him
- `<p>`: [Tom Counsell](https://tomcounsell.com), who runs Yudame, started building Valor in March 2024 and directs his work.
- `<p>`: All of Valor's code is public. [Read the code](https://github.com/tomcounsell/ai)

**Screen 6: contact** (`<section id="contact">`)

- `<h2>`: Work with Valor
- `<p>`: To put Valor on your product, [talk to Yudame](https://yuda.me/#contact). Tom sets him up on your project.
- `<p>`: Already working with him? Ask in your team's chat.

No email address anywhere on the site. No `.src` source lines, no section
labels, no diagrams, no tables.

### `404.html`

No header, no nav, same footer. `<title>`: Page not found · Valor Engels.

- `<h1>`: This page doesn't exist.
- `<p class="lede">`: Valor's site is one page. [Go to the home page](/)

## 4. Navigation and footer

Navigation: none. One page of six short blocks needs no menu; the only
in-page link is the "Work with Valor" call to action on screen 1.

Footer, on both pages, one line that wraps:

> Valor Engels · product manager and engineer at Yudame · [GitHub](https://github.com/valorengels) · [LinkedIn](https://www.linkedin.com/in/valor-engels) · [X](https://x.com/valorengels)

The three account links keep `rel="me noopener" target="_blank"`. No
"updated" date, no comparisons link, no "written from the docs" line.

## 5. CSS (`site/assets/site.css`)

Keep: `:root` variables, the `*`, `html`, `body`, `a` rules, `:focus-visible`,
`main`, `h1`, `.lede`, `section`, `section > h2`, `p`, `ul`/`li`, `.hero`,
`.hero h1`, `.hero .lede`, `.hero .cta`, `h1 a.mark`, `figure.activity` and
its `object` (the graphic keeps its 600px minimum width and scrolls sideways
on a phone, as now), `footer.site`.

Change:
- `main { max-width: 40rem; }` One column at every width; nothing sits beside anything.
- `.hero h1`: 2.4rem, and 1.9rem at 560px and under, so screen 1 fits a phone.
- `section { margin-top: 72px; }` (64px at 560px and under, as now); `section { scroll-margin-top: 16px; }`.
- `figure.activity { max-width: 100%; }` so it scrolls inside the column.
- `footer.site .inner`: same 40rem column as `main`.

Add (three rules):
- `.frame { color: var(--muted); font-size: 0.95rem; margin: 0 0 22px; }` A plain sentence in the body font: not mono, not uppercase.
- `.hero img { width: 72px; height: 72px; border-radius: 8px; border: 1px solid var(--border); display: block; margin: 0 0 16px; }`
- `ul.plain { list-style: none; padding: 0; }` and `ul.plain li { margin-bottom: 14px; }`

Strip everything else: `.topnav`, `.brand`, `nav.subnav`, `.kicker`,
`.sec-label`, `.copy-link`, `code`/`pre`, `h3`, `.cols-2`, `.def-list`/`.def-row`,
`.table-wrap`/`table.doc`, `.dg-*`/`.fg-*`, `.byline*`, `.page-next`, `.dir`,
`.hero-grid`, `.hero-copy`, `.hero-card`, `.safety`, `.accounts`, `.rules`,
`blockquote.verbatim`, `.src`, `.split`, `.fig`, `.callout`, `ul.tight`,
`.toc`, and every media-query rule that names one of them. Unused
variables (`--code-*`, `--good`, `--warn`, `--danger`, `--mono`, `--page`,
`--surface-deep`) go too. No JavaScript, no framework, no build step.

## 6. Tests (`tests/test_site.py`)

Unchanged and still passing: `test_every_internal_link_and_anchor_lands`
(the 404 page links `/`, which `_target` resolves to `index.html`),
`test_every_source_link_names_a_path_in_this_checkout`,
`test_sitemap_lists_exactly_the_pages` (the sitemap lists only `/`),
`test_nothing_private_is_published`, and both `activity.svg` tests.

Breaks:

1. `test_each_removed_page_redirects_to_a_page_that_exists`. Its regex wants
   every target to end in `.html`, its expected key set is the old eleven,
   and it asserts `("/reflections", "/chat.html", "routines")`. Instead:
   - match `"(/[\w/-]+)":\s*"/(?:#([\w-]+))?"`, so every target is the home page, with or without an anchor;
   - the key set equals the old eleven plus `/product`, `/chat`,
     `/engineering`, `/trust`, `/alignment`, `/rules`, `/philosophy`,
     `/durability`, `/comparisons`, `/vs/firstmate`, `/vs/openclaw`,
     `/vs/meta-muse`, `/vs/openai-dots`, `/vs/grok-bot`;
   - assert `("/trust", "trust")` is among them, in place of the `/reflections` line;
   - for each: no `site/<old>.html` exists, and the anchor, when there is one, is an id in `index.html`.
2. `test_every_page_carries_the_same_top_nav`, with `TOPNAV`, `_from_root`
   and `_topnav`. There is no nav, so delete all four. In their place,
   `test_the_site_is_one_page_that_opens_with_its_frame`:
   - `PAGES` is exactly `index.html` and `404.html`;
   - the first text inside `<main>` of `index.html` is the frame line, word for word;
   - `index.html` contains "product manager and engineer", `data="/activity.svg"` and a link to `https://yuda.me`;
   - no page has a `mailto:` link or a `<script>`.

Also update the module docstring ("the removed pages redirect to the home
page") and item 15 of `tests/README.md` ("each removed page redirects to the
home page").
