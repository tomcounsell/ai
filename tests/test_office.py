"""The "At the office" Sheet (`core/office.py`): rows the watch adds and
closes, rows a session adds, and the open list in the restart event.
Google is a stand-in holding the Sheet's values and the event's
description. Live spend: none."""

import asyncio
from datetime import date

from core import office, restart

TODAY, LATER = date(2026, 12, 14), date(2026, 12, 18)
CHROME = "Google Chrome is not open: at the Mac, open Google Chrome"
LOGIN = "nobody is logged in: at the Mac, log in"
SETUP = "Restarts one Mac at a time with Tom in the room.\n\nONE-TIME SETUP: ..."


class Google:
    """The Sheet (header and rows) and the event's description; each write."""

    def __init__(self, rows=(), description=SETUP):
        self.values = [office.HEADER, *map(list, rows)]
        self.description = description
        self.writes: list[str] = []

    async def __call__(self, resource, method, params, body):
        if resource == office.VALUES:
            assert params["spreadsheetId"] == office.SHEET
            if method == "get":
                return {"values": self.values[1:]} if len(self.values) > 1 else {}
            assert method == "update" and params["valueInputOption"] == "RAW"
            self.values = body["values"]
        else:
            assert resource == office.EVENTS and params["eventId"] == restart.EVENT
            if method == "get":
                return {"description": self.description}
            assert method == "patch" and params["sendUpdates"] == "none"
            self.description = body["description"]
        self.writes.append(f"{resource[0]} {method}")
        return {}

    @property
    def rows(self):
        return self.values[1:]


def run(coro):
    return asyncio.run(coro)


def test_a_new_need_is_a_to_do_row_with_its_step_and_why_and_unchanged_needs_write_nothing():
    g = Google()
    run(office.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    assert g.rows == [
        ["Valor the Alpha", "open Google Chrome", "Google Chrome is not open", "to do", "2026-12-14", "", "",
         f"Valor the Alpha:{CHROME}"],
    ]  # fmt: skip
    assert g.writes == ["sheets update", "calendar patch"]
    run(office.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert g.writes == ["sheets update", "calendar patch"]


def test_a_cleared_need_is_marked_done_and_kept_and_a_changed_one_closes_the_old_row():
    g = Google()
    run(office.reconcile({"Valor the Alpha": [CHROME, LOGIN]}, TODAY, g))
    run(office.reconcile({"Valor the Alpha": [LOGIN.replace("log in", "log in as valorengels")]}, LATER, g))
    assert [(r[1], r[3], r[5]) for r in g.rows] == [
        ("open Google Chrome", "done", "2026-12-18"),
        ("log in", "done", "2026-12-18"),
        ("log in as valorengels", "to do", ""),
    ]


def test_a_mac_not_passed_and_rows_a_session_or_tom_added_are_never_closed():
    tom = ["Valor the Bravo", "plug in the display", "", "to do", "2026-12-13", "", "", ""]
    hand = [
        "Valor the Alpha",
        "approve the prompt",
        "why",
        "to do",
        "2026-12-13",
        "",
        "https://x/p1",
        "hand:1",
    ]
    g = Google([tom, hand])
    run(office.reconcile({"Valor the Bravo": [CHROME]}, TODAY, g))
    run(office.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.rows[0] == tom and g.rows[1] == hand
    assert g.rows[2][0] == "Valor the Bravo" and g.rows[2][3] == "done"
    # Bravo not read this run (unreachable): its open row stands.
    run(office.reconcile({"Valor the Bravo": [LOGIN]}, LATER, g))
    run(office.reconcile({"Valor the Alpha": []}, LATER, g))
    assert g.rows[3][1] == "log in" and g.rows[3][3] == "to do"


def test_a_row_deleted_or_marked_done_by_hand_while_its_need_stands_comes_back():
    g = Google()
    run(office.reconcile({"Valor the Alpha": [CHROME]}, TODAY, g))
    g.values = [office.HEADER]
    run(office.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[4] for r in g.rows] == ["2026-12-18"]
    g.values[1][3] = "Done"
    run(office.reconcile({"Valor the Alpha": [CHROME]}, LATER, g))
    assert [r[3] for r in g.rows] == ["Done", "to do"]


def test_the_event_keeps_its_own_text_and_carries_the_link_and_only_open_rows_grouped_by_mac():
    g = Google()
    run(office.reconcile({"Valor the Alpha": [CHROME, LOGIN], "Valor the Bravo": [CHROME]}, TODAY, g))
    run(office.reconcile({"Valor the Alpha": [CHROME], "Valor the Bravo": [CHROME]}, TODAY, g))
    assert g.description == (
        f"{SETUP}\n\n{office.MARK}\n{office.URL}\n\n"
        "Valor the Alpha:\n- open Google Chrome (Google Chrome is not open)\n\n"
        "Valor the Bravo:\n- open Google Chrome (Google Chrome is not open)"
    )
    run(office.reconcile({"Valor the Alpha": [], "Valor the Bravo": []}, LATER, g))
    assert g.description == f"{SETUP}\n\n{office.MARK}\n{office.URL}\n\nNothing open."
    # Already current: not patched again.
    writes = len(g.writes)
    run(office.reconcile({"Valor the Alpha": []}, LATER, g))
    assert len(g.writes) == writes


def test_a_row_a_session_adds_carries_its_thread_reaches_the_event_and_done_takes_it_off():
    g = Google()
    first = run(office.add("Valor the Pirate", "System Settings > Privacy & Security > Full Disk Access, turn "
                           "on Valor", "the backup cannot read Mail", "https://yudame.slack.com/archives/D1/p1",
                           TODAY, g))  # fmt: skip
    second = run(office.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    assert (first, second) == ("hand:1", "hand:2")
    assert g.rows[0][6] == "https://yudame.slack.com/archives/D1/p1" and g.rows[0][3] == "to do"
    assert "Valor the Pirate:\n- System Settings > Privacy & Security > Full Disk Access" in g.description
    assert run(office.done("hand:1", LATER, g)) is True
    assert g.rows[0][3:6] == ["done", "2026-12-14", "2026-12-18"]
    assert "Full Disk Access" not in g.description and "eject the disk" in g.description
    assert run(office.done("hand:1", LATER, g)) is False
    # A watch reconcile leaves both alone.
    run(office.reconcile({"Valor the Pirate": []}, LATER, g))
    assert [r[3] for r in g.rows] == ["done", "to do"]


def test_tom_editing_the_sheet_reaches_the_event_at_the_next_reconcile():
    g = Google()
    run(office.add("Valor the Pirate", "eject the disk", "it is full", "", TODAY, g))
    g.values[1][3] = "done"
    run(office.reconcile({}, LATER, g))
    assert g.description.endswith("Nothing open.")
