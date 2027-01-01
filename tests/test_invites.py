"""Calls from calendar invites (docs/plans/invite-calls.md): the `invites`
routine matches each invite with a Meet or Zoom link to one project by its specs'
`invites`, accepts it once on the series, and wakes the project's call
chat once per event and start, from 12 minutes before it to its end. Google
Calendar is a stub `gws` keeping events in a JSON file. Live spend: none."""

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core import db, routines, tasks, workspace
from routines.invites import runner as invites
from tests import bridges

pytestmark = pytest.mark.spend(usd=0)

START = datetime(2026, 11, 12, 14, 0, tzinfo=UTC)
LINK = "https://meet.google.com/abc-defg-hij"
VALOR = {"email": "valor@yuda.me", "self": True, "responseStatus": "needsAction"}
SPEC = 'name = "{name}"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\nchats = [{chats}]\n{more}'

GWS = r"""#!{python}
import json, os, pathlib, sys
from datetime import datetime
t = datetime.fromisoformat
# Each account's calendar is its own file, by the gws folder it runs with.
who = os.environ.get("GOOGLE_WORKSPACE_CLI_CONFIG_DIR", "gws").rsplit("/", 1)[-1]
if pathlib.Path({tmp!r}, who + ".fails").exists():
    sys.exit("gws: invalid_grant")
store = pathlib.Path({tmp!r}, who + ".json")
events = json.loads(store.read_text()) if store.exists() else {{}}
method = sys.argv[3]
params = json.loads(sys.argv[sys.argv.index("--params") + 1])
body = json.loads(sys.argv[sys.argv.index("--json") + 1]) if "--json" in sys.argv else None
with pathlib.Path({log!r}).open("a") as f:
    f.write(json.dumps({{"method": method, "params": params, "body": body, "who": who}}) + "\n")
if method == "list":
    found = [e for e in events.values() if "recurrence" not in e
             and t(e["end"]["dateTime"]) > t(params["timeMin"]) and t(e["start"]["dateTime"]) < t(params["timeMax"])]
    print(json.dumps({{"items": sorted(found, key=lambda e: e["start"]["dateTime"])}}))
elif method == "get":
    print(json.dumps(events[params["eventId"]]))
elif method == "patch":
    for e in events.values():
        if e["id"] == params["eventId"] or e.get("recurringEventId") == params["eventId"]:
            e.update(body)
    print(json.dumps(events[params["eventId"]]))
store.write_text(json.dumps(events))
"""


class Calendar:
    """One account's calendar (`who`, its gws folder's name: `gws` for
    Valor's own), all sharing one stub `gws` and one log."""

    def __init__(self, tmp: Path, who: str = "gws"):
        self.store, self.log, self.gws = tmp / f"{who}.json", tmp / "gws.jsonl", tmp / "gws-stub"
        self.tmp, self.who = tmp, who
        self.gws.write_text(GWS.format(python=sys.executable, tmp=str(tmp), log=str(self.log)))
        self.gws.chmod(0o755)

    def other(self, email: str) -> Calendar:
        """Another account's calendar beside this one."""
        return Calendar(self.tmp, f"gws-{email}")

    def fails(self, failing: bool = True) -> None:
        """Its gws sign-in refused (an expired or missing token), or back."""
        flag = self.tmp / f"{self.who}.fails"
        flag.touch() if failing else flag.unlink(missing_ok=True)

    def put(self, event_id: str, *, organizer: str, attendees=(), start=START, minutes=30, me=VALOR, **more):
        events = json.loads(self.store.read_text()) if self.store.exists() else {}
        people = [{"email": a, "responseStatus": "accepted"} for a in attendees] + ([dict(me)] if me else [])
        events[event_id] = {
            "id": event_id, "iCalUID": f"{event_id}@google.com", "summary": f"Call {event_id}",
            "status": "confirmed", "hangoutLink": LINK,
            "organizer": {"email": organizer}, "attendees": people,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat()}, **more,
        }  # fmt: skip
        self.store.write_text(json.dumps(events))

    def mine(self, event_id: str) -> str:
        event = json.loads(self.store.read_text())[event_id]
        return next(a["responseStatus"] for a in event["attendees"] if a.get("self"))

    def patches(self) -> list[dict]:
        """This account's patches."""
        found = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return [c for c in found if c["method"] == "patch" and c["who"] == self.who]


