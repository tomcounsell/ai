# valorengels.com: client entries say what Valor shipped, from git history

Tom, 2026-12-24 (#valor-product): what Valor shipped for each client, from its git
history, is a better showcase than the agency's own descriptions. This repository is
public: client names and details live only in the private
`~/Desktop/Valor/projects/valorengels-site/clients.html`, which
`scripts/deploy-site.sh` puts into the home page in place of `<!-- clients -->`.

## What is built

1. **Research, per client (four of them, as listed in the private file).** Count
   Valor's own commits and merged PRs (author valorengels / valor@yuda.me, and any
   other identity the record shows Valor committed under) with first and last dates,
   and read the commit subjects for what shipped. Sources, in order: `gh` as
   valorengels (`gh search commits --author`, `gh pr list --author --state merged`,
   repo commit lists); local clones under `~/src` and on the other Macs over ssh;
   the old system's record (`git show old-system:...`) and `valor-record memory`.
   Two are known gaps at planning time: one client's repo now returns 404 for
   valorengels, and no repo for another is visible to valorengels. Search harder
   (other orgs, other identities, other Macs' clones, Tom's commit trailers naming
   Valor) before calling either not found. Notes (counts, repos, commands, dates)
   go in the private folder as `clients-evidence-2026-12-24.md`, not the repo.
2. **Rewrite each entry** in the private `clients.html`: link and the
   `role · years` line kept; the body becomes one or two plain sentences a CEO
   reads, saying what Valor built and shipped, with counts where they help
   ("N commits over M months", "N merged pull requests"). It credits the work
   to Valor alongside Tom / Yudame, as the site already frames it. Every claim has a
   line in the evidence notes. A client whose history can't be found keeps a
   one-line statement of the engagement that the record supports, with no invented
   numbers, and the report says it was not found.
3. **Intro line** in `site/index.html` (line 60): drop "as yuda.me describes them";
   it says the entries are what Valor shipped for each client, from its commit
   history. The first sentence (Tom leads every Yudame engagement) stays. The home
   intro beside the portrait is untouched, word for word.
4. **Deploy and check.** After the kernel merges: `scripts/deploy-site.sh` from a
   clean worktree of origin/main, three cache-busted loads of the live home page
   showing the four new entries and the new intro, and a 390 px phone screenshot
   saved to `~/Desktop/Valor/projects/valorengels-site/2026-12-24/`.

## Out of scope

The client list itself (the four stay, the dropped file stays as it is), other pages,
`/old/`, layout and CSS, the commits graphic, the open-source section.

## Tests

`tests/test_site.py` runs as it stands, and it reads the private files on this Mac:
no client named in the public repo (it now covers the new intro wording too), dropped
names absent from the list, and the build puts the list in place of the marker. One
test is added. It pins the documented wording change by asserting that the home page
no longer says the entries are the agency's descriptions ("as yuda.me describes").
It uses no client names. Full suite before merge.

## Budget

Stakes: a public site that must stay honest about Tom and Valor, but any mistake
is undone by a redeploy. Critique rounds 0. Review rounds 1, so a fresh reader
checks each claim in the entries against the evidence notes. No new governance, no
tech debt.
