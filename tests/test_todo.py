"""The "At Valor's Macs" Sheet (`core/todo.py`): on its Macs tab, rows the
watch adds and closes, rows a session adds, and the open list in the
restart event; on its laptop tab, every Mac's waits on Tom. Google is a
stand-in holding each tab's cells and the event's description. Live
spend: none."""

import asyncio
import json
from datetime import date

from core import restart, todo

TODAY, LATER = date(2026, 12, 14), date(2026, 12, 18)
CHROME = "Google Chrome is not open: at the Mac, open Google Chrome"
LOGIN = "nobody is logged in: at the Mac, log in"
SETUP = "Restarts one Mac at a time with Tom in the room.\n\nONE-TIME SETUP: ..."


class Google:
    """The Sheet (header and rows) and the event's description; each write."""

    def __init__(self, rows=(), description=SETUP, laptop=None):
        self.tabs = {todo.MACS: [todo.HEADER, *map(list, rows)], todo.LAPTOP: laptop or []}
        self.description = description
        self.writes: list[str] = []

    @property
    def values(self):
        return self.tabs[todo.MACS]

    @values.setter
    def values(self, v):
        self.tabs[todo.MACS] = v

    async def __call__(self, resource, method, params, body):
        if resource == todo.VALUES:
            assert params["spreadsheetId"] == todo.SHEET
            tab, _, cells = params["range"].partition("!")
            tab = tab.strip("'")
            if method == "get":
                assert cells == "A1:Z"
                # Google leaves trailing blank rows out.
                got = list(self.tabs[tab])
                while got and not any(got[-1]):
                    got.pop()
                return {"values": got} if got else {}
            assert method == "update" and params["valueInputOption"] == "RAW" and cells == "A1"
            # An update from A1 writes its rows over the old; rows below them stay.
            self.tabs[tab] = body["values"] + self.tabs[tab][len(body["values"]) :]
        else:
            assert resource == todo.EVENTS and params["eventId"] == restart.EVENT
            if method == "get":
                return {"description": self.description}
            assert method == "patch" and params["sendUpdates"] == "none"
            self.description = body["description"]
        self.writes.append(f"{resource[0]} {method}")
        return {}

    @property
    def rows(self):
        return [r for r in self.values[1:] if any(r)]


def run(coro):
    return asyncio.run(coro)


