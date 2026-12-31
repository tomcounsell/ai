"""The weekly `security` and `dependencies` reviews (`routines/audit`):
which repositories each starts on which day, and the fix tasks their notes
start, once per finding across weeks. GitHub is a stub; tasks start on the
test database, unprovisioned. Live spend: none."""

import asyncio
import pathlib
from datetime import UTC, date, datetime, timedelta

import pytest

from core import db, findings, ledger, routines, tasks, workspace
from core.settings import resolve_seat, settings
from routines.audit import runner as audit
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

WED, WED_LATER, FRI = "2026-12-02", "2026-12-09", "2026-12-11"  # 12-02 is the month's first Wednesday


class GitHub:
    """Packages, commits and open Dependabot alerts per repository; a
    repository in `unread` fails. `read` lists the repositories whose alerts
    were asked for."""

    def __init__(self, packages=None, commits=None, unread=(), alerts=None):
        self.p, self.c, self.unread, self.a, self.read = (
            packages or {},
            commits or {},
            set(unread),
            alerts or {},
            [],
        )

    def alerts(self, repo):
        self.read.append(repo)
        if repo in self.unread:
            raise audit.Unread("HTTP 403: Dependabot alerts are disabled")
        return self.a.get(repo, [])

    def packages(self, repo):
        if repo in self.unread:
            raise audit.Unread("HTTP 404: Not Found")
        return self.p.get(repo, 5)

    def commits(self, repo, since):
        return self.c.get(repo, 10)


@pytest.fixture
def here(tmp_path):
    with bridges.operator(tmp_path):
        yield pathlib.Path(settings.projects_dir)


def spec(d, name, repo="acme/app", more=""):
    (d / f"{name}.toml").write_text(
        f'name = "{name}"\nrepo = "https://github.com/{repo}"\nkind = "plain"\nsuite = "true"\n{more}'
    )


class Started:
    """The composition root's start, as a plain child task on the database."""

    def __init__(self):
        self.calls = []

    async def __call__(self, conn, *, parent, instruction, routine, ceiling, model, project, branch, marker):
        task = await tasks.start_child(conn, parent, ceiling=ceiling, marker=marker, by="routine", via="test",
                                       instruction=instruction, routine=routine, project={"name": project})  # fmt: skip
        self.calls.append({"task": task, "parent": parent, "instruction": instruction, "project": project,
                           "marker": marker})  # fmt: skip
        return task

    def reviews(self):
        return [c for c in self.calls if "audit" in c["marker"]]

    def fixes(self):
        return [c for c in self.calls if "finding" in c["marker"]]


class Kev:
    """CISA's feed: `listed` (CVE: dateAdded), or a failure; `reads` counts its reads."""

    def __init__(self, listed=None, fails=False):
        self.listed, self.fails, self.reads = listed or {}, fails, 0

    def __call__(self):
        self.reads += 1
        if self.fails:
            raise audit.Unread("HTTP 403: Forbidden")
        return self.listed


def fire(dsn, name, day, started, gh=None, hour=12, kev=None):
    """A firing at `hour`:00 UTC on `day`."""
    now = datetime.fromisoformat(f"{day}T{hour:02d}:00").replace(tzinfo=UTC)

    async def go():
        async with await db.connect(dsn) as conn:
            await routines.run(conn, name, {"audit": audit.runner(github=gh or GitHub(), feed=kev or Kev())}, now=now,
                               start_project=started)  # fmt: skip
            objective = (await routines.registrations(conn, name))[-1]["objective"]
            return (await routines.runs(conn, [objective]))[-1]

    return asyncio.run(go())


def end(dsn, task, note=None, kind="decided"):
    async def go():
        async with await db.connect(dsn) as conn:
            await ledger.append(conn, task, "task.ended", {"kind": kind, "by": "valor", "turn_id": "t",
                                                           **({"text": note} if note else {})})  # fmt: skip

    asyncio.run(go())


def holder(dsn, key):
    async def go():
        async with await db.connect(dsn) as conn:
            return await findings.holder(conn, key)

    return asyncio.run(go())


