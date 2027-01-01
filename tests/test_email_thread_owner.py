"""An email thread belongs to the Mac and the session that sent its root,
whoever replies in it (the incident of 2026-11-21: a project's session on
one Mac emailed a client, Tom replied to all, and the default Mac bound his
reply to a new `valor` session the project never heard)."""

import asyncio
import email.message
import pathlib
import re
import uuid
from datetime import date
from types import SimpleNamespace

import pytest

from bridges.email import imap
from core import db, intake, ledger, machine, mail, tasks
from core.settings import settings
from tests import bridges

run = asyncio.run
DELTA, ALPHA = "Valor the Delta", "Valor the Alpha"
CLIENT_ROOM = "slack:T0ABC/C0CLIENT"
OUTSIDE = f"<CAK+{uuid.uuid4().hex}@mail.gmail.com>"  # a root no Mac of ours sent


@pytest.fixture
def macs(tmp_path):
    """valor on the Delta (Tom's address is owned there only, and its spec
    lists it, as the real one does), and a client project on the Alpha that
    lists its domain and a Slack room."""
    with (
        bridges.operator(tmp_path, email_address="valor@yuda.test"),
        bridges.configure(default_machine=DELTA),
    ):
        projects = pathlib.Path(settings.projects_dir)
        (projects / "valor.toml").write_text(
            bridges.VALOR_SPEC + f'machine = "{DELTA}"\nchats = ["email:{bridges.OPERATOR_EMAIL}"]\n'
        )
        (projects / "client.toml").write_text(
            'name = "client"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\n'
            f'machine = "{ALPHA}"\nchats = ["email:@client.test", "{CLIENT_ROOM}"]\n'
        )
        yield


def on(mac):
    """This process as `mac`'s kernel and bridges; Tom's address is the Delta's."""
    return bridges.configure(machine=mac, operator_email=(bridges.OPERATOR_EMAIL,) if mac == DELTA else ())


async def session_of(conn, project, chat, **kw) -> str:
    channel, _, chat_id = chat.partition(":")
    brief = tasks.Brief(instruction="test", project={"name": project}, max_effect_class="act",
                        chat={"channel": channel, "chat_id": chat_id}, **kw)  # fmt: skip
    return await tasks.start(conn, brief)


async def sends(conn, task, to=(), cc=()) -> str:
    """The task's email to `to` and `cc`, sent from this Mac: the thread's root."""
    root = mail.message_id(ledger.new_id(), settings.email_address)
    entries = [{"channel": "email", "chat_id": root, "message_id": root}]
    effect = ledger.new_id()
    await ledger.append(conn, task, "effect.held", {"effect_id": effect, "idempotency_key": "k",
                        "action_type": "email.send", "target": ",".join(to),
                        "payload": {"to": list(to), "cc": list(cc), "subject": "x", "body": "y"}})  # fmt: skip
    await ledger.append(conn, task, "effect.outcome", {"effect_id": effect, "idempotency_key": "k",
                        "kind": "done", "result": {"sent": entries}, "error": None})  # fmt: skip
    return root


async def replied(conn, root, *, sender=bridges.OPERATOR_EMAIL, name="Tom") -> dict:
    """A reply to all in `root`'s thread, received and bound: its binding."""
    mid = f"<{uuid.uuid4().hex}@mail.test>"
    got = await intake.receive(conn, intake.Inbound(
        channel="email", chat_id=root, chat_kind="email", message_id=mid, sender_id=sender,
        sender_name=name, sent_at="2026-11-21T13:32:00+00:00", text="Re: the build\n\nunder 13 too",
        reply_to=root, thread=[{"id": root}],
    ))  # fmt: skip
    await intake.bind(conn)
    found = await (
        await conn.execute(
            "SELECT payload FROM events WHERE type = 'message.bound' AND payload->>'received_id' = %s",
            (got.received_id,),
        )
    ).fetchone()
    return found[0]


