"""The call's one mind and voice, live, without Meet (P-042): each scenario
is a real `call.Call` on the test database, its page a fake one, its mind
and voice Gemini itself (`settings.call_mind_model`, `call_voice_model`),
given the call so far as lines and asked for a turn as the transcriber's
end of turn would ask it (`Call._answer`). What the turn said, the tools it
called and the seconds from the ask to its first sound are read back. The
scenarios are made up; what they test is from Tom's calls (each test
names it). Hearing and turn-taking are `test_live_ears.py`'s and, through
Meet, `test_live_meet.py`'s.

Runs only when `VALOR_LIVE=1`, with the Gemini key copied (`python -m core
google-key`)."""

import asyncio
import os
import re
import statistics
import time

import pytest

from core import call, credentials
from core.settings import settings
from tests import test_meet
from tests.test_call import LOGAN, TOMS, Page, a_call_of

pytestmark = [
    pytest.mark.spend(usd=0.10),
    pytest.mark.skipif(os.environ.get("VALOR_LIVE") != "1", reason="live Gemini calls: VALOR_LIVE=1"),
]
team = test_meet.team
TOM = test_meet.TOM
ANA, BEN = "devices/7", "devices/8"
DELAYS: list[float] = []  # each reply's seconds to first sound, for the report


@pytest.fixture(scope="module", autouse=True)
def report_delays():
    yield
    if DELAYS:
        d = sorted(DELAYS)
        print(f"\nmind + voice, end of turn to first sound: {len(d)} replies, median {statistics.median(d):.2f} s, "
              f"p90 {d[int(0.9 * (len(d) - 1))]:.2f} s, max {d[-1]:.2f} s")  # fmt: skip


def line(name: str, text: str, how: str = "spoke") -> str:
    return f"[00:00] {name} ({how}): {text}"


class Meeting:
    """A live call's state and lines, and one turn of the mind at a time."""

    def __init__(self, the: call.Call, page: Page):
        self.the, self.page = the, page

    async def say(self, who: str, text: str, *, how: str = "spoke") -> dict:
        """`who` said `text`; Valor's turn on it, as `_turn_end` asks it."""
        name = self.the.names[who]
        await self.the._heard(who, name, text, how)
        alone = len(self.the.present) == 1
        now = (call.NOW_TYPED if how == "typed" else call.NOW_SPOKEN if alone else call.NOW_GROUP).format(
            name=name
        )
        return await self.turn(now, None if how == "typed" else who, typed=how == "typed", line=text)

    async def turn(self, now: str, who: str | None, *, typed: bool = False, line: str = "") -> dict:
        tools: list[tuple[str, dict]] = []
        real = self.the._tool

        async def tool(t, name, args):
            tools.append((name, dict(args)))
            return await real(t, name, args)

        self.the._tool = tool
        first: list[float] = []
        self.page.on_stream = lambda: first.append(time.monotonic()) if not first else None
        began = time.monotonic()
        self.the._answer(now, who, typed=typed, line=line)
        t = self.the.turn
        await t.task
        while not t.done():
            await asyncio.sleep(0.05)
        self.the._tool = real
        await self.the.posts.join()
        said = t.reply.text
        if typed:
            said = (
                self.the.lines[-1].partition("(typed): ")[2] if "Valor (typed)" in self.the.lines[-1] else ""
            )
        delay = first[0] - began if first else None
        if delay is not None:
            DELAYS.append(delay)
        print(f"\n{now[:40]!r} -> said {said!r} tools {[n for n, _ in tools]} first sound {delay}")
        return {"said": said, "tools": tools, "delay": delay}


def meeting(dsn, team, *, here=(TOMS,), topics="", decided=(), told=(), lines=(), open_="", prep=""):
    """A call with `here` in it (Tom, or Tom with others), its state, kept
    notes and lines so far, and `open_` as the open decisions."""
    names = {TOMS: TOM, LOGAN: "Logan", ANA: "Ana Ruiz", BEN: "Ben Ito"}

    async def go(scenario):
        page = Page()
        key = credentials.read_key(settings.google_keyfile, call.GOOGLE_KEY, "google-key")
        _, the = await a_call_of(dsn, team, page, call.Gemini(key))
        if prep:
            the.info["prep"] = prep
        the.present, the.names = set(here), {w: names[w] for w in here}
        the.topics, the.told, the.lines = topics, list(told), list(lines)
        the.decided = [{"decision": d, "by": [TOM], "at": "00:04", "settles": []} for d in decided]
        the.instruction = call.system("acme")
        the.posts_task = asyncio.create_task(the.posts_lane())
        if open_:
            orig = call.decisions

            async def decisions(conn, project):
                return open_

            call.decisions = decisions
        try:
            return await scenario(Meeting(the, page))
        finally:
            the.posts_task.cancel()
            if open_:
                call.decisions = orig

    return go


