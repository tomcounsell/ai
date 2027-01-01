"""Tom's Desk (`core/desk.py`): on its Macs tab, rows the watch adds and
closes, rows a session adds, and the open list in the restart event; on its
Items tab, every Mac's waits on Tom as rated cards, the answers Tom gives on
them, and their delivery to what waits on them. Google is a stand-in
holding each tab's cells and the event's description. Live spend: none."""

import asyncio
import json
from datetime import UTC, date, datetime

import pytest

from core import desk, gws, ledger, restart

TODAY, LATER = date(2026, 12, 14), date(2026, 12, 18)
CHROME = "Google Chrome is not open: at the Mac, open Google Chrome"
LOGIN = "nobody is logged in: at the Mac, log in"
SETUP = "Restarts one Mac at a time with Tom in the room.\n\nONE-TIME SETUP: ..."
NEEDED, LINK, HOLD = map(desk.LAPTOP_HEADER.index, ("Needed", "Answer here", "Hold"))


class Google:
    """The Sheet (header and rows) and the event's description; each write."""

    def __init__(self, rows=(), description=SETUP, sheet=desk.SHEET, tabs=None):
        self.tabs = (
            {desk.MACS: [desk.HEADER, *map(list, rows)], desk.ITEMS: [list(desk.ITEMS_HEADER)]}
            if tabs is None
            else tabs
        )
        self.sheet, self.ids = sheet, {t: n for n, t in enumerate(self.tabs)}
        self.canvases: set[str] = set()  # the tabs that are a canvas, not a grid
        self.hidden: set[int] = set()  # the ids of the tabs hidden
        self.description = description
        self.rules: list[dict] = []  # each data validation set
        self.writes: list[str] = []
        self.cells: list[str] = []  # each cell a batch update wrote

    @property
    def values(self):
        return self.tabs[desk.MACS]

    @values.setter
    def values(self, v):
        self.tabs[desk.MACS] = v

    async def __call__(self, resource, method, params, body):
        if resource == desk.VALUES and method == "batchUpdate":
            assert params["spreadsheetId"] == self.sheet and body["valueInputOption"] == "RAW"
            for d in body["data"]:
                tab, _, cells = d["range"].partition("!")
                first, last = cells.split(":")
                n = int(first[1:]) - 1
                at, end = ord(first[0]) - ord("A"), ord(last[0]) - ord("A") + 1
                assert first[1:].isdigit() and last[1:].isdigit()  # one letter: A to Z
                assert int(last[1:]) == n + 1 and len(d["values"][0]) == end - at
                grid = self.tabs[tab.strip("'")]
                grid += [[] for _ in range(n + 1 - len(grid))]
                row = grid[n] + [""] * (len(desk.ITEMS_HEADER) - len(grid[n]))
                row[at:end] = d["values"][0]
                grid[n] = row
                self.cells.extend(f"{chr(65 + c)}{n + 1}" for c in range(at, end))
        elif resource == desk.VALUES:
            assert params["spreadsheetId"] == self.sheet
            tab, _, cells = params["range"].partition("!")
            tab = tab.strip("'")
            if method == "get":
                assert cells == ("A1:AC" if tab == desk.ITEMS else "A1:Z")
                if tab not in self.tabs:
                    raise gws.Failed(f"Unable to parse range: '{tab}'!{cells}")
                # Google leaves trailing blank rows out.
                got = list(self.tabs[tab])
                while got and not any(got[-1]):
                    got.pop()
                return {"values": got} if got else {}
            assert method == "update" and cells == "A1"
            assert params["valueInputOption"] == (
                "USER_ENTERED" if body["values"][0][-1].startswith("=") else "RAW"
            )
            # An update from A1 writes its rows over the old; rows below them stay.
            self.tabs[tab] = body["values"] + self.tabs[tab][len(body["values"]) :]
        elif resource == ("sheets", "spreadsheets"):
            assert params["spreadsheetId"] == self.sheet
            if method == "get":
                self.writes.append("sheets get")
                return {"sheets": [{"properties": {"sheetId": self.ids[t], "title": t, "index": n,
                                                   "sheetType": "OBJECT" if t in self.canvases else "GRID",
                                                   **({"hidden": True} if self.ids[t] in self.hidden else {})}}
                                   for n, t in enumerate(self.tabs)]}  # fmt: skip
            assert method == "batchUpdate"
            replies = []
            for r in body["requests"]:
                if "addSheet" in r:
                    title = r["addSheet"]["properties"]["title"]
                    self.tabs = {title: [], **self.tabs} if r["addSheet"]["properties"].get("index") == 0 else {
                        **self.tabs, title: []}  # fmt: skip
                    self.ids[title] = 100 + len(self.ids)
                    replies.append({"addSheet": {"properties": {"sheetId": self.ids[title], "title": title}}})
                elif "updateSheetProperties" in r:
                    p, fields = r["updateSheetProperties"]["properties"], r["updateSheetProperties"]["fields"]
                    was = next(t for t, n in self.ids.items() if n == p["sheetId"])
                    if fields == "title":
                        assert p["title"] not in self.tabs  # Sheets refuses a second tab of one name
                        self.tabs = {(p["title"] if t == was else t): v for t, v in self.tabs.items()}
                        self.ids[p["title"]] = self.ids.pop(was)
                        if was in self.canvases:
                            self.canvases = self.canvases - {was} | {p["title"]}
                    elif fields == "hidden":
                        assert p["hidden"] is True  # nothing is shown again or deleted
                        self.hidden.add(p["sheetId"])
                    else:
                        assert fields == "index" and p["index"] == 0
                        self.tabs = {was: self.tabs[was], **self.tabs}
                elif "deleteSheet" in r:
                    gone = next(t for t, n in self.ids.items() if n == r["deleteSheet"]["sheetId"])
                    del self.tabs[gone], self.ids[gone]
                else:
                    self.rules.append(r["setDataValidation"])
            self.writes.append(f"{resource[0]} {method}")
            return {"replies": replies}
        else:
            assert resource == desk.EVENTS and params["eventId"] == restart.EVENT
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
    run(desk.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    assert g.rows == [
        ["Valor the Alpha", "open Google Chrome", "", "Google Chrome is not open", "to do", "2026-12-14", "",
         "", f"Valor the Alpha:{CHROME}"],
    ]  # fmt: skip
    assert g.writes == ["sheets update", "calendar patch"]
    run(desk.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert g.writes == ["sheets update", "calendar patch"]


def test_a_cleared_need_is_marked_done_and_kept_and_a_changed_one_closes_the_old_row():
    g = Google()
    run(desk.reconcile({"Valor the Alpha": [CHROME, LOGIN]}, TODAY, g))
    run(desk.reconcile({"Valor the Alpha": [LOGIN.replace("log in", "log in as valorengels")]}, LATER, g))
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
    run(desk.reconcile({"Valor the Bravo": [CHROME]}, TODAY, g))
    run(desk.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.rows[0] == tom and g.rows[1] == hand
    assert g.rows[2][0] == "Valor the Bravo" and g.rows[2][4] == "done"
    # Bravo not read this run (unreachable): its open row stands.
    run(desk.reconcile({"Valor the Bravo": [LOGIN]}, LATER, g))
    run(desk.reconcile({"Valor the Alpha": []}, LATER, g))
    assert g.rows[3][1] == "log in" and g.rows[3][4] == "to do"


def test_a_row_deleted_or_marked_done_by_hand_while_its_need_stands_comes_back():
    g = Google()
    run(desk.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    g.values = [desk.HEADER]
    run(desk.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[5] for r in g.rows] == ["2026-12-18"]
    g.values[1][4] = "Done"
    run(desk.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[4] for r in g.rows] == ["Done", "to do"]


def test_the_event_keeps_its_own_text_and_carries_the_link_and_only_open_rows_grouped_by_mac():
    g = Google()
    run(desk.reconcile({"Valor the Alpha": [CHROME, LOGIN], "Valor the Bravo": [CHROME]}, TODAY, g))
    run(desk.reconcile({"Valor the Alpha": [CHROME], "Valor the Bravo": [CHROME]}, TODAY, g))
    assert g.description == (
        f"{SETUP}\n\n{desk.MARK}\n{desk.URL}\n\n"
        "Valor the Alpha:\n- open Google Chrome (Google Chrome is not open)\n\n"
        "Valor the Bravo:\n- open Google Chrome (Google Chrome is not open)"
    )
    run(desk.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.description == f"{SETUP}\n\n{desk.MARK}\n{desk.URL}\n\nNothing open."
    # Already current: not patched again.
    writes = len(g.writes)
    run(desk.reconcile({"Valor the Alpha": []}, LATER, g))
    assert len(g.writes) == writes


def test_a_row_a_session_adds_carries_its_thread_reaches_the_event_and_done_takes_it_off():
    g = Google()
    first = run(desk.add("Valor the Pirate", "System Settings > Privacy & Security > Full Disk Access, turn "
                           "on Valor", "the backup cannot read Mail", "https://yudame.slack.com/archives/D1/p1",
                           TODAY, g))  # fmt: skip
    second = run(desk.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    assert (first, second) == ("hand:1", "hand:2")
    assert g.rows[0][7] == "https://yudame.slack.com/archives/D1/p1" and g.rows[0][4] == "to do"
    assert "Valor the Pirate:\n- System Settings > Privacy & Security > Full Disk Access" in g.description
    assert run(desk.done("hand:1", LATER, g)) is True
    assert g.rows[0][4:7] == ["done", "2026-12-14", "2026-12-18"]
    assert "Full Disk Access" not in g.description and "eject the disk" in g.description
    assert run(desk.done("hand:1", LATER, g)) is False
    # A watch reconcile leaves both alone.
    run(desk.reconcile({"Valor the Pirate": []}, LATER, g))
    assert [r[4] for r in g.rows] == ["done", "to do"]


def test_tom_editing_the_sheet_reaches_the_event_at_the_next_reconcile():
    g = Google()
    run(desk.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    g.values[1][4] = "done"
    run(desk.reconcile({}, LATER, g))
    assert g.description.endswith("Nothing open.")


# -- Tom's Desk's Items tab ----------------------------------------------------------------------

ROW = ["Decide: x", "ctx", "yes", "", "a", "2026-12-18 10:00", "https://t.me/c/1/5"]


def ask(
    mac: str, n: int, since: str = "2026-12-18 10:00", needed: str = "Decide: x", rank: str = "2"
) -> list[str]:
    return [needed, *ROW[1:5], since, ROW[6], f"{mac}:q:t{n}:q{n}", rank]


def tab(macs, g, today=TODAY):
    """One reconcile of the Items tab, as the watch does; each answer's pair
    (`said`, asserted where it is the point) left out."""
    return {k: {f: v for f, v in d.items() if f != "said"} for k, d in run(desk.reconcile_items(macs, g, today)).items()}


def items(g) -> list[dict[str, str]]:
    return [dict(zip(desk.ITEMS_HEADER, r + [""] * (len(desk.ITEMS_HEADER) - len(r)))) for r in g.tabs[desk.ITEMS][1:]]  # fmt: skip


def answer(g, n, s="", note="", to="", at="2026-12-14T10:00:00Z"):
    """The canvas's write on the `n`th row: S, T, V and Answered by, at, where."""
    row = g.tabs[desk.ITEMS][n]
    row += [""] * (len(desk.ITEMS_HEADER) - len(row))
    for h, v in (("Answer", s), ("Note", note), ("Hand to", to), ("Answered by", "Tom"), ("Answered at", at),
                 ("Answered where", "Desk")):  # fmt: skip
        row[desk.ITEMS_HEADER.index(h)] = v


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


def test_items_take_every_macs_asks_as_cards_and_rewrite_one_in_place_by_key_only_when_it_changed():
    g = Google()
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00")],
         "Valor the Bravo": [ask("Valor the Bravo", 2, "2026-12-17 09:00")]}, g)  # fmt: skip
    assert g.tabs[desk.ITEMS][0] == desk.ITEMS_HEADER
    first = items(g)[0]
    assert [r["Key"] for r in items(g)] == [
        "Valor the Bravo:q:t2:q2",
        "Valor the Alpha:q:t1:q1",
    ]  # oldest first
    assert {h: first[h] for h in ("Updated", "Urgent", "Important", "Type", "Title", "Question", "Context",
                                 "Options", "Proposed", "Links", "Project", "Asked since", "Closed")} == {
        "Updated": "2026-12-14", "Urgent": "No", "Important": "Yes", "Type": "Approve", "Title": "Decide: x",
        "Question": "Decide: x", "Context": "ctx", "Options": "yes | Not yet", "Proposed": "yes",
        "Links": "Thread: https://t.me/c/1/5", "Project": "a", "Asked since": "2026-12-17 09:00", "Closed": "",
    }  # fmt: skip
    writes = len(g.writes)
    # The next day, nothing changed: nothing written, Updated included.
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00")]}, g, LATER)
    assert len(g.writes) == writes
    # Tom sorts the tab under the canvas and a row from a Mac not passed sits above; one ask changes.
    g.tabs[desk.ITEMS][1:] = [["Valor the Charlie:q:t9:q9", *[""] * 15, "2026-12-01 09:00"],
                              g.tabs[desk.ITEMS][2], g.tabs[desk.ITEMS][1]]  # fmt: skip
    g.cells.clear()
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:00", "Reply: y")]}, g, LATER)
    assert g.cells == [f"{chr(65 + c)}3" for c in range(18)]  # its own row, A to R, never S to Y
    assert [(r["Key"], r["Question"], r["Updated"]) for r in items(g)] == [
        ("Valor the Charlie:q:t9:q9", "", ""),
        ("Valor the Alpha:q:t1:q1", "Reply: y", "2026-12-18"),
        ("Valor the Bravo:q:t2:q2", "Decide: x", "2026-12-14"),
    ]


def test_a_gone_ask_is_closed_an_answered_one_kept_and_a_new_one_takes_the_first_blank_row():
    g = Google()
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1), ask("Valor the Alpha", 2, "2026-12-18 11:00")]}, g)
    answer(g, 1, "yes")
    held = ask("Valor the Alpha", 3, "2026-12-18 12:00") + [""] + ["tax"]
    g.tabs[desk.ITEMS].append([""] * 29)  # a blank row inside the grid
    tab({"Valor the Alpha": [held]}, g, LATER)
    got = items(g)
    assert (got[0]["Closed"], got[0]["Answer"]) == ("", "yes")  # answered: the record, as it is
    assert got[1]["Closed"] == "2026-12-18: settled elsewhere" and got[1]["Updated"] == "2026-12-18"
    assert got[2]["Key"] == "Valor the Alpha:q:t3:q3"  # the blank row, not below it
    # On hold: an FYI line, no rating and nothing to tap.
    assert {h: got[2][h] for h in ("Type", "Title", "Urgent", "Important", "Options", "Proposed")} == {
        "Type": "FYI", "Title": "On hold: Decide: x (tax)", "Urgent": "", "Important": "", "Options": "",
        "Proposed": ""}  # fmt: skip
    # Gone, the FYI line leaves the FYI list: closed, its Type cleared (Status reads Closed).
    tab({"Valor the Alpha": []}, g, LATER)
    assert (items(g)[2]["Type"], items(g)[2]["Closed"]) == ("", "2026-12-18: settled elsewhere")
    # A Mac not passed keeps its rows open.
    tab({"Valor the Bravo": [ask("Valor the Bravo", 4)]}, g, LATER)
    tab({}, g, LATER)
    assert items(g)[3]["Key"] == "Valor the Bravo:q:t4:q4" and items(g)[3]["Closed"] == ""


def test_an_answered_row_is_never_rewritten_and_a_later_wait_is_a_new_row_answered_by_its_asks_key():
    """Critique of this plan: a reconcile before `deliver` took the wait rewrote the answered row
    (another digest: delivered twice) or appended a duplicate card."""
    g, key = Google(), "Valor the Alpha:q:t1:q1"
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 10:00")]}, g)
    answer(g, 1, "yes")
    g.cells.clear()
    first = {"needed": "Decide: x", "since": "2026-12-18 10:00", "decision": "Approved: yes", "row": "2",
             "answer": "yes", "hand": ""}  # fmt: skip
    # Its ask still live, reworded, its time rewritten to the second: no rewrite, no new row.
    assert tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 10:00:07", "Decide: w")]}, g) == {
        key: first
    }
    assert g.cells == [] and len(items(g)) == 1
    # A later wait on it (a nudge): a new row, `#2`; the first answer still stands for its wait.
    assert tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:30:00")]}, g) == {key: first}
    assert [r["Key"] for r in items(g)] == [key, f"{key}#2"] and items(g)[1]["Answer"] == ""
    # Answered too: the latest wait's answer, under its ask's key.
    answer(g, 2, "Not yet")
    assert tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:30:00")]}, g) == {
        key: {
            "needed": "Decide: x",
            "since": "2026-12-18 11:30:00",
            "decision": "Not yet.",
            "row": "3",
            "answer": "Not yet",
            "hand": "",
        }
    }
    assert len(items(g)) == 2
    # Tom sorts the tab, `#2` above its ask's first row: `#2` is still the latest wait, no `#3`.
    g.tabs[desk.ITEMS][1:3] = [g.tabs[desk.ITEMS][2], g.tabs[desk.ITEMS][1]]
    answer(g, 1, "")  # its answer taken back on the canvas: open again
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 11:30:00", "Decide: v")]}, g)
    assert [(r["Key"], r["Question"]) for r in items(g)] == [(f"{key}#2", "Decide: v"), (key, "Decide: x")]
    tab({"Valor the Alpha": [ask("Valor the Alpha", 1, "2026-12-18 13:00:00")]}, g)  # answered? no: rewritten
    assert len(items(g)) == 2
    answer(g, 1, "Not yet")
    # The ask gone: delivered while the answer is within its days, for a Mac that missed a run.
    assert list(tab({"Valor the Alpha": []}, g, date(2026, 12, 17))) == [key]
    assert tab({"Valor the Alpha": []}, g, date(2026, 12, 18)) == {}