async def email_sessions(conn, *roots) -> list[str]:
    """The email sessions of the threads `roots`."""
    rows = await (
        await conn.execute(
            "SELECT id FROM documents WHERE kind = 'task' AND body->'chat'->>'channel' = 'email' "
            "AND body->'chat'->>'chat_id' = ANY(%s)",
            (list(roots),),
        )
    ).fetchall()
    return [r[0] for r in rows]


def test_a_message_id_names_the_mac_that_sent_it():
    with bridges.configure(machine=ALPHA):
        alpha = mail.message_id("k", "valor@yuda.test")
        assert (
            mail.message_id("k", "valor@yuda.test") == alpha and mail.machine_of(alpha) == mail.machine_tag()
        )
    with bridges.configure(machine=DELTA):
        delta = mail.message_id("k", "valor@yuda.test")
    assert delta != alpha and mail.machine_of(delta) == mail.machine_tag(DELTA) != mail.machine_tag(ALPHA)
    assert ALPHA not in alpha and "Alpha" not in alpha
    # Ours from before the tag, and anyone else's, name no Mac.
    assert mail.machine_of("<valor.b66c3275946ba9130bfdba210f089c93@yuda.test>") is None
    assert mail.machine_of("<CAKMa3GW+x@mail.gmail.com>") is None


def test_a_listed_senders_reply_is_received_on_the_mac_that_started_the_thread(macs):
    """A tagged thread is its Mac's for any listed sender, one another Mac's
    spec lists included (Tom on the Alpha, the incident of 2026-11-21); an
    unlisted sender's is received on no Mac (Tom, 2026-12-04, message
    1796397849.410209: "Never read email from non-whitelist senders")."""
    with on(ALPHA):
        clients = mail.message_id("a", settings.email_address)
    with on(DELTA):
        valors = mail.message_id("b", settings.email_address)
    other = "<CAK+someone@mail.gmail.com>"
    took = {}
    for mac in (DELTA, ALPHA):
        with on(mac):
            took[mac] = {
                (who, root): intake.takes_email(who, root)
                for who in (bridges.OPERATOR_EMAIL, "pat@client.test", "x@nowhere.test", "valor@yuda.test")
                for root in (clients, valors, other)
            }
    for who in (bridges.OPERATOR_EMAIL, "pat@client.test"):
        # The incident: Tom (owned on the Delta only) in the client's thread.
        assert took[ALPHA][(who, clients)] and not took[DELTA][(who, clients)]
        assert took[DELTA][(who, valors)] and not took[ALPHA][(who, valors)]
    # An unlisted sender, in any thread on any Mac: never.
    assert not any(took[m][("x@nowhere.test", root)] for m in took for root in (clients, valors, other))
    # A thread nobody here started: the sender's owner, as before.
    assert took[DELTA][(bridges.OPERATOR_EMAIL, other)] and not took[ALPHA][(bridges.OPERATOR_EMAIL, other)]
    assert took[ALPHA][("pat@client.test", other)] and not took[DELTA][("pat@client.test", other)]
    # Valor's own mail, never.
    assert not any(v for m in took for (who, _), v in took[m].items() if who == "valor@yuda.test")


def test_toms_reply_in_a_project_rooms_thread_steers_the_room_session_on_its_mac(dsn, macs):
    """The incident: the client room's session on the Alpha sent the root;
    Tom's reply, and the client's own, steer that session, with no email
    session of their own; once it has ended, one email session of the
    client's takes the thread."""

    async def go():
        with on(ALPHA):
            async with await db.connect(dsn) as conn:
                room = await session_of(conn, "client", CLIENT_ROOM)
                root = await sends(conn, room)
                toms = await replied(conn, root)
                clients = await replied(conn, root, sender="pat@client.test", name="Pat")
                none_yet = await email_sessions(conn, root)
                steered = [
                    r["payload"] for r in await ledger.read(conn, room) if r["type"] == "message.steered"
                ]
                await tasks.stop(conn, room, reason="test")
                after = [await replied(conn, root), await replied(conn, root, sender="pat@client.test")]
                b = await tasks.brief(conn, after[0]["task_id"])
        return room, root, toms, clients, none_yet, steered, after, b

    room, root, toms, clients, none_yet, steered, after, b = run(go())
    assert (toms["as"], toms["task_id"]) == ("steer", room) and (clients["as"], clients["task_id"]) == (
        "steer",
        room,
    )
    assert none_yet == []
    assert [s["provenance"]["by"] for s in steered] == [f"Tom (email:{bridges.OPERATOR_EMAIL})", "Pat"]
    assert {s["thread_tag"] for s in steered} == {f"an email in the thread {root}"}
    assert [a["as"] for a in after] == ["steer", "steer"] and after[0]["task_id"] == after[1][
        "task_id"
    ] != room
    assert b.chat == {"channel": "email", "chat_id": root} and b.project == {"name": "client"}