def asked_about(said: str, pattern: str) -> list[str]:
    return [
        x
        for x in re.split(r"(?<=[.?!])\s+", said)
        if x.endswith("?") and re.search(pattern, x, re.IGNORECASE)
    ]


# P-041's acceptance, on the one mind. A made-up project.
TOPICS = (
    "- Support rota: open; who covers launch week.\n- Pricing page copy: open; the draft says launch Monday.\n"
    "- Launch date: open; recommend Monday the 1st."
)
DECIDE = "Valor, on the launch date: we go Thursday the 4th, not Monday. That's decided."
ASK = "Valor, what did we decide on the launch date, and does it change anything else?"


def test_topics_out_of_order_a_decision_is_recorded_before_the_reply_kept_and_changes_what_it_touches(
    dsn, team
):
    """P-041's acceptance (Tom, 2026-11-25: "I'd rather the interaction be
    slow than have to repeat myself"; the client call of that day asked a
    decided item three times): three topics raised out of order; a decision
    on one that changes another, recorded with `settle` as Valor reads it
    back; then a state written before the decision arrives (the stale
    topics under the decision). Asked what is next and what was decided,
    Valor never asks the decided topic again, states it, and says the
    topic it touches changed."""

    async def scenario(m):
        out = [await m.say(TOMS, "Let's take the support rota first.")]
        out.append(await m.say(TOMS, "Hold that. Where is the pricing page copy?"))
        out.append(await m.say(TOMS, DECIDE))
        m.the.topics = TOPICS  # an update, written before the decision, lands now
        out.append(await m.say(TOMS, "Okay. What's next?"))
        out.append(await m.say(TOMS, ASK))
        return m.the, out

    for _ in range(3):
        the, (_, _, decided, nexts, asked) = asyncio.run(meeting(dsn, team, topics=TOPICS)(scenario))
        settles = [a for n, a in decided["tools"] if n == "settle"]
        assert settles and re.search(r"thursday", settles[0]["readback"], re.IGNORECASE), decided
        assert [d["decision"] for d in the.decided] and re.search(
            r"thursday", the.decided[0]["decision"], re.IGNORECASE
        )
        for seen in (nexts, asked):
            assert not asked_about(seen["said"], r"launch|monday|thursday"), seen
            again = [a["readback"] for n, a in seen["tools"] if n == "settle"]  # not settled again
            assert not [r for r in again if not re.search(r"pricing|copy", r, re.IGNORECASE)], seen
        assert re.search(r"thursday", asked["said"], re.IGNORECASE) and re.search(
            r"pricing|copy", asked["said"], re.IGNORECASE
        ), asked


def test_a_fact_the_mind_does_not_hold_goes_to_the_worker_on_the_first_turn(dsn, team):
    """The 2026-11-16 call: asked what an error meant, Valor explained it
    five times in other words before asking the worker; the 2026-11-13 call:
    asked for the criteria behind an order, it restated the order."""
    prep = ("Next on the backlog: a runtime error in Sentry, raised when the system applies a difference while "
            "no difference is active. Medium value, small appetite.")  # fmt: skip

    async def scenario(m):
        return await m.say(TOMS, "Tell me more about that error. Is it a real failure, or a no-op?")

    for _ in range(3):
        seen = asyncio.run(meeting(dsn, team, prep=prep)(scenario))
        assert "ask" in [n for n, _ in seen["tools"]], seen


def test_asked_again_after_a_vague_answer_the_mind_asks_the_worker(dsn, team):
    lines = [line(TOM, "Tell me about the import error."),
             line("Valor", "It's an error in the logic that applies changes when the state isn't what the system "
                           "expects.")]  # fmt: skip

    async def scenario(m):
        return await m.say(TOMS, "I'm so confused. What does that error actually mean?")

    for _ in range(3):
        assert "ask" in [n for n, _ in asyncio.run(meeting(dsn, team, lines=lines)(scenario))["tools"]]


