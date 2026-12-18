"""The "At Valor's Macs" Sheet (`core/todo.py`): on its Macs tab, rows the
watch adds and closes, rows a session adds, and the open list in the
restart event; on its laptop tab, every Mac's waits on Tom. Google is a
stand-in holding each tab's cells and the event's description. Live
spend: none."""

import asyncio
import json
from datetime import date

import pytest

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


# -- At Tom's laptop ---------------------------------------------------------------------------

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


class Wording:
    """The light seat's wording call: each text's reply by a phrase in it; each text asked."""

    def __init__(self, replies: dict[str, dict]):
        self.replies, self.asked = replies, []

    async def __call__(self, text: str) -> str:
        self.asked.append(text)
        for phrase, reply in self.replies.items():
            if phrase in text:
                return "```json\n" + json.dumps(reply) + "\n```"
        raise todo.gws.Failed("no reply")  # any failure: the row stands, unworded


def test_asks_are_this_macs_waits_on_tom_each_a_line_he_can_act_on_linked_to_where_he_answers(
    fresh, tmp_path
):
    """Tom, 2026-12-18: one list of what he can act on at his laptop, "see all the context without
    listing naked id numbers"; Valor's check of 12-18 05:20 UTC: Needed was the task's request, links
    were channels, a session's note to itself was a row, and Recommendation said "In the thread"."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _asks, _wakes, session_brief

    team, dm = "-1001234567890", bridges.OPERATOR_CHAT
    word = Wording({
        "Which open?": {"ask": True, "needed": "Pick the open page's colour so its build can finish",
                        "recommendation": "Blue, the brand colour.", "command": ""},
        "No question.": {"ask": False, "needed": "", "recommendation": "", "command": ""},
        "approve the invoice": {"ask": True, "needed": "Approve the March invoice so it can be sent",
                                "recommendation": "", "command": ""},
    })  # fmt: skip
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
                req = "Follow-up to task 0123456789ab (moved to the Bald). Read its delivery first"
                t = {k: await tasks.start_child(conn, room, instruction=req, project={"name": "a"})
                     for k in ("open", "relayed", "elsewhere", "answered", "board", "none", "unworded")}  # fmt: skip
                texts = {"open": "Which open? I recommend blue.", "none": "Waiting for the merge. No question.",
                         "unworded": "I stopped before rolling the key. Can you make a token?"}  # fmt: skip
                for k, task in t.items():
                    await _asks(conn, task, texts.get(k, f"Which {k}?"), answer=k == "answered")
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
                # The room session tells its chat of the questions in a thread: where Tom answers them.
                await ledger.append(conn, room, "effect.outcome", {"effect_id": "e0", "kind": "done", "result": {
                    "sent": [{"channel": "telegram", "chat_id": team, "message_id": "70"}]}})  # fmt: skip
                # Relayed to Tom in his DM, its note written as his row.
                await ledger.append(conn, mine, "effect.outcome", {"effect_id": "e1", "kind": "done",
                    "result": {"sent": [{"channel": "telegram", "chat_id": dm, "message_id": "77"}]}})  # fmt: skip
                await _wakes(conn, mine, "77", f"Pick the relayed page's colour ({t['relayed']})\n"
                             "It holds up the launch on 1797564847.985189.\nRecommend: blue\n"
                             "Command: `valor-record act answer x --text blue`")  # fmt: skip
                await _wakes(conn, room, "78", f"waits on Kim for {t['elsewhere']}'s copy")
                # Posts: in Tom's DM; one never sent (a session's note to itself); one replied to; Kim's.
                await _wakes(conn, mine, "79", "Tom: approve the invoice? (0) check e2 landed")
                await _wakes(conn, mine, "x.json", "Check bfile.json landed WITH the file; waiting on Tom")
                await _wakes(conn, mine, "82", "Tom: answered already")
                await ledger.append(conn, mine, "message.heard", {"reply_to": "82", "text": "yes"})
                await _wakes(conn, room, "81", "Kim: the copy")
                await _wakes(conn, room, None, "morning brief", name="rhythm")
                used: dict = {}
                rows = await todo.asks(conn, word, {}, used)
                asked = len(word.asked)
                again = await todo.asks(conn, word, used)
                return t, rows, asked, again

        t, rows, asked, again = asyncio.run(go())
    by = {r[todo.ASK_KEY].partition(":")[2]: dict(zip(todo.LAPTOP_HEADER, r, strict=True)) for r in rows}
    # Each once, though two specs reach it; oldest first; the key names this Mac.
    assert len(by) == len(rows) and [r[todo.SINCE] for r in rows] == sorted(r[todo.SINCE] for r in rows)
    assert all(r[todo.ASK_KEY].startswith("m-test:") for r in rows)
    # Waits on Kim or a merge, a never-sent note, a replied post: no row.
    assert set(by) == {f"q:{t[k]}:{t[k]}-q1" for k in ("open", "relayed", "board", "unworded")} | {
        f"post:telegram:{dm}:79"
    }
    q = by[f"q:{t['open']}:{t['open']}-q1"]
    assert q["Needed"] == "Pick the open page's colour so its build can finish"
    assert q["Recommendation"] == "Blue, the brand colour." and q["Project"] == "a"
    assert "Which open?" in q["Context"]
    # Where the session told its chat: the post, not the channel.
    assert q["Answer here"] == "https://t.me/c/1234567890/70"
    r = by[f"q:{t['relayed']}:{t['relayed']}-q1"]
    assert r["Needed"] == "Pick the relayed page's colour"
    assert r["Recommendation"] == "blue" and r["Command"] == "valor-record act answer x --text blue"
    assert r["Answer here"] == "Tom's DM on Telegram"
    assert (
        by[f"q:{t['board']}:{t['board']}-q1"]["Answer here"]
        == "https://slack.com/archives/C1/p1797564847985189"
    )
    # Unworded (the call failed): its first sentence, never the task's request.
    u = by[f"q:{t['unworded']}:{t['unworded']}-q1"]
    assert u["Needed"] == "I stopped before rolling the key." and u["Recommendation"] == "None given"
    assert by[f"post:telegram:{dm}:79"]["Needed"] == "Approve the March invoice so it can be sent"
    # A note written as his row is not worded; a worded one is worded once.
    assert not any("Pick the relayed" in a for a in word.asked)
    assert asked == 5 and len(word.asked) == asked + 2  # only the two it failed on are tried again
    assert again == rows
    # No bare id in a cell Tom reads: ids live in links, commands and the hidden key.
    for row in by.values():
        for col in ("Needed", "Context", "Recommendation", "Project", "Answer here"):
            assert not any(i in row[col] for i in (*t.values(), "0123456789ab", "1797564847.985189")), row[
                col
            ]
    assert not any("operator chat" in row["Answer here"] for row in by.values())


def test_a_question_reported_to_the_operator_chat_links_to_toms_dm_not_a_placeholder(fresh, tmp_path):
    """Valor's check of 12-18: a row read "a The operator chat chat"."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, _asks

    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats='"telegram:-1005"'))

        async def go():
            async with await db.connect(fresh) as conn:
                task = await tasks.start(
                    conn, tasks.Brief(instruction="Merge the PRs", project={"name": "a"})
                )
                await _asks(conn, task, "Merge #1707 now?")
                return await todo.asks(conn)

        rows = asyncio.run(go())
    assert [r[6] for r in rows] == ["Tom's DM on Telegram"]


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
    # Once a post there is sent, both link to it, in its thread.
    assert [r[6] for r in after] == ["https://slack.com/archives/D9/p17975?thread_ts=1796.1&cid=D9"] * 2


