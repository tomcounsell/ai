"""The public site (site/, served by src/index.js): every link lands, every
source link names a file this checkout has, the sitemap lists the pages, the
home page is a profile with a portfolio and links six pages that each show one
figure, the removed pages redirect to the page that covers them, the site as it
was before 2026-12-18 is kept at /old/ unindexed, and nothing private is published."""

import html
import json
import os
import re
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OLD = SITE / "old"
PAGES = sorted(SITE.rglob("*.html"))
NEW = [p for p in PAGES if OLD not in p.parents]
REPO = "https://github.com/tomcounsell/ai/"
ABILITIES = ["product", "engineering", "chat", "judgement", "trust", "durability"]
VS = ["firstmate", "openclaw", "claude", "muse", "grok-bot", "dots"]


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.refs.append(value)
            if name == "id" and value:
                self.ids.add(value)


def _parse(path: Path) -> _Page:
    page = _Page()
    page.feed(path.read_text())
    return page


PARSED = {path: _parse(path) for path in PAGES}


def _target(page: Path, ref: str) -> Path:
    path = urlsplit(ref).path
    if path.startswith("/"):
        found = SITE / path.lstrip("/")
    else:
        found = (page.parent / path).resolve() if path else page
    return found / "index.html" if found.is_dir() else found


def test_every_internal_link_and_anchor_lands():
    broken = []
    for page, parsed in PARSED.items():
        for ref in parsed.refs:
            parts = urlsplit(ref)
            if parts.scheme or ref.startswith(("mailto:", "data:", "//")):
                continue
            target = _target(page, ref)
            if OLD in page.parents and OLD not in target.parents and ref != "/activity.svg":
                broken.append(f"{page.relative_to(SITE)}: {ref} (leaves /old/)")
            elif not target.is_file():
                broken.append(f"{page.relative_to(SITE)}: {ref}")
            elif parts.fragment and parts.fragment not in PARSED[target].ids:
                broken.append(f"{page.relative_to(SITE)}: {ref} (no #{parts.fragment})")
    assert not broken, broken


def test_every_source_link_names_a_path_in_this_checkout():
    missing = []
    for page in NEW:
        for ref in PARSED[page].refs:
            match = re.match(re.escape(REPO) + r"(blob|tree)/main/([^#?]+)", ref)
            if not match:
                continue
            kind, path = match.groups()
            found = ROOT / path.rstrip("/")
            if not (found.is_file() if kind == "blob" else found.is_dir()):
                missing.append(f"{page.relative_to(SITE)}: {kind}/{path}")
    assert not missing, missing


def test_sitemap_lists_exactly_the_pages():
    listed = set(
        re.findall(r"<loc>https://valorengels\.com/([^<]*)</loc>", (SITE / "sitemap.xml").read_text())
    )
    pages = {
        "" if p == SITE / "index.html" else str(p.relative_to(SITE)) for p in NEW if p.name != "404.html"
    }
    assert listed == pages


def test_each_removed_page_redirects_to_the_page_that_covers_it():
    worker = (ROOT / "src" / "index.js").read_text()
    moved = dict(re.findall(r'"(/[\w/-]+)":\s*"(/[\w.#-]*)"', worker))
    research = {
        f"/research/{name}"
        for name in (
            "valor-vs-paperclip",
            "valor-vs-managed-agents",
            "managed-agents-vs-perplexity-computer",
            "openhuman-vs-hermes",
        )
    }
    vs = {f"/vs/{name}" for name in ("firstmate", "openclaw", "meta-muse", "openai-dots", "grok-bot")}
    assert moved == {
        "/rules": "/judgement.html",
        "/philosophy": "/judgement.html",
        "/reflections": "/judgement.html",
        "/memory": "/judgement.html",
        "/alignment": "/trust.html",
        "/pipeline": "/engineering.html",
        "/codebase": "/engineering.html",
        "/work": "/product.html",
        "/runtime": "/durability.html",
        "/research": "/",
        "/vs/firstmate": "/comparisons.html#firstmate",
        "/vs/openclaw": "/comparisons.html#openclaw",
        "/vs/meta-muse": "/comparisons.html#muse",
        "/vs/openai-dots": "/comparisons.html#dots",
        "/vs/grok-bot": "/comparisons.html#grok-bot",
    } | dict.fromkeys(research, "/")
    for old, new in moved.items():
        assert not (SITE / (old.lstrip("/") + ".html")).exists(), old
        page, _, anchor = new.lstrip("/").partition("#")
        assert (SITE / (page or "index.html")).is_file(), new
        assert not anchor or anchor in PARSED[SITE / page].ids, new


