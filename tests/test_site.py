"""The public site (site/, served by src/index.js): every link lands, every
source link names a file this checkout has, the sitemap lists the pages, the
removed pages redirect somewhere real, and nothing private is published."""

import json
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
PAGES = sorted(SITE.rglob("*.html"))
REPO = "https://github.com/tomcounsell/ai/"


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
            if not target.is_file():
                broken.append(f"{page.relative_to(SITE)}: {ref}")
            elif parts.fragment and parts.fragment not in PARSED[target].ids:
                broken.append(f"{page.relative_to(SITE)}: {ref} (no #{parts.fragment})")
    assert not broken, broken


def test_every_source_link_names_a_path_in_this_checkout():
    missing = []
    for page, parsed in PARSED.items():
        for ref in parsed.refs:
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
        "" if p == SITE / "index.html" else str(p.relative_to(SITE)) for p in PAGES if p.name != "404.html"
    }
    assert listed == pages


def test_each_removed_page_redirects_to_a_page_that_exists():
    worker = (ROOT / "src" / "index.js").read_text()
    moved = re.findall(r'"(/[\w/-]+)":\s*"(/[\w./-]+\.html)(?:#([\w-]+))?"', worker)
    research = {
        f"/research/{name}"
        for name in (
            "valor-vs-paperclip",
            "valor-vs-managed-agents",
            "managed-agents-vs-perplexity-computer",
            "openhuman-vs-hermes",
        )
    }
    assert {old for old, _, _ in moved} == {
        "/runtime",
        "/codebase",
        "/memory",
        "/reflections",
        "/work",
        "/pipeline",
        "/research",
    } | research
    assert ("/reflections", "/chat.html", "routines") in moved
    for old, new, anchor in moved:
        assert not (SITE / (old.lstrip("/") + ".html")).exists(), old
        target = SITE / new.lstrip("/")
        assert target.is_file(), new
        assert not anchor or anchor in PARSED[target].ids, f"{new}#{anchor}"


TOPNAV = [
    ("product.html", "Product and projects"),
    ("engineering.html", "Engineering"),
    ("trust.html", "Trust and safety"),
    ("index.html#architecture", "How he's built"),
    ("index.html#contact", "Work with Valor"),
]


def _from_root(page: Path, href: str) -> str:
    if href.startswith("/"):
        return href[1:]
    return (page.parent / href).resolve().relative_to(SITE).as_posix()


def _topnav(path: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """The top nav's links as (href from the site root, text), and which carry aria-current."""
    nav = re.search(r'<header class="topnav">.*?<nav>(.*?)</nav>', path.read_text(), re.DOTALL).group(1)
    links = re.findall(r'<a href="([^"]+)"( aria-current="page")?>([^<]+)</a>', nav)
    current = [_from_root(path, h) for h, cur, _ in links if cur]
    return [(_from_root(path, h), t) for h, _, t in links], current


def test_every_page_carries_the_same_top_nav():
    for path in PAGES:
        links, current = _topnav(path)
        assert links == TOPNAV, path.relative_to(SITE)
        assert len(current) <= 1, path.relative_to(SITE)
    for name in ("comparisons.html", "vs/openclaw.html", "index.html", "404.html"):
        assert _topnav(SITE / name)[1] == [], name
    assert _topnav(SITE / "trust.html")[1] == ["trust.html"]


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