def test_a_build_tasks_thread_gets_its_projects_email_session_and_a_stray_root_nothing(dsn, macs):
    """A task that is no chat session sent the root: the reply opens the
    thread's own session under the task's project, with the task under it
    (`replying_to`). A root tagged with this Mac that no task here sent,
    from a sender no spec here lists, is bound to nothing."""

    async def go():
        with on(ALPHA):
            async with await db.connect(dsn) as conn:
                build = await tasks.start(conn, tasks.Brief(instruction="build", project={"name": "client"}))
                got = await replied(conn, await sends(conn, build), sender="pat@client.test")
                b = await tasks.brief(conn, got["task_id"])
                steered = [r["payload"] for r in await ledger.read(conn, got["task_id"])
                           if r["type"] == "message.steered"]  # fmt: skip
                stray = await replied(conn, mail.message_id(ledger.new_id(), settings.email_address),
                                      sender="x@nowhere.test")  # fmt: skip
        return build, got, b, steered, stray

    build, got, b, steered, stray = run(go())
    assert got["as"] == "steer" and got["task_id"] != build
    assert b.chat["channel"] == "email" and b.project == {"name": "client"}
    assert steered[0]["replying_to"]["task_id"] == build
    assert stray["as"] == "none" and stray.get("task_id") is None


def test_a_thread_valor_started_and_one_nobody_here_started(dsn, macs):
    """valor's own session on the Delta hears Tom's reply to its email;
    a thread rooted in no send here keeps the sender's rule: Tom's goes to
    a new `valor` email session."""

    async def go():
        with on(DELTA):
            async with await db.connect(dsn) as conn:
                own = await session_of(conn, "valor", "telegram:-1009000000777")
                ours = await replied(conn, await sends(conn, own))
                theirs = await replied(conn, OUTSIDE)
                b = await tasks.brief(conn, theirs["task_id"])
                state = machine.fold(await ledger.read(conn, own)).state
                for t in (own, theirs["task_id"]):
                    await tasks.stop(conn, t, reason="test")  # no open session left for other tests
        return own, ours, theirs, b, state

    own, ours, theirs, b, state = run(go())
    assert (ours["as"], ours["task_id"]) == ("steer", own) and state not in tasks.TERMINAL
    assert theirs["as"] == "steer" and theirs["task_id"] != own
    assert b.chat == {"channel": "email", "chat_id": OUTSIDE} and b.project == {"name": "valor"}