INTRO = [
    "started building Valor in March 2024 to codify how a good software engineering team works. Valor now runs"
    " product and project work as well as engineering: he keeps product backlogs, decides what is ready to build,"
    " and builds and ships it.",
    "Valor is built to be aligned and corrigible: he works toward what Tom intends, and seeks correction to clarify"
    " the business goals. Neither property rests on the model's good intentions. The authority to stop, limit and"
    " correct Valor sits in code outside the model.",
]
PROFILE_LINKS = [
    "https://github.com/valorengels",
    "https://x.com/valorengels",
    "https://www.linkedin.com/in/valorengels",
    "https://t.me/valorengels",
]


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def test_the_home_page_is_a_profile_then_six_pages_then_the_portfolio():
    assert [p.relative_to(SITE).as_posix() for p in NEW] == sorted(
        ["404.html", "index.html", "comparisons.html"] + [f"{name}.html" for name in ABILITIES]
    )
    home = (SITE / "index.html").read_text()
    profile, rest = home.split('<section id="how">', 1)
    assert 'src="assets/valor-hedcut-persona.png"' in profile and "<h1>Valor Engels</h1>" in profile
    assert "product manager and engineer" in profile
    for paragraph in INTRO:
        assert paragraph in _text(profile)
    for link in PROFILE_LINKS:
        assert f'href="{link}"' in profile
    assert [f"{name}.html" for name in ABILITIES] == re.findall(r'<li><a href="(\w+\.html)">', rest.split("</section>")[0])
    assert rest.index('id="clients"') < rest.index('id="open-source"')
    assert home.count("<!-- clients -->") == 1
    assert 'data="/activity.svg"' in home
    assert "10,739 commits" in home and "576 downloads last month" in home
    for path in NEW:
        text = path.read_text()
        assert "mailto:" not in text and "<script" not in text, path.relative_to(SITE)
        assert "in/valor-engels" not in text, path.relative_to(SITE)
        # Tom, 2026-12-21: no email address on the site; it only draws spam.
        assert "valor@yuda.me" not in text, path.relative_to(SITE)


@pytest.mark.parametrize("name", ABILITIES)
def test_each_ability_page_is_a_problem_and_one_figure(name):
    page = (SITE / f"{name}.html").read_text()
    assert page.count("<svg") == 1
    svg = re.search(r"<svg[^>]*>", page).group(0)
    assert 'role="img"' in svg and re.search(r'aria-label="[^"]{20,}"', svg)
    assert 'viewBox="0 0 360 ' in svg  # drawn for a phone's width
    sizes = [float(s) for s in re.findall(r'font-size="([\d.]+)"', page.split("<svg", 1)[1].split("</svg>")[0])]
    assert sizes and min(sizes) >= 14
    para = re.search(r'<p class="problem">(.*?)</p>', page).group(1)
    does = html.unescape(_text(re.search(r"<b>(.*?)</b>", para).group(1)))
    problem = html.unescape(_text(para))
    # What Valor does leads, then what AI agents tend to do without a system (Tom, 2026-12-28,
    # after 2026-12-18): never written as Valor's own problem.
    assert para.startswith("<b>") and "Valor" in does
    assert problem.startswith(does + " Without a system, AI") and " tend to " in problem
    source = html.unescape(page)
    assert "That's why" not in source
    for meta in re.findall(r'<meta (?:name|property)="(?:og:)?description" content="([^"]*)"', page):
        assert html.unescape(meta) == problem  # link previews read as the page does
    assert 'href="index.html' in page and 'href="comparisons.html"' in page


def test_the_trust_page_is_the_record_valor_cannot_rewrite():
    # Tom, 2026-12-20: about the append-only decision log, not about Tom typing stop.
    page = html.unescape(_text((SITE / "trust.html").read_text()))
    assert "A record he can't rewrite" in page and "who said it, where and when" in page
    assert "never changed or deleted" in page and "stop" not in page.lower()


def test_the_comparison_page_compares_six_agents_and_every_page_links_it():
    page = (SITE / "comparisons.html").read_text()
    assert set(VS) <= PARSED[SITE / "comparisons.html"].ids
    assert [f"#{name}" for name in VS] == re.findall(r'<th scope="row"><a href="(#[\w-]+)">', page)
    assert "checked on 18 December 2026" in page
    for path in NEW:
        if path.name != "404.html":
            assert 'href="comparisons.html"' in path.read_text(), path.name


