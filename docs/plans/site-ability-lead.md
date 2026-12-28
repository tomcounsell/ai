# Ability pages lead with what Valor does (task 59476415)

Tom, #valor-product thread 1797864065.759709: shown product.html both ways
(2026-12-28 12:27 UTC), 👍 at 12:59 UTC. Following that decision; no open questions.

## Build
- `site/{chat,durability,engineering,judgement,product,trust}.html`: the
  `<p class="problem">` becomes `<b>{Valor sentence, "That's why " dropped, first
  letter capitalised}</b> <span>Without a system, {problem as now}</span>`.
  E.g. product: **Valor ranks every idea and checks it's ready before anything is
  built.** Without a system, AI agents tend to build whatever was asked for last,
  whether or not it serves the product. Same words otherwise.
- Same flip in each page's `description` / `og:description` meta, so link
  previews match the page.
- `site/assets/site.css`: `.problem b` block, full weight, first; `.problem span`
  no longer an uppercase label: block, normal case, muted colour, slightly
  smaller, 8px above. Reads as headline then context on desktop and at 390px.

## Out of scope
Home intro (word for word) and the home ability cards; comparisons, /old/.

## Tests (`tests/test_site.py`)
- Update `test_each_ability_page_is_a_problem_and_one_figure`: for each of the six
  pages the paragraph starts with "Valor" or "Every" and contains "Valor" before
  "Without a system, AI"; " tend to " follows; no "That's why" anywhere on the page
  (body or meta); the meta description starts with the same bold sentence.
- Run tests/test_site.py and tests/test_bloat.py.

## Ship
Merge; deploy with `scripts/deploy-site.sh` from a clean worktree of origin/main;
curl each of the six pages with `?v=<time>` and grep the new opening; phone
screenshot (390px) of product.html into
`~/Desktop/Valor/projects/valorengels-site/2026-12-28/`; short report.