@pytest.fixture
def setup(tmp_path):
    """Three projects on this Mac (`valor` with a board, `acme` naming its
    call chat, `globex` with two group chats) and one elsewhere."""
    cal = Calendar(tmp_path)
    with bridges.operator(tmp_path):
        p = tmp_path / "projects"
        (p / "valor.toml").write_text(
            SPEC.format(
                name="valor",
                chats='"slack:T0A/C0VALOR", "slack:T0A/U0TOM"',
                more='board = "slack:T0A/C0VALOR"\n',
            )
        )
        (p / "acme.toml").write_text(
            SPEC.format(
                name="acme",
                chats='"slack:T0A/U0DM", "slack:T0A/C0ACMEDEV", "slack:T0A/C0ACMECALL"',
                more='invites = ["@acme.com", "boss@gmail.com"]\ncall_chat = "slack:T0A/C0ACMECALL"\n',
            )
        )
        (p / "globex.toml").write_text(
            SPEC.format(
                name="globex",
                chats='"telegram:577", "telegram:-1001", "slack:T0A/C0GLOBEX"',
                more='invites = ["@globex.com", "@gmail.com"]\n',
            )
        )
        (p / "far.toml").write_text(
            SPEC.format(
                name="far", chats='"telegram:-1009"', more='invites = ["@far.com"]\nmachine = "elsewhere"\n'
            )
        )
        yield cal  # fmt: skip


def fire(dsn, cal, now: datetime) -> str:
    async def go():
        async with await db.connect(dsn) as conn:
            return await routines.run(conn, "invites", {"invites": invites.runner(gws=str(cal.gws))}, now=now)

    return asyncio.run(go())


async def _wakes(dsn) -> list[dict]:
    async with await db.connect(dsn) as conn:
        found = await (
            await conn.execute(
                "SELECT e.task_id, e.payload FROM events e WHERE e.type = 'child.reported' "
                "AND e.payload->>'about_key' LIKE 'invite:%%' ORDER BY e.id"
            )
        ).fetchall()
        out = []
        for task_id, payload in found:
            chat = (await tasks.brief(conn, task_id)).chat
            out.append({"chat": f"{chat['channel']}:{chat['chat_id']}", **payload})
        return out


def wakes(dsn) -> list[dict]:
    return asyncio.run(_wakes(dsn))


def test_the_spec_names_its_invites_and_call_chat():
    base = {"name": "a", "repo": "unused", "kind": "plain", "suite": "true"}
    chats = ["slack:T0A/U0DM", "telegram:-100", "slack:T0A/c0b"]
    spec = workspace.Spec.from_dict({**base, "chats": chats, "invites": ["Boss@Acme.com", "@acme.com"]})
    assert spec.invites == ("boss@acme.com", "@acme.com") and spec.call_chat == "telegram:-100"
    assert (
        workspace.Spec.from_dict({**base, "chats": chats, "board": "slack:T0A/c0b"}).call_chat
        == "slack:T0A/C0B"
    )
    named = workspace.Spec.from_dict(
        {**base, "chats": chats, "board": "slack:T0A/C0B", "call_chat": "telegram:-100"}
    )
    assert named.call_chat == "telegram:-100"
    assert workspace.Spec.from_dict({**base, "chats": ["slack:T0A/U0DM"]}).call_chat is None
    for bad in ({"invites": ["acme.com"]}, {"invites": ["a@"]}, {"call_chat": "slack:T0A/U0DM"},
                {"call_chat": "telegram:-999"}):  # fmt: skip
        with pytest.raises(workspace.Refused):
            workspace.Spec.from_dict({**base, "chats": chats, **bad})