def test_a_new_need_is_a_to_do_row_with_its_step_and_why_and_unchanged_needs_write_nothing():
    g = Google()
    run(todo.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    assert g.rows == [
        ["Valor the Alpha", "open Google Chrome", "", "Google Chrome is not open", "to do", "2026-12-14", "",
         "", f"Valor the Alpha:{CHROME}"],
    ]  # fmt: skip
    assert g.writes == ["sheets update", "calendar patch"]
    run(todo.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert g.writes == ["sheets update", "calendar patch"]


def test_a_cleared_need_is_marked_done_and_kept_and_a_changed_one_closes_the_old_row():
    g = Google()
    run(todo.reconcile({"Valor the Alpha": [CHROME, LOGIN]}, TODAY, g))
    run(todo.reconcile({"Valor the Alpha": [LOGIN.replace("log in", "log in as valorengels")]}, LATER, g))
    assert [(r[1], r[4], r[6]) for r in g.rows] == [
        ("open Google Chrome", "done", "2026-12-18"),
        ("log in", "done", "2026-12-18"),
        ("log in as valorengels", "to do", ""),
    ]


def test_a_mac_not_passed_and_rows_a_session_or_tom_added_are_never_closed():
    tom = ["Valor the Bravo", "plug in the display", "", "", "to do", "2026-12-13", "", "", ""]
    hand = [
        "Valor the Alpha",
        "approve the prompt",
        "",
        "why",
        "to do",
        "2026-12-13",
        "",
        "https://x/p1",
        "hand:1",
    ]
    g = Google([tom, hand])
    run(todo.reconcile({"Valor the Bravo": [CHROME]}, TODAY, g))
    run(todo.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.rows[0] == tom and g.rows[1] == hand
    assert g.rows[2][0] == "Valor the Bravo" and g.rows[2][4] == "done"
    # Bravo not read this run (unreachable): its open row stands.
    run(todo.reconcile({"Valor the Bravo": [LOGIN]}, LATER, g))
    run(todo.reconcile({"Valor the Alpha": []}, LATER, g))
    assert g.rows[3][1] == "log in" and g.rows[3][4] == "to do"


def test_a_row_deleted_or_marked_done_by_hand_while_its_need_stands_comes_back():
    g = Google()
    run(todo.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    g.values = [todo.HEADER]
    run(todo.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[5] for r in g.rows] == ["2026-12-18"]
    g.values[1][4] = "Done"
    run(todo.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[4] for r in g.rows] == ["Done", "to do"]


def test_the_event_keeps_its_own_text_and_carries_the_link_and_only_open_rows_grouped_by_mac():
    g = Google()
    run(todo.reconcile({"Valor the Alpha": [CHROME, LOGIN], "Valor the Bravo": [CHROME]}, TODAY, g))
    run(todo.reconcile({"Valor the Alpha": [CHROME], "Valor the Bravo": [CHROME]}, TODAY, g))
    assert g.description == (
        f"{SETUP}\n\n{todo.MARK}\n{todo.URL}\n\n"
        "Valor the Alpha:\n- open Google Chrome (Google Chrome is not open)\n\n"
        "Valor the Bravo:\n- open Google Chrome (Google Chrome is not open)"
    )
    run(todo.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.description == f"{SETUP}\n\n{todo.MARK}\n{todo.URL}\n\nNothing open."
    # Already current: not patched again.
    writes = len(g.writes)
    run(todo.reconcile({"Valor the Alpha": []}, LATER, g))
    assert len(g.writes) == writes


def test_a_row_a_session_adds_carries_its_thread_reaches_the_event_and_done_takes_it_off():
    g = Google()
    first = run(todo.add("Valor the Pirate", "System Settings > Privacy & Security > Full Disk Access, turn "
                           "on Valor", "the backup cannot read Mail", "https://yudame.slack.com/archives/D1/p1",
                           TODAY, g))  # fmt: skip
    second = run(todo.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    assert (first, second) == ("hand:1", "hand:2")
    assert g.rows[0][7] == "https://yudame.slack.com/archives/D1/p1" and g.rows[0][4] == "to do"
    assert "Valor the Pirate:\n- System Settings > Privacy & Security > Full Disk Access" in g.description
    assert run(todo.done("hand:1", LATER, g)) is True
    assert g.rows[0][4:7] == ["done", "2026-12-14", "2026-12-18"]
    assert "Full Disk Access" not in g.description and "eject the disk" in g.description
    assert run(todo.done("hand:1", LATER, g)) is False
    # A watch reconcile leaves both alone.
    run(todo.reconcile({"Valor the Pirate": []}, LATER, g))
    assert [r[4] for r in g.rows] == ["done", "to do"]


def test_tom_editing_the_sheet_reaches_the_event_at_the_next_reconcile():
    g = Google()
    run(todo.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    g.values[1][4] = "done"
    run(todo.reconcile({}, LATER, g))
    assert g.description.endswith("Nothing open.")


# -- At my laptop ---------------------------------------------------------------------------

ROW = ["Decide: x", "ctx", "yes", "", "a", "2026-12-18 10:00", "https://t.me/c/1/5"]


def ask(mac: str, n: int, since: str = "2026-12-18 10:00", needed: str = "Decide: x") -> list[str]:
    return [needed, *ROW[1:5], since, ROW[6], f"{mac}:q:t{n}:q{n}"]


def test_links_open_the_post_in_its_thread_or_the_chat_and_a_dm_without_a_conversation_has_none():
    from core.record import link

    assert link("slack:T1/C1", "1797564847.985189") == "https://slack.com/archives/C1/p1797564847985189"
    assert link("slack:T1/C1", "1797564900.000100", "1797564847.985189") == (
        "https://slack.com/archives/C1/p1797564900000100?thread_ts=1797564847.985189&cid=C1"
    )
    assert link("slack:T1/C1") == "https://slack.com/archives/C1"
    # A Slack DM is its person's id: linked only through the conversation its send recorded.
    assert link("slack:T1/U42", "1.2") is None
    assert link("slack:T1/U42", "1.2", None, "D9") == "https://slack.com/archives/D9/p12"
    assert link("telegram:-1001234567890", "5") == "https://t.me/c/1234567890/5"
    assert link("telegram:42", "5") is None and link("imessage:+15550100", "5") is None


def test_the_laptop_tab_holds_every_macs_asks_oldest_first_and_a_gone_ask_leaves_no_cells():
    g = Google()
    run(todo.reconcile_laptop({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00")],
                               "Valor the Bravo": [ask("Valor the Bravo", 2, "2026-12-17 09:00")]}, g))  # fmt: skip
    assert g.tabs[todo.LAPTOP][0] == todo.LAPTOP_HEADER
    assert [r[-1] for r in g.tabs[todo.LAPTOP][1:]] == ["Valor the Bravo:q:t2:q2", "Valor the Alpha:q:t1:q1"]
    writes = len(g.writes)
    run(todo.reconcile_laptop({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00")]}, g))
    assert len(g.writes) == writes  # unchanged: nothing written
    # Changed in place; Bravo, not passed (no file), keeps its row.
    run(
        todo.reconcile_laptop(
            {"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00", "Reply: y")]}, g
        )
    )
    assert [r[0] for r in g.tabs[todo.LAPTOP][1:]] == ["Decide: x", "Reply: y"]
    # Answered: its row is gone and its cells blank, not left below the shorter list.
    run(todo.reconcile_laptop({"Valor the Alpha": [], "Valor the Bravo": []}, g))
    assert g.tabs[todo.LAPTOP][0] == todo.LAPTOP_HEADER and not any(any(r) for r in g.tabs[todo.LAPTOP][1:])
    # A row Tom added himself (no Mac in its key) stays.
    g.tabs[todo.LAPTOP][1] = ["call the bank", "", "", "", "", "2026-12-18 08:00", "", ""]
    run(todo.reconcile_laptop({"Valor the Alpha": [ask("Valor the Alpha", 3)]}, g))
    assert [r[0] for r in g.tabs[todo.LAPTOP][1:] if any(r)] == ["call the bank", "Decide: x"]


def test_each_mac_saves_its_asks_when_they_change_and_load_reads_every_macs(tmp_path):
    from core.settings import settings

    rows = [ask(settings.machine, 1)]
    assert todo.save(rows, tmp_path) is True and todo.save(rows, tmp_path) is False
    (tmp_path / "Valor the Bravo.json").write_text(json.dumps([ask("Valor the Bravo", 2)]))
    (tmp_path / "Valor the Charlie.json").write_text("{half a file")
    assert todo.load(tmp_path) == {settings.machine: rows, "Valor the Bravo": [ask("Valor the Bravo", 2)]}


def test_the_macs_tab_takes_old_rows_by_their_header_and_gives_each_step_its_command_to_copy():
    old = ["Mac", "Step", "Why", "Status", "Added", "Done", "Context", "Key"]
    sudo = "in Terminal there, run `sudo visudo -f /etc/sudoers.d/valor-restart`, paste this line"
    g = Google()
    g.values = [old, ["Valor the Alpha", sudo, "sudo asks for a password", "to do", "2026-12-14", "", "", "hand:1"],
                ["Valor the Alpha", "log in", "nobody is logged in", "to do", "2026-12-14", "", "", "hand:2"]]  # fmt: skip
    run(todo.reconcile({}, LATER, g))
    assert g.values[0] == todo.HEADER
    assert g.rows[0] == ["Valor the Alpha", sudo, "sudo visudo -f /etc/sudoers.d/valor-restart",
                         "sudo asks for a password", "to do", "2026-12-14", "", "", "hand:1"]  # fmt: skip
    assert g.rows[1][2] == ""  # not a command
    key = run(
        todo.add("Valor the Bravo", "run the restart", "it is due", "", LATER, g, cmd="sudo shutdown -r now")
    )
    assert key == "hand:3" and g.rows[2][2] == "sudo shutdown -r now"
    assert "AT VALOR'S MACS" in todo.MARK and todo.MARK in g.description


def test_asks_are_this_macs_waits_on_tom_in_plain_words_each_linked_to_where_he_answers(fresh, tmp_path):
    """Tom, 2026-12-18: one list of what he can act on at his laptop, "see all the context without
    listing naked id numbers"."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _asks, _wakes, session_brief

    team, dm = "-1001234567890", bridges.OPERATOR_CHAT
    with bridges.operator(tmp_path):
        chats = f'"telegram:{team}", "telegram:{dm}", "slack:T1/C1"'
        spec = SPEC.format(name="a", chats=chats) + 'board = "slack:T1/C1"\n'
        (tmp_path / "projects" / "a.toml").write_text(spec)
        # A second spec of the same project: each wait still one row.
        (tmp_path / "projects" / "a2.toml").write_text(spec)

        async def go():
            async with await db.connect(fresh) as conn:
                room = await tasks.start(conn, session_brief("a", team, tmp_path / "s1"))
                mine = await tasks.start(conn, session_brief("a", dm, tmp_path / "s2"))
                t = {k: await tasks.start_child(conn, room, instruction=f"Build the {k} page (task 0123456789ab)",
                                                project={"name": "a"})
                     for k in ("open", "relayed", "elsewhere", "answered", "board")}  # fmt: skip
                for k, task in t.items():
                    await _asks(conn, task, f"Which {k}? I recommend blue.", answer=k == "answered")
                # The board question's post, the one Tom reacts to.
                eff = ledger.new_id()
                await ledger.append(
                    conn,
                    room,
                    "effect.intent",
                    {
                        "effect_id": eff,
                        "action_type": "slack.send_message",
                        "target": "T1/C1",
                        "payload": {"about": f"question:{t['board']}-q1"},
                    },
                )
                await ledger.append(conn, room, "effect.outcome", {"effect_id": eff, "kind": "done",
                    "result": {"sent": [{"message_id": "1797564847.985189"}]}})  # fmt: skip
                # Relayed to Tom in his DM, a sent post with a link, its note in his row's words.
                await ledger.append(conn, mine, "effect.outcome", {"effect_id": "e1", "kind": "done",
                    "result": {"sent": [{"channel": "telegram", "chat_id": dm, "message_id": "77"}]}})  # fmt: skip
                await _wakes(conn, mine, "77", f"Tom: pick the relayed page's colour ({t['relayed']})\n"
                             "It holds up the launch on 1797564847.985189.\nRecommend: blue\n"
                             "Command: `valor-record act answer x --text blue`")  # fmt: skip
                await _wakes(conn, room, "78", f"waits on Kim for {t['elsewhere']}'s copy")
                # Posts: in Tom's DM; in the team chat naming Tom, or not; one gone; one replied to.
                await _wakes(conn, mine, "79", "Tom: approve the invoice")
                await _wakes(conn, room, "80", "Tom: the logo, yes or no?\nRecommend: yes")
                await _wakes(conn, room, "81", "Kim: the copy")
                await _wakes(conn, mine, "x.json", "Tom: never sent")
                await _wakes(conn, mine, "82", "Tom: answered already")
                await ledger.append(conn, mine, "message.heard", {"reply_to": "82", "text": "yes"})
                await _wakes(conn, room, None, "morning brief", name="rhythm")
                return t, await todo.asks(conn)

        t, rows = asyncio.run(go())
    by = {r[todo.ASK_KEY].partition(":")[2]: dict(zip(todo.LAPTOP_HEADER, r)) for r in rows}
    m = "m-test"  # `bridges.operator`'s machine
    # Each once, though two specs reach it; oldest first.
    assert len(by) == len(rows) and [r[todo.SINCE] for r in rows] == sorted(r[todo.SINCE] for r in rows)
    assert set(by) == {f"q:{t['open']}:{t['open']}-q1", f"q:{t['relayed']}:{t['relayed']}-q1",
                       f"q:{t['board']}:{t['board']}-q1", f"post:telegram:{dm}:79", f"post:telegram:{team}:80"}  # fmt: skip
    assert all(r[todo.ASK_KEY].startswith(f"{m}:") for r in rows)
    q = by[f"q:{t['open']}:{t['open']}-q1"]
    assert q["Needed"] == "Decide: Build the open page" and "Which open?" in q["Context"]
    assert q["Recommendation"] == "Which open? I recommend blue." and q["Project"] == "a"
    assert q["Answer here"] == "https://t.me/c/1234567890"  # the chat it was asked in
    r = by[f"q:{t['relayed']}:{t['relayed']}-q1"]
    assert r["Needed"] == "Tom: pick the relayed page's colour"
    assert r["Recommendation"] == "blue" and r["Command"] == "valor-record act answer x --text blue"
    assert r["Answer here"] == "Tom's DM on Telegram"
    b = by[f"q:{t['board']}:{t['board']}-q1"]
    assert b["Answer here"] == "https://slack.com/archives/C1/p1797564847985189"
    assert by[f"post:telegram:{dm}:79"]["Needed"] == "Tom: approve the invoice"
    assert by[f"post:telegram:{team}:80"]["Recommendation"] == "yes"
    assert by[f"post:telegram:{team}:80"]["Answer here"] == "https://t.me/c/1234567890/80"
    # No bare id in a cell Tom reads: ids live in links, commands and the hidden key.
    for row in by.values():
        for col in ("Needed", "Context", "Recommendation"):
            assert not any(i in row[col] for i in (*t.values(), "0123456789ab", "1797564847.985189")), row[
                col
            ]


def test_a_question_in_toms_slack_dm_links_to_the_dm_a_send_there_recorded(fresh, tmp_path):
    """A Slack DM's chat names the person; the link needs the conversation (`D...`), which a send records."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _asks, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                mine = await tasks.start(conn, session_brief("a", dm, tmp_path / "s", channel="slack"))
                task = await tasks.start_child(conn, mine, instruction="Roll the key", project={"name": "a"})
                await _asks(conn, task, "Roll it?")
                before = await todo.asks(conn)
                # A post there sent after this change, its conversation recorded, waiting on Tom.
                await ledger.append(conn, mine, "effect.outcome", {"effect_id": "e1", "kind": "done", "result": {
                    "sent": [{"channel": "slack", "chat_id": dm, "message_id": "1797.5", "thread_ts": "1796.1",
                              "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, mine, "1797.5", "Tom: the key, rolled yet?")
                return before, await todo.asks(conn)

        before, after = asyncio.run(go())
    assert [r[6] for r in before] == ["Tom's DM on Slack"]
    assert [r[6] for r in after] == [
        "https://slack.com/archives/D9",
        "https://slack.com/archives/D9/p17975?thread_ts=1796.1&cid=D9",
    ]