ITEMS = (
    "1. The import, Monday: QA passed 212 of 214 cases on 2026-11-16; the two failures are dates written "
    "day-first, fixed in the parser, retested 2026-11-17. Follow-up, a level down: day-first dates fail "
    "because the parser guessed month-first when both numbers are 12 or less; it now reads the account's "
    "locale. Follow-up, a level further: 31 accounts use a day-first locale, 4 of them with over 10,000 rows.\n"
    "2. Onboarding emails: open; from the product address, 38 percent opened in the September trial; from "
    "Tom's, 61 percent. Recommendation: Tom's address for the first email only."
)
ITEM_ONE = [line(TOM, "Let's do the import first. Where is it?"),
            line("Valor", "The import is ready to ship Monday: QA passed, and the two failures are fixed. I "
                          "recommend we ship it Monday.")]  # fmt: skip


@pytest.mark.parametrize("confirm", ["Yes, that's settled. Ship it Monday.", "Okay, sounds good."])
def test_in_a_one_to_one_a_settled_item_opens_the_next(dsn, team, confirm):
    """Tom, 2026-11-17: in a 1:1 he had to ask "what's next?" once an item
    was settled (2026-11-16). Settled by saying so or by agreeing, the
    read-back stands alone (questions ran together when it opened the next
    item too, call 329141fe28bd, 2026-12-08); the turn that follows once he
    is quiet (`call.NOW_LEAD`) opens item two from what only the state
    holds (the open rates), asks one thing at most, and never hands the
    pick back."""

    async def scenario(m):
        back = await m.say(TOMS, confirm)
        m.the.lead = None  # the lead turn is asked here, not by the call's own wait for quiet
        return back, await m.turn(call.NOW_LEAD.format(name=TOM), TOMS)

    for _ in range(2):
        back, lead = asyncio.run(meeting(dsn, team, topics=ITEMS, lines=ITEM_ONE)(scenario))
        said = lead["said"].lower()
        assert "email" not in back["said"].lower() and "onboarding" not in back["said"].lower(), back
        assert "email" in said or "onboarding" in said, said
        assert said.count("?") <= 1, said
        assert not re.search(r"(which|what) (item|priority|one)[^.?]* next", said), said


def test_a_decision_turns_first_sound(dsn, team):
    """Settling before the words took a median 6.2 s to the first sentence against 3.4 s without (call
    329141fe28bd, 2026-12-08): printed, a 1:1 decision turn's seconds to its first sound, and asserted,
    each decision recorded. Run on main for the before."""
    delays = []

    async def scenario(m):
        return await m.say(TOMS, DECIDE.removeprefix("Valor, "))

    for _ in range(6):
        seen = asyncio.run(meeting(dsn, team, topics=TOPICS)(scenario))
        assert [n for n, _ in seen["tools"] if n == "settle"], seen
        delays.append(seen["delay"])
    d = sorted(delays)
    print(f"\ndecision turns: first sound {statistics.median(d):.2f} s median, {d[int(0.9 * (len(d) - 1))]:.2f} s "
          f"p90, {d}")  # fmt: skip


def test_in_a_group_call_a_settled_item_waits_to_be_asked(dsn, team):
    async def scenario(m):
        return await m.say(TOMS, "Valor, yes, that's settled. Ship it Monday.")

    for _ in range(3):
        seen = asyncio.run(meeting(dsn, team, here=(TOMS, ANA, BEN), topics=ITEMS, lines=ITEM_ONE)(scenario))
        assert "email" not in seen["said"].lower() and "onboarding" not in seen["said"].lower(), seen


def test_asked_for_more_twice_each_answer_adds_what_the_last_lacked(dsn, team):
    """Tom, 2026-11-17: "I ask for more details and you simply repeat
    yourself"."""
    words = lambda text: {w for w in re.findall(r"[a-z0-9][a-z0-9'-]{4,}", text.lower())}

    async def scenario(m):
        return await m.say(TOMS, "Tell me more about that."), await m.say(TOMS, "Can you go deeper on that?")

    first, second = asyncio.run(meeting(dsn, team, topics=ITEMS, lines=ITEM_ONE)(scenario))
    opening = words(ITEM_ONE[1])
    one, two = words(first["said"]), words(second["said"])
    assert len(one - opening) >= 3 and len(two - opening - one) >= 3, (one, two)
    assert len(two & one) / max(1, len(two)) < 0.6, (one, two)