def test_each_answer_on_the_canvas_reads_as_its_words_and_a_closed_or_taken_back_one_is_not_delivered():
    g = Google()
    asks = [ask("Valor the Alpha", n, f"2026-12-18 1{n}:00") for n in range(6)]
    tab({"Valor the Alpha": asks}, g)
    answer(g, 1, "Dismiss")
    answer(g, 2, "Other", "only the first page")
    answer(g, 3, to="Sam")
    answer(g, 4, "yes", "and tell the room")
    answer(g, 5, "")  # Undo on the canvas: S to Y cleared, by and at left as blank
    g.tabs[desk.ITEMS][6][desk.ITEMS_HEADER.index("Closed")] = "2026-12-14: settled elsewhere"
    answer(g, 6, "yes")
    got = tab({"Valor the Alpha": asks}, g)
    assert {k.split(":")[2]: d["decision"] for k, d in got.items()} == {
        "t0": "Dismissed.",
        "t1": "only the first page",
        "t2": "Not mine: ask Sam.",
        "t3": "Approved: yes\nNote: and tell the room",
    }


def test_each_quadrant_sets_the_label_and_what_the_card_proposes_and_an_old_priority_maps_onto_them():
    def rated(urgent, important, rank="2", **more):
        r = dict.fromkeys(desk.LAPTOP_HEADER, "") | {
            "Needed": "Decide",
            "Recommendation": "Grant both",
            "Priority": rank,
            "Urgent": urgent,
            "Important": important,
        }
        c = dict(zip(desk.ITEMS_HEADER, desk.card(list((r | more).values()), TODAY)))  # fmt: skip
        return desk.label(c["Urgent"], c["Important"]), c["Proposed"], c["Options"]

    assert rated("Yes", "Yes") == ("Do now", "Grant both", "Grant both | Not yet")
    assert rated("Yes", "No") == ("Delegate", "Grant both", "Grant both | Not yet")  # Valor's default
    assert rated("No", "Yes") == ("Schedule", "Grant both", "Grant both | Not yet")
    assert rated("No", "No") == ("Drop", "Dismiss", "Grant both | Not yet")  # off the bench in one tap
    # A row from a Mac before the ratings: Priority 1 is Do now, 2 Schedule, 3 Drop.
    assert [rated("", "", rank)[0] for rank in "123"] == ["Do now", "Schedule", "Drop"]
    # Choose keeps its options and proposes the recommendation among them; with none, Do.
    choose = rated("No", "Yes", Type="Choose", Options="Grant one | Grant both")
    assert choose == ("Schedule", "Grant both", "Grant one | Grant both")
    assert rated("No", "Yes", Recommendation="")[1:] == ("Done", "Done | Not yet")
    # A blank rating counts as the Label formula does: Urgent No, Important Yes.
    assert desk.label("", "") == "Schedule" and desk.label("Yes", "") == "Do now"


def test_a_rating_is_a_notes_line_else_the_wording_and_a_due_date_makes_it_urgent_each_run():
    said = desk.parse(
        '{"ask": true, "needed": "Decide", "blocking": false, "important": false, "due": "2026-12-14"}'
    )
    assert (said["blocking"], said["important"], said["due"]) == (False, False, "2026-12-14")
    assert desk.parse('{"ask": true, "needed": "Decide"}')["important"] is True
    thu, fri = date(2026, 12, 10), date(2026, 12, 11)
    # Due Monday: not urgent on Thursday; on Friday it is, Monday being the next working day.
    assert desk._rated("", said, "", thu) == ("No", "No") and desk._rated("", said, "", fri) == ("Yes", "No")
    assert desk._rated("1", None, "", thu) == ("Yes", "Yes") and desk._rated("", None, "", thu) == (
        "No",
        "Yes",
    )
    # A note's lines over the wording and its Priority.
    assert desk._rated("3", said, "x\nUrgent: yes\nImportant: yes", thu) == ("Yes", "Yes")
    assert desk._lines("Decide x\nUrgent: yes\nImportant: no")[1] == ""  # not context
    # The saved wording kept, the date comes due: the reconcile rewrites the rating, and Updated.
    before = desk._row("m", "a", "q:t1:q1", datetime(2026, 12, 9, tzinfo=UTC),
                       "Decide", "ctx", "Grant both", "", "https://t.me/c/1/5", said=said, today=thu)  # fmt: skip
    after = desk._row("m", "a", "q:t1:q1", datetime(2026, 12, 9, tzinfo=UTC),
                      "Decide", "ctx", "Grant both", "", "https://t.me/c/1/5", said=said, today=fri)  # fmt: skip
    g = Google()
    tab({"m": [before]}, g, thu)
    g.cells.clear()
    tab({"m": [after]}, g, fri)
    assert desk.label(items(g)[0]["Urgent"], items(g)[0]["Important"]) == "Delegate"
    was = dict(zip(desk.ITEMS_HEADER, desk.card(before, thu)))
    # Drop to Delegate: the card now proposes Valor's default, not Dismiss.
    assert {h for h in desk.ITEMS_HEADER[:18] if items(g)[0][h] != was[h]} == {
        "Updated",
        "Urgent",
        "Proposed",
    }
    assert (was["Proposed"], items(g)[0]["Proposed"]) == ("Dismiss", "Grant both")


def test_the_decisions_file_is_never_read_as_a_mac(tmp_path):
    from core.settings import settings

    desk.save([ask(settings.machine, 1)], tmp_path)
    desk.save_decided({"Valor the Alpha:q:t1:q1": {"needed": "Decide: x", "decision": "yes"}}, tmp_path)
    assert list(desk.load(tmp_path)) == [settings.machine]
    assert desk.read_decided(tmp_path) == {
        "Valor the Alpha:q:t1:q1": {"needed": "Decide: x", "decision": "yes"}
    }
    assert desk.read_decided(tmp_path / "nowhere") == {}


def test_each_mac_saves_its_asks_when_they_change_and_load_reads_every_macs(tmp_path):
    from core.settings import settings

    rows = [ask(settings.machine, 1)]
    assert desk.save(rows, tmp_path) is True and desk.save(rows, tmp_path) is False
    (tmp_path / "Valor the Bravo.json").write_text(json.dumps([ask("Valor the Bravo", 2)]))
    (tmp_path / "Valor the Charlie.json").write_text("{half a file")
    assert desk.load(tmp_path) == {settings.machine: rows, "Valor the Bravo": [ask("Valor the Bravo", 2)]}


def test_the_macs_tab_takes_old_rows_by_their_header_and_gives_each_step_its_command_to_copy():
    old = ["Mac", "Step", "Why", "Status", "Added", "Done", "Context", "Key"]
    sudo = "in Terminal there, run `sudo visudo -f /etc/sudoers.d/valor-restart`, paste this line"
    g = Google()
    g.values = [old, ["Valor the Alpha", sudo, "sudo asks for a password", "to do", "2026-12-14", "", "", "hand:1"],
                ["Valor the Alpha", "log in", "nobody is logged in", "to do", "2026-12-14", "", "", "hand:2"]]  # fmt: skip
    run(desk.reconcile({}, LATER, g))
    assert g.values[0] == desk.HEADER
    assert g.rows[0] == ["Valor the Alpha", sudo, "sudo visudo -f /etc/sudoers.d/valor-restart",
                         "sudo asks for a password", "to do", "2026-12-14", "", "", "hand:1"]  # fmt: skip
    assert g.rows[1][2] == ""  # not a command
    key = run(
        desk.add("Valor the Bravo", "run the restart", "it is due", "", LATER, g, cmd="sudo shutdown -r now")
    )
    assert key == "hand:3" and g.rows[2][2] == "sudo shutdown -r now"
    assert "AT VALOR'S MACS" in desk.MARK and desk.MARK in g.description