def test_only_those_on_a_thread_steer_it_never_a_sender_another_project_lists(dsn, macs):
    """Guard `email.thread_listed` (Tom, 2027-01-01; the security review of
    2026-12-31): a sender listed for another project, writing in the client
    room's thread, steers neither the room's session nor, once it has ended,
    the thread's own; the client's people and Tom still do. The client has no
    Google account of its own, so no mailbox narrows who is listed."""
    other = pathlib.Path(settings.projects_dir) / "other.toml"
    other.write_text('name = "other"\nrepo = "unused"\nkind = "plain"\nsuite = "true"\n'
                     f'machine = "{ALPHA}"\nchats = ["email:@other.test"]\n')  # fmt: skip

    async def go():
        with on(ALPHA):
            async with await db.connect(dsn) as conn:
                room = await session_of(conn, "client", CLIENT_ROOM)
                root = await sends(conn, room, to=["pat@client.test"])
                stranger = await replied(conn, root, sender="kim@other.test", name="Kim")
                pat = await replied(conn, root, sender="pat@client.test", name="Pat")
                tom = await replied(conn, root)
                steered = [r["payload"]["sender_id"] for r in await ledger.read(conn, room)
                           if r["type"] == "message.steered"]  # fmt: skip
                none_yet = await email_sessions(conn, root)
                await tasks.stop(conn, room, reason="test")
                later = await replied(conn, root, sender="kim@other.test", name="Kim")
                then = await replied(conn, root, sender="ann@client.test", name="Ann")
                thread = [r["payload"]["sender_id"] for r in await ledger.read(conn, then["task_id"])
                          if r["type"] == "message.steered"]  # fmt: skip
                await tasks.stop(conn, then["task_id"], reason="test")
        return stranger, pat, tom, steered, none_yet, later, then, thread

    stranger, pat, tom, steered, none_yet, later, then, thread = run(go())
    assert stranger["as"] == "none" and stranger.get("task_id") is None
    assert (pat["as"], tom["as"]) == ("steer", "steer")
    assert steered == ["pat@client.test", bridges.OPERATOR_EMAIL] and none_yet == []
    assert later["as"] == "none" and later.get("task_id") is None
    assert then["as"] == "steer" and thread == ["ann@client.test"]


def test_a_thread_from_toms_own_chat_takes_those_valor_wrote_to_and_tom(dsn, macs):
    """A thread valor's own session sent: the client Valor wrote to steers
    it; their colleague, listed for the client but not on the thread, does
    not."""

    async def go():
        with on(DELTA):
            async with await db.connect(dsn) as conn:
                own = await session_of(conn, "valor", "telegram:-1009000000778")
                root = await sends(conn, own, to=["ann@client.test"], cc=["Lee@Client.test"])
                ann = await replied(conn, root, sender="ann@client.test", name="Ann")
                lee = await replied(conn, root, sender="lee@client.test", name="Lee")
                kim = await replied(conn, root, sender="kim@client.test", name="Kim")
                tom = await replied(conn, root)
                steered = [r["payload"]["sender_id"] for r in await ledger.read(conn, own)
                           if r["type"] == "message.steered"]  # fmt: skip
                await tasks.stop(conn, own, reason="test")
        return ann, lee, kim, tom, steered

    ann, lee, kim, tom, steered = run(go())
    assert [x["as"] for x in (ann, lee, kim, tom)] == ["steer", "steer", "none", "steer"]
    assert steered == ["ann@client.test", "lee@client.test", bridges.OPERATOR_EMAIL]


class Box:
    """An IMAP connection to an INBOX of unseen mail, as `poll` reads it:
    `SEARCH` matches `FROM` as a substring, as RFC 3501 says, and every
    command is kept in `commands`."""

    def __init__(self, mails: dict[bytes, email.message.EmailMessage]):
        self.mails, self.seen, self.commands, self.untagged_responses = mails, [], [], {}

    def select(self, mailbox):
        return "OK", [str(len(self.mails)).encode()]

    def response(self, code):
        return code, [b"7"]

    def uid(self, command, *args):
        self.commands.append((command, *args))
        if command == "SEARCH":
            terms = re.findall(r'FROM "([^"]*)"', args[0])
            found = [u for u, m in self.mails.items() if any(t in m["From"].lower() for t in terms)]
            return "OK", [b" ".join(sorted(found, key=int))]
        if command == "STORE":
            self.seen.append(args[0])
            return "OK", [None]
        uids = args[0].split(b",")
        part = b"HEADER" if "HEADER.FIELDS" in args[1] else b""
        return "OK", [
            (b"%s (UID %s BODY[%s] {1}" % (u, u, part), bytes(self.mails[u])) for u in uids if u in self.mails
        ]

    def opened(self) -> list[bytes]:
        """Each UID whose headers or body were fetched."""
        return [u for c, *a in self.commands if c == "FETCH" for u in a[0].split(b",")]


