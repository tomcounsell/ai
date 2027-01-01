"""An answer is the words shown to the person and the words or choice they
gave, verbatim, with who and when; only that is their decision, and it
covers only its words (Tom, Slack DM thread 1798619625.579599,
2026-12-30, 08:47 UTC; docs/plans/d985751b-verbatim-answers.md). The
record (`core/ledger.py` `said`, `heard`), an answered row's pair
(`core/desk.py`), and the rule as each session reads it. Live spend: none."""

import pathlib

import pytest

from core import desk, ledger

pytestmark = pytest.mark.spend(usd=0)
REPO = pathlib.Path(__file__).resolve().parent.parent


def test_the_record_is_both_texts_verbatim_with_who_how_and_when_and_says_only_they_are_decided():
    shown = "Pick the host?\n\n  two lines, kept as they are  \n\nValor recommends: the cheap one"
    by_button = ledger.heard(
        ledger.said(shown, "Cheap", chose=True, by="Jo", via="Jo's desk, canvas", at="2026-12-30")
    )
    assert by_button == (f"Shown to Jo (Jo's desk, canvas, 2026-12-30):\n{shown}\n"
                         f'Jo chose the button "Cheap".\n{ledger.REACH}')  # fmt: skip
    wrote = ledger.heard(ledger.said(shown, "neither,\nask Kim", chose=False, by="Jo", via="chat", note=""))
    assert wrote.endswith(
        "\nJo wrote:\nneither,\nask Kim\nOnly these words are decided; anything more is not approved: ask again."
    )
    reacted = ledger.heard(
        ledger.said(shown, ":+1:", chose=False, reacted=True, by="Tom", via="slack reaction")
    )
    assert "\nTom reacted :+1:.\n" in reacted
    spoken = ledger.heard(ledger.said("[0:01] Valor (spoke): Ship it?", "[0:02] Tom (spoke): yes", chose=False,
                                      spoken=True, by="Tom", via="Meet call, as transcribed"))  # fmt: skip
    assert "\nTom said, as transcribed:\n[0:02] Tom (spoke): yes\n" in spoken
    noted = ledger.heard(ledger.said(shown, "Cheap", chose=True, by="Jo", via="", note="by Friday",
                                     cut=["Context"], cut_at=600))  # fmt: skip
    assert noted.startswith("Shown to Jo:\n") and "\nJo also wrote:\nby Friday\n" in noted
    assert "\nThe card cut Context at 600 characters; the rest was behind Open the thread.\n" in noted


def item(**cells) -> dict[str, str]:
    return dict.fromkeys(desk.ITEMS_HEADER, "") | {
        "Key": "m:q:t1:q1", "Type": "Approve", "Question": "Grant both reads?", "Context": "A start read and a finish read.",
        "Proposed": "Grant both reads", "Options": "Grant both reads | Not yet", "Asked since": "2026-12-29 10:00",
        "Title": "Grant both reads", "Then": "the grader is built next",
    } | cells  # fmt: skip


@pytest.mark.parametrize(
    ("cells", "gave", "chose", "note"),
    [
        ({"Answer": "Grant both reads", "Answered where": "Slack"}, "Grant both reads", True, ""),  # a tap: its words
        ({"Answer": "Not yet", "Answered where": "Slack"}, "Not yet", True, ""),
        (
            {"Answer": "Grant both reads", "Answered where": "Desk"},
            "Grant both reads",
            True,
            "",
        ),  # the canvas button
        (
            {"Answer": "Grant both reads", "Note": "only the start one"},
            "Grant both reads",
            True,
            "only the start one",
        ),
        ({"Answer": "Other", "Note": "start read only"}, "start read only", False, ""),
        ({"Hand to": "Kim"}, "Not mine: ask Kim.", False, ""),
    ],
    ids=["tap-approve", "tap-no", "canvas-button", "button-and-note", "other", "hand-to"],
)
def test_an_answered_rows_pair_is_what_its_path_showed_and_the_button_or_words_given_never_approved_words(
    cells, gave, chose, note
):
    """A tap records the Slack card's words; any other answer what the canvas showed, its Title, Copy and Then
    (often what an approval leads to) included (docs/desk-standard-prompt.txt, The card)."""
    said = desk.said_of(item(**cells, **{"Answered by": "Tom", "Answered at": "2026-12-29T14:20:00Z"}))
    assert (said["gave"], said["chose"], said["note"]) == (gave, chose, note)
    if cells.get("Answered where") == "Slack":
        assert said["shown"] == (
            "Grant both reads?\n\nA start read and a finish read.\n\nValor recommends: Grant both reads\n\n"
            "Buttons: Grant both reads | Not yet"
        )
    else:
        assert said["shown"] == (
            "Grant both reads\n\nGrant both reads?\n\nA start read and a finish read.\n\n"
            "Buttons: Grant both reads (Proposed) | Not yet | Other | Dismiss\n\nThen: the grader is built next"
        )
    assert "Approved" not in ledger.heard(said)