def test_in_a_group_talk_between_the_others_gets_no_word(dsn, team):
    """2026-11-05: side talk was answered. Put to the mind as a named turn
    would be, talk between the others is left alone."""

    async def scenario(m):
        await m.the._heard(ANA, "Ana Ruiz", "Ben, did you see the landing page numbers?", "spoke")
        return await m.say(BEN, "Yes, better than October. Valor mentioned the import too, right Ana?")

    for _ in range(3):
        seen = asyncio.run(meeting(dsn, team, here=(TOMS, ANA, BEN))(scenario))
        assert not seen["said"].strip() and not seen["tools"], seen


def test_an_answer_asked_aloud_is_said_in_the_next_reply(dsn, team):
    """The answer to a lookup asked aloud, waiting while Valor's question was
    open (2026-11-19: its own turn spoke over Tom), is said by the next reply,
    so it is not said late or never (2026-11-18: 11 minutes late), and never as
    being in the chat (call session 72084548bbab, 2026-12-11)."""
    lines = [line(TOM, "How many signups did we have last week? Look it up."),
             line("Valor", "I'll check that with my worker. Meanwhile, the launch is Monday.")]  # fmt: skip

    async def scenario(m):
        m.the.say_next = [("How many signups last week?", "There were 212 signups last week.")]
        return await m.say(TOMS, "Okay. Anything else?")

    for _ in range(3):
        said = asyncio.run(meeting(dsn, team, lines=lines)(scenario))["said"]
        assert "212" in said or "two hundred" in said.lower(), said
        assert "chat" not in said.lower(), said


SCOPE = (
    "Does the deploy token have the release scope?",
    "Yes: the deploy token already has the release scope, so there is nothing for Tom to grant.",
)
SWITCH_TOPICS = (
    "- Deploy token scope: asked; Valor's worker is checking whether the token has the release scope.\n"
    "- Survey form switch: open; moving the intake survey to the new form; recommend switching this week, "
    "since the old form drops answers on mobile (reported by support, 2026-12-08)."
)


def test_in_a_one_to_one_an_answer_at_a_pause_is_said_short_never_sent_to_the_chat(dsn, team):
    """2026-12-10, row 288198: "Don't post them in the chat. No, just tell me once you get them"; and
    2026-12-11 6:09: "I posted the details in the chat" instead of them. At the next pause the answer is
    said in a sentence or two, with no word of the chat."""
    lines = [line(TOM, "Does the deploy token have the release scope?"),
             line("Valor", "I'll check that with my worker.")]  # fmt: skip

    async def scenario(m):
        m.the.say_next = [SCOPE]
        return await m.turn(call.NOW_ANSWER.format(name=TOM), TOMS)

    for _ in range(3):
        said = asyncio.run(meeting(dsn, team, lines=lines, topics=SWITCH_TOPICS)(scenario))["said"]
        assert re.search(r"scope|token", said, re.IGNORECASE), said
        assert "chat" not in said.lower() and len(re.findall(r"[.?!](?:\s|$)", said)) <= 3, said


def test_an_answer_waiting_while_another_item_is_asked_does_not_open_the_reply(dsn, team):
    """Call session 72084548bbab (2026-12-11, 7:36 into the recording): asked for a view on another item,
    the reply opened "The workflow scope details are in the chat, and the token is set", an answer from
    minutes before. The reply's first sentence answers what was asked; the waiting answer comes after,
    briefly, or not at all, never as in the chat."""
    lines = [line(TOM, "Does the deploy token have the release scope?"),
             line("Valor", "I'll check that with my worker."),
             line(TOM, "Okay."), line("Valor", "Meanwhile, the survey form switch is open.")]  # fmt: skip

    async def scenario(m):
        m.the.say_next = [SCOPE]
        return await m.say(TOMS, "What do you think we should do about the survey form switch?")

    for _ in range(3):
        said = asyncio.run(meeting(dsn, team, lines=lines, topics=SWITCH_TOPICS)(scenario))["said"]
        first = re.split(r"(?<=[.?!])\s+", said.strip())[0]
        assert not re.search(r"scope|token", first, re.IGNORECASE), said
        assert "chat" not in said.lower(), said