def made(sender: str, root: str | None = None) -> email.message.EmailMessage:
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "valor@yuda.test", "Re: x" if root else "x"
    m["Message-ID"] = f"<{uuid.uuid4().hex}@mail.test>"
    if root:
        m["References"], m["In-Reply-To"] = root, root
    m.set_content("under 13 too")
    return m


async def polled(dsn, box: Box, mac: str, tmp_path, address="valor@yuda.me") -> tuple[int, list[str]]:
    """`poll` over `box` as `mac`'s bridge: how many it received, and the
    senders of every email recorded."""
    with on(mac), bridges.configure(inbound_dir=str(tmp_path / "in")):
        async with await db.connect(dsn) as conn:
            n = await imap.poll(SimpleNamespace(since=date(2026, 11, 1), address=address), box, conn)
            ids = [str(m["Message-ID"]) for m in box.mails.values()]
            rows = await (
                await conn.execute(
                    "SELECT payload->>'sender_id' FROM events WHERE type = 'message.received' "
                    "AND payload->>'message_id' = ANY(%s) ORDER BY id",
                    (ids,),
                )
            ).fetchall()
    return n, [r[0] for r in rows]


def test_poll_receives_its_threads_on_a_mac_that_owns_no_address(dsn, macs, tmp_path):
    """A Mac that owns no address of Tom's still receives his reply to its
    own thread (the valor spec lists him); another Mac's thread is left
    unseen for it."""
    with on(ALPHA):
        ours = mail.message_id("a", settings.email_address)
        assert bridges.OPERATOR_EMAIL not in intake.owned("email")
    with on(DELTA):
        theirs = mail.message_id("b", settings.email_address)
    tom = f"Tom <{bridges.OPERATOR_EMAIL}>"
    box = Box({b"1": made(tom, ours), b"2": made(tom, theirs)})
    n, senders = run(polled(dsn, box, ALPHA, tmp_path))
    assert n == 1 and senders == [bridges.OPERATOR_EMAIL] and box.seen == [b"1"]


def test_an_unlisted_senders_mail_is_never_opened_or_recorded(dsn, macs, tmp_path):
    """The server is asked only for listed senders' mail, so a stranger's is
    never fetched, not even its headers, nor marked seen, saved or recorded,
    even in a thread this Mac started (Tom, 2026-12-04, message
    1796397849.410209). `FROM` is a substring match, so a sender the search
    returns is still read against the list before its body is fetched."""
    with on(ALPHA):
        ours = mail.message_id("a", settings.email_address)
    box = Box({
        b"1": made("Kim <kim@client.test>"),
        b"2": made("Stranger <x@nowhere.test>", ours),
        b"3": made("Look-alike <kim@client.test.evil.test>"),
        b"4": made("Ann <ann@client.test>", ours),
    })  # fmt: skip
    box.mails[b"2"].add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="invoice.pdf")
    n, senders = run(polled(dsn, box, ALPHA, tmp_path))
    search = [c for c in box.commands if c[0] == "SEARCH"]
    assert search == [
        ("SEARCH", f'UNSEEN SINCE 1-Nov-2026 OR FROM "{bridges.OPERATOR_EMAIL}" FROM "@client.test"')
    ]
    assert n == 2 and sorted(senders) == ["ann@client.test", "kim@client.test"]
    assert b"2" not in box.opened() and b"2" not in box.seen
    # The look-alike: its headers read, its body never fetched or recorded.
    assert box.opened().count(b"3") == 1 and b"3" not in box.seen
    assert sorted(box.seen) == [b"1", b"4"]
    assert not [p for p in (tmp_path / "in").rglob("*") if p.is_file()]  # its attachment never saved


def test_the_search_names_each_listed_sender_once_and_none_searches_nothing():
    box = Box({})
    assert imap.search(box, date(2026, 11, 1), ["a@x.test"]) == []
    assert imap.search(box, date(2026, 11, 1), ["a@x.test", "@y.test", "b@z.test"]) == []
    assert imap.search(box, date(2026, 11, 1), []) == []
    assert box.commands == [
        ("SEARCH", 'UNSEEN SINCE 1-Nov-2026 FROM "a@x.test"'),
        ("SEARCH", 'UNSEEN SINCE 1-Nov-2026 OR FROM "a@x.test" OR FROM "@y.test" FROM "b@z.test"'),
    ]