# -- the spec --------------------------------------------------------------------------


def test_audit_day_parses_each_weekday_and_off_refuses_the_rest_and_defaults_to_wednesday():
    base = {"name": "p", "repo": "r", "kind": "plain", "suite": "true"}
    assert workspace.Spec.from_dict(base).audit_day == "wednesday"
    for day in workspace.AUDIT_DAYS:
        assert workspace.Spec.from_dict({**base, "audit_day": day}).audit_day == day
    for bad in ("Friday", "", "weds", 3, None):
        with pytest.raises(workspace.Refused, match="audit_day"):
            workspace.Spec.from_dict({**base, "audit_day": bad})


def test_both_routines_load_with_the_audit_runner_and_carry_their_cadence_tables():
    sec, dep = routines.load("security"), routines.load("dependencies")
    assert sec.runner == dep.runner == "audit" and sec.ceiling == dep.ceiling == "act"
    assert all(f"S{n} " in sec.instruction for n in range(1, 17))
    assert all(f"D{n} " in dep.instruction for n in range(1, 16))
    assert "S10 branch protection: monthly" in sec.instruction and "D1-D5 only, weekly" in dep.instruction
    # Goal first, the table as reference; how work lands is the project's own practice.
    for r in (sec, dep):
        assert r.instruction.startswith("Goal:") and "Reference, not a script" in r.instruction
        assert "How this project raises and lands work is its own" in r.instruction


def test_the_security_reviews_and_their_fixes_stay_on_opus_5_5_whatever_the_frontier_seat():
    """Tom, 2026-12-23: the weekly security and dependency reviews and their fix tasks stay on Opus 5.5."""
    for r in (routines.load("security"), routines.load("dependencies")):
        assert r.model == "claude-opus-5-5" and resolve_seat(r.model) == ("claude_code", "claude-opus-5-5")


def test_tiers_monthly_on_the_first_audit_day_quarterly_in_its_quarter_month():
    assert audit.tiers(date(2026, 12, 2)) == ["weekly", "monthly"]
    assert audit.tiers(date(2026, 12, 9)) == ["weekly"]
    assert audit.tiers(date(2027, 4, 7)) == ["weekly", "monthly", "quarterly"]
    assert audit.tiers(date(2027, 4, 14)) == ["weekly"]
    assert audit.tiers(date(2027, 5, 5)) == ["weekly", "monthly"]


# -- starting reviews ------------------------------------------------------------------


def test_a_non_audit_day_starts_nothing_and_a_specs_own_day_starts_it(fresh, here):
    spec(here, "alpha", "acme/app")
    spec(here, "beta", "acme/api", 'audit_day = "friday"')
    s = Started()
    assert fire(fresh, "dependencies", "2026-12-08", s)["outcome"] == "nothing_due" and not s.calls
    fire(fresh, "dependencies", WED, s)
    assert [c["project"] for c in s.reviews()] == ["alpha"]
    fire(fresh, "dependencies", FRI, s)
    assert [c["project"] for c in s.reviews()] == ["alpha", "beta"]
    assert "the tiers due are: weekly, monthly." in s.calls[0]["instruction"]
    assert "the tiers due are: weekly." in s.calls[1]["instruction"]


def test_specs_sharing_a_repo_start_one_task_and_off_starts_none(fresh, here):
    spec(here, "beta", "acme/app")
    spec(here, "alpha", "acme/app")
    spec(here, "vault", "acme/notes", 'audit_day = "off"')
    s = Started()
    fire(fresh, "dependencies", WED, s)
    assert [(c["project"], c["marker"]["audit"]["repo"]) for c in s.reviews()] == [("alpha", "acme/app")]