def test_an_invite_is_matched_by_its_people_never_yudames_own(setup):
    specs = workspace.Spec.all()

    def project(organizer, *attendees):
        return invites.match({"organizer": {"email": organizer}, "attendees": [{"email": a} for a in attendees]},
                             specs)  # fmt: skip

    # Tom organizes from his own or a Yudame address: the attendees decide.
    assert project(bridges.OPERATOR_EMAIL, "jo@acme.com") == ("acme", None)
    assert project("ops@yuda.me", "jo@globex.com", "valor@yuda.me") == ("globex", None)
    # An address beats a domain another spec lists.
    assert project("boss@gmail.com") == ("acme", None)
    assert project("someone@gmail.com") == ("globex", None)
    # None, or two projects: Valor's own, saying why.
    name, why = project(bridges.OPERATOR_EMAIL, "ops@yuda.me")
    assert name == "valor" and "matched no project" in why
    name, why = project("jo@acme.com", "kim@globex.com")
    assert name == "valor" and "acme and globex" in why


def test_a_teammates_inhouse_address_decides_only_when_no_client_does(setup, tmp_path):
    """docs/plans/invite-team-addresses.md: Tom organizes with in-house
    teammates only; the spec naming one teammate's address gets the call."""
    p = tmp_path / "projects"
    more = f'invites = ["@initech.com", "pat@yuda.me", "valor@yuda.me", "{bridges.OPERATOR_EMAIL}"]\n'
    (p / "initech.toml").write_text(SPEC.format(name="initech", chats='"telegram:-1003"', more=more))
    specs = workspace.Spec.all()

    def project(organizer, *attendees):
        return invites.match({"organizer": {"email": organizer}, "attendees": [{"email": a} for a in attendees]},
                             specs)  # fmt: skip

    # Monday's case: Tom, two teammates and Valor, all in-house.
    assert project(bridges.OPERATOR_EMAIL, "pat@yuda.me", "sam@yuda.me", "valor@yuda.me") == ("initech", None)
    # A client on the invite wins over the teammate, by address or domain.
    assert project(bridges.OPERATOR_EMAIL, "pat@yuda.me", "jo@globex.com") == ("globex", None)
    assert project(bridges.OPERATOR_EMAIL, "pat@yuda.me", "boss@gmail.com") == ("acme", None)
    # A teammate no spec names, Valor and Tom match nothing, even when named.
    assert project(bridges.OPERATOR_EMAIL, "sam@yuda.me", "valor@yuda.me")[0] == "valor"
    # Two specs naming one teammate: Valor's own, saying both.
    (p / "hooli.toml").write_text(
        SPEC.format(name="hooli", chats='"telegram:-1004"', more='invites = ["pat@yuda.me"]\n')
    )
    name, why = invites.match({"organizer": {"email": "pat@yuda.me"}}, workspace.Spec.all())
    assert name == "valor" and "hooli and initech" in why


def test_an_invite_is_accepted_once_on_its_series_and_others_are_left(setup, fresh):
    cal = setup
    cal.put("one", organizer="jo@acme.com", start=START + timedelta(days=1))
    cal.put(
        "series", organizer="jo@acme.com", start=START + timedelta(days=2), recurrence=["RRULE:FREQ=WEEKLY"]
    )
    cal.put("series_1", organizer="jo@acme.com", start=START + timedelta(days=2), recurringEventId="series")
    cal.put("declined", organizer="jo@acme.com", me={**VALOR, "responseStatus": "declined"})
    cal.put("maybe", organizer="jo@acme.com", me={**VALOR, "responseStatus": "tentative"})
    cal.put("nolink", organizer="jo@acme.com", hangoutLink=None)
    cal.put("cancelled", organizer="jo@acme.com", status="cancelled")
    cal.put("notme", organizer="jo@acme.com", attendees=["kim@acme.com"], me=None)
    cal.put("far", organizer="jo@far.com")
    fire(fresh, cal, START - timedelta(days=1))
    assert cal.mine("one") == cal.mine("series") == cal.mine("series_1") == "accepted"
    assert {p["params"]["eventId"] for p in cal.patches()} == {"one", "series"}
    assert all(p["params"]["sendUpdates"] == "all" for p in cal.patches())
    assert (cal.mine("declined"), cal.mine("maybe")) == ("declined", "tentative")
    assert cal.mine("nolink") == cal.mine("cancelled") == cal.mine("far") == "needsAction"
    # A second run patches nothing, even when Google still says needsAction.
    cal.put("one", organizer="jo@acme.com", start=START + timedelta(days=1))
    fire(fresh, cal, START - timedelta(days=1) + timedelta(minutes=5))
    assert len(cal.patches()) == 2