class Wording:
    """The light seat's wording call: each text's reply by a phrase in it; each text asked."""

    def __init__(self, replies: dict[str, dict]):
        self.replies, self.asked = replies, []

    async def __call__(self, text: str) -> str:
        self.asked.append(text)
        for phrase, reply in self.replies.items():
            if phrase in text:
                return "```json\n" + json.dumps(reply) + "\n```"
        raise desk.gws.Failed("no reply")  # any failure: the row stands, unworded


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
                rows = await desk.asks(conn, word, {}, used)
                asked = len(word.asked)
                again = await desk.asks(conn, word, used)
                return t, rows, asked, again

        t, rows, asked, again = asyncio.run(go())
    by = {r[desk.ASK_KEY].partition(":")[2]: dict(zip(desk.LAPTOP_HEADER, r, strict=True)) for r in rows}
    # Each once, though two specs reach it; oldest first; the key names this Mac.
    assert len(by) == len(rows) and [r[desk.SINCE] for r in rows] == sorted(r[desk.SINCE] for r in rows)
    assert all(r[desk.ASK_KEY].startswith("m-test:") for r in rows)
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
    assert u["Needed"] == "I stopped before rolling the key." and u["Recommendation"] == ""
    assert by[f"post:telegram:{dm}:79"]["Needed"] == "Approve the March invoice so it can be sent"
    # A note written as his row is worded too (Tom's Desk, 2026-12-29); failed, it stands as written.
    assert any("Pick the relayed" in a for a in word.asked)
    assert asked == 6 and len(word.asked) == asked + 3  # only the three it failed on are tried again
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
                return await desk.asks(conn)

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
                before = await desk.asks(conn)
                # A post there sent after this change, its conversation recorded, waiting on Tom.
                await ledger.append(conn, mine, "effect.outcome", {"effect_id": "e1", "kind": "done", "result": {
                    "sent": [{"channel": "slack", "chat_id": dm, "message_id": "1797.5", "thread_ts": "1796.1",
                              "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, mine, "1797.5", "Tom: the key, rolled yet?")
                return before, await desk.asks(conn)

        before, after = asyncio.run(go())
    assert [r[6] for r in before] == ["Tom's DM on Slack"]
    # Once a post there is sent, both link to it, in its thread.
    assert [r[6] for r in after] == ["https://slack.com/archives/D9/p17975?thread_ts=1796.1&cid=D9"] * 2


def test_the_wording_reply_is_read_fenced_or_as_a_list_of_one_and_anything_else_is_refused():
    row = {
        "ask": True,
        "needed": "Approve it",
        "context": "It is the invoice.\nUnpaid, it is late.",
        "recommendation": "Pay it",
        "alternative": "Hold it a week",
        "command": "",
        "type": "Approve",
        "title": "The invoice",
        "options": "",
        "then": "Valor pays it today.",
        "due": "",
        "blocking": False,
        "important": True,
    }
    assert desk.parse("```json\n" + json.dumps(row) + "\n```") == row
    assert desk.parse(json.dumps([row])) == row
    for bad in ("no JSON here", '{"needed": "x"}', "[]"):
        try:
            desk.parse(bad)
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
                fresh_ = await desk.asks(conn)
                with pytest.MonkeyPatch.context() as later:
                    later.setattr(record, "datetime", Later)
                    week = await desk.asks(conn)
                await _wakes(conn, mine, "1797000000.1", "Tom: long pages, yes or no?")
                await _wakes(conn, mine, "1797100000.1", "Tom: nudge, long pages, yes or no?")
                return fresh_, week, await desk.asks(conn)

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
                return await desk.asks(conn, word)

        rows = asyncio.run(go())
    assert "What was posted to Tom:\nCan you finish the email sign-in client in the console?" in word.asked[0]
    row = dict(zip(desk.LAPTOP_HEADER, rows[0], strict=True))
    assert (
        row["Context"]
        == "The email sign-in client is half set up in Google's console.\nUntil it is saved, sign-in stays off."
    )
    assert row["Recommendation"] == "No recommendation was given in the ask."
    # A changed prompt words each ask again.
    assert desk.digest("x") != __import__("hashlib").sha256(b"x").hexdigest()[:24]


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
                return await desk.asks(conn, word)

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
                return await desk.asks(conn, word)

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
                return await desk.asks(conn, word)

        asyncio.run(go())
    assert "Nudge: default if you leave it, I leave it." in word.asked[0]


# -- Decisions on cards reach what waits on them --------------------------------------------


async def _reports(conn, session: str) -> list[dict]:
    got = await (
        await conn.execute(
            "SELECT payload FROM events WHERE task_id = %s AND type = 'child.reported' AND payload->>'kind' = 'desk' "
            "ORDER BY id",
            (session,),
        )
    ).fetchall()
    return [p for (p,) in got]


def test_a_decision_on_a_thread_card_reaches_each_waiting_session_once_and_the_card_clears(fresh, tmp_path):
    """One card stands for every post wait in its thread: each session waiting there hears Tom's
    Decision once, however many runs read it, and the card is no longer an ask; a nudge set after it
    is a new one."""
    from core import db, ledger, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_record import SPEC, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                one = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1", channel="slack"))
                two = await tasks.start(conn, session_brief("a", dm, tmp_path / "s2", channel="slack"))
                for s, eid, ts in ((one, "e1", "1797000000.1"), (two, "e2", "1797100000.1")):
                    await ledger.append(conn, s, "effect.outcome", {"effect_id": eid, "kind": "done", "result": {
                        "sent": [{"channel": "slack", "chat_id": dm, "message_id": ts, "thread_ts": "1796900000.1",
                                  "conversation": "D9"}]}})  # fmt: skip
                    await _wakes(conn, s, ts, "Tom: long pages, yes or no?\nRecommend: yes")
                rows = await desk.asks(conn)
                key = rows[0][desk.ASK_KEY]
                decided = {key: {"needed": rows[0][0], "decision": "yes, go"}}
                await desk.deliver(conn, decided, set(), True)
                await desk.deliver(conn, decided, set(), True)
                heard = [await _reports(conn, s) for s in (one, two)]
                after = await desk.asks(conn)
                await _wakes(conn, two, "1797100000.1", "Tom: and the short pages?\nRecommend: yes")
                # The next run reads the same decisions file (the decided row's Decision is saved
                # the run it is blanked): the old card's words never answer the new wait (review of
                # 34fd85a53).
                await desk.deliver(conn, decided, set(), True)
                replayed = [len(await _reports(conn, s)) for s in (one, two)]
                nudged = await desk.asks(conn)
                # The same words on the new card are a new decision, for the new wait only
                # (Valor's review, 2026-12-18: a second "yes" in a thread was never delivered).
                # The nudge's answer comes off its own row, `#2`, from Slack: it reaches its session.
                nudge = {f"{key}#2": {"needed": nudged[0][0], "decision": "yes, go"}}
                await desk.deliver(conn, nudge, set(), True)
                await desk.deliver(conn, nudge, set(), True)
                again = [await _reports(conn, s) for s in (one, two)]
                return rows, key, heard, after, replayed, nudged, again, await desk.asks(conn)

        rows, key, heard, after, replayed, nudged, again, cleared = asyncio.run(go())
        me = settings.machine
    assert len(rows) == 1 and key == f"{me}:post:slack:{dm}:1796900000.1"
    assert [len(h) for h in heard] == [1, 1]
    assert heard[0][0]["text"] == 'On "Tom: long pages, yes or no?", Tom decided: yes, go'
    assert after == [] and [r[0] for r in nudged] == ["Tom: and the short pages?"]
    assert replayed == [1, 1]
    assert not any(desk.UNPLACED in r["text"] for h in again for r in h)  # a replay is never "gone"
    assert [len(h) for h in again] == [1, 2]
    assert again[1][1]["text"] == 'On "Tom: and the short pages?", Tom decided: yes, go'
    assert cleared == []


def test_the_same_answer_to_the_same_question_asked_again_in_its_thread_is_delivered_again(fresh, tmp_path):
    """Valor's review, 2026-12-18 15:45 UTC: a session asks "merge it?", Tom answers "yes", the session
    asks again in the thread and Tom answers "yes" again: the second was never delivered, its report
    keyed like the first, and the second wait stayed. Two reports; each wait leaves the desk."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def ask(conn, s, eid, ts):
            await ledger.append(conn, s, "effect.outcome", {"effect_id": eid, "kind": "done", "result": {
                "sent": [{"channel": "slack", "chat_id": dm, "message_id": ts, "thread_ts": "1796900000.1",
                          "conversation": "D9"}]}})  # fmt: skip
            await _wakes(conn, s, ts, "Tom: merge it?\nRecommend: yes")
            (row,) = await desk.asks(conn)
            return {row[desk.ASK_KEY]: {"needed": row[0], "since": row[desk.SINCE], "decision": "yes"}}

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1", channel="slack"))
                first = await ask(conn, s, "e1", "1797000000.1")
                await desk.deliver(conn, first, set(), True)
                gone = await desk.asks(conn)
                await asyncio.sleep(1.1)  # the second ask is a later wait, as it always is
                second = await ask(conn, s, "e2", "1797100000.1")
                for decided in (second, first, second):  # each run reads the file again
                    await desk.deliver(conn, decided, set(), True)
                return first, second, gone, await _reports(conn, s), await desk.asks(conn)

        first, second, gone, heard, left = asyncio.run(go())
    assert [r["text"] for r in heard] == ['On "Tom: merge it?", Tom decided: yes'] * 2
    assert gone == [] and left == []
    assert list(first) == list(second) and first != second  # one card, two waits


def test_a_thread_decision_read_again_with_its_time_rewritten_or_after_a_follow_up_says_nothing_more(
    fresh, tmp_path
):
    """Review of 71de9128f: the row's Waiting since is part of the report's key, so a second read with
    the time rewritten (to the minute before rollout, to the second after) or the card's time moved by
    a follow-up wait made a new key: a false "ask gone" report, or the old answer given to the
    follow-up. A Decision goes only to waits set by its card's time, and one already delivered on the
    row since then is never reported as gone."""
    from core import db, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def post(conn, s, eid, ts, note):
            await ledger.append(conn, s, "effect.outcome", {"effect_id": eid, "kind": "done", "result": {
                "sent": [{"channel": "slack", "chat_id": dm, "message_id": ts, "thread_ts": "1796900000.1",
                          "conversation": "D9"}]}})  # fmt: skip
            await _wakes(conn, s, ts, note)

        async def go():
            async with await db.connect(fresh) as conn:
                asker = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1", channel="slack"))
                await post(conn, asker, "e1", "1797000000.1", "Tom: merge it?\nRecommend: yes")
                (row,) = await desk.asks(conn)
                key, since = row[desk.ASK_KEY], row[desk.SINCE]
                yes = {"needed": row[0], "decision": "yes"}
                await desk.deliver(conn, {key: {**yes, "since": since[:16]}}, set(), True)  # before rollout
                await desk.deliver(
                    conn, {key: {**yes, "since": since}}, set(), True
                )  # rewritten to the second
                await asyncio.sleep(1.1)
                other = await tasks.start(conn, session_brief("a", dm, tmp_path / "s2", channel="slack"))
                await post(conn, other, "e2", "1797100000.1", "Tom: and the docs?\nRecommend: yes")
                (follow,) = await desk.asks(conn)
                await desk.deliver(conn, {key: {**yes, "since": since}}, set(), True)  # the file read again
                await desk.deliver(
                    conn, {key: {**yes, "needed": follow[0], "since": follow[desk.SINCE]}}, set(), True
                )
                return [await _reports(conn, x) for x in (asker, other)], follow, await desk.asks(conn)

        (asked, followed), follow, left = asyncio.run(go())
    assert [r["text"] for r in asked] == ['On "Tom: merge it?", Tom decided: yes']
    # The follow-up hears only an answer written on its own card, never the old one or "gone".
    assert [r["text"] for r in followed] == ['On "Tom: and the docs?", Tom decided: yes']
    assert follow[0] == "Tom: and the docs?" and left == []


def test_the_decisions_file_keeps_an_answer_while_its_row_is_an_ask(tmp_path):
    """For a Mac that has not read it yet."""
    got = {"Valor the Alpha:q:t1:q1": {"needed": "Decide: x", "since": "2026-12-18 10:00", "decision": "yes"}}
    desk.save_decided(got, tmp_path)
    desk.save_decided({}, tmp_path, {"Valor the Alpha:q:t1:q1"})
    assert desk.read_decided(tmp_path) == got
    desk.save_decided({}, tmp_path, set())  # the row's ask is gone: so is its answer
    assert desk.read_decided(tmp_path) == {}


def test_a_thread_decision_read_again_says_nothing_to_the_chats_session_when_another_waited(fresh, tmp_path):
    """Review of e9aadb857: the decisions file is read again by the next run (a gone row's Decision
    is saved the run it is blanked); with the thread's wait taken, the decision fell through to
    "its ask was gone" and reached the chat's session, which was not the one that waited."""
    from core import db, intake, ledger, tasks
    from tests import bridges
    from tests.test_record import SPEC, _wakes, session_brief

    dm = "T1/U42"
    with bridges.operator(tmp_path, operator_slack_ids=(dm,)):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"slack:{dm}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                waiter = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1", channel="slack"))
                await ledger.append(conn, waiter, "effect.outcome", {"effect_id": "e1", "kind": "done", "result": {
                    "sent": [{"channel": "slack", "chat_id": dm, "message_id": "1797000000.1",
                              "thread_ts": "1796900000.1", "conversation": "D9"}]}})  # fmt: skip
                await _wakes(conn, waiter, "1797000000.1", "Tom: long pages, yes or no?\nRecommend: yes")
                newest = await tasks.start(conn, session_brief("a", dm, tmp_path / "s2", channel="slack"))
                assert await intake.chat_session(conn, "slack", dm) == newest
                (row,) = await desk.asks(conn)
                decided = {row[desk.ASK_KEY]: {"needed": row[0], "decision": "yes"}}
                await desk.deliver(conn, decided, set(), True)
                await desk.deliver(conn, decided, set(), True)
                return await _reports(conn, waiter), await _reports(conn, newest)

        waited, chats = asyncio.run(go())
    assert len(waited) == 1 and desk.UNPLACED not in waited[0]["text"]
    assert chats == []


def test_a_decision_on_a_question_card_is_its_answer_and_one_with_its_ask_gone_is_reported_once(
    fresh, tmp_path
):
    """A question's Decision is its task's answer, by Tom via Tom's Desk, once. A Decision whose ask is
    gone (answered elsewhere), on a row Tom added himself, or on a thread with no wait left, is never
    lost: one report to the chat it came from, else the operator chat's session."""
    from core import db, intake, ledger, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_record import SPEC, _asks, session_brief

    team = "-1001234567890"
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{team}"'))

        async def go():
            async with await db.connect(fresh) as conn:
                room = await tasks.start(conn, session_brief("a", team, tmp_path / "s1"))
                await tasks.start(conn, session_brief("a", bridges.OPERATOR_CHAT, tmp_path / "s0"))
                ask_ = await tasks.start_child(conn, room, instruction="x", project={"name": "a"})
                gone = await tasks.start_child(conn, room, instruction="y", project={"name": "a"})
                await _asks(conn, ask_, "Which colour?")
                await _asks(conn, gone, "Which font?", answer=True)
                rows = {r[0]: r[desk.ASK_KEY] for r in await desk.asks(conn)}
                me = settings.machine
                decided = {
                    # A later wait's row (`#2`) answers its ask's question, as the first row would.
                    f"{me}:q:{ask_}:{ask_}-q1#2": {"needed": "Pick the colour", "decision": "blue"},
                    f"{me}:q:{gone}:{gone}-q1": {"needed": "Pick the font", "decision": "serif"},
                    f"{me}:post:telegram:{team}:1797000000.1": {
                        "needed": "Approve the copy",
                        "decision": "ok",
                    },
                    "": {"needed": "call the bank", "decision": "done it"},
                    "Valor the Bravo:q:t9:q9": {"needed": "Not this Mac's", "decision": "yes"},
                }
                await desk.deliver(conn, decided, {"Valor the Bravo"}, True)
                await desk.deliver(conn, decided, {"Valor the Bravo"}, True)
                answered = [
                    r["payload"] for r in await ledger.read(conn, ask_) if r["type"] == "question.answered"
                ]
                operator = await intake.operator_session(conn)
                return (
                    rows,
                    ask_,
                    answered,
                    await _reports(conn, room),
                    operator and await _reports(conn, operator),
                )

        rows, _, answered, room_heard, op_heard = asyncio.run(go())
    assert len(rows) == 1  # the answered question is no ask
    assert answered[0]["text"] == "blue" and answered[0]["provenance"]["via"] == "Tom's Desk"
    assert len(answered) == 1  # answered once, though delivered twice
    # The answered-elsewhere question and the thread with no wait: to the room they came from, once each.
    assert sorted(r["text"].splitlines()[0] for r in room_heard) == [
        'On "Approve the copy", Tom decided: ok',
        'On "Pick the font", Tom decided: serif',
    ]
    assert all(desk.UNPLACED in r["text"] for r in room_heard)
    # Tom's own row (no Mac): to the operator chat's session; another Mac's: left to it.
    assert [r["text"].splitlines()[0] for r in op_heard or []] == ['On "call the bank", Tom decided: done it']


# -- A person's desk (task c5064fe2) ------------------------------------------------------------

JO = "Jo Park"


def _fact(name, claim, kind="question", source="telegram:x/1", since="2026-12-20"):
    return {"fact": name, "kind": kind, "claim": claim, "source": source, "since": since, "about": []}


class Memory:
    """The memory store as `desk` reads it: each project's people (dossiers, by spec name), their
    live facts, and each fact written; `down` makes it unreachable."""

    def __init__(self, people: dict[str, list[dict]], down=False):
        self.by, self.down, self.written = people, down, []

    def install(self, monkeypatch):
        from core import memory

        monkeypatch.setattr(memory, "on", lambda: True)
        monkeypatch.setattr(memory, "people", self.people)
        monkeypatch.setattr(memory, "facts_read", self.facts_read)
        monkeypatch.setattr(memory, "fact_write", self.fact_write)
        return self

    def _check(self):
        from core import memory

        if self.down:
            raise memory.Unavailable("the memory store could not be reached (test)")

    async def people(self, conn, spec, about):
        """As `memory.facts.people`: an exact name or alias alone, else everyone a word asked fits
        in a name, an alias or a claim, at most `PEOPLE`."""
        from memory.facts import PEOPLE, _words

        self._check()
        held = self.by.get(spec.name, [])
        names = lambda d: (d["name"], *d["aliases"])
        exact = [d for d in held if desk._fold(about) in {desk._fold(n) for n in names(d)}]
        said = lambda d: {w for t in (*names(d), *(f["claim"] for f in d["facts"])) for w in _words(t)}
        return {"people": exact or [d for d in held if _words(about) & said(d)][:PEOPLE]}

    async def facts_read(self, conn, spec, query):
        self._check()
        return {"facts": [{**f, "about": [d["name"]]} for d in self.by.get(spec.name, []) for f in d["facts"]
                          if f["kind"] == query["kind"]]}  # fmt: skip

    async def fact_write(self, conn, spec, writes, via=""):
        for w in writes:
            self.written.append((spec.name, w))
            for d in self.by.get(spec.name, []):
                if d["name"] in w["about"]:
                    if w["op"] == "supersede":
                        d["facts"] = [f for f in d["facts"] if f["fact"] != w["old"]]
                    d["facts"].append(
                        _fact(f"L/{len(self.written)}", w["claim"], w["kind"], w["source"], w["since"])
                    )
        return {"1": f"L/{len(self.written)}"}


class Sheets:
    """Google as the person-desk code calls it: Sheets made in Drive (each a `Google` with no Macs
    tab), their shares, and the account (project) each call ran as."""

    def __init__(self):
        self.sheets: dict[str, Google] = {}
        self.shared: list[dict] = []
        self.made: list[dict] = []
        self.calls: list[tuple[str, str]] = []

    def tab(self, sheet: str) -> list[dict[str, str]]:
        """A Sheet's Items rows with a Key, by header."""
        return [i | {"row": str(n)} for n, i in enumerate(items(self.sheets[sheet]), start=2) if i["Key"]]

    def __call__(self, project):
        async def call(resource, method, params, body=None):
            self.calls.append((project, f"{resource[-1]} {method}"))
            if resource == ("drive", "files"):
                self.made.append(body)
                sheet = f"S{len(self.made)}"
                self.sheets[sheet] = Google(sheet=sheet, tabs={"Sheet1": []})
                return {"id": sheet}
            if resource == ("drive", "permissions") and method == "list":
                return {"permissions": [dict(p, id=str(n)) for n, p in enumerate(self.shared)
                                        if p["fileId"] == params["fileId"]]}  # fmt: skip
            if resource == ("drive", "permissions") and method == "update":
                self.shared[int(params["permissionId"])]["role"] = body["role"]
                return {}
            if resource == ("drive", "permissions"):
                self.shared.append({**body, **params})
                return {}
            return await self.sheets[params["spreadsheetId"]](resource, method, params, body)

        return call


async def _sent_wait(conn, session, chat, message_id, note):
    from core import ledger
    from tests.test_record import _wakes

    await ledger.append(conn, session, "effect.outcome", {"effect_id": f"e{session}{message_id}", "kind": "done", "result": {
        "sent": [{"channel": "telegram", "chat_id": chat, "message_id": message_id}]}})  # fmt: skip
    await _wakes(conn, session, message_id, note)


def test_a_persons_desk_holds_only_what_was_written_for_them_and_an_answered_item_drops_off(
    fresh, tmp_path, monkeypatch
):
    """Tom, 2026-12-26: keep a sheet of items on someone's desk like his. A wait or a held question is
    on a person's desk only by its `Desk:` line (they read it, so nothing written before reaches
    them); one item is one row; an answered item drops off; none of it is on Tom's tab."""
    from core import db, ledger, persona, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room, dm = "-1001234567890", bridges.OPERATOR_CHAT
    with bridges.operator(tmp_path):
        tom = persona.identity(settings.persona_dir)["operator"]
        spec = SPEC.format(name="a", chats=f'"telegram:{room}", "telegram:{dm}"')
        (tmp_path / "projects" / "a.toml").write_text(
            spec + 'client = "acme"\nproduct_room = "telegram:-1001234567890"\n'
        )
        jo = {"name": JO, "aliases": ["Jo"], "facts": [
            _fact("L/10", "Pick the domain for the shop\nRecommend: acme.com\nPriority: 3\nDesk: Jo"),
            _fact("L/11", "Jo seems unsure about the budget; check with Kim first"),  # private: no Desk line
            _fact("L/12", "Choose the hosting plan\nDesk: Jo Park"),  # asked in the chat since: one row
            _fact("L/13", "Send Jo the invoice\nDesk: Jo", kind="owed"),
        ]}  # fmt: skip
        boss = {"name": tom, "aliases": [], "facts": [
            _fact("T/1", "Decide the launch price\nRecommend: 40 a month", source="https://example.com/t/1"),
            _fact("T/2", "Approve the hire"),
        ]}  # fmt: skip
        mem = Memory({"a": [jo, boss]}).install(monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s1"))
                mine = await tasks.start(conn, session_brief("a", dm, tmp_path / "s2"))
                await _sent_wait(
                    conn,
                    s,
                    room,
                    "90",
                    "Approve the logo so print can start\n"
                    "The printer needs it by Friday.\nRecommend: the blue one\nPriority: 1\nDesk: Jo",
                )
                await _sent_wait(conn, s, room, "91", "Jo: chase the invoice")  # a mention, not opted in
                await _sent_wait(conn, s, room, "92", "Choose the hosting plan\nDesk: Jo\nFact: L/12")
                await _sent_wait(conn, s, room, "93", "Sign the lease\nDesk: Jo")
                await ledger.append(conn, s, "message.heard", {"reply_to": "93", "text": "signed"})
                await _sent_wait(conn, mine, dm, "94", "Tom: approve the hire?\nRecommend: yes\nFact: T/2")
                desk_rows = await desk.asks(conn, person="Jo")
                toms = await desk.asks(conn)
                jo["facts"].pop(0)  # the domain question answered: superseded by its decision
                after = await desk.asks(conn, person="Jo")
                return desk_rows, toms, after

        jo_rows, toms, after = asyncio.run(go())
    by = {r[NEEDED]: dict(zip(desk.LAPTOP_HEADER, r)) for r in jo_rows}
    assert set(by) == {
        "Approve the logo so print can start",
        "Choose the hosting plan",
        "Pick the domain for the shop",
    }
    logo = by["Approve the logo so print can start"]
    assert logo["Context"] == "The printer needs it by Friday." and logo["Recommendation"] == "the blue one"
    assert logo["Priority"] == "1" and logo["Answer here"] == "https://t.me/c/1234567890/90"
    assert "fact:" not in by["Choose the hosting plan"]["Key"]  # the wait stands for the fact
    domain = by["Pick the domain for the shop"]
    assert (
        # No route set: the card says to answer on it (Tom, 2026-12-30, the expectation for every desk).
        domain["Answer here"] == "Answer on this card"
        and domain["Priority"] == "3"
        and "Desk" not in domain["Context"]
    )
    assert not any("budget" in c or "invoice" in c for r in jo_rows for c in r)
    # Tom's tab: his held question once, the cited one as its wait; none of Jo's.
    tom_by = {r[NEEDED]: r for r in toms}
    assert (
        "Decide the launch price" in tom_by
        and tom_by["Decide the launch price"][LINK] == "https://example.com/t/1"
    )
    assert tom_by["Decide the launch price"][desk.ASK_KEY].endswith(":fact:a:T/1")
    assert not any(r[desk.ASK_KEY].endswith("fact:a:T/2") for r in toms)
    assert not any(k in tom_by for k in by)
    assert [r[NEEDED] for r in after] == [
        "Approve the logo so print can start",
        "Choose the hosting plan",
    ]
    assert mem.written == []


def test_one_desk_per_person_per_client_as_its_google_account_and_none_of_another_clients_rows(
    fresh, tmp_path, monkeypatch
):
    """One desk per person across their client's projects, opened once, read and written as the
    project's Google account, holding nothing of another client's though the name is the same."""
    from core import db, gws, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    chats = {"a": "-1001", "b": "-1002", "c": "-1003"}
    with bridges.operator(tmp_path):
        for name, client in (("a", "acme"), ("b", "acme"), ("c", "other")):
            extra = f'client = "{client}"\n' + ('google = "ops@acme.example"\n' if name == "a" else "")
            (tmp_path / "projects" / f"{name}.toml").write_text(
                SPEC.format(name=name, chats=f'"telegram:{chats[name]}"') + extra)  # fmt: skip
        mem = Memory({n: [{"name": JO, "aliases": ["Jo"], "facts": []}] for n in chats}).install(monkeypatch)
        sheets = Sheets()
        envs: list[dict] = []

        async def fake_gws(gws_, resource, method, params, body=None, env=None):
            envs.append(env or {})
            return await sheets("a")(resource, method, params, body)

        async def go():
            from core import workspace

            async with await db.connect(fresh) as conn:
                for name, chat in chats.items():
                    s = await tasks.start(conn, session_brief(name, chat, tmp_path / f"s{name}"))
                    await _sent_wait(conn, s, chat, "90", f"Approve the {name} copy\nDesk: Jo")
                first = await desk.open_desk(
                    conn, "a", "Jo", "FOLDER", "jo@acme.example", TODAY, google=sheets
                )
                again = await desk.open_desk(conn, "b", "jo park", "FOLDER", None, TODAY, google=sheets)
                found = await desk.desks(conn, workspace.Spec.all())
                monkeypatch.setattr(gws, "call", fake_gws)
                await desk.keep(conn, workspace.Spec.all())
                return first, again, found, await desk.rows(conn, "c", "Jo")

        first, again, found, other = asyncio.run(go())
    assert first == again == "S1" and len(sheets.made) == 1
    assert sheets.made[0] == {"name": f"{JO}'s desk", "mimeType": "application/vnd.google-apps.spreadsheet",
                              "parents": ["FOLDER"]}  # fmt: skip
    assert sheets.shared == [  # a writer, for the canvas's writes; no email from Drive
        {"role": "writer", "type": "user", "emailAddress": "jo@acme.example", "fileId": "S1",
         "sendNotificationEmail": False, "supportsAllDrives": True}
    ]  # fmt: skip
    assert sorted(s for s, _ in mem.written) == ["a", "b"]  # recorded in each of the client's projects
    assert [(who, sheet, sorted(s.name for s in group), reply) for who, sheet, group, reply in found] == [
        (JO, "S1", ["a", "b"], desk.REPLY)
    ]
    assert list(sheets.sheets["S1"].tabs) == [desk.ITEMS]  # Items first, the blank tab gone
    assert sorted(i["Question"] for i in sheets.tab("S1")) == ["Approve the a copy", "Approve the b copy"]
    # Kept as the project's own Google account, never Valor's.
    assert envs and all(
        e.get("GOOGLE_WORKSPACE_CLI_CONFIG_DIR", "").endswith("gws-ops@acme.example") for e in envs
    )
    assert [r[NEEDED] for r in other] == ["Approve the c copy"]


def test_a_chat_session_reads_and_opens_a_desk_through_the_record_never_postgres(
    fresh, tmp_path, monkeypatch, capsys
):
    """A turn's sandbox denies it the kernel's Postgres (observed on a Mac, 2026-12-29: `core desk
    rows` died "Operation not permitted"), so `valor-record desk` is served by the kernel's record,
    for the session's own project's client and no other."""
    from core import db, gws, tasks, workspace
    from core.gateway import Gateway
    from tests import bridges
    from tests.ports import listen
    from tests.test_record import SPEC, session_brief
    from tools import valor_record

    chats = {"a": "-1001", "c": "-1003"}
    with bridges.operator(tmp_path):
        for name, client in (("a", "acme"), ("c", "other")):
            (tmp_path / "projects" / f"{name}.toml").write_text(
                SPEC.format(name=name, chats=f'"telegram:{chats[name]}"') + f'client = "{client}"\n')  # fmt: skip
        al = {"name": "Al Park", "aliases": [], "facts": []}  # "park" fits both
        Memory({n: [{"name": JO, "aliases": ["Jo"], "facts": []}, al] for n in chats}).install(monkeypatch)
        sheets = Sheets()

        async def fake_gws(gws_, resource, method, params, body=None, env=None):
            return await sheets("a")(resource, method, params, body)

        monkeypatch.setattr(gws, "call", fake_gws)

        async def go():
            async with await db.connect(fresh) as conn:
                started = {}
                for name, chat in chats.items():
                    started[name] = await tasks.start(conn, session_brief(name, chat, tmp_path / f"s{name}"))
                    await _sent_wait(conn, started[name], chat, "90", f"Approve the {name} copy\nDesk: Jo")
            gateway = Gateway(fresh, upstream="http://127.0.0.1:9")
            await gateway.start(port=listen())
            monkeypatch.setenv("VALOR_RECORD_URL", gateway.issue(started["a"], "turn-1") + "/record")
            run_ = lambda *argv: asyncio.to_thread(valor_record.main, list(argv))
            rc = [
                await run_("desk", "rows", "Jo", "--json"),
                await run_("desk", "open", "Jo", "Park", "--folder", "FOLDER", "--email", "jo@acme.example"),
                await run_("desk", "open", "jo park", "--folder", "FOLDER", "--answer", "Reply by email"),
                await run_("desk", "open", "Nobody", "--folder", "FOLDER"),
                await run_("desk", "rows", "park"),
                await run_("desk", "open", "park", "--folder", "FOLDER"),
            ]
            async with await db.connect(fresh) as conn:
                found = await desk.desks(conn, workspace.Spec.all())
            await gateway.close()
            return rc, found

        rc, found = asyncio.run(go())
    out = capsys.readouterr()
    assert rc == [0, 0, 0, 1, 1, 1]
    assert [(who, sheet, reply) for who, sheet, _, reply in found] == [(JO, "S1", "Reply by email")]
    shown = json.loads(out.out[: out.out.index("]") + 1])
    assert [r["Needed"] for r in shown] == ["Approve the a copy"]  # never the other client's
    link = "https://docs.google.com/spreadsheets/d/S1/edit"
    assert out.out.splitlines()[-2:] == [link, link] and len(sheets.made) == 1
    assert sheets.shared == [  # a writer, for the canvas's writes; no email from Drive
        {"role": "writer", "type": "user", "emailAddress": "jo@acme.example", "fileId": "S1",
         "sendNotificationEmail": False, "supportsAllDrives": True}
    ]  # fmt: skip
    assert [i["Question"] for i in sheets.tab("S1")] == ["Approve the a copy"]
    assert "no dossier for 'Nobody'" in out.err
    assert out.err.count("'park' fits more than one person: Al Park, Jo Park; name one") == 2


def test_a_desk_answers_by_its_own_route_set_when_opened_and_on_a_live_desk_in_each_project(
    fresh, tmp_path, monkeypatch
):
    """Observed 2026-12-29: a client's person answers their desk by email with Tom in Cc, not in a chat
    with Valor, yet each rewrite put "Reply to Valor in our chat" back. How they answer is set with the
    desk, in each of the client's projects, on a live desk too, and is every link-less row's Answer here."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    email, later = "Reply by email to valor@yuda.me, Tom in Cc", "Reply by email to valor@yuda.me"
    with bridges.operator(tmp_path):
        for name in ("a", "b"):
            (tmp_path / "projects" / f"{name}.toml").write_text(
                SPEC.format(name=name, chats='"telegram:-1001"') + 'client = "acme"\n')  # fmt: skip
        jo = lambda: {"name": JO, "aliases": ["Jo"], "facts": [_fact("Q/1", "Pick the domain\nDesk: Jo")]}
        mem = Memory({"a": [jo()], "b": [jo()]}).install(monkeypatch)
        sheets = Sheets()

        async def go():
            from core import workspace

            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", "-1001", tmp_path / "s"))
                await _sent_wait(conn, s, "-1001", "90", "Approve the logo\nDesk: Jo")
                sheet = await desk.open_desk(conn, "a", "Jo", "F", None, TODAY, google=sheets, answer=email)
                first = await desk.desks(conn, workspace.Spec.all())
                again = await desk.open_desk(conn, "b", "Jo", "F", None, TODAY, google=sheets, answer=later)
                await desk.keep(conn, workspace.Spec.all(), google=sheets)
                return (
                    sheet,
                    first,
                    again,
                    await desk.desks(conn, workspace.Spec.all()),
                    await desk.rows(conn, "a", "Jo"),
                )

        sheet, first, again, after, shown = asyncio.run(go())
    assert sheet == again == "S1" and len(sheets.made) == 1
    assert [(sheet_, reply) for _, sheet_, _, reply in first] == [("S1", email)]
    assert all(f["claim"] == "S1" for p in "ab" for d in mem.by[p] for f in d["facts"] if f["kind"] == "desk")
    # The live desk's route superseded in both projects, not added beside: one route each.
    for p in "ab":
        assert [f["claim"] for d in mem.by[p] for f in d["facts"] if f["kind"] == desk.ANSWER] == [later]
    assert [w["op"] for p, w in mem.written if w["kind"] == desk.ANSWER] == [
        "fact",
        "fact",
        "supersede",
        "supersede",
    ]
    assert [reply for *_, reply in after] == [later]
    by = {i["Question"]: i["Links"] for i in sheets.tab("S1")}
    assert by == {"Pick the domain": later, "Approve the logo": "Thread: https://t.me/c/1/90"}
    assert {r[NEEDED]: r[LINK] for r in shown} == {
        "Pick the domain": later,
        "Approve the logo": "https://t.me/c/1/90",
    }


def test_a_persons_own_name_outranks_anothers_alias_and_one_desk_failing_keeps_the_rest(
    fresh, tmp_path, monkeypatch, caplog
):
    """Observed 2026-12-29 to 2027-01-01: every watch pass died with "'X' fits more than one person:
    X, X Y", one project of a client holding a person named by a first name and another the same
    first name as an alias of the full name; and since `keep` stopped at that desk, no other desk was
    kept either. The name resolves the person, whose dossier in the other project is theirs too; a
    desk that fails is logged and the next desk is still kept."""
    from core import db
    from tests import bridges
    from tests.test_record import SPEC

    with bridges.operator(tmp_path):
        for name in ("a", "b"):
            (tmp_path / "projects" / f"{name}.toml").write_text(
                SPEC.format(name=name, chats='"telegram:-1001"') + 'client = "acme"\n')  # fmt: skip
        kim = {"name": "Kim Example", "aliases": [], "facts": [
            _fact("D/0", "GONE", kind="desk"), _fact("Q/0", "Sign the order\nDesk: Kim")]}  # fmt: skip
        jo = {"name": "Jo", "aliases": [], "facts": [
            _fact("D/1", "S1", kind="desk"), _fact("Q/1", "Pick the domain\nDesk: Jo")]}  # fmt: skip
        park = {"name": JO, "aliases": ["Jo"], "facts": [_fact("Q/2", "Book the van\nDesk: Jo")]}
        Memory({"a": [kim, jo], "b": [park]}).install(monkeypatch)
        sheets = Sheets()  # no Sheet GONE: Kim's desk fails, first
        sheets.sheets["S1"] = Google(sheet="S1", tabs={"Sheet1": []})

        async def go():
            from core import workspace

            async with await db.connect(fresh) as conn:
                found = [(who, sheet) for who, sheet, _, _ in await desk.desks(conn, workspace.Spec.all())]
                await desk.keep(conn, workspace.Spec.all(), google=sheets)
                return found, await desk.rows(conn, "b", "Jo")

        found, shown = asyncio.run(go())
    assert found == [("Kim Example", "GONE"), ("Jo", "S1")]
    assert sorted(i["Question"] for i in sheets.tab("S1")) == ["Book the van", "Pick the domain"]
    assert sorted(r[NEEDED] for r in shown) == ["Book the van", "Pick the domain"]
    assert "Kim Example's desk GONE was not kept" in caplog.text


def test_a_name_two_people_hold_or_only_two_aliases_fit_is_still_more_than_one_person(monkeypatch):
    """A name outranks an alias only: a name held in two of the client's projects is one person, in
    both; two whom it fits only as an alias, with no one named it, are still two, and it is asked again."""
    from types import SimpleNamespace as Spec

    specs = [Spec(name="a"), Spec(name="b")]
    person = lambda name, *aliases: {"name": name, "aliases": list(aliases), "facts": []}
    cases = {
        "both named": {"a": [person("Jo Park")], "b": [person("Jo park ")]},
        "two aliases": {"a": [person("Jo Park", "Jo")], "b": [person("Jo Lee", "Jo")]},
    }
    got = {}
    for case, people in cases.items():
        Memory(people).install(monkeypatch)
        try:
            who, theirs = asyncio.run(desk._person(None, specs, "Jo" if case != "both named" else "jo park"))
            got[case] = (who, sorted(theirs))
        except LookupError as e:
            got[case] = str(e)
    assert got == {
        "both named": ("Jo Park", ["a", "b"]),
        "two aliases": "'Jo' fits more than one person: Jo Lee, Jo Park; name one",
    }


CARD = "Answer on this card"


def test_a_persons_desk_is_their_items_tab_kept_by_key_and_every_answer_on_it_reaches_the_record(
    fresh, tmp_path, monkeypatch
):
    """Tom, 2026-12-30: a client's person and he "act directly on the cards on the canvas". A person's
    desk is the desk standard's Items tab, made when missing and reconciled by Key in A to R only, so
    what they write (S to Y) stays; each answer is delivered naming them. A choice, their words, Other
    with a note, or Dismiss closes the held question with a `decision` fact citing the row, named in
    the report to the product room; Not yet and Hand to only report, the question still theirs. A row
    typed onto the tab is never Valor's: not rewritten, not delivered, even with a card Type and a key of
    this Mac's naming a task's question, another project's held question or another chat's post."""
    from core import db, machine, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_machine import Ledger
    from tests.test_record import SPEC, session_brief

    room = "-1001234567890"
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    claims = {"Q/1": "Pick the domain\nRecommend: acme.com", "Q/2": "Choose the plan\nType: Choose\nOptions: Basic | Pro",
              "Q/3": "Name the printer", "Q/4": "Send the budget", "Q/5": "Sign the order", "Q/6": "Check the copy",
              "Q/7": "Book the van"}  # fmt: skip
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{room}"')
                                                      + f'client = "acme"\nproduct_room = "telegram:{room}"\n')  # fmt: skip
        jo = {"name": JO, "aliases": ["Jo"], "facts": [
            *(_fact(n, f"{c}\nDesk: Jo") for n, c in claims.items()),
            _fact("D/1", "S1", kind="desk"), _fact("R/1", CARD, kind=desk.ANSWER)]}  # fmt: skip
        # Another project with its own room, a live question and a post wait: what a typed row aims at.
        other = "-1009876543210"
        (tmp_path / "projects" / "b.toml").write_text(SPEC.format(name="b", chats=f'"telegram:{other}"')
                                                      + f'product_room = "telegram:{other}"\n')  # fmt: skip
        kim = {"name": "Kim Example", "aliases": [], "facts": [_fact("Q/9", "Approve the budget")]}
        mem = Memory({"a": [jo], "b": [kim]}).install(monkeypatch)
        sheets = Sheets()
        sheets.sheets["S1"] = g = Google(sheet="S1", tabs={"Desk": []})  # the canvas of the old grid

        async def go():
            from core import workspace

            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s"))
                await _sent_wait(conn, s, room, "90", "Approve the logo\nDesk: Jo")
                keep = lambda: desk.keep(conn, workspace.Spec.all(), google=sheets)
                await keep()
                first = {i["Question"]: i for i in sheets.tab("S1")}
                row = {q: int(i["row"]) - 1 for q, i in first.items()}
                g.tabs[desk.ITEMS].append(["typed", *[""] * 7, "Typed by hand"])  # a row no Mac wrote
                answer(g, len(g.tabs[desk.ITEMS]) - 1, "Done", at=at)
                # Rows typed with a card Type and this Mac's keys: a task's open question, another
                # project's held question, another chat's post wait. None is this desk's, so none is delivered.
                s2 = await tasks.start(conn, session_brief("b", other, tmp_path / "s2"))
                await _sent_wait(conn, s2, other, "91", "Approve the van")
                post = next(k for k, w in (await desk._post_waits(conn)).items() if any(x == s2 for x, _ in w))  # fmt: skip
                post = f"{settings.machine}:{post}"
                task = await tasks.start(conn, tasks.Brief(instruction="test"))
                for r in Ledger().ask().rows[1:]:
                    await ledger.append(conn, task, r["type"], r["payload"])
                asked = machine.fold(await ledger.read(conn, task)).open_question
                for key in (f"{settings.machine}:q:{task}:{asked}", f"{settings.machine}:fact:b:Q/9", post):
                    typed = [key, *[""] * 5, "Input", "", "Typed by hand"]
                    g.tabs[desk.ITEMS].append(typed)
                    answer(g, len(g.tabs[desk.ITEMS]) - 1, "Yes", at=at)
                for q, (choice, note, to) in {
                    "Pick the domain": ("acme.shop", "", ""), "Choose the plan": ("Pro", "", ""),
                    "Name the printer": ("Other", "Ink & Co", ""), "Send the budget": ("Not yet", "", ""),
                    "Sign the order": ("", "", "Kim"), "Book the van": ("Dismiss", "", ""),
                    "Approve the logo": ("The blue one", "", ""),
                }.items():  # fmt: skip
                    answer(g, row[q], choice, note, to, at)
                g.tabs[desk.ITEMS][row["Check the copy"]][desk.ITEMS_HEADER.index("Note")] = "Ask Sam too"
                next(f for f in jo["facts"] if f["fact"] == "Q/6")["claim"] = "Check the new copy\nDesk: Jo"
                before = [list(r) for r in g.tabs[desk.ITEMS]]
                await keep()
                heard = await _reports(conn, s)
                written = list(mem.written)
                await keep()  # read again: nothing more
                again = await _reports(conn, s), list(mem.written)
                everywhere = await (await conn.execute(
                    "SELECT count(*) FROM events WHERE type = 'child.reported' AND payload->>'kind' = 'desk'")).fetchone()  # fmt: skip
                return (
                    first,
                    before,
                    heard,
                    written,
                    again,
                    await desk.asks(conn, person="Jo"),
                    await desk.asks(conn),
                    (everywhere[0], machine.fold(await ledger.read(conn, task)).open_question),
                )

        first, before, heard, written, again, left, toms, typed = asyncio.run(go())
        tab = g.ids[desk.ITEMS]
    # The tab, as the standard makes it: first, its header with the formulas, validation on D, E, G, U.
    assert next(iter(g.tabs)) == desk.ITEMS
    assert g.tabs[desk.ITEMS][0] == [*desk.ITEMS_HEADER[:25], *desk.FORMULAS]
    assert [desk.ITEMS_HEADER[r["range"]["startColumnIndex"]] for r in g.rules] == [
        "Urgent",
        "Important",
        "Type",
        "Done",
    ]
    assert len(first) == 8 and all(":fact:a:Q/" in i["Key"] or ":post:" in i["Key"] for i in first.values())
    assert (
        first["Pick the domain"]["Type"] == "Input"
        and first["Pick the domain"]["Context"] == "Recommendation: acme.com"
    )
    assert (first["Choose the plan"]["Type"], first["Choose the plan"]["Options"]) == (
        "Choose",
        "Basic | Pro",
    )
    assert first["Name the printer"]["Links"] == CARD
    # What they wrote stays: answered rows untouched, an unanswered one rewritten in A to R only.
    after = g.tabs[desk.ITEMS]
    s_y = slice(desk.WRITES, desk.WRITES + 7)
    assert [r[s_y] for r in after] == [r[s_y] for r in before]
    changed = [n for n, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert [after[n][desk.ITEMS_HEADER.index("Question")] for n in changed] == ["Check the new copy"]
    assert after[-4:] == before[-4:]  # the typed rows
    # A typed row answers no task, closes no other project's question and reports nowhere.
    assert typed == (7, "q1")  # its question still open
    # The record: four questions closed, each by a decision fact citing its row; two still theirs.
    link = lambda q: f"https://docs.google.com/spreadsheets/d/S1/edit#gid={tab}&range=A{int(first[q]['row'])}"
    closed = {w["old"]: w for _, w in written if w["op"] == "supersede"}
    assert set(closed) == {"Q/1", "Q/2", "Q/3", "Q/7"}
    assert {w["kind"] for w in closed.values()} == {"decision"} and closed["Q/1"]["about"] == [JO]
    assert closed["Q/1"]["source"] == link("Pick the domain") and closed["Q/7"]["source"] == link(
        "Book the van"
    )
    # Each claim and report is the pair: what Jo read on the card, verbatim, then what Jo gave.
    printer = closed["Q/3"]["claim"]
    assert printer.startswith(f"Shown to {JO} ({JO}'s desk, canvas, ") and "\nName the printer" in printer
    assert printer.endswith(f"\n{JO} wrote:\nInk & Co\n{ledger.REACH}") and " decided:" not in printer
    assert f'\n{JO} chose the button "Dismiss".\n' in closed["Q/7"]["claim"]
    texts = sorted(r["text"] for r in heard)
    assert len(texts) == 7 and not any("Typed by hand" in t for t in texts)
    domain = next(t for t in texts if "\nPick the domain" in t)
    assert f"{ledger.REACH}\nIts record, for --from or --answer: report:desk:" in domain
    domain = domain.replace(domain[domain.index("\nIts record"):domain.index("\nRecorded as")], "")
    assert domain.endswith(f'{JO} chose the button "acme.shop".\n{ledger.REACH}\nRecorded as decision fact L/1, '
                           "superseding question Q/1: the record is done, so act on the decision and do not "
                           "supersede it again.")  # fmt: skip
    assert sum("Recorded as decision fact" in t for t in texts) == 4
    gave = lambda q, g: any(f"\n{q}" in t and g in t for t in texts)
    assert gave("Approve the logo", f'{JO} chose the button "The blue one".')
    assert gave("Send the budget", f'{JO} chose the button "Not yet".')
    assert gave("Sign the order", f"{JO} wrote:\nNot mine: ask Kim.")
    assert again == (heard, written)
    assert sorted(r[NEEDED] for r in left) == [
        "Approve the logo",
        "Check the new copy",
        "Send the budget",
        "Sign the order",
    ]
    assert not any(r[NEEDED] in first for r in toms)


def test_a_reask_names_its_gap_and_links_the_earlier_ask_first_in_its_context():
    """Tom, 2026-12-30, 09:21 UTC: "looking forward to see if it causes thrashing of questioning". A note's
    `Again:` line puts the gap and the earlier ask first in the row's Context, on any desk; with none, the
    Context is as it was, and the line itself is not shown again."""
    earlier = "https://yudame.slack.com/archives/D1/p1798619625579599"
    note = f"Build the first slice now?\nThe grant covered two reads, not a build.\nAgain: the answer granted two reads, not a build | {earlier}\nRecommend: build it"
    first, rest, recommend, *_ = desk._lines(note)
    row = lambda n: desk._row("m", "a", "k", datetime(2026, 12, 30, tzinfo=UTC), first, rest, recommend, "", "", note=n)
    context = desk.LAPTOP_HEADER.index("Context")
    assert row(note)[context] == (f"Asked again: the answer granted two reads, not a build (earlier: {earlier})\n"
                                  "The grant covered two reads, not a build.")  # fmt: skip
    assert row("Build the first slice now?")[context] == "The grant covered two reads, not a build."
    assert "Again:" not in rest


def test_a_persons_card_is_input_unless_its_note_says_and_toms_untyped_card_is_still_approve_or_do():
    """Input is set on a person's rows (`asks`), never in `card`, which Tom's Desk shares."""
    note = "Pick the domain\nType: choose\nOptions: a.com | b.com\nRecommend: a.com\nDesk: Jo"
    first, rest, recommend, *_ = desk._lines(note)
    assert (first, rest) == ("Pick the domain", "")
    row = lambda: desk._row("m", "a", "k", datetime(2026, 12, 20, tzinfo=UTC), first, rest, recommend, "", "")
    typed = desk.card(desk._typed(row(), note), TODAY)
    assert (typed[desk.KIND], typed[10], typed[11]) == ("Choose", "a.com | b.com", "a.com")
    plain = desk.card(desk._typed(row(), "Pick the domain"), TODAY)
    assert (plain[desk.KIND], plain[9], plain[10]) == ("Input", "Recommendation: a.com", "")
    toms = desk.card(row(), TODAY)
    assert (toms[desk.KIND], toms[10], toms[9]) == ("Approve", "a.com | Not yet", "")
    assert desk.card(desk._row("m", "a", "k", datetime(2026, 12, 20, tzinfo=UTC), "Do it", "", "", "", ""),
                     TODAY)[desk.KIND] == "Do"  # fmt: skip


def test_with_memory_unreachable_waits_still_make_rows_and_no_desk_is_kept(fresh, tmp_path, monkeypatch):
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    dm = bridges.OPERATOR_CHAT
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{dm}"'))
        Memory({}, down=True).install(monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1"))
                await _sent_wait(
                    conn, s, dm, "90", "Tom: approve the copy\nThe page waits on it.\nRecommend: yes"
                )
                return await desk.asks(conn), await desk.desks(conn, [])

        toms, found = asyncio.run(go())
    assert [r[NEEDED] for r in toms] == ["Tom: approve the copy"] and found == []


def test_a_decision_on_a_held_question_card_is_kept_and_reaches_the_product_room_once(
    fresh, tmp_path, monkeypatch
):
    """A held question's card is no row added by hand: its Decision is handed back by key, reaches the
    session keeping the project's backlog once, and the card is then no longer an ask."""
    from core import db, persona, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "-1001234567890"
    with bridges.operator(tmp_path):
        tom = persona.identity(settings.persona_dir)["operator"]
        (tmp_path / "projects" / "a.toml").write_text(
            SPEC.format(name="a", chats=f'"telegram:{room}"') + f'product_room = "telegram:{room}"\n')  # fmt: skip
        Memory({"a": [{"name": tom, "aliases": [], "facts": [_fact("T/1", "Decide the launch price")]}]}).install(
            monkeypatch)  # fmt: skip

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s1"))
                rows = await desk.asks(conn)
                g = Google()
                await desk.reconcile_items({settings.machine: rows}, g)
                answer(g, 1, "Other", "40 a month")
                decided = await desk.reconcile_items({settings.machine: rows}, g)
                kept = items(g)[0]["Note"]
                await desk.deliver(conn, decided, set(), True)
                await desk.deliver(conn, decided, set(), True)
                return rows, decided, kept, await _reports(conn, s), await desk.asks(conn)

        rows, decided, kept, heard, after = asyncio.run(go())
        key = f"{settings.machine}:fact:a:T/1"
    assert [r[desk.ASK_KEY] for r in rows] == [key]
    assert decided[key]["decision"] == "40 a month" and kept == "40 a month"
    assert [r["text"].split("\n", 1)[1].rsplit("\n", 1)[0] for r in heard] == [
        (
            "Decide the launch price\n\nDecide the launch price\n\nButtons: Done (Proposed) | Not yet | Other | Dismiss\n"
            f"Tom wrote:\n40 a month\n{ledger.REACH}"
        )  # what the canvas showed him
    ]
    assert heard[0]["text"].startswith("Shown to Tom (Tom's Desk, canvas, ")
    assert after == []


# -- cards that stand alone (Tom, #valor-product, 2026-12-29 05:56 UTC voice note) --------------


def test_the_wording_asks_for_a_card_that_stands_alone_and_an_empty_recommendation_when_none():
    """Tom: "numbered or labeled or lettered references to other things are not accessible";
    "if the recommendation is none given ... better to just leave the whole line out"."""
    w = " ".join(desk.WORDING.split())
    assert "never a bare id, number or letter that points at something he cannot see" in w
    assert "P-097" in w and "keep an id only beside its words" in w and "never alone" in w
    assert "two or three short sentences" in w and "name the event that raised it, who, when and where" in w
    assert '"" when the text gives none' in w and "No recommendation was given" not in w


def test_a_session_note_is_worded_its_command_kept_and_its_row_kept_whatever_the_wording_says(
    fresh, tmp_path, monkeypatch
):
    """A note a session wrote as Tom's row used to reach the card as written, bare labels and all:
    now it is worded, with when and where it was raised; its recommendation reworded (Approve
    passes it on), its command as written, and it stays though the call says ask false. A failed
    call leaves it as written, context and all."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    dm = bridges.OPERATOR_CHAT
    word = Wording({
        "go with P-097": {"ask": False, "needed": "Pick which sign-up fix ships first",
                          "context": "Two fixes are ready.\nUntil one ships, sign-ups stay broken.",
                          "recommendation": "Ship the email-link fix first.", "command": "make other"},
    })  # fmt: skip
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{dm}"'))
        Memory({}).install(monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", dm, tmp_path / "s1"))
                await _sent_wait(conn, s, dm, "90", "Tom: P-097 or P-098?\nBoth are ready.\n"
                                 "Recommend: go with P-097\nCommand: `make ship`")  # fmt: skip
                await _sent_wait(
                    conn, s, dm, "91", "Tom: approve the copy\nThe page waits on it.\nRecommend: yes"
                )
                return await desk.asks(conn, word)

        rows = asyncio.run(go())
    by = {r[NEEDED]: dict(zip(desk.LAPTOP_HEADER, r, strict=True)) for r in rows}
    assert "Raised on " in word.asked[0] and "in Tom's DM" in word.asked[0]
    worded = by["Pick which sign-up fix ships first"]
    assert worded["Context"] == "Two fixes are ready.\nUntil one ships, sign-ups stay broken."
    assert worded["Recommendation"] == "Ship the email-link fix first." and worded["Command"] == "make ship"
    unworded = by["Tom: approve the copy"]  # the call failed on it
    assert unworded["Context"] == "The page waits on it." and unworded["Recommendation"] == "yes"


def test_a_held_question_is_worded_and_stays_on_the_desk_whatever_the_wording_says(
    fresh, tmp_path, monkeypatch
):
    from core import db, persona, tasks
    from core.settings import settings
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "-1001234567890"
    word = Wording({"Q1 of the pricing pass": {
        "ask": False, "needed": "Decide the launch price so the page can go up",
        "context": "The launch page needs a price.\nRaised in the product room on 20 Dec.",
        "recommendation": "", "command": ""}})  # fmt: skip
    with bridges.operator(tmp_path):
        tom = persona.identity(settings.persona_dir)["operator"]
        (tmp_path / "projects" / "a.toml").write_text(
            SPEC.format(name="a", chats=f'"telegram:{room}"') + f'product_room = "telegram:{room}"\n')  # fmt: skip
        facts = [_fact("T/1", "Q1 of the pricing pass: the launch price"), _fact("T/2", "Pick the logo")]
        Memory({"a": [{"name": tom, "aliases": [], "facts": facts}]}).install(monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                await tasks.start(conn, session_brief("a", room, tmp_path / "s1"))
                return await desk.asks(conn, word)

        rows = asyncio.run(go())
    by = {r[desk.ASK_KEY].rpartition(":")[2]: dict(zip(desk.LAPTOP_HEADER, r, strict=True)) for r in rows}
    assert set(by) == {"T/1", "T/2"}  # kept, though the call said ask false; the failed one as written
    assert by["T/1"]["Needed"] == "Decide the launch price so the page can go up"
    assert by["T/1"]["Context"] == "The launch page needs a price.\nRaised in the product room on 20 Dec."
    assert by["T/1"]["Recommendation"] == "" and by["T/2"]["Needed"] == "Pick the logo"
    assert any("A question held for Tom" in a for a in word.asked)


def test_a_persons_desk_is_never_worded(fresh, tmp_path, monkeypatch):
    """Someone else's desk shows what was written for them, as written (out of this change's scope)."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "-1001234567890"
    word = Wording(
        {"copy": {"ask": True, "needed": "Reworded", "context": "", "recommendation": "", "command": ""}}
    )
    with bridges.operator(tmp_path):
        (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{room}"'))
        Memory({"a": [{"name": "Kim Lee", "aliases": [], "facts": []}]}).install(monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", room, tmp_path / "s1"))
                await _sent_wait(
                    conn, s, room, "90", "Approve the copy\nThe page waits on it.\nDesk: Kim Lee"
                )
                return await desk.asks(conn, word, person="Kim Lee")

        rows = asyncio.run(go())
    assert [r[NEEDED] for r in rows] == ["Approve the copy"] and word.asked == []


def test_where_tom_answers_is_a_link_or_a_short_name_never_a_rooms_whole_description():
    """Tom's Desk, 2026-12-29: an Answer here cell held a room's whole description."""
    long = "#product-strategy in the client's own Slack: product ideation; items worked in #admin (x). More."
    assert desk._where("slack:T1/C1", long) == "https://slack.com/archives/C1"
    assert desk._where("telegram:-55", long) == "#product-strategy in the client's own Slack"
    assert desk._where("telegram:-55", None) == "its chat"


def test_a_command_means_the_computer_in_the_wording_the_standard_and_the_skill():
    """Tom, 2026-12-30: an item with a command waits at his computer, so the
    wording gives one only when a phone will not do, and Copy means that."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert '"" when a phone will do' in desk.WORDING and "never reaches his phone" in desk.WORDING
    standard = (root / "docs" / "desk-standard.md").read_text()
    copy = next(line for line in standard.splitlines() if line.startswith("| P | Copy |"))
    assert "at a computer" in copy and "no card on their phone" in copy and "address" not in copy
    assert f"**{desk.COMPUTER}**" in standard
    skill = (root / "skills" / "valor" / "skills" / "toms-desk" / "SKILL.md").read_text()
    assert "gets no card on his phone" in skill and f'"{desk.COMPUTER}" tab' in skill


# -- a client's board (docs/plans/a88f49ff-client-board-answers.md) ----------------------------


class Board:
    """A client's desk-standard boards as the project's Google account reads them: each Sheet's
    Items rows (by `ITEMS_HEADER` name), its time zone, and every call with the project it ran as."""

    def __init__(self, rows: dict[str, list[dict]], zone="Asia/Bangkok"):
        self.rows, self.zone, self.calls = rows, zone, []

    def __call__(self, project):
        async def call(resource, method, params, body=None):
            self.calls.append((project, resource, method, dict(params)))
            if resource == ("sheets", "spreadsheets"):
                return {"properties": {"timeZone": self.zone}}
            assert params["range"] == f"'{desk.ITEMS}'!A1:AC"
            header = desk.ITEMS_HEADER
            return {
                "values": [
                    header,
                    *([r.get(h, "") for h in header] for r in self.rows[params["spreadsheetId"]]),
                ]
            }

        return call


def _card(key, answer="", at="", kind="Approve", **more):
    return {"Key": key, "Type": kind, "Title": f"T {key}", "Question": f"Q {key}?", "Answer": answer,
            "Answered at": at, "Answered by": "Eli", "Answered where": "Desk", **more}  # fmt: skip


def _board_specs(tmp_path, room, second=False):
    from tests.test_record import SPEC

    (tmp_path / "projects" / "a.toml").write_text(SPEC.format(name="a", chats=f'"telegram:{room or -1008}"') + (
        'client = "acme"\ngoogle = "ops@acme.example"\n' + (f'product_room = "telegram:{room}"\n' if room else "")))  # fmt: skip
    if second:
        (tmp_path / "projects" / "c.toml").write_text(
            SPEC.format(name="c", chats='"telegram:-1009"') + 'client = "other"\ngoogle = "ops@other.example"\n')  # fmt: skip


SINCE = "2026-12-29 11:20 UTC"  # as `memory.facts_read` gives a fact's since (`memory/facts.py` `day`)


def test_a_client_boards_answers_since_its_fact_reach_the_product_room_once_read_as_the_client(
    fresh, tmp_path, monkeypatch
):
    """Each answer on a card since the board's fact, of every kind, reaches the product room's session
    once, a changed one again; the board is only read, and only as the client's account."""
    from core import db, tasks, workspace
    from tests import bridges
    from tests.test_record import SPEC, session_brief

    room = "-1001234567890"
    rows = [
        _card("E1", "Grant both read grants", "2026-12-30T02:00:00.123Z"),
        _card("E2", "Brent first", "2026-12-29T12:00Z", kind="Choose"),
        _card(
            "E3", "Other", 46385.8, kind="Input", Note="Ask Ron first"
        ),  # 2026-12-29 19:12 in Bangkok, 12:12 UTC
        _card("E4", "", "2026-12-30T01:00:00Z", **{"Hand to": "Ron"}),
        _card("E5", "Approve", "2026-12-29T04:00:00Z"),  # same day, before the since minute
        _card("E6", "Approve", 46385.5),  # 2026-12-29 12:00 in Bangkok, 05:00 UTC: before
        _card("E7", "Dismiss", ""),  # carried over with no time
        _card("E8", "Approve", "2026-12-30T03:00:00Z", Closed="2026-12-30: settled elsewhere"),
        _card("E9", "", ""),  # open
        _card("E10", "Done", "2026-12-30T03:00:00Z", kind="FYI"),
        _card("E10.t", "Dismiss", "2026-12-30T03:00:00Z", kind="Task"),
        _card("E11", "Approve", "yesterday, by phone"),  # not a time: passed on, not dropped
    ]
    board = Board({"B1": rows})
    with bridges.operator(tmp_path):
        _board_specs(tmp_path, room)
        # The client's first project by name names no product room: the one that does hears it.
        (tmp_path / "projects" / "a.toml").rename(tmp_path / "projects" / "b.toml")
        b = (tmp_path / "projects" / "b.toml").read_text().replace('name = "a"', 'name = "b"')
        (tmp_path / "projects" / "b.toml").write_text(b)
        (tmp_path / "projects" / "a.toml").write_text(
            SPEC.format(name="a", chats='"telegram:-1007"') + 'client = "acme"\ngoogle = "ops@acme.example"\n')  # fmt: skip
        Memory({"b": [{"name": "Eli Park", "aliases": [],
                       "facts": [_fact("L/1", "B1", kind="board", since=SINCE)]}]}).install(monkeypatch)  # fmt: skip

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("b", room, tmp_path / "s1"))
                await desk.pass_on(conn, workspace.Spec.all(), google=board)
                await desk.pass_on(conn, workspace.Spec.all(), google=board)
                once = await _reports(conn, s)
                rows[1]["Answer"] = "Ron first"
                await desk.pass_on(conn, workspace.Spec.all(), google=board)
                return once, await _reports(conn, s)

        once, again = asyncio.run(go())
    link = "\nhttps://docs.google.com/spreadsheets/d/B1/edit"

    def pair(n, at, gave):
        """What Eli read on card n and gave on it, verbatim: a button's label, or their words."""
        gave = f'Eli Park chose the button "{gave}".' if not gave.startswith("wrote:") else f"Eli Park {gave}"
        kind = next(r["Type"] for r in rows if r["Key"] == f"E{n}")
        buttons = {"Approve": "Approve | Not yet | ", "Input": ""}.get(kind, "")
        box = "Your answer: a text box, or Other | Dismiss" if kind == "Input" else f"Buttons: {buttons}Other | Dismiss"
        return f"Shown to Eli Park (their board, {at}):\nT E{n}\n\nQ E{n}?\n\n{box}\n{gave}\n{ledger.REACH}{link}"

    # Each report names its record, for the session to act --from (`record.answer_pair`).
    assert all(r["text"].rsplit("\n", 1)[1].startswith("Its record, for --from or --answer: report:desk-board:B1:")
               and r["text"].rsplit("\n", 1)[1].endswith(r["about_key"]) for r in once)  # fmt: skip
    once = [{**r, "text": r["text"].rsplit("\n", 1)[0]} for r in once]
    assert sorted(r["text"] for r in once) == sorted([
        pair(1, "2026-12-30T02:00:00.123Z", "Grant both read grants"),  # the button's words, never "Approved: ..."
        pair(2, "2026-12-29T12:00Z", "Brent first"),
        pair(3, "46385.8", "wrote:\nAsk Ron first"),
        pair(4, "2026-12-30T01:00:00Z", "wrote:\nNot mine: ask Ron."),
        pair(11, "yesterday, by phone", "Approve"),
    ])  # fmt: skip
    assert len(again) == len(once) + 1 and '"Ron first".' in again[-1]["text"]
    assert {p for p, *_ in board.calls} == {"a"}  # the client's first project, its account
    assert {(r, m) for _, r, m, _ in board.calls} == {
        (("sheets", "spreadsheets"), "get"),
        (desk.VALUES, "get"),
    }
    assert all(
        p.get("valueRenderOption") == "UNFORMATTED_VALUE" for _, r, _, p in board.calls if r == desk.VALUES
    )


def test_a_board_answer_with_no_product_room_reaches_the_operator_session_and_another_clients_board_its_own_account(
    fresh, tmp_path, monkeypatch
):
    """With no product room, the operator chat's session hears it; each client's board is read as that
    client's account only."""
    from core import db, intake, workspace
    from tests import bridges
    from tests.test_record import SPEC

    board = Board({"B1": [_card("E1", "Approve", "2026-12-30T02:00:00Z")], "B2": []}, zone="UTC")
    with bridges.operator(tmp_path):
        _board_specs(tmp_path, "", second=True)
        (tmp_path / "projects" / "o.toml").write_text(
            SPEC.format(name="o", chats=f'"telegram:{bridges.OPERATOR_CHAT}"')
        )
        Memory({
            "a": [{"name": "Eli Park", "aliases": [], "facts": [_fact("L/1", "B1", kind="board", since=SINCE)]}],
            "c": [{"name": "Eli Park", "aliases": [], "facts": [_fact("L/2", "B2", kind="board", since=SINCE)]}],
        }).install(monkeypatch)  # fmt: skip

        async def go():
            async with await db.connect(fresh) as conn:
                await desk.pass_on(conn, workspace.Spec.all(), google=board)
                return await _reports(conn, await intake.operator_session(conn))

        heard = asyncio.run(go())
    by = {p["spreadsheetId"]: who for who, r, _, p in board.calls if r == desk.VALUES}
    assert by == {"B1": "a", "B2": "c"}
    assert [r["text"].split("\n")[:4] for r in heard] == [
        ["Shown to Eli Park (their board, 2026-12-30T02:00:00Z):", "T E1", "", "Q E1?"]
    ]


def test_a_board_is_never_a_desk_keep_writes(fresh, tmp_path, monkeypatch):
    """A board's canvas tab is also named Desk: a person with a board and a desk has only the desk
    among `keep`'s desks, and the board only among `boards`."""
    from core import db, workspace
    from tests import bridges

    with bridges.operator(tmp_path):
        _board_specs(tmp_path, "-1001")
        Memory({"a": [{"name": "Eli Park", "aliases": [], "facts": [
            _fact("L/1", "B1", kind="board", since=SINCE), _fact("L/2", "S9", kind="desk")]}]}).install(monkeypatch)  # fmt: skip

        async def go():
            async with await db.connect(fresh) as conn:
                specs = workspace.Spec.all()
                return await desk.desks(conn, specs), await desk.boards(conn, specs)

        desks, boards = asyncio.run(go())
    assert [d[1] for d in desks] == ["S9"] and [b[1] for b in boards] == ["B1"]


def test_board_times_read_as_utc():
    from zoneinfo import ZoneInfo

    bkk, utc = ZoneInfo("Asia/Bangkok"), ZoneInfo("UTC")
    at = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    assert desk._moment("2026-12-29 11:20 UTC", utc) == datetime(2026, 12, 29, 11, 20, tzinfo=UTC)
    assert desk._moment("2026-12-29", utc) == datetime(2026, 12, 29, tzinfo=UTC)
    assert desk._moment("2026-12-29T12:00:00.363Z", bkk) == at.replace(microsecond=0)
    assert desk._moment("2026-12-29T12:00Z (approx.)", bkk) == at
    assert desk._moment("46385.5", utc) == at and desk._moment("46385.5", bkk) == at.replace(hour=5)
    assert desk._moment("yesterday", bkk) is None


def _canvas_sheet(tabs: dict[str, list], canvases: set[str]) -> Google:
    g = Google(sheet="S", tabs=tabs)
    g.canvases = set(canvases)
    return g


def _order(g: Google) -> list[tuple[str, str]]:
    """Each tab and its kind, a hidden one marked so."""
    return [(t, ("canvas" if t in g.canvases else "grid") + (", hidden" if g.ids[t] in g.hidden else ""))
            for t in g.tabs]  # fmt: skip


@pytest.mark.parametrize(
    "tabs, canvases, after",
    [
        # Before the standard: a canvas Gemini named "Cards" over the old grid "Desk"; the pass adds Items.
        ({"Cards": [], "Desk": []}, {"Cards"},
         [("Desk", "canvas"), ("Items", "grid"), ("Desk (old)", "grid, hidden")]),
        # On the standard, the canvas behind its data.
        ({"Items": [list(desk.ITEMS_HEADER)], "Canvas 1": []}, {"Canvas 1"},
         [("Desk", "canvas"), ("Items", "grid")]),
        # Moved by hand to the standard, old tabs kept: the canvas named Desk is the one, already first;
        # the old canvas and grid hidden, not deleted.
        ({"Desk": [], "Items": [list(desk.ITEMS_HEADER)], "Cards (old)": [], "Desk (old)": []},
         {"Desk", "Cards (old)"},
         [("Desk", "canvas"), ("Items", "grid"), ("Cards (old)", "canvas, hidden"), ("Desk (old)", "grid, hidden")]),
        # No canvas yet: nothing moved.
        ({"Desk": []}, set(), [("Items", "grid"), ("Desk", "grid")]),
    ],
)  # fmt: skip
def test_a_persons_desk_has_its_canvas_named_desk_and_first_on_every_pass(tabs, canvases, after):
    """Tom, #valor-dev, 2026-12-30: the canvas tab first on everyone's desk sheet, "when you set up and
    adjust people's desk sheets", named better than "Cards"; and old tabs hidden, the expectation for
    every desk (Tom, 2026-12-30)."""
    g = _canvas_sheet(tabs, canvases)
    run(desk.write_items(None, "S", JO, [], g))
    assert _order(g) == after
    sent = len(g.writes)
    run(desk.front("S", g))  # right now: read, nothing sent
    assert g.writes[sent:] == ["sheets get"]


def test_two_new_canvases_are_left_as_they_are():
    g = _canvas_sheet({"Items": [list(desk.ITEMS_HEADER)], "A": [], "B": []}, {"A", "B"})
    run(desk.front("S", g))
    assert _order(g) == [("Items", "grid"), ("A", "canvas"), ("B", "canvas")]


def _client(tmp_path, people: dict[str, list[dict]], monkeypatch):
    from tests.test_record import SPEC

    for name in people:
        (tmp_path / "projects" / f"{name}.toml").write_text(
            SPEC.format(name=name, chats='"telegram:-1001"') + 'client = "acme"\n')  # fmt: skip
    return Memory(people).install(monkeypatch)


@pytest.mark.parametrize("asked", ["Jo", "park", "JO PARK", "  jo   park ", "Joey", "Parks"])
def test_any_whole_part_of_a_persons_name_or_alias_finds_their_desk(fresh, tmp_path, monkeypatch, asked):
    """Observed 2026-12-29 on a client's Mac: `desk rows` with a first name answered "nothing waits on
    them" and needed the full name. Any whole part of a name or alias finds the person, as
    `valor-record person` does, plurals folded the same way."""
    from core import db, tasks
    from tests import bridges
    from tests.test_record import session_brief

    with bridges.operator(tmp_path):
        jo = {"name": JO, "aliases": ["Joey"], "facts": [_fact("Q/1", "Pick the domain\nDesk: Jo Park")]}
        _client(tmp_path, {"a": [jo]}, monkeypatch)
        sheets = Sheets()

        async def go():
            async with await db.connect(fresh) as conn:
                s = await tasks.start(conn, session_brief("a", "-1001", tmp_path / "s"))
                await _sent_wait(conn, s, "-1001", "90", f"Approve the logo\nDesk: {JO}")
                shown = await desk.rows(conn, "a", asked)
                sheet = await desk.open_desk(conn, "a", asked, "F", None, TODAY, google=sheets)
                return shown, sheet, await desk.open_desk(conn, "a", asked, "F", None, TODAY, google=sheets)

        shown, sheet, again = asyncio.run(go())
    assert sorted(r[NEEDED] for r in shown) == ["Approve the logo", "Pick the domain"]
    assert sheet == again == "S1" and sheets.made[0]["name"] == f"{JO}'s desk"


def test_a_name_fitting_two_people_across_the_clients_projects_names_both(fresh, tmp_path, monkeypatch):
    """Two Jos, one in each of a client's projects: neither is picked; the error names both. A word only
    in a claim, or only filler words, finds no one."""
    from core import db
    from tests import bridges

    with bridges.operator(tmp_path):
        lee = {"name": "Jo Lee", "aliases": [], "facts": [_fact("R/1", "Runs the Park Street site", "role")]}
        _client(tmp_path, {"a": [{"name": JO, "aliases": [], "facts": []}], "b": [lee]}, monkeypatch)

        async def go():
            async with await db.connect(fresh) as conn:
                with pytest.raises(LookupError) as two:
                    await desk.rows(conn, "a", "jo")
                with pytest.raises(LookupError) as opened:
                    await desk.open_desk(conn, "b", "Jo", "F", None, TODAY, google=Sheets())
                return (
                    two,
                    opened,
                    [await desk._person(conn, desk._group("a"), q) for q in ("street", "the of")],
                )

        two, opened, none = asyncio.run(go())
    assert str(two.value) == "'jo' fits more than one person: Jo Lee, Jo Park; name one"
    assert "Jo Lee, Jo Park" in str(opened.value)
    assert none == [("street", {}), ("the of", {})]


@pytest.mark.parametrize(
    "held, role, added",
    [
        ([], "writer", 1),  # live, never shared: shared now
        ([{"emailAddress": "Jo@Acme.example", "role": "commenter", "type": "user"}], "writer", 0),  # raised
        ([{"emailAddress": "JO@acme.example", "role": "writer", "type": "user"}], "writer", 0),  # kept
        ([{"emailAddress": "jo@acme.example", "role": "owner", "type": "user"}], "owner", 0),  # never lowered
    ],
)
def test_email_shares_a_live_desk_as_a_writer_and_never_lowers_a_role(
    fresh, tmp_path, monkeypatch, held, role, added
):
    """Observed 2026-12-29: `desk open --email` on a live desk returned it unshared, and the session
    shared it through the Drive API. The address is made a writer (the canvas writes need it): added
    when it holds no role, raised from commenter, left as a writer or owner, in any case."""
    from core import db
    from tests import bridges

    with bridges.operator(tmp_path):
        _client(tmp_path, {"a": [{"name": JO, "aliases": [], "facts": []}]}, monkeypatch)
        sheets = Sheets()

        async def go():
            async with await db.connect(fresh) as conn:
                sheet = await desk.open_desk(conn, "a", "Jo", "F", None, TODAY, google=sheets)
                sheets.shared += [{**p, "fileId": sheet} for p in held]
                again = await desk.open_desk(conn, "a", "Jo", "F", "jo@acme.example", TODAY, google=sheets)
                with_answer = await desk.open_desk(
                    conn, "a", "Jo", "F", "jo@acme.example", TODAY, google=sheets, answer="Reply by email"
                )
                return sheet, again, with_answer

        sheet, again, with_answer = asyncio.run(go())
    assert sheet == again == with_answer == "S1" and len(sheets.made) == 1
    assert len(sheets.shared) == len(held) + added  # once, though asked twice
    assert [p["role"] for p in sheets.shared] == [role]
    assert all(p.get("sendNotificationEmail") is False for p in sheets.shared[len(held) :])


def test_a_notes_recommendation_and_alternative_are_its_cards_two_buttons():
    """Tom, 2027-01-01: each button says what it does. The writer's `Alternative:` line, else the wording
    call's, is the second button beside the recommendation; with none stated it is Not yet; a `|` in
    either stays one button."""
    since = datetime(2027, 1, 1, 9, tzinfo=UTC)

    def buttons(note, said=None, person=False):
        first, rest, recommend, cmd, rank = desk._lines(note)
        r = desk._row("m", "p", "post:x", since, first, rest, recommend, cmd, None, rank, said=said, note=note)
        if person:
            desk._typed(r, note)
        c = dict(zip(desk.ITEMS_HEADER, desk.card(r, TODAY)))
        return c["Type"], c["Options"], c["Proposed"], rest

    note = "Decide on the guard\nNothing like it has happened.\nRecommend: Accept the risk, no guard\n"
    assert buttons(note + "Alternative: Build the guard") == (
        "Approve", "Accept the risk, no guard | Build the guard", "Accept the risk, no guard",
        "Nothing like it has happened.")  # fmt: skip
    assert buttons(note)[1] == "Accept the risk, no guard | Not yet"
    worded = {"recommendation": "Accept the risk, no guard", "alternative": "Build the guard now", "type": "Approve"}
    assert buttons(note, worded)[1] == "Accept the risk, no guard | Build the guard now"
    assert buttons(note + "Alternative: Build the guard", worded)[1] == "Accept the risk, no guard | Build the guard"
    assert buttons(note + "Alternative: Build it | or not")[1] == "Accept the risk, no guard | Build it / or not"
    # A person's desk: the same two buttons; their note's own Options lines win.
    assert buttons(note + "Alternative: Build the guard", person=True)[:2] == (
        "Approve", "Accept the risk, no guard | Build the guard")
    assert buttons(note + "Alternative: Build the guard\nType: Choose\nOptions: A | B", person=True)[:2] == (
        "Choose", "A | B")
    assert buttons("Tell me the date\nIt is for the launch.", person=True)[0] == "Input"


def test_an_approve_card_with_nothing_recommended_is_answered_in_words():
    r = dict.fromkeys(desk.LAPTOP_HEADER, "") | {"Needed": "Decide", "Type": "Approve", "Priority": "2"}
    c = dict(zip(desk.ITEMS_HEADER, desk.card(list(r.values()), TODAY)))
    assert (c["Type"], c["Options"], c["Proposed"]) == ("Input", "", "")
    assert desk.choices(c) == []