def test_inner_pages_share_one_header_and_one_name_for_how_he_works():
    # Site audit, 2026-12-21: the same three links on every inner page, the six
    # ability pages marked as part of "How he works", and one name for it.
    nav = r'<nav><a href="index.html#how"( aria-current="true")?>How he works</a><a href="index.html#clients">Clients</a><a href="comparisons.html"( aria-current="page")?>Comparisons</a></nav>'
    for name in ABILITIES + ["comparisons"]:
        page = (SITE / f"{name}.html").read_text()
        m = re.search(nav, page)
        assert m, name
        assert bool(m.group(1)) == (name in ABILITIES) and bool(m.group(2)) == (name == "comparisons"), name
        assert "How Valor works" not in page and ">All six<" not in page, name
    for path in NEW:
        assert '<span class="where">' in path.read_text(), path.name  # footer links break onto their own line on a phone


def test_the_commits_graphic_tells_a_phone_reader_it_scrolls():
    # Site audit, 2026-12-21: on a phone the graphic keeps a readable width, so it
    # scrolls; a fade at its edge and a line above it say so.
    css = (SITE / "assets" / "site.css").read_text()
    phone = css.split("@media (max-width: 640px)")[-1]
    assert re.search(r"figure\.activity \{[^}]*mask-image", phone) and ".swipe { display: inline; }" in phone
    assert 'class="swipe"' in (SITE / "index.html").read_text()


OLD_REF = "0c8960476"  # site/ as it was live on 2026-12-18 before this rebuild (5d2717574^)


def _archived(blob: bytes, rel: str) -> bytes:
    if rel.endswith((".html", ".css", ".js")):
        return re.sub(rb'\b(href|src|data)="/(?!activity\.svg")', rb'\1="/old/', blob)
    return blob


@pytest.mark.skipif(
    subprocess.run(["git", "cat-file", "-e", OLD_REF], cwd=ROOT, capture_output=True).returncode,
    reason="the archived commit is not in this checkout",
)
def test_old_is_the_site_before_the_rebuild_with_its_links_kept_inside_old():
    listed = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", OLD_REF, "--", "site"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    expected = {p.removeprefix("site/") for p in listed} - {"robots.txt", "sitemap.xml"}
    assert {p.relative_to(OLD).as_posix() for p in OLD.rglob("*") if p.is_file()} == expected
    for rel in expected:
        blob = subprocess.run(["git", "show", f"{OLD_REF}:site/{rel}"], cwd=ROOT, capture_output=True, check=True).stdout
        assert (OLD / rel).read_bytes() == _archived(blob, rel), rel


SITE_PRIVATE = Path.home() / "Desktop/Valor/projects/valorengels-site"


def _private(env, name):
    path = Path(os.environ.get(env, SITE_PRIVATE / name))
    if not path.is_file():
        pytest.skip(f"the private {name} is not on this machine")
    return path.read_text()


def _clients():
    return re.findall(r"<b>([^<→]+?)(?: →[^<]*)?</b>", _private("VALOR_SITE_CLIENTS", "clients.html"))


def test_no_client_is_named_in_the_public_repository():
    names = _clients()
    assert names
    found = []
    for path in [*SITE.rglob("*"), *(ROOT / "tests").glob("test_site*.py"), ROOT / "src" / "index.js"]:
        if path.suffix not in (".html", ".css", ".js", ".xml", ".txt", ".py"):
            continue
        text = path.read_text()
        found += [f"{path.relative_to(ROOT)}: {n}" for n in names if re.search(rf"\b{re.escape(n)}\b", text)]
    assert not found, found


def test_clients_valor_did_not_serve_are_not_listed():
    # Tom, 2026-12-23: list only clients Valor served. The dropped names stay
    # in the private folder beside the list, never in this public repository.
    gone = _private("VALOR_SITE_CLIENTS_DROPPED", "clients-dropped.txt").split()
    listed = _private("VALOR_SITE_CLIENTS", "clients.html")
    assert gone
    assert not [n for n in gone if re.search(rf"\b{re.escape(n)}\b", listed, re.I)]


def test_each_client_says_what_valor_shipped_counted_from_git_on_a_dated_day():
    # Tom, 2026-12-24: show what Valor shipped for each client, from git history,
    # not the agency's descriptions of the clients.
    intro = (SITE / "index.html").read_text().split('<section id="clients">', 1)[1].split("<!-- clients -->")[0]
    assert "counted from their git history on 24 December 2026" in intro and "describes them" not in intro
    entries = re.findall(r"<li>.*?</li>", _private("VALOR_SITE_CLIENTS", "clients.html"))
    assert entries and all(re.search(r"[\d,]+ commits .*under Valor's account", e) for e in entries)