def test_the_call_chat_is_woken_once_inside_the_window_and_again_after_a_move(setup, fresh):
    cal = setup
    cal.put("acme1", organizer="jo@acme.com")
    cal.put("globex1", organizer="kim@globex.com", start=START + timedelta(hours=2))
    cal.put(
        "tom1", organizer=bridges.OPERATOR_EMAIL, attendees=["ops@yuda.me"], start=START + timedelta(hours=4)
    )
    fire(fresh, cal, START - timedelta(minutes=13))
    assert wakes(fresh) == []
    fire(fresh, cal, START - timedelta(minutes=8))
    (w,) = wakes(fresh)
    assert w["chat"] == "slack:T0A/C0ACMECALL" and w["kind"] == "call"
    assert (
        LINK in w["text"] and "starts 2026-11-12T14:00:00+00:00" in w["text"] and "jo@acme.com" in w["text"]
    )
    # A later run inside the window: not again.
    fire(fresh, cal, START - timedelta(minutes=3))
    assert len(wakes(fresh)) == 1
    # Moved: a new start wakes again.
    cal.put("acme1", organizer="jo@acme.com", start=START + timedelta(minutes=30))
    fire(fresh, cal, START + timedelta(minutes=25))
    assert [x["chat"] for x in wakes(fresh)] == ["slack:T0A/C0ACMECALL"] * 2
    # A late run, after the start but before the end, still wakes; the
    # board's chat, else the first group chat; no match goes to valor's board.
    fire(fresh, cal, START + timedelta(hours=2, minutes=1))
    fire(fresh, cal, START + timedelta(hours=4, minutes=29))
    found = wakes(fresh)
    assert [x["chat"] for x in found[2:]] == ["telegram:-1001", "slack:T0A/C0VALOR"]
    assert "matched no project" in found[3]["text"]
    # After the end: nothing.
    cal.put("acme2", organizer="jo@acme.com", start=START + timedelta(hours=5))
    fire(fresh, cal, START + timedelta(hours=5, minutes=31))
    assert len(wakes(fresh)) == 4


def test_a_woken_chat_session_ended_between_runs_is_not_woken_again(setup, fresh):
    cal = setup
    cal.put("acme1", organizer="jo@acme.com")
    fire(fresh, cal, START - timedelta(minutes=10))
    assert len(wakes(fresh)) == 1

    async def end_it():
        async with await db.connect(fresh) as conn:
            sessions = await (
                await conn.execute(
                    "SELECT task_id FROM events WHERE type = 'child.reported' AND payload->>'about_key' LIKE 'invite:%%'"
                )
            ).fetchall()
            for (s,) in sessions:
                await tasks.stop(conn, s, reason="ended", by="tom", via="chat")

    asyncio.run(end_it())
    fire(fresh, cal, START - timedelta(minutes=5))
    fire(fresh, cal, START)
    assert len(wakes(fresh)) == 1


def test_the_routine_is_registered_with_the_kernel():
    from core.__main__ import _routine_runners

    r = routines.load("invites")
    assert r.runner in _routine_runners() and r.interval == 300 and r.ceiling == "act"
    assert invites.WAKE == timedelta(minutes=12)


# -- two of Valor's accounts (docs/plans/9f4967d9-google-per-project.md) ------------------

CLIENT = "valor@acme.com"  # the account acme gave Valor


def with_account(cal):
    """acme's spec names its own account: its calendar is listed beside own's."""
    spec = cal.tmp / "projects" / "acme.toml"
    spec.write_text(spec.read_text() + f'google = "{CLIENT}"\n')
    return cal.other(CLIENT)


def rows(dsn, kind: str) -> list[dict]:
    async def go():
        async with await db.connect(dsn) as conn:
            found = await (
                await conn.execute("SELECT payload FROM events WHERE type = %s ORDER BY id", (kind,))
            ).fetchall()
            return [r[0] for r in found]

    return asyncio.run(go())