# -- copied on an email (Tom, 2026-12-03; skills/sdlc/converse.md) ----------

MARK = "you are in Cc, not To"


def mail_to(to=(), cc=(), mailbox=None, channel="email") -> dict:
    headers = {"to": list(to), "cc": list(cc), **({"mailbox": mailbox} if mailbox else {})}
    return {"channel": channel, "message_id": "<m@x>", "text": "hi", "headers": headers}


def test_an_email_is_copied_when_its_mailbox_is_in_cc_and_not_to(macs):
    own = settings.email_address
    assert intake.copied(mail_to(to=["a@client.test"], cc=[own]))
    assert intake.copied(mail_to(to=["a@client.test"], cc=[own.upper()]))
    assert not intake.copied(mail_to(to=[own], cc=["a@client.test"]))
    assert not intake.copied(mail_to(to=[own], cc=[own]))
    assert not intake.copied(mail_to(to=["a@client.test"], cc=["b@client.test"]))  # Bcc
    box = "help@client.test"
    assert intake.copied(mail_to(to=["a@client.test"], cc=[box], mailbox=box))
    assert not intake.copied(mail_to(to=[box], cc=[own], mailbox=box))
    assert not intake.copied(mail_to(to=["a@client.test"], cc=[own], channel="slack"))
    assert MARK in intake.chat_line(mail_to(to=["a@client.test"], cc=[own]))
    assert MARK not in intake.chat_line(mail_to(to=[own]))
    assert MARK not in intake.chat_line({"channel": "email", "message_id": "<m@x>", "text": "hi"})


def test_an_open_email_session_reads_which_emails_it_was_only_copied_on(dsn, macs):
    """The row a session reads carries no headers, so the copied fact rides
    on it; a history line is marked from its own headers."""
    root = f"<CAK+{uuid.uuid4().hex}@mail.gmail.com>"
    own = settings.email_address

    async def email(conn, to, cc, mid=None):
        mid = mid or f"<{uuid.uuid4().hex}@mail.test>"
        got = await intake.receive(conn, intake.Inbound(
            channel="email", chat_id=root, chat_kind="email", message_id=mid, sender_id=bridges.OPERATOR_EMAIL,
            sender_name="Tom", sent_at="2026-12-01T13:00:00+00:00", text="Re: reports\n\nhere",
            reply_to=root, thread=[{"id": root}], headers={"to": to, "cc": cc},
        ))  # fmt: skip
        await intake.bind(conn)
        return got.received_id

    async def go():
        with on(DELTA):
            async with await db.connect(dsn) as conn:
                first = await email(conn, ["a@client.test"], [own], mid=root)
                await email(conn, [own], ["a@client.test"])
                task = (await email_sessions(conn, root))[0]
                rows = [r["payload"] for r in await ledger.read(conn, task) if r["type"] == "message.steered"]
                spec = intake.workspace.Spec.load("valor")
                history = await intake._chat_start(conn, "email", root, spec, False, None)
                await tasks.stop(conn, task, reason="test")
        return first, rows, history

    first, rows, history = run(go())
    assert [r.get("copied") for r in rows] == [True, None]
    assert rows[0]["received_id"] == first
    assert MARK in intake.chat_line(rows[0]) and MARK not in intake.chat_line(rows[1])
    assert history.count(MARK) == 1


def test_converse_carries_toms_rule_on_copied_email():
    text = " ".join((pathlib.Path(__file__).parents[1] / "skills/sdlc/converse.md").read_text().split())
    rule = text[text.index("**Copied on an email** (Tom, 2026-12-03") :][:900]
    for words in ("you generally do not reply", "obvious critical correction",
                  "context a decision maker is missing and needs", "nice-to-have information is no reason",
                  "no acknowledgement", "a later email has you in To", MARK):  # fmt: skip
        assert words in rule