def test_a_repo_specs_share_across_macs_is_reviewed_only_on_its_first_specs_mac_and_day(fresh, here):
    spec(here, "alpha", "acme/vault", 'machine = "elsewhere"')
    spec(here, "beta", "acme/vault")
    spec(here, "gamma", "acme/app")
    spec(here, "zeta", "acme/app", 'machine = "elsewhere"')
    spec(here, "delta", "acme/notes", 'audit_day = "off"')
    spec(here, "omega", "acme/notes")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    assert [(c["project"], c["marker"]["audit"]["repo"]) for c in s.reviews()] == [("gamma", "acme/app")]


def test_every_repo_gets_both_reviews_and_one_with_no_manifest_the_security_one_only(fresh, here):
    spec(here, "busy", "acme/busy")
    spec(here, "quiet", "acme/quiet")
    spec(here, "docs", "acme/docs")
    gh = GitHub(packages={"acme/docs": 0}, commits={"acme/quiet": 9})
    sec, dep = Started(), Started()
    fire(fresh, "security", WED, sec, gh)
    fire(fresh, "dependencies", WED, dep, gh)
    assert [(c["project"], c["marker"]["audit"]["active"]) for c in sec.reviews()] == [
        ("busy", True),
        ("docs", True),
        ("quiet", False),
    ]
    assert [(c["project"], c["marker"]["audit"]["active"]) for c in dep.reviews()] == [
        ("busy", True),
        ("quiet", False),
    ]
    assert "It is quiet" in dep.reviews()[1]["instruction"]
    assert "Every FIX and FIXED key starts `dependencies:acme/quiet:`" in dep.reviews()[1]["instruction"]