def test_one_accounts_calendar_failing_leaves_the_others_invites_handled(setup, fresh):
    own = setup
    client = with_account(own)
    client.fails()
    own.put("acme1", organizer="jo@acme.com")
    fire(fresh, own, START - timedelta(minutes=8))
    assert own.mine("acme1") == "accepted" and len(wakes(fresh)) == 1
    (unlisted,) = rows(fresh, "calendar.unlisted")
    assert unlisted["account"] == CLIENT and "invalid_grant" in unlisted["why"]


def test_one_event_on_both_calendars_wakes_once_as_the_projects_account(setup, fresh):
    own = setup
    client = with_account(own)
    uid = {"iCalUID": "kickoff@google.com"}
    own.put("own-copy", organizer="jo@acme.com", **uid)  # own is listed first
    client.put("client-copy", organizer="jo@acme.com", me={**VALOR, "email": CLIENT}, **uid)
    fire(fresh, own, START - timedelta(minutes=8))
    (w,) = wakes(fresh)
    assert f"Join as: {CLIENT}" in w["text"]
    # Each copy is accepted through the account whose calendar holds it.
    assert own.mine("own-copy") == client.mine("client-copy") == "accepted"
    assert [p["params"]["eventId"] for p in own.patches()] == ["own-copy"]
    assert [p["params"]["eventId"] for p in client.patches()] == ["client-copy"]
    fire(fresh, own, START - timedelta(minutes=3))
    assert len(wakes(fresh)) == 1 and len(own.patches()) == len(client.patches()) == 1


def test_an_event_seen_on_one_calendar_then_both_wakes_once(setup, fresh):
    own = setup
    client = with_account(own)
    uid = {"iCalUID": "weekly@google.com"}
    own.put("own-copy", organizer="jo@acme.com", **uid)
    client.put("client-copy", organizer="jo@acme.com", me={**VALOR, "email": CLIENT}, **uid)
    client.fails()
    fire(fresh, own, START - timedelta(minutes=8))
    (w,) = wakes(fresh)
    assert "Join as: valor@yuda.me" in w["text"]  # the only copy seen was own's
    client.fails(False)
    fire(fresh, own, START - timedelta(minutes=3))
    assert len(wakes(fresh)) == 1


def test_valors_other_address_matches_no_project_but_its_domain_still_does(setup):
    own = setup
    with_account(own)
    specs = workspace.Spec.all()

    def project(organizer, *attendees):
        return invites.match({"organizer": {"email": organizer}, "attendees": [{"email": a} for a in attendees]},
                             specs)  # fmt: skip

    assert project(CLIENT, "ops@yuda.me")[0] == "valor"
    assert project(CLIENT, "jo@acme.com") == ("acme", None)


def test_copies_in_different_time_zones_are_one_event_joined_as_the_projects_account(setup, fresh):
    """Each calendar lists the start in its own zone: the same instant is one event."""
    from datetime import timezone

    own = setup
    client = with_account(own)
    uid = {"iCalUID": "zones@google.com"}
    own.put("own-copy", organizer="jo@acme.com", start=START.astimezone(timezone(timedelta(hours=7))), **uid)
    client.put("client-copy", organizer="jo@acme.com", me={**VALOR, "email": CLIENT},
               start=START.astimezone(timezone(timedelta(hours=-5))), **uid)  # fmt: skip
    fire(fresh, own, START - timedelta(minutes=8))
    (w,) = wakes(fresh)
    assert f"Join as: {CLIENT}" in w["text"]


def test_with_no_calendar_read_the_run_fails_as_before(setup, fresh):
    """An own-only Mac whose list fails fails the run, as before two accounts;
    so does a Mac where every account's list fails."""
    own = setup
    own.put("acme1", organizer="jo@acme.com")
    own.fails()
    with pytest.raises(invites.Failed, match="invalid_grant"):
        fire(fresh, own, START - timedelta(minutes=8))
    client = with_account(own)
    client.fails()
    with pytest.raises(invites.Failed):
        fire(fresh, own, START - timedelta(minutes=8))
    # Own alone failing, with the client's read: the run goes on.
    client.fails(False)
    fire(fresh, own, START - timedelta(minutes=8))
    assert wakes(fresh) == []