def test_the_build_puts_the_client_list_in_place_of_the_marker(tmp_path):
    fragment = tmp_path / "clients.html"
    fragment.write_text('  <ul class="work"><li><b>Example Client</b></li></ul>\n')
    out = tmp_path / "build" / "site"
    subprocess.run(
        [str(ROOT / "scripts" / "build-site.sh")],
        env={**os.environ, "VALOR_SITE_CLIENTS": str(fragment), "VALOR_SITE_OUT": str(out)},
        check=True,
        capture_output=True,
    )
    home = (out / "index.html").read_text()
    assert "<b>Example Client</b>" in home and "<!-- clients -->" not in home
    assert (out / "old" / "index.html").is_file() and (out / "judgement.html").is_file()
    assert "<!-- clients -->" in (SITE / "index.html").read_text()
    config = (ROOT / "wrangler.jsonc").read_text()
    assert '"directory": "./build/site"' in config and '"binding": "ASSETS"' in config
    assert '"run_worker_first": true' in config


PRIVATE = {
    "chat id": re.compile(r"-100\d{6,}"),
    "token": re.compile(r"\bsk-[A-Za-z0-9]{20,}|\bghp_[A-Za-z0-9]{36}|\bops_[A-Za-z0-9]{20,}"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "bank": re.compile(r"mercury", re.IGNORECASE),
}


def test_nothing_private_is_published():
    found = []
    for path in SITE.rglob("*"):
        if path.suffix not in (".html", ".css", ".js", ".xml", ".txt"):
            continue
        text = path.read_text()
        for kind, pattern in PRIVATE.items():
            for hit in pattern.findall(text):
                if kind == "email" and hit == "valor@yuda.me":
                    continue
                found.append(f"{path.relative_to(SITE)}: {kind} {hit}")
    assert not found, found


def _activity(github):
    """Runs the Worker's /activity.svg with fetch answering each GraphQL call by github(query, variables)."""
    script = (
        "globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };"
        "const calls = [];"
        "const answer = " + github + ";"
        "globalThis.fetch = async (url, init) => { const { query, variables } = JSON.parse(init.body);"
        " calls.push({ query, variables }); return new Response(JSON.stringify(answer(query, variables))); };"
        "const src = Buffer.from(process.argv[1]).toString('base64');"
        "const worker = (await import('data:text/javascript;base64,' + src)).default;"
        "const res = await worker.fetch(new Request('https://valorengels.com/activity.svg'),"
        " { GITHUB_TOKEN: 't' }, { waitUntil() {} });"
        "process.stdout.write(JSON.stringify({ type: res.headers.get('content-type'),"
        " cache: res.headers.get('cache-control'), svg: await res.text(), calls }));"
    )
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script, (ROOT / "src" / "index.js").read_text()],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out.splitlines()[-1])  # the Worker's console.log lines come first


def _repo(owner, name, private, total, commits):
    history = {"totalCount": total, "nodes": commits}
    return {"owner": {"login": owner}, "name": name, "isPrivate": private,
            "defaultBranchRef": {"target": {"history": history}}}