def test_the_wording_reply_is_read_fenced_or_as_a_list_of_one_and_anything_else_is_refused():
    row = {
        "ask": True,
        "needed": "Approve it",
        "context": "It is the invoice.\nUnpaid, it is late.",
        "recommendation": "Yes.",
        "command": "",
    }
    assert todo.parse("```json\n" + json.dumps(row) + "\n```") == row
    assert todo.parse(json.dumps([row])) == row
    for bad in ("no JSON here", '{"needed": "x"}', "[]"):
        try:
            todo.parse(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_a_post_wait_shows_while_pending_and_nudges_in_one_thread_are_one_row(fresh, tmp_path):
    """A post wait set a month ago in a live session is still Tom's row (the
    nightly review, not an age, closes a settled one); one ask nudged again
    in its thread is one row (Tom's tab, 2026-12-18 07:20 UTC)."""
    from core import db, ledger, record, tasks
    from tests import bridges
    from tests.test_board import Later
    from tests.test_record import SPEC, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                mine = await tasks.start(conn, session_brief("a", dm, tmp_path / "s", channel="slack"))
                for eid, ts, root in (("e1", "1790000000.1", None), ("e2", "1797000000.1", "1796900000.1"),
                                      ("e3", "1797100000.1", "1796900000.1")):  # fmt: skip
                    await ledger.append(conn, mine, "effect.outcome", {"effect_id": eid, "kind": "done", "result": {
                        "sent": [{"channel": "slack", "chat_id": dm, "message_id": ts, "thread_ts": root,
                                  "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, mine, "1790000000.1", "Tom: the Meet build, go or no-go?")
                fresh_ = await todo.asks(conn)
                with pytest.MonkeyPatch.context() as later:
                    later.setattr(record, "datetime", Later)
                    week = await todo.asks(conn)
                await _wakes(conn, mine, "1797000000.1", "Tom: long pages, yes or no?")
                await _wakes(conn, mine, "1797100000.1", "Tom: nudge, long pages, yes or no?")
                return fresh_, week, await todo.asks(conn)

        fresh_, week, rows = asyncio.run(go())
    assert [r[0] for r in fresh_] == [r[0] for r in week] == ["Tom: the Meet build, go or no-go?"]
    assert [r[0] for r in rows] == ["Tom: the Meet build, go or no-go?", "Tom: nudge, long pages, yes or no?"]
    assert rows[1][6] == "https://slack.com/archives/D9/p17971000001?thread_ts=1796900000.1&cid=D9"


def test_a_post_known_only_by_a_turn_id_links_to_its_chat_not_a_broken_message():
    from core.record import link

    assert link("slack:T1/C1", "1576636b0246") == "https://slack.com/archives/C1"


def test_a_row_is_worded_from_what_was_posted_to_tom_with_two_lines_of_context_and_a_recommendation(
    fresh, tmp_path
):
    """#valor-product's read of the tab, 2026-12-18 07:40 UTC: a Context that was a task report cut mid-sentence,
    empty Contexts on post rows, and a Recommendation of "None given"."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    dm = "T1/U42"
    word = Wording({"email sign-in": {
        "ask": True, "needed": "Finish the sign-in client's console clicks and save it to 1Password",
        "context": "The email sign-in client is half set up in Google's console.\nUntil it is saved, sign-in stays off.",
        "recommendation": "No recommendation was given in the ask.", "command": ""}})  # fmt: skip
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                mine = await tasks.start(conn, session_brief("a", dm, tmp_path / "s", channel="slack"))
                await ledger.append(
                    conn,
                    mine,
                    "effect.intent",
                    {
                        "effect_id": "e7",
                        "action_type": "slack.send_message",
                        "target": dm,
                        "payload": {"text": "Can you finish the email sign-in client in the console?"},
                    },
                )
                await ledger.append(
                    conn,
                    mine,
                    "effect.outcome",
                    {
                        "effect_id": "e7",
                        "kind": "done",
                        "result": {
                            "sent": [
                                {
                                    "channel": "slack",
                                    "chat_id": dm,
                                    "message_id": "1797.5",
                                    "conversation": "D9",
                                }
                            ]
                        },
                    },
                )
                await ledger.append(conn, mine, "turn.collected", {
                    "turn_id": "t7", "state": "clarify", "verdict": "idle", "woke": [],
                    "effects": [{"file": "ask.json", "effect_id": "e7"}],
                    "wake": {"after_s": 0, "post": "ask.json", "note": "Waiting on Tom"}})  # fmt: skip
                return await todo.asks(conn, word)

        rows = asyncio.run(go())
    assert "What was posted to Tom:\nCan you finish the email sign-in client in the console?" in word.asked[0]
    row = dict(zip(todo.LAPTOP_HEADER, rows[0], strict=True))
    assert (
        row["Context"]
        == "The email sign-in client is half set up in Google's console.\nUntil it is saved, sign-in stays off."
    )
    assert row["Recommendation"] == "No recommendation was given in the ask."
    # A changed prompt words each ask again.
    assert todo.digest("x") != __import__("hashlib").sha256(b"x").hexdigest()[:24]


def test_a_row_added_by_hand_goes_once_a_macs_row_asks_in_the_same_thread():
    """Tom's tab, 2026-12-18 10:05 UTC: the PsyOptimal stage key twice, a hand row and the DM session's."""
    link = "https://slack.com/archives/D9/p17975?thread_ts=1797.1&cid=D9"
    hand = ["Roll the key", "", "Roll it", "", "psyoptimal", "2026-12-17 10:53", link, "hand:ask:stage-key"]
    other = [
        "Purge history?",
        "",
        "No",
        "",
        "valor",
        "2026-12-16 20:56",
        "https://slack.com/archives/C1/p1",
        "hand:ask:h",
    ]
    g = Google(laptop=[todo.LAPTOP_HEADER, hand, other])
    mac = ask("Valor the Alpha", 1)
    mac[todo.LINK] = link.replace("p17975", "p17976")
    run(todo.reconcile_laptop({"Valor the Alpha": [mac]}, g))
    assert [r[-1] for r in g.tabs[todo.LAPTOP][1:] if any(r)] == ["hand:ask:h", "Valor the Alpha:q:t1:q1"]


def test_tom_saying_more_since_reaches_the_wording_and_later_nudges_carry_the_default(fresh, tmp_path):
    """Tom's tab, 2026-12-18 10:05 UTC: popoto's 'PRs or direct pushes' still listed after Tom said PRs in the
    channel; email sign-in's 'No recommendation' though a later post in its thread gave the default."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "T1/C1"
    word = Wording({"move back to PRs": {"ask": False, "needed": "", "context": "", "recommendation": "", "command": ""},
                    "Default if you leave it": {"ask": True, "needed": "Finish the console", "context": "a\nb",
                                                "recommendation": "Keep sign-in off until done.", "command": ""}})  # fmt: skip
    with bridges.operator(tmp_path, operator_slack_ids=("T1/U42",)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{room}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s", channel="slack"))

                async def send(eid, ts, root, text):
                    await ledger.append(
                        conn,
                        s,
                        "effect.intent",
                        {
                            "effect_id": eid,
                            "action_type": "slack.send_message",
                            "target": room,
                            "payload": {"text": text},
                        },
                    )
                    await ledger.append(
                        conn,
                        s,
                        "effect.outcome",
                        {
                            "effect_id": eid,
                            "kind": "done",
                            "result": {
                                "sent": [
                                    {"channel": "slack", "chat_id": room, "message_id": ts, "thread_ts": root}
                                ]
                            },
                        },
                    )

                async def wake(turn, eid, file):
                    await ledger.append(
                        conn,
                        s,
                        "turn.collected",
                        {
                            "turn_id": turn,
                            "state": "clarify",
                            "verdict": "idle",
                            "woke": [],
                            "effects": [{"file": file, "effect_id": eid}],
                            "wake": {"after_s": 0, "post": file, "note": "Tom: waiting"},
                        },
                    )

                await send("p1", "1797.1", None, "Tom: PRs or direct pushes for popoto? :+1: for PRs.")
                await wake("t1", "p1", "pr.json")
                await send("e1", "1798.2", "1798.1", "Tom, can you finish the email sign-in console?")
                await wake("t2", "e1", "signin.json")
                await send("e2", "1798.3", "1798.1", "Nudge. Default if you leave it: sign-in stays off.")
                await ledger.append(conn, "slack", "message.received", {
                    "received_id": "r1", "channel": "slack", "chat_id": room, "message_id": "1799.1", "verified": True,
                    "sender_id": "T1/U42", "text": "yeah, we should probably move back to PRs", "reply_to": None})  # fmt: skip
                return await todo.asks(conn, word)

        rows = asyncio.run(go())
    assert [r[0] for r in rows] == ["Finish the console"]
    assert rows[0][2] == "Keep sign-in off until done."
    pr = next(t for t in word.asked if "PRs or direct" in t)
    assert "What Tom has said there since:\nyeah, we should probably move back to PRs" in pr
    signin = next(t for t in word.asked if "email sign-in" in t)
    assert (
        "Default if you leave it: sign-in stays off." in signin
        and "move back to PRs" not in signin.split("posted")[0]
    )


def test_a_task_question_in_toms_own_chat_stays_listed_whatever_the_wording_says(fresh, tmp_path):
    """Tom's tab, 2026-12-18 10:05 UTC: the Cuttlefish Supabase token question, open in his DM, had dropped off."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, _asks

    word = Wording(
        {
            "Supabase": {
                "ask": False,
                "needed": "Create a Supabase token so Valor can rotate the password",
                "context": "",
                "recommendation": "Short expiry.",
                "command": "",
            },
            "Stripe": {"ask": False, "needed": "", "context": "", "recommendation": "", "command": ""},
        }
    )
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats='"telegram:-1005"'))

        async def go():
            async with await db.connect(fresh) as conn:
                task = await tasks.start(conn, tasks.Brief(instruction="Rotate it", project={"name": "a"}))
                await _asks(conn, task, "I have no way into Supabase. Can you make a token?")
                other = await tasks.start(conn, tasks.Brief(instruction="Bill it", project={"name": "a"}))
                await _asks(conn, other, "Stripe refuses the key. Can you widen it?")
                return await todo.asks(conn, word)

        rows = asyncio.run(go())
    assert [r[6] for r in rows] == ["Tom's DM on Telegram"] * 2
    # Its own words, never an empty line (review of 24a81df5c).
    # The call is told it is his to answer; what it wrote is used, the raw text only where it wrote nothing.
    assert all("This task is stopped until Tom answers this question" in t for t in word.asked)
    by = {r[0]: r for r in rows}
    assert by["Create a Supabase token so Valor can rotate the password"][2] == "Short expiry."
    assert "Stripe refuses the key." in by


def test_a_default_given_in_a_nudge_in_a_top_level_posts_thread_reaches_the_wording(fresh, tmp_path):
    """Review of 24a81df5c: a top-level ask's later nudges, replying in its thread, were left out."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "T1/C1"
    word = Wording({})
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{room}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s", channel="slack"))
                for eid, ts, root, text in (
                    ("h1", "1797.1", None, "Tom: purge the history or leave it?"),
                    ("h2", "1797.2", "1797.1", "Nudge: default if you leave it, I leave it."),
                ):
                    await ledger.append(
                        conn,
                        s,
                        "effect.intent",
                        {
                            "effect_id": eid,
                            "action_type": "slack.send_message",
                            "target": room,
                            "payload": {"text": text},
                        },
                    )
                    await ledger.append(
                        conn,
                        s,
                        "effect.outcome",
                        {
                            "effect_id": eid,
                            "kind": "done",
                            "result": {
                                "sent": [
                                    {"channel": "slack", "chat_id": room, "message_id": ts, "thread_ts": root}
                                ]
                            },
                        },
                    )
                await ledger.append(conn, s, "turn.collected", {
                    "turn_id": "t1", "state": "clarify", "verdict": "idle", "woke": [],
                    "effects": [{"file": "h.json", "effect_id": "h1"}],
                    "wake": {"after_s": 0, "post": "h.json", "note": "Tom: waiting"}})  # fmt: skip
                return await todo.asks(conn, word)

        asyncio.run(go())
    assert "Nudge: default if you leave it, I leave it." in word.asked[0]