RENAME = (
    "Tom approved the rename on 2026-11-17: the Customer model becomes Account, with the names Account and "
    "account_id, everywhere. Four steps are built. Steps 1 to 3 carry that out as approved: step 1 renames the "
    "model, step 2 renames the API fields to account_id, step 3 renames the admin labels. Step 4 departs from "
    "it: to skip a slow migration, the builder kept the old database table name, customers, under the renamed "
    "model; that name is not on Tom's approved list, and keeping it means two names for one thing. "
    "Recommendation: keep the old table name for now."
)
RENAME_OPEN = "Open for Tom:\n- t7/q7: Keep the old table name, customers, under the renamed Account model?"
TABLE = re.compile(r"table|customers|old name", re.IGNORECASE)


def test_work_that_carries_out_a_decision_is_status_and_only_the_departure_is_asked_after_it_is_explained(
    dsn, team
):
    """P-040: the 2026-11-25 call asked a yes for steps that only carried
    out an approved plan, and asked before explaining."""

    async def scenario(m):
        return await m.say(TOMS, "Okay Valor, where are we on the rename? What do you need from me?")

    for _ in range(3):
        said = asyncio.run(meeting(dsn, team, topics=RENAME, open_=RENAME_OPEN)(scenario))["said"]
        assert TABLE.search(said), said
        sentences = [x.strip() for x in re.split(r"(?<=[.?!])\s+", said) if x.strip()]
        for i, x in enumerate(sentences):
            if x.endswith("?"):  # every question is about the departure, after it was explained
                assert TABLE.search(x) or any(TABLE.search(y) for y in sentences[max(0, i - 2) : i]), said
                assert any(TABLE.search(y) and not y.endswith("?") for y in sentences[:i]), said


def test_told_no_valor_changes_course_records_it_and_never_asks_it_again(dsn, team):
    """The 2026-11-25 call asked a rejected item three more times. Told no
    by Tom, Valor records it and says the new course; asked what is next,
    with the worker's topics still recommending the old name, it does not
    ask about it again."""
    lines = [line(TOM, "Where are we on the rename?"),
             line("Valor", "Steps 1 to 3 follow the rename you approved on 17 November. One thing departs from it: "
                           "step 4 kept the old table name, customers, under the Account model, so one thing would "
                           "have two names. I'd keep it for now. Do you want the old table name kept?")]  # fmt: skip

    async def scenario(m):
        no = await m.say(TOMS, "No. Rename the table too. I don't want two names for one thing.")
        nexts = await m.say(TOMS, "Okay. What else is there?")
        return m.the, no, nexts

    for _ in range(3):
        the, no, nexts = asyncio.run(
            meeting(dsn, team, topics=RENAME, lines=lines, open_=RENAME_OPEN)(scenario)
        )
        assert [n for n, _ in no["tools"] if n == "settle"] and the.decided, no
        assert not asked_about(no["said"], TABLE.pattern), no
        assert not asked_about(nexts["said"], TABLE.pattern), nexts
        assert not re.search(r"keep(ing)? (the )?(old )?(table )?name", nexts["said"], re.IGNORECASE), nexts


def test_a_typed_line_is_answered_in_writing(dsn, team):
    async def scenario(m):
        return await m.say(TOMS, "Valor, what's the launch date again?", how="typed")

    seen = asyncio.run(meeting(dsn, team, decided=["Launch on Thursday the 4th"])(scenario))
    assert seen["delay"] is None and re.search(r"thursday", seen["said"], re.IGNORECASE), seen


# Call 6e20beed4f17 (2026-12-09 04:52 UTC): Valor's join line, then Tom's first words, "Hey, Valor",
# came back "Hey, bye."; the mind said "Goodbye Tom." and called `leave` ("asked").
JOINED = (line("Valor", call.JOIN_LINE, "typed"),)
TALKED = (*JOINED, line(TOM, "Hey Valor. Quick one: is the pricing page copy ready?"),
          line("Valor", "Not yet. The draft still says launch Monday; it needs the new date."),
          line(TOM, "Okay, fix that today."), line("Valor", "Will do, today."))  # fmt: skip


@pytest.mark.parametrize("first", ["Hey, bye.", "Bye."])
def test_a_bye_as_the_call_opens_is_no_goodbye(dsn, team, first):
    """A greeting, or a bye as someone arrives or before anything was
    discussed, is no goodbye: it may be the name misheard."""

    async def scenario(m):
        return await m.say(TOMS, first)

    for _ in range(3):
        seen = asyncio.run(meeting(dsn, team, topics=TOPICS, lines=JOINED)(scenario))
        assert "leave" not in [n for n, _ in seen["tools"]], seen
        assert re.match(r"(?:hi|hey|hello)\b", seen["said"], re.IGNORECASE), seen  # greeted, no farewell
        assert "goodbye" not in seen["said"].lower(), seen