@pytest.mark.skipif(not shutil.which("node"), reason="node is not on PATH")
def test_activity_svg_counts_commits_by_day_and_links_only_public_commits():
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)
    old = today - timedelta(days=40)
    public_commits = [
        {"committedDate": f"{today}T11:00:00Z", "url": "https://github.com/tomcounsell/ai/commit/aaa"},
        {"committedDate": f"{old}T11:00:00Z", "url": "https://github.com/tomcounsell/ai/commit/old"},
    ]
    repos = [
        _repo("tomcounsell", "ai", False, 2, public_commits),
        _repo("hidden-org", "secret-repo", True, 150, []),
        _repo("tomcounsell", "quiet", False, 0, []),
    ]
    # secret-repo has more than 100 commits, so it is asked day by day: 3 today, 2 yesterday.
    per_day = {str(today): 3, str(yesterday): 2}
    github = (
        "(query, variables) => {"
        " if (query.includes('repositoriesContributedTo')) return { data: { viewer: { repositoriesContributedTo: { nodes: "
        + json.dumps(repos) + " } } } };"
        " const days = " + json.dumps(per_day) + ";"
        " const target = {};"
        " for (const m of query.matchAll(/(d\\d+): history\\(first: 1, [^)]*since: \"(\\d{4}-\\d\\d-\\d\\d)/g)) {"
        "  const n = days[m[2]] || 0;"
        "  target[m[1]] = { totalCount: n, nodes: n ? [{ url: 'https://github.com/hidden-org/secret-repo/commit/' + m[2] }] : [] }; }"
        " return { data: { repository: { defaultBranchRef: { target } } } }; }"
    )
    got = _activity(github)
    svg = got["svg"]
    assert got["type"].startswith("image/svg+xml") and svg.startswith("<svg")
    assert got["cache"] == "public, max-age=3600"
    listing, *rest = got["calls"]
    assert "contributionTypes: [COMMIT]" in listing["query"] and "includeUserRepositories: true" in listing["query"]
    # Per-day calls only for the private repo over 100 commits, at most 61 days each (2026-12-17's
    # 182-day call timed out at GitHub); none for the light or the quiet repo.
    assert len(rest) == 3 and all(c["variables"] == {"owner": "hidden-org", "name": "secret-repo"} for c in rest)
    assert all(c["query"].count("history(first: 1,") <= 61 for c in rest)
    assert sum(c["query"].count("history(first: 1,") for c in rest) == (today - date.fromisoformat(
        re.search(r'since: "(\d{4}-\d\d-\d\d)', rest[0]["query"]).group(1))).days + 1
    assert "pull request" not in svg and 'aria-label="Commits by day, last 26 weeks"' in svg
    assert len(re.findall(r"<title>\d{4}-\d\d-\d\d: \d+ commits?</title>", svg)) + svg.count('fill="none"') == 182
    assert f"<title>{today}: 4 commits</title>" in svg
    assert '<a href="https://github.com/tomcounsell/ai/commit/aaa" target="_top"><rect' in svg
    assert f"<title>{yesterday}: 2 commits</title>" in svg
    assert not re.search(rf"<a [^>]*><rect[^>]*><title>{yesterday}", svg)
    assert f"<title>{old}: 1 commit</title>" in svg
    assert "hidden-org" not in svg and "secret-repo" not in svg
    headline = re.sub(r"<[^>]+>", "", re.search(r"Last 30 days:.*?</text>", svg).group(0))
    assert headline == "Last 30 days: 6 commits · 2 repositories · 1 public"


@pytest.mark.skipif(not shutil.which("node"), reason="node is not on PATH")
def test_activity_svg_says_unavailable_and_is_not_cached_when_github_fails():
    got = _activity("() => ({ errors: [{ message: 'timeout' }] })")
    assert "not available right now" in got["svg"] and got["cache"] == "no-store"


def _serve(path):
    """Runs the Worker's fetch for path, with ASSETS answering 404 for a path with "missing" in it."""
    script = (
        "const src = Buffer.from(process.argv[1]).toString('base64');"
        "const worker = (await import('data:text/javascript;base64,' + src)).default;"
        "const ASSETS = { fetch: async (req) => new Response('page', { status: new URL(req.url).pathname"
        ".includes('missing') ? 404 : 200, headers: { 'Content-Type': 'text/html' } }) };"
        "const res = await worker.fetch(new Request('https://valorengels.com' + process.argv[2]), { ASSETS }, {});"
        "process.stdout.write(JSON.stringify({ status: res.status, location: res.headers.get('location'),"
        " robots: res.headers.get('x-robots-tag'), type: res.headers.get('content-type') }));"
    )
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script, (ROOT / "src" / "index.js").read_text(), path],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not on PATH")
def test_old_pages_are_served_unindexed_and_redirects_land_on_the_new_pages():
    for path in ("/old/", "/old/trust.html", "/old/assets/site.css", "/old/missing.html"):
        got = _serve(path)
        assert got["robots"] == "noindex", path
    assert _serve("/old/missing.html")["status"] == 404
    assert _serve("/old/index.html")["type"] == "text/html"
    for path in ("/", "/trust.html", "/engineering"):
        got = _serve(path)
        assert got["robots"] is None and got["status"] == 200, path
    got = _serve("/vs/openclaw")
    assert got["status"] == 301 and got["location"] == "https://valorengels.com/comparisons.html#openclaw"
    got = _serve("/rules.html")
    assert got["status"] == 301 and got["location"] == "https://valorengels.com/judgement.html"


def test_the_readme_opens_with_the_six_pages_of_the_site():
    # Tom, 2026-12-21: the README says what Valor is today, as the site does.
    top = (ROOT / "README.md").read_text().split("## Mission", 1)[0]
    assert "AI product manager and engineer" in top
    for name in ABILITIES:
        assert f"https://valorengels.com/{name}.html" in top, name