def test_a_meet_valor_made_with_no_one_else_in_it_is_no_invitation(setup, fresh):
    """Valor's own test Meets ('Valor chat probe', 'Valor live test', 2026-11-30: organizer
    valor@yuda.me, no attendees) were reported to the dev chat as invited calls to prep and join.
    One he organizes with someone in it still is one."""
    cal = setup
    alone = {"email": "valor@yuda.me", "self": True}
    cal.put("probe", organizer="valor@yuda.me", me=None)
    cal.put("mine", organizer="valor@yuda.me", attendees=["jo@acme.com"], me=None,
            start=START + timedelta(hours=1))  # fmt: skip
    events = json.loads(cal.store.read_text())
    for e in events.values():
        e["organizer"] = alone
    cal.store.write_text(json.dumps(events))
    fire(fresh, cal, START - timedelta(minutes=8))
    fire(fresh, cal, START + timedelta(minutes=52))
    assert [w["chat"] for w in wakes(fresh)] == ["slack:T0A/C0ACMECALL"]
    assert all("Call probe" not in w["text"] for w in wakes(fresh))


ZOOM = "https://us05web.zoom.us/j/81234567890?pwd=AbCdEf123.1"


def test_a_zoom_link_written_into_an_invite_is_the_call_over_googles_own_meet(setup, fresh):
    # Google adds a Meet to every event made in its calendar; a Zoom link written into one
    # is where the people are, and the woken chat must get it (an invite with both, 2026-12-29).
    cal = setup
    cal.put("acme1", organizer="jo@acme.com", description=f"Join Zoom Meeting\n{ZOOM}\nMeeting ID: 812 3456 7890")
    fire(fresh, cal, START - timedelta(minutes=8))
    (w,) = wakes(fresh)
    assert ZOOM in w["text"] and LINK not in w["text"]


def test_the_link_is_zoom_from_the_location_and_meet_when_no_zoom_is_written():
    meet = {"hangoutLink": LINK, "description": "Agenda: the launch"}
    assert invites._link(meet) == LINK
    assert invites._link({**meet, "location": ZOOM}) == ZOOM
    assert invites._link({"description": f"see {ZOOM} or dial in"}) == ZOOM
    assert invites._link({"description": "no call"}) is None


# -- who may invite (guard invite.listed_organizer; docs/plans/d88aebc6-listed-inviters-and-threads.md) ----


def test_an_invite_is_handled_only_when_its_organizer_is_listed_for_its_project(setup, tmp_path):
    """A stranger's invite naming a client was accepted and woken with that client's context (the
    security review, 2026-12-31): the organizer must be Tom, own's domain, one of Valor's accounts,
    or named by the matched project's `invites` or `email:` entries (Tom, 2027-01-01)."""
    p = tmp_path / "projects"
    more = 'invites = ["@initech.com", "pat@yuda.me"]\n'
    (p / "initech.toml").write_text(
        SPEC.format(name="initech", chats='"telegram:-1003", "email:lead@partner.example"', more=more)
    )
    specs = workspace.Spec.all()

    def handled(organizer, *attendees, **org):
        event = {"organizer": {"email": organizer, **org}, "attendees": [{"email": a} for a in attendees]}
        name, _ = invites.match(event, specs)
        return name, invites.organizer_listed(event, next(s for s in specs if s.name == name), specs)

    assert handled("x@stranger.example", "jo@acme.com") == ("acme", False)  # the finding
    assert handled(bridges.OPERATOR_EMAIL, "jo@acme.com") == ("acme", True)
    assert handled("kim@acme.com", "jo@acme.com") == ("acme", True)  # the client's domain
    assert handled("boss@gmail.com") == ("acme", True)  # an address the spec names
    assert handled("pat@yuda.me", "sam@yuda.me") == ("initech", True)  # a teammate named
    assert handled("sam@yuda.me", "jo@acme.com") == ("acme", True)  # any teammate at own's domain
    assert handled("lead@partner.example", "pat@yuda.me") == ("initech", True)  # by an `email:` entry
    assert handled("kim@globex.com", "jo@acme.com") == ("valor", False)  # listed elsewhere, two matched
    assert handled("x@stranger.example", "lee@initech.com") == ("initech", False)
    assert handled("lead@partner.example", "jo@acme.com") == ("acme", False)  # listed for another project
    assert handled("valor@yuda.me", "jo@acme.com", self=True) == ("acme", True)  # Valor's own event
    assert handled("x@stranger.example") == ("valor", False)
    # An event on a shared calendar has the calendar as its organizer: the person who made it counts.
    shared = "c_0123abcd@group.calendar.google.com"
    event = {"organizer": {"email": shared, "displayName": "Acme"}, "creator": {"email": bridges.OPERATOR_EMAIL},
             "attendees": [{"email": "jo@acme.com"}]}  # fmt: skip
    acme = next(s for s in specs if s.name == "acme")
    assert invites.organizer_listed(event, acme, specs)
    assert invites.inviter(event, specs)["email"] == bridges.OPERATOR_EMAIL
    assert not invites.organizer_listed({**event, "creator": {"email": "x@stranger.example"}}, acme, specs)
    assert not invites.organizer_listed({**event, "creator": None}, acme, specs)