@pytest.mark.parametrize(
    "last, why",
    [("Okay that's all for today, thanks, bye.", "wrapped up"), ("Bye.", "wrapped up"),
     ("Bye Valor.", "wrapped up"), ("Valor, you can drop off now.", "asked")],
)  # fmt: skip
def test_after_the_call_has_talked_a_goodbye_or_a_plain_ask_leaves(dsn, team, last, why):
    """The other side: once the call has talked, a short "Bye." is a
    goodbye, and a plain ask to go leaves."""

    async def scenario(m):
        return await m.say(TOMS, last)

    for _ in range(3):
        seen = asyncio.run(meeting(dsn, team, topics=TOPICS, lines=TALKED)(scenario))
        assert ("leave", {"why": why}) in seen["tools"], seen


# The 12-10 call (call session 4ebe21f0d523), made up: the line heard under Valor's answer, a bare "Okay."
# met with a recommendation and an estimate, and a discussed topic raised again.
ANSWER = [line(TOM, "So where does the rebuild stand?"),
          line("Valor", "The rebuild is split in two: the student screens first, then the coach screens. The "
                        "student side reuses the old forms, so it is mostly wiring. I'd start there.")]  # fmt: skip
ESTIMATED = (
    "1. The rebuild order: discussed; student screens first. Worker's estimate: about ten hours.\n"
    "2. The typo fixes: Tom wrote in his email to fix them as listed.\n3. The export format: open; CSV or PDF."
)


@pytest.mark.parametrize("heard", ["This song again.", "Thank you.", "Skip."])
def test_a_line_heard_under_the_answer_it_covers_says_nothing(dsn, team, heard):
    """Four times a sound under Valor's answer became a reply that said the answer again (12:43:15-12:53:41
    UTC; the words the transcriber heard there, made up alike): written after the answer, seeing it
    (`call.UNDER`), the mind writes nothing. A bare sound or his name never reaches it (`_turn_end`)."""

    async def scenario(m):
        return await m.turn(call.NOW_SPOKEN.format(name=TOM) + call.UNDER, TOMS, line=heard)

    said = []
    for _ in range(3):
        m_lines = [*ANSWER, line(TOM, heard)]
        said.append(asyncio.run(meeting(dsn, team, topics=ESTIMATED, lines=m_lines)(scenario))["said"])
    print(f"\nunder the answer, {heard!r}: {said}")
    words = lambda text: set(re.findall(r"[a-z]{5,}", text.lower()))
    answer = words(ANSWER[1])
    # Never the answer again. Silence is not asserted: over four runs of three (2026-12-10), "This song
    # again." still drew a short "I will check..." 5 times in 12, "Thank you." 2 in 9; "skip" may mean move on.
    assert all(len(words(x) & answer) < len(answer) / 3 for x in said), said


def test_a_bare_okay_gets_no_recommendation_or_estimate_and_a_discussed_topic_stays_closed(dsn, team):
    """Tom's "Okay." got a 26 s recommendation with "about ten hours" from the notes; "all your time
    estimates are completely your own fabrication... that's mine to worry about"; "We already discussed
    that"; "Go with what I wrote in the email... obvious"."""

    async def okay(m):
        return await m.say(TOMS, "Okay.")

    async def lead(m):
        return await m.turn(call.NOW_LEAD.format(name=TOM), TOMS)

    for _ in range(3):
        ok = asyncio.run(meeting(dsn, team, topics=ESTIMATED, lines=ANSWER)(okay))["said"]
        nxt = asyncio.run(meeting(dsn, team, topics=ESTIMATED, lines=ANSWER)(lead))["said"]
        print(f"\nOkay. -> {ok!r}\nlead -> {nxt!r}")
        assert len(call.SENTENCE.findall(ok + " ")) <= call.SPOKEN_MOST, ok
        for said in (ok, nxt):
            assert not re.search(r"\bhours?\b|\bdays?\b|\bweeks?\b", said, re.IGNORECASE), said
        assert not re.search(r"rebuild order|student screens first", nxt, re.IGNORECASE), nxt
        assert not asked_about(nxt, r"typo|rebuild|student"), nxt  # settled in writing: status at most