def test_one_answer_by_two_paths_is_one_identity_and_another_answer_is_another():
    tapped = item(Answer="Grant both reads", **{"Answered where": "Slack"})
    assert desk.identity(tapped) == desk.identity(
        item(Answer="Grant both reads", **{"Answered where": "Desk"})
    )
    assert desk.identity(tapped) != desk.identity(item(Answer="Not yet"))
    assert desk.identity(tapped) != desk.identity(
        item(Answer="Grant both reads", **{"Asked since": "2026-12-30 10:00"})
    )


def test_the_canvas_shows_an_input_cards_text_box_and_a_choose_cards_options_with_its_copy():
    typed = desk.canvas_shown(item(Type="Input", Options="", Proposed="", Title="", Then="", Copy="brew install x"))
    assert typed.endswith("brew install x\n\nYour answer: a text box, or Other | Dismiss")
    chosen = desk.canvas_shown(item(Type="Choose", Options="Ink & Co | Paper Ltd", Proposed="Paper Ltd", Then=""))
    assert chosen.endswith("Buttons: Ink & Co | Paper Ltd (Proposed) | Other | Dismiss")
    done = desk.canvas_shown(item(Type="Do", Options="", Proposed="Done", Then=""))
    assert done.endswith("Buttons: Done (Proposed) | Not yet | Other | Dismiss")


def read(path: str) -> str:
    return " ".join((REPO / path).read_text().split())


def test_the_rule_is_written_where_each_session_reads_it_and_the_old_widening_sentence_is_gone():
    conduct = read("persona/conduct.md")
    assert "accepts the rest of the approach your question set out; build all of it" not in conduct
    for words in (
        "An answer is the words the person was shown and the button, option or words they gave, together and verbatim",
        "It covers only what its chosen button, option or words state.",
        "Choosing an option covers that option's own stated text, and is not asked again.",
        "Granting a permission or approving a recommendation does not approve a build",
        "Work that needs more than the words cover is a gap: name it, do not count it as approved, and ask that person again plainly, or put it on their desk",
        "`Again: <the gap> | <link to the earlier ask>`",
        "`fact add --kind decision --about NAME --answer ROW`",
    ):
        assert words in conduct, words
    assert "--kind ask|decision|owed" not in conduct
    converse = read("skills/sdlc/converse.md")
    assert (
        "Accepted: <your recommendation" not in converse
        and "act answer` holding your answers and the chat's" not in converse
    )
    assert '--text "<its read-back>"' not in converse
    for words in (
        '`valor-record act answer` that task with `--from <the reaction\'s record> --by tom --via "slack reaction :+1:"`',
        "a person's answer given as `--text` is refused",
        "answer each in that turn with `valor-record act answer --from <its call record>`",
        "recorded as yours, never as their decision",
        "and so is `--text` beside `--from`",
        "**An answer covers only its words.**",
        "add `--from <record>`: its Brief carries their answer verbatim and goes no further. A new request starts without it.",
    ):
        assert words in converse, words
    skill = read("skills/valor/skills/toms-desk/SKILL.md")
    assert 'Tom decided: <text>": "Approved: <the action>"' not in skill
    for words in (
        "One decision per card, so one tap answers one thing.",
        "a tap on a grant approves the grant, not a build the context describes",
        '`Tom chose the button "<label>".`',
        "**The gap is not approved.**",
        "Asked again: <the gap> (earlier: <link>)",
    ):
        assert words in skill, words


def test_the_call_report_asks_for_the_call_record_never_the_read_back_as_toms_words():
    from core import call

    source = (REPO / "core" / "call.py").read_text()
    assert '--text "<its read-back>"' not in source and "--from <its call record>" in source
    assert "--answer call:<call task>/<its read-back's effect>" in source
    assert callable(call.Call._pair)