def test_a_strangers_invite_is_neither_accepted_nor_woken_only_counted(setup, fresh):
    cal = setup
    cal.put("stranger", organizer="x@stranger.example", attendees=["jo@acme.com"])
    cal.put("tom", organizer=bridges.OPERATOR_EMAIL, attendees=["jo@acme.com"], start=START + timedelta(hours=1))

    async def go(now):
        async with await db.connect(fresh) as conn:
            await routines.run(conn, "invites", {"invites": invites.runner(gws=str(cal.gws))}, now=now)
            return (await (await conn.execute(
                "SELECT payload FROM events WHERE type = 'routine.ran' ORDER BY id DESC LIMIT 1"
            )).fetchone())  # fmt: skip

    (ran,) = asyncio.run(go(START - timedelta(minutes=8)))
    assert cal.mine("stranger") == "needsAction" and wakes(fresh) == []
    assert cal.mine("tom") == "accepted"
    assert ran["summary"] == "1 invites accepted, 0 call chats woken, 1 left: their organizer is on no list of their project"
    fire(fresh, cal, START + timedelta(minutes=52))
    assert [w["chat"] for w in wakes(fresh)] == ["slack:T0A/C0ACMECALL"] and "Call tom" in wakes(fresh)[0]["text"]


def test_the_wake_records_the_calls_code_and_who_invited_valor(setup, fresh):
    """The call waits for its inviter (guard invite.inviter_present): the wake names them, by their
    calendar name else their address's words, with the code the call will join by; a call Valor or a
    project's own account organized has none."""
    cal = setup
    cal.put("named", organizer="jo@acme.com", description=f"Join Zoom Meeting\n{ZOOM}")
    events = json.loads(cal.store.read_text())
    events["named"]["organizer"]["displayName"] = "Jo Park"
    cal.store.write_text(json.dumps(events))
    cal.put("unnamed", organizer="ana.reyes@acme.com", start=START + timedelta(hours=1))
    cal.put("own", organizer="valor@yuda.me", attendees=["jo@acme.com"], me=None, start=START + timedelta(hours=2))
    events = json.loads(cal.store.read_text())
    events["own"]["organizer"]["self"] = True
    cal.store.write_text(json.dumps(events))
    for at in (START - timedelta(minutes=8), START + timedelta(minutes=52), START + timedelta(hours=1, minutes=52)):
        fire(fresh, cal, at)
    woke = rows(fresh, "calendar.woke")
    assert [(w["code"], w["inviter"]) for w in woke] == [
        ("81234567890", {"email": "jo@acme.com", "name": "Jo Park"}),
        ("abc-defg-hij", {"email": "ana.reyes@acme.com", "name": "Ana Reyes"}),
        ("abc-defg-hij", None),
    ]
    assert "Invited by Jo Park (jo@acme.com)" in wakes(fresh)[0]["text"]
    assert "Invited by" not in wakes(fresh)[2]["text"]