def test_an_unreadable_dependency_graph_still_starts_the_review_and_is_named(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    ran = fire(fresh, "dependencies", WED, s, GitHub(unread={"acme/app"}))
    assert len(s.reviews()) == 1 and "dependency graph could not be read" in s.calls[0]["instruction"]
    assert "not read: acme/app: dependency graph: HTTP 404" in ran["summary"]


def test_a_second_firing_the_same_day_starts_nothing(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    fire(fresh, "dependencies", WED, s, hour=13)
    assert len(s.reviews()) == 1


def test_a_project_placed_on_another_mac_starts_nothing(fresh, here):
    spec(here, "alpha", "acme/app", 'machine = "elsewhere"')
    s = Started()
    assert fire(fresh, "dependencies", WED, s)["outcome"] == "nothing_due" and not s.calls


# -- harvesting notes ------------------------------------------------------------------


ROOM = "T0ABC/CDEV"
CVE, PKG = "dependencies:acme/app:vuln:CVE-2026-48710", "dependencies:acme/app:pkg:pypi/left-pad"
NOTE = (
    "Done: 2 new\n"
    f"FIX {CVE} now starlette 0.40, on KEV\n"
    f"FIX {PKG} week abandoned\n"
    "FIX dependencies:acme/other:vuln:CVE-1 week another repo's key\n"
    "FIX security:acme/app:secret:aws:x:abc now another routine's key\n"
)


def test_a_note_starts_one_fix_per_finding_in_the_dev_room_and_none_twice_across_weeks(fresh, here):
    spec(here, "alpha", "acme/app", f'chats = ["slack:{ROOM}"]\nboard = "slack:{ROOM}"')
    s = Started()
    fire(fresh, "dependencies", WED, s)
    end(fresh, s.reviews()[0]["task"], NOTE)
    ran = fire(fresh, "dependencies", WED, s, hour=13)
    fixes = s.fixes()
    assert [c["marker"]["finding"]["keys"] for c in fixes] == [[CVE], [PKG]]
    assert all(c["project"] == "alpha" for c in fixes) and "fixes started 2" in ran["summary"]
    (parent,) = {c["parent"] for c in fixes}
    assert asyncio.run(_chat_of(fresh, parent)) == ROOM
    assert "act on it at once" in fixes[0]["instruction"] and "on KEV" in fixes[0]["instruction"]
    assert "not urgent" in fixes[1]["instruction"] and "at once" not in fixes[1]["instruction"]
    # The `now` fix is marked for the scheduler to serve as foreground; the `week` one is not.
    assert fixes[0]["marker"]["finding"].get("now") is True and "now" not in fixes[1]["marker"]["finding"]
    for f in fixes:
        assert "follow the project's own practice" in f["instruction"] and "lands by push" in f["instruction"]
        assert "rather than push" in f["instruction"] and "dev room hears" in f["instruction"]
    # Read once: the next firing starts nothing more.
    fire(fresh, "dependencies", WED, s, hour=14)
    assert len(s.fixes()) == 2
    # A week on, one fix ended and both still listed: neither restarts.
    end(fresh, fixes[1]["task"], "Done: blocked")
    fire(fresh, "dependencies", WED_LATER, s)
    end(fresh, s.reviews()[-1]["task"], NOTE)
    fire(fresh, "dependencies", WED_LATER, s, hour=13)
    assert len(s.fixes()) == 2 and holder(fresh, PKG) == fixes[1]["task"]


def test_only_a_fixed_line_clears_and_a_cleared_finding_that_returns_starts_again(fresh, here):
    (here / "valor.toml").write_text(bridges.VALOR_SPEC + 'audit_day = "off"\n')  # Tom's own chat's project
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    end(fresh, s.reviews()[0]["task"], NOTE)
    fire(fresh, "dependencies", WED, s, hour=13)
    (cve_fix, pkg_fix) = [c["task"] for c in s.fixes()]
    # No dev room: the `now` fix is the operator session's, the `week` fix the objective's.
    assert s.fixes()[1]["parent"] == s.reviews()[0]["parent"]
    assert asyncio.run(_chat_of(fresh, s.fixes()[0]["parent"])) == bridges.OPERATOR_CHAT
    end(fresh, cve_fix, "Done: shipped")
    end(fresh, pkg_fix, "Done: blocked")
    # A nothing-new note and a note that omits a held key clear nothing.
    fire(fresh, "dependencies", WED_LATER, s)
    end(fresh, s.reviews()[-1]["task"], "Done: nothing new")
    ran = fire(fresh, "dependencies", WED_LATER, s, hour=13)
    assert holder(fresh, CVE) == cve_fix and holder(fresh, PKG) == pkg_fix and "cleared" not in ran
    # A FIXED line clears that key alone; the finding coming back starts a new task.
    fire(fresh, "dependencies", "2026-12-16", s)
    end(fresh, s.reviews()[-1]["task"], f"Done: fixed 1\nFIXED {CVE}\nFIXED dependencies:acme/other:x\n")
    ran = fire(fresh, "dependencies", "2026-12-16", s, hour=13)
    assert ran["cleared"] == [CVE] and ran["run"] == s.reviews()[-1]["task"]
    assert holder(fresh, CVE) is None and holder(fresh, PKG) == pkg_fix
    fire(fresh, "dependencies", "2026-12-23", s)
    end(fresh, s.reviews()[-1]["task"], NOTE)
    fire(fresh, "dependencies", "2026-12-23", s, hour=13)
    assert [c["marker"]["finding"]["keys"] for c in s.fixes()[2:]] == [[CVE]]


def test_a_review_that_ended_without_a_note_starts_and_clears_nothing(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    end(fresh, s.reviews()[0]["task"], kind="stopped")
    ran = fire(fresh, "dependencies", WED, s, hour=13)
    assert not s.fixes() and ran["outcome"] == "nothing_due"


async def _chat_of(dsn, task):
    async with await db.connect(dsn) as conn:
        b = await tasks.brief(conn, task)
    return b.chat["chat_id"] if b.chat else None


def test_reviews_start_from_noon_utc_on_the_audit_days_utc_date(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", "2026-12-01", s, hour=23)  # Wednesday 06:00 in Bangkok, Tuesday in UTC
    fire(fresh, "dependencies", WED, s, hour=11)
    assert not s.calls
    fire(fresh, "dependencies", WED, s, hour=12)
    assert len(s.reviews()) == 1


def test_every_fix_line_a_note_writes_starts_its_task(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    p = "dependencies:acme/app:"
    keys = [f"pkg:npm/w{i}" for i in range(3)] + [f"vuln:CVE-{i}" for i in range(3)]
    note = "Done:\n" + "".join(f"FIX {p}{k} {'now' if 'CVE' in k else 'week'} x\n" for k in keys)
    end(fresh, s.reviews()[0]["task"], note)
    ran = fire(fresh, "dependencies", WED, s, hour=13)
    assert [c["marker"]["finding"]["keys"][0][len(p) :] for c in s.fixes()] == keys
    assert "fixes started 6, held 0" in ran["summary"]


def test_a_fix_line_with_several_keys_starts_one_task_holding_them_all(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s)
    p = "dependencies:acme/app:"
    a, b, c = f"{p}pkg:pypi/a", f"{p}pkg:pypi/b", f"{p}config:cooldown"
    note = f"Done:\nFIX {a},{b} week remove two unused packages\nFIX {c},security:acme/app:x week mixed prefixes\n"
    end(fresh, s.reviews()[0]["task"], note)
    fire(fresh, "dependencies", WED, s, hour=13)
    (fix,) = s.fixes()
    assert fix["marker"]["finding"]["keys"] == [a, b] and f"found {a}, {b}" in fix["instruction"]
    assert holder(fresh, a) == holder(fresh, b) == fix["task"] and holder(fresh, c) is None
    # A week on, one of the two listed alone is still held: nothing restarts.
    fire(fresh, "dependencies", WED_LATER, s)
    end(fresh, s.reviews()[-1]["task"], f"Done:\nFIX {b} week still unused\n")
    fire(fresh, "dependencies", WED_LATER, s, hour=13)
    assert len(s.fixes()) == 1


def test_a_live_secret_in_a_repo_with_no_dev_room_wakes_the_operator_at_once(fresh, here):
    """Observed 2026-12-16: a live key found in a repository with no dev
    room ended `Done:` under the routine's objective, and its report sat
    quietly in Tom's chat about 12 hours until his next turn. A `week`
    finding in the same note stays quiet; a repository with a dev room
    keeps both there."""
    from core import notices

    (here / "valor.toml").write_text(bridges.VALOR_SPEC + 'audit_day = "off"\n')  # Tom's own chat's project
    spec(here, "vault", "acme/vault")
    spec(here, "alpha", "acme/app", f'chats = ["slack:{ROOM}"]\nboard = "slack:{ROOM}"')
    s = Started()
    fire(fresh, "security", WED, s)
    for review in s.reviews():
        repo = review["marker"]["audit"]["repo"]
        end(fresh, review["task"], f"Done:\nFIX security:{repo}:secret:k:f:c now rotate\n"
                                   f"FIX security:{repo}:config:x week tidy\n")  # fmt: skip
    fire(fresh, "security", WED, s, hour=13)
    by = {(c["project"], c["marker"]["finding"]["keys"][0].endswith(":c")): c for c in s.fixes()}
    secret, tidy = by[("vault", True)], by[("vault", False)]
    assert asyncio.run(_chat_of(fresh, secret["parent"])) == bridges.OPERATOR_CHAT
    assert tidy["parent"] == s.reviews()[0]["parent"]
    assert {asyncio.run(_chat_of(fresh, by[("alpha", k)]["parent"])) for k in (True, False)} == {ROOM}

    async def reports():
        async with await db.connect(fresh) as conn:
            for fix in (secret, tidy):
                await ledger.append(conn, fix["task"], "task.ended", {"kind": "decided", "by": "valor",
                                                                      "turn_id": "t", "text": "Done: x"})  # fmt: skip
                await notices.request(
                    conn, fix["task"], kind="ended", about_key=f"ended:{fix['task']}", text="x"
                )
            rows = await (await conn.execute(
                "SELECT payload->>'from', payload->>'quiet' FROM events WHERE type = 'child.reported'"
            )).fetchall()  # fmt: skip
            return dict(rows)

    heard = asyncio.run(reports())
    assert heard[secret["task"]] is None and heard[tidy["task"]] == "true"


# -- the daily KEV check (P-061) -------------------------------------------------------

TUE = "2026-12-08"
VITE, STAR = "CVE-2026-140097", "CVE-2026-48710"
LISTED = {VITE: "2026-12-11", STAR: "2025-09-10"}


def alert(cve, ghsa, opened, manifest="package-lock.json", pkg="vite", n=1):
    return {
        "number": n,
        "html_url": f"https://github.com/acme/app/security/dependabot/{n}",
        "created_at": opened,
        "dependency": {
            "package": {"ecosystem": "npm", "name": pkg},
            "manifest_path": manifest,
            "scope": "development",
        },
        "security_advisory": {"cve_id": cve, "ghsa_id": ghsa},
        "security_vulnerability": {"severity": "high", "first_patched_version": {"identifier": "8.3.7"}},
    }


VITE_ALERT = alert(VITE, "GHSA-vite-0001-aaaa", "2026-12-17T03:00:00Z")
KEYS = ["dependencies:acme/app:vuln:CVE-2026-140097", "dependencies:acme/app:vuln:GHSA-vite-0001-aaaa"]


@pytest.mark.parametrize("day", [TUE, WED])
def test_a_kev_listed_open_alert_starts_one_now_fix_in_the_dev_room_on_any_day(fresh, here, day):
    spec(here, "alpha", "acme/app", f'chats = ["slack:{ROOM}"]\nboard = "slack:{ROOM}"')
    s = Started()
    ran = fire(fresh, "dependencies", day, s, GitHub(alerts={"acme/app": [VITE_ALERT]}), kev=Kev(LISTED))
    (fix,) = s.fixes()
    assert fix["marker"]["finding"]["keys"] == KEYS and fix["project"] == "alpha"
    assert fix["marker"]["finding"]["now"] is True
    assert asyncio.run(_chat_of(fresh, fix["parent"])) == ROOM
    assert "act on it at once" in fix["instruction"]
    for fact in ("npm/vite", "package-lock.json", "(development)", "severity high", "opened 2026-12-17",
                 "added 2026-12-11", "first patched version 8.3.7"):  # fmt: skip
        assert fact in fix["instruction"]
    assert "kev fixes started 1, held 0" in ran["summary"]
    assert len(s.reviews()) == (1 if day == WED else 0)


def test_a_cve_not_on_kev_or_an_alert_with_no_cve_starts_nothing(fresh, here):
    spec(here, "alpha", "acme/app")
    gh = GitHub(
        alerts={
            "acme/app": [alert("CVE-2026-1", "GHSA-x", "2026-12-01"), alert(None, "GHSA-y", "2026-12-01")]
        }
    )
    s = Started()
    assert (
        fire(fresh, "dependencies", TUE, s, gh, kev=Kev(LISTED))["outcome"] == "nothing_due" and not s.calls
    )


def test_an_alert_opened_before_or_after_its_kev_listing_starts_one_fix(fresh, here):
    spec(here, "alpha", "acme/app")
    spec(here, "beta", "acme/api")
    starlette = alert(STAR, "GHSA-star-0001-bbbb", "2025-06-01T00:00:00Z", "uv.lock", "starlette")
    s = Started()
    fire(fresh, "dependencies", TUE, s, GitHub(alerts={"acme/api": [starlette], "acme/app": [VITE_ALERT]}),
         kev=Kev(LISTED))  # fmt: skip
    assert sorted(c["marker"]["finding"]["keys"][0] for c in s.fixes()) == [
        f"dependencies:acme/api:vuln:{STAR}",
        f"dependencies:acme/app:vuln:{VITE}",
    ]


def test_one_cve_in_two_manifests_is_one_fix_naming_both(fresh, here):
    spec(here, "alpha", "acme/app")
    other = alert(VITE, "GHSA-vite-0001-aaaa", "2026-12-17T03:00:00Z", "web/pnpm-lock.yaml", n=2)
    s = Started()
    ran = fire(
        fresh, "dependencies", TUE, s, GitHub(alerts={"acme/app": [VITE_ALERT, other]}), kev=Kev(LISTED)
    )
    (fix,) = s.fixes()
    assert fix["marker"]["finding"]["keys"] == KEYS
    assert "package-lock.json" in fix["instruction"] and "web/pnpm-lock.yaml" in fix["instruction"]
    assert "held 0" in ran["summary"]


@pytest.mark.parametrize("state", ["running", "decided", "stopped", "merged"])
def test_the_check_reads_once_a_day_and_never_restarts_a_flaw_a_task_was_started_for(fresh, here, state):
    spec(here, "alpha", "acme/app")
    gh, kev = GitHub(alerts={"acme/app": [VITE_ALERT]}), Kev(LISTED)
    s = Started()
    fire(fresh, "dependencies", TUE, s, gh, kev=kev)
    fire(fresh, "dependencies", TUE, s, gh, hour=13, kev=kev)
    assert len(s.fixes()) == 1 and kev.reads == 1 and gh.read == ["acme/app"]
    if state != "running":
        end(fresh, s.fixes()[0]["task"], "Done: shipped" if state == "decided" else None, kind=state)
    ran = fire(fresh, "dependencies", WED, s, gh, kev=kev)
    assert len(s.fixes()) == 1 and kev.reads == 2 and "kev fixes started 0, held 1" in ran["summary"]


@pytest.mark.parametrize("key", KEYS)
def test_a_later_wednesday_note_naming_the_flaw_by_either_id_is_held(fresh, here, key):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", WED, s, GitHub(alerts={"acme/app": [VITE_ALERT]}), kev=Kev(LISTED))
    (fix,) = s.fixes()
    end(fresh, s.reviews()[0]["task"], f"Done:\nFIX {key} now vite 8.3.7, on KEV\n")
    ran = fire(fresh, "dependencies", WED, s, hour=13)
    assert len(s.fixes()) == 1 and holder(fresh, key) == fix["task"] and "held 1" in ran["summary"]


def test_an_unreadable_repo_is_named_once_and_a_kev_feed_failure_retries_next_firing(fresh, here):
    spec(here, "alpha", "acme/app")
    spec(here, "beta", "acme/api")
    gh = GitHub(alerts={"acme/app": [VITE_ALERT]}, unread={"acme/api"})
    s = Started()
    ran = fire(fresh, "dependencies", TUE, s, gh, kev=Kev(fails=True))
    assert not s.calls and gh.read == [] and "not read: CISA KEV feed: HTTP 403" in ran["summary"]
    ran = fire(fresh, "dependencies", TUE, s, gh, hour=13, kev=Kev(LISTED))
    assert [c["project"] for c in s.fixes()] == ["alpha"]
    assert (
        ran["summary"].count("acme/api") == 1
        and "not read: acme/api: dependabot alerts: HTTP 403" in ran["summary"]
    )


def test_a_repo_owned_on_another_mac_or_off_is_not_read(fresh, here):
    spec(here, "alpha", "acme/app", 'machine = "elsewhere"')
    spec(here, "beta", "acme/app")
    spec(here, "gamma", "acme/notes", 'audit_day = "off"')
    spec(here, "delta", "acme/api")
    gh = GitHub(alerts={r: [VITE_ALERT] for r in ("acme/app", "acme/notes", "acme/api")})
    s = Started()
    fire(fresh, "dependencies", TUE, s, gh, kev=Kev(LISTED))
    assert gh.read == ["acme/api"] and [c["project"] for c in s.fixes()] == ["delta"]


def test_with_no_dev_room_the_kev_fix_wakes_the_operator_session(fresh, here):
    (here / "valor.toml").write_text(bridges.VALOR_SPEC + 'audit_day = "off"\n')  # Tom's own chat's project
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "dependencies", TUE, s, GitHub(alerts={"acme/app": [VITE_ALERT]}), kev=Kev(LISTED))
    (fix,) = s.fixes()
    assert asyncio.run(_chat_of(fresh, fix["parent"])) == bridges.OPERATOR_CHAT


def test_the_security_routine_reads_no_alerts_and_starts_no_daily_fix(fresh, here):
    spec(here, "alpha", "acme/app")
    gh, kev = GitHub(alerts={"acme/app": [VITE_ALERT]}), Kev(LISTED)
    s = Started()
    fire(fresh, "security", TUE, s, gh, kev=kev)
    assert not s.calls and gh.read == [] and kev.reads == 0


# -- the security review's depth (Tom, 2026-12-29) -------------------------------------


def test_one_asvs_chapter_a_week_sign_in_sessions_and_permissions_first_all_17_then_again():
    first = [audit.chapter(d) for d in (date(2026, 12, 30), date(2027, 1, 6), date(2027, 1, 13))]
    assert first == ["V6 Authentication", "V7 Session Management", "V8 Authorization"]
    weeks = [audit.chapter(date(2026, 12, 28) + timedelta(days=7 * i)) for i in range(18)]
    assert len(set(weeks[:17])) == 17 == len(audit.CHAPTERS) and weeks[17] == weeks[0]
    assert {f"V{n} " for n in range(1, 18)} == {c.split(" ")[0] + " " for c in audit.CHAPTERS}
    assert audit.chapter(date(2027, 1, 4)) == audit.chapter(date(2027, 1, 10))  # a Monday and its Sunday


def test_the_security_review_names_the_weeks_chapter_and_the_dependency_review_none(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "security", "2026-12-30", s)
    fire(fresh, "dependencies", "2026-12-30", s)
    sec, dep = s.reviews()
    assert "This week's OWASP ASVS chapter: V6 Authentication." in sec["instruction"]
    assert "ASVS chapter:" not in dep["instruction"]


def test_the_security_instruction_reads_old_code_proves_locally_and_lists_open_issues():
    sec = routines.load("security").instruction
    for said in (
        "Every week, in every repository, whether or not it had commits",
        "The first pass is the ways in: sign-up, sign-in, invitations, sign-in codes",
        "account merging and roles",
        "a stranger (not signed in), an ordinary signed-in user",
        "and a removed user",
        "through the shared helpers",
        "signs someone in, gives access, or saves data",
        "throwaway test on this local copy",
        "its own local test database",
        "never a production, staging or remote database, site, API or service",
        "commit and push nothing",
        "`read, not run`",
        "every other caller of the same code",
        "everything else that code saves",
        "whatever their label",
        "age in days",
        "keyed `issue:<number>`",
        "this week's OWASP ASVS chapter",
        "Counts: critical N, high N, medium N, low N; proven N, read not run N",
        "`Areas read:`",
    ):
        assert said in sec, said
    assert "nothing new" not in sec  # no quiet-repository early stop
    assert "S4 endpoints and permissions: weekly, the week's area" in sec
    assert "S15 one OWASP ASVS chapter: weekly" in sec and "monthly" not in sec.split("S15")[1].split("\n")[0]


def test_last_weeks_areas_read_reaches_the_reviewer(fresh, here):
    spec(here, "alpha", "acme/app")
    s = Started()
    fire(fresh, "security", WED, s)
    end(fresh, s.reviews()[0]["task"], "Done: read the ways in.\nAreas read: ways in")
    fire(fresh, "security", WED_LATER, s)
    assert "Areas read: ways in" in s.reviews()[-1]["instruction"]


def test_an_open_security_issue_starts_one_fix_and_none_the_next_week(fresh, here):
    spec(here, "alpha", "acme/app")
    note = "Done: issue #7, 30 days open.\nFIX security:acme/app:issue:7 week invitations lack a team check"
    s = Started()
    fire(fresh, "security", WED, s)
    end(fresh, s.reviews()[0]["task"], note)
    fire(fresh, "security", WED, s, hour=13)
    fire(fresh, "security", WED_LATER, s)
    end(fresh, s.reviews()[-1]["task"], note)
    fire(fresh, "security", WED_LATER, s, hour=13)
    assert [c["marker"]["finding"]["keys"] for c in s.fixes()] == [["security:acme/app:issue:7"]]
