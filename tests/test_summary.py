"""The `summary` routine (`routines/summary`): a project's summary rebuilt
on a night after work on it, on top of the last, and carried in its
sessions' Briefs (`core/record.py`, `summary`). The model is a stub
`claude` calling the routine's own gateway over a local upstream, which
answers each prompt with a summary naming its project. Live spend: none."""

import asyncio
from datetime import UTC

import pytest
from aiohttp import web

from core import db, ledger, routines, tasks
from core.record import Block
from routines.summary import runner as summary
from tests import bridges
from tests.ports import listen
from tests.test_hours import SPEC, Calendar, _Gateway, at, row, turn

pytestmark = pytest.mark.spend(usd=0)


class Model(Calendar):
    """The stub `claude` and an upstream that answers `Summary of <project>
    #n`, or fails for a project named in `failing`."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.failing: set[str] = set()

    async def upstream(self):
        async def handle(request: web.Request) -> web.Response:
            body = await request.json()
            prompt = body["messages"][0]["content"]
            self.prompts.append(prompt)
            name = next(n for n in ("alpha", "beta", "gamma") if f"[{n}]" in prompt)
            if name in self.failing:
                return web.json_response({"type": "error", "error": {"type": "api_error", "message": "down"}},
                                         status=500)  # fmt: skip
            return web.json_response({
                "id": "msg", "type": "message", "role": "assistant", "model": body["model"],
                "content": [{"type": "text", "text": f"Summary of {name} #{len(self.prompts)}"}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 3},
            })  # fmt: skip

        app = web.Application()
        app.router.add_post("/v1/messages", handle)
        r = web.AppRunner(app)
        await r.setup()
        site = web.TCPSite(r, "127.0.0.1", listen())
        await site.start()
        return r, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"


def projects(tmp_path):
    d = tmp_path / "projects"
    for name, chat in (("alpha", "-2001"), ("beta", "-2002"), ("gamma", "-2003")):
        (d / f"{name}.toml").write_text(SPEC.format(name=name, chats=f'"telegram:{chat}"', more=""))


def test_a_night_after_work_updates_the_summary_its_sessions_briefs_carry(fresh, tmp_path):
    model = Model(tmp_path)
    with bridges.operator(tmp_path):
        projects(tmp_path)

        async def go():
            up, url = await model.upstream()
            run = summary.runner(claude=str(model.claude), gateway=lambda d: _Gateway(d, upstream=url))
            async with await db.connect(fresh) as conn:

                async def fire(now: str) -> str:
                    return await routines.run(
                        conn, "summary", {"summary": run}, now=at(now).astimezone(UTC), dsn=fresh
                    )

                async def project_task(name: str, chat: str | None = None) -> str:
                    b = tasks.Brief(instruction=f"[{name}] build the export", project={"name": name},
                                    workspace=str(tmp_path / name))  # fmt: skip
                    if chat:
                        b = tasks.Brief(instruction=f"You are in the chat {chat}", project={"name": name},
                                        workspace=str(tmp_path / name), chat={"channel": "telegram", "chat_id": chat})  # fmt: skip
                    return await tasks.start(conn, b)

                a = await project_task("alpha")
                a_chat = await project_task("alpha", "-2001")
                b = await project_task("beta")
                loose = await tasks.start(
                    conn, tasks.Brief(instruction="[gamma] no project", workspace=str(tmp_path))
                )
                await turn(conn, a, "11-10 10:00", "11-10 11:00", "Shipped the alpha export")
                await turn(conn, b, "11-10 14:00", "11-10 14:30", "Fixed the beta login")
                await turn(conn, loose, "11-10 15:00", "11-10 15:30", "Not any project's work")

                before = (await tasks.dispatch(conn, a))["text"]
                first = await fire("11-11 03:00")
                one = list(model.prompts)
                # The second night: only alpha worked, and beta's call fails once.
                await turn(conn, a, "11-11 09:00", "11-11 09:30", "Merged the alpha reports page")
                model.failing.add("beta")
                await turn(conn, b, "11-11 10:00", "11-11 10:20", "Beta docs")
                await fire("11-12 03:00")
                two = model.prompts[len(one) :]
                model.failing.clear()
                await fire("11-13 03:00")
                three = model.prompts[len(one) + len(two) :]
                briefs = {k: (await tasks.dispatch(conn, t))["text"] for k, t in
                          (("a", a), ("chat", a_chat), ("b", b), ("loose", loose))}  # fmt: skip
                review = (await tasks.dispatch(conn, a, fresh="review"))["text"]
                objective = (await routines.ensure(conn, routines.load("summary")))[0]
                runs = await tasks.children(conn, objective)
                rows = []
                for child in runs:
                    rows += await ledger.read(conn, child)
            await up.cleanup()
            return before, first, one, two, three, briefs, review, runs, rows

        before, first, one, two, three, briefs, review, runs, rows = asyncio.run(go())

    assert "Where the project stands" not in before
    assert "finished" in first
    # Each run's calls' home goes with the run: reclaim never sees a run.
    assert len(runs) == 3 and not any((tmp_path / "work" / r).exists() for r in runs)
    # Night one: a call per project with work, each from its own project's record only.
    assert len(one) == 2
    alpha1, beta1 = sorted(one, key=lambda p: "[beta]" in p)
    assert "Shipped the alpha export" in alpha1 and "(none: this is the first)" in alpha1
    for p in one:
        assert "Not any project's work" not in p
    assert "Fixed the beta login" not in alpha1 and "Shipped the alpha export" not in beta1
    # Night two: on top of night one, with only the new day; beta fails, alpha still written.
    alpha2 = next(p for p in two if "[alpha]" in p)
    assert "Summary of alpha" in alpha2 and "Merged the alpha reports page" in alpha2
    assert "Shipped the alpha export" not in alpha2
    # Night three: alpha had no work, so no call; beta's failed day is covered again.
    assert len(three) == 1 and "[beta]" in three[0] and "Beta docs" in three[0]
    written = [r["payload"] for r in rows if r["type"] == "summary.written"]
    unwritten = [r["payload"] for r in rows if r["type"] == "summary.unwritten"]
    assert [(w["project"], w["through"]) for w in written] == [
        ("alpha", "2026-11-10"), ("beta", "2026-11-10"), ("alpha", "2026-11-11"), ("beta", "2026-11-12"),
    ]  # fmt: skip
    assert [u["project"] for u in unwritten] == ["beta"]
    # The Brief of a working and a chat session carries its project's latest summary, never another's.
    for k in ("a", "chat"):
        assert "## Where the project stands" in briefs[k] and "through 2026-11-11" in briefs[k]
        assert written[2]["text"] in briefs[k] and "Summary of beta" not in briefs[k]
    assert written[3]["text"] in briefs["b"] and "Summary of alpha" not in briefs["b"]
    assert "Where the project stands" not in briefs["loose"]
    assert "Where the project stands" not in review


def test_a_week_with_no_work_adds_no_entry(fresh, tmp_path):
    model = Model(tmp_path)
    with bridges.operator(tmp_path):
        projects(tmp_path)

        async def go():
            up, url = await model.upstream()
            run = summary.runner(claude=str(model.claude), gateway=lambda d: _Gateway(d, upstream=url))
            async with await db.connect(fresh) as conn:
                a = await tasks.start(conn, tasks.Brief(instruction="[alpha] x", project={"name": "alpha"}))
                await turn(conn, a, "11-01 10:00", "11-01 11:00", "Shipped the alpha export")
                await routines.run(
                    conn, "summary", {"summary": run}, now=at("11-02 03:00").astimezone(UTC), dsn=fresh
                )
                calls = len(model.prompts)
                lines = []
                for day in range(3, 10):
                    lines.append(await routines.run(conn, "summary", {"summary": run},
                                                    now=at(f"11-{day:02d} 03:00").astimezone(UTC), dsn=fresh))  # fmt: skip
                objective = (await routines.ensure(conn, routines.load("summary")))[0]
                runs = await tasks.children(conn, objective)
                rows = [r for c in runs for r in await ledger.read(conn, c) if r["type"] == "summary.written"]
            await up.cleanup()
            return calls, lines, runs, rows

        calls, lines, runs, rows = asyncio.run(go())

    assert calls == 1 and len(model.prompts) == 1
    assert all("nothing_due" in line for line in lines)
    assert len(runs) == 1 and len(rows) == 1 and rows[0]["payload"]["through"] == "2026-11-01"


def test_a_run_that_fails_leaves_no_folder(fresh, tmp_path):
    model = Model(tmp_path)

    class Drains(_Gateway):
        async def drain(self, run_id):
            raise RuntimeError("drain failed")

    with bridges.operator(tmp_path):
        projects(tmp_path)

        async def go():
            up, url = await model.upstream()
            run = summary.runner(claude=str(model.claude), gateway=lambda d: Drains(d, upstream=url))
            async with await db.connect(fresh) as conn:
                a = await tasks.start(conn, tasks.Brief(instruction="[alpha] x", project={"name": "alpha"}))
                await turn(conn, a, "11-01 10:00", "11-01 11:00", "Shipped the alpha export")
                with pytest.raises(RuntimeError, match="drain failed"):
                    await routines.run(
                        conn, "summary", {"summary": run}, now=at("11-02 03:00").astimezone(UTC), dsn=fresh
                    )
                runs = await tasks.children(conn, (await routines.ensure(conn, routines.load("summary")))[0])
            await up.cleanup()
            return runs

        runs = asyncio.run(go())

    assert len(runs) == 1 and not (tmp_path / "work" / runs[0]).exists()


def test_a_busy_days_evening_delivery_and_merge_reach_the_summary(fresh, tmp_path):
    """The 9 Dec shape (task 4d917881cb75): a day's record far past
    MATERIAL, its release delivered and merged in the evening, past where
    the old cut fell. The delivery, the merge and the ended report reach the
    call, and every turn keeps its start, the day's last turn included."""
    model = Model(tmp_path)
    with bridges.operator(tmp_path):
        projects(tmp_path)

        async def go():
            up, url = await model.upstream()
            run = summary.runner(claude=str(model.claude), gateway=lambda d: _Gateway(d, upstream=url))
            async with await db.connect(fresh) as conn:
                busy = await tasks.start(
                    conn, tasks.Brief(instruction="[alpha] busy", project={"name": "alpha"})
                )
                release = await tasks.start(
                    conn, tasks.Brief(instruction="[alpha] release", project={"name": "alpha"})
                )
                for i in range(170):  # ~240,000 characters of the day's turns
                    start = 8 * 60 + 4 * i
                    await turn(conn, busy, f"11-09 {start // 60:02d}:{start % 60:02d}",
                               f"11-09 {(start + 2) // 60:02d}:{(start + 2) % 60:02d}", f"step {i} " + "x" * 1400)  # fmt: skip
                await turn(conn, release, "11-09 20:00", "11-09 20:30", "Released to production")
                # The merge's intent came the day before: the window still finds the merge.
                await row(conn, release, "effect.intent", at("11-08 23:00"), {"effect_id": "m1", "action_type": "merge",
                          "payload": {"head_sha": "abc1234", "target_branch": "main"}})  # fmt: skip
                await row(conn, release, "task.delivered", at("11-09 20:31"), {"outcome": "merge",
                          "summary": "Prod release #1063 shipped"})  # fmt: skip
                await row(conn, release, "effect.outcome", at("11-09 20:40"), {"effect_id": "m1", "kind": "done",
                          "result": {"squash_sha": "feed9876"}})  # fmt: skip
                await row(
                    conn,
                    busy,
                    "task.ended",
                    at("11-09 20:50"),
                    {"kind": "decided", "text": "Done: the 90-day rule is on prod"},
                )
                await routines.run(
                    conn, "summary", {"summary": run}, now=at("11-10 03:00").astimezone(UTC), dsn=fresh
                )
            await up.cleanup()

        asyncio.run(go())

    [prompt] = model.prompts
    assert "delivered (merge) at 20:31: Prod release #1063 shipped" in prompt
    assert "merged feed9876 to main at 20:40" in prompt
    assert "ended (decided) at 20:50: Done: the 90-day rule is on prod" in prompt
    assert "step 0 " in prompt and "step 169 " in prompt and "Released to production" in prompt
    assert "shortened to its first " in prompt
    assert len(prompt) < summary.MATERIAL + 5000


def _block(day: str, *said: str) -> Block:
    return Block(at(f"{day} 10:00"), at(f"{day} 11:00"), [], list(said))


def test_a_day_over_the_cap_keeps_its_last_entry():
    """One day of ~240,000 characters in 170 entries: every entry keeps its
    start, the last included, all cut to the one length the line names."""
    said = [f"entry {i} " + "x" * 1400 for i in range(169)] + ["last entry: released to production"]
    day = at("11-09 00:00").date()
    text = summary.material(None, day, day, [_block("11-09", *said)], {})
    assert sum(map(len, said)) > 200_000 and len(text) <= summary.MATERIAL
    n = int(text.split("shortened to its first ")[1].split()[0])
    assert 0 < n < summary.SAID and text.count("[each entry below") == 1
    assert "entry 0 " in text and "entry 168 " in text and "last entry: released to production" in text
    assert all(len(line) <= n for line in text.splitlines() if line.startswith("entry "))


def test_every_day_shares_one_length_and_a_small_window_is_whole():
    small, huge = "small day " + "s" * 100, ["huge day " + "h" * 1000] * 100
    text = summary.material(None, at("11-01 00:00").date(), at("11-02 00:00").date(),
                            [_block("11-01", small), _block("11-02", *huge)], {},
                            {at("11-02 00:00").date(): ["Task t delivered (merge) at 22:00: shipped"]})  # fmt: skip
    # The small day's entry is under the length, so it is whole; each huge one is cut.
    assert small in text and text.count("huge day ") == len(huge) and ("huge day " + "h" * 1000) not in text
    assert text.count("[each entry below") == 1 and "Task t delivered (merge) at 22:00: shipped" in text
    assert len(text) <= summary.MATERIAL
    whole = summary.material(
        None, at("11-01 00:00").date(), at("11-01 00:00").date(), [_block("11-01", small)], {}
    )
    assert small in whole and "[each entry below" not in whole


def test_reports_past_material_are_shortened_like_every_entry():
    """Two deliveries of 30,000 characters each, a day apart: the material
    fits, each delivery and each turn keeps its start, and a merge line,
    short, is whole."""
    many = {at(f"11-0{d} 00:00").date(): [f"Task t{d} delivered: " + "r" * 30_000] for d in (1, 2)}
    many[at("11-02 00:00").date()].append("Task t2 merged feed9876 to main at 22:00")
    text = summary.material(None, at("11-01 00:00").date(), at("11-02 00:00").date(),
                            [_block("11-01", "first"), _block("11-02", "second")], {}, many)  # fmt: skip
    assert len(text) <= summary.MATERIAL and text.count("[each entry below") == 1
    assert "Task t1 delivered: rrr" in text and "Task t2 delivered: rrr" in text and "r" * 30_000 not in text
    assert (
        "\nfirst\n" in text and text.endswith("second") and "Task t2 merged feed9876 to main at 22:00" in text
    )


def test_a_merge_the_kernel_made_after_the_last_turn_shows_as_merged(fresh, tmp_path):
    """The task's last turn says "ready to merge" on 11-01 and the night's
    summary covers it; the kernel merges on 11-02 with no turn that day.
    The next night still runs a call for the project, and it says merged."""
    model = Model(tmp_path)
    with bridges.operator(tmp_path):
        projects(tmp_path)

        async def go():
            up, url = await model.upstream()
            run = summary.runner(claude=str(model.claude), gateway=lambda d: _Gateway(d, upstream=url))
            async with await db.connect(fresh) as conn:
                t = await tasks.start(
                    conn, tasks.Brief(instruction="[alpha] rule", project={"name": "alpha"})
                )
                await turn(conn, t, "11-01 10:00", "11-01 11:00", "Built the rule, ready to merge")
                await row(conn, t, "effect.intent", at("11-01 11:01"), {"effect_id": "m1", "action_type": "merge",
                          "payload": {"head_sha": "abc1234", "target_branch": "main"}})  # fmt: skip
                for now in ("11-02 03:00", "11-03 03:00"):
                    if now == "11-03 03:00":
                        await row(conn, t, "effect.outcome", at("11-02 09:00"), {"effect_id": "m1", "kind": "done",
                                  "result": {"squash_sha": "feed9876"}})  # fmt: skip
                    await routines.run(
                        conn, "summary", {"summary": run}, now=at(now).astimezone(UTC), dsn=fresh
                    )
            await up.cleanup()

        asyncio.run(go())

    first, second = model.prompts
    assert "ready to merge" in first and "merged" not in first
    assert "Summary of alpha #1" in second and "## 2026-11-02" in second
    assert "merged feed9876 to main at 09:00" in second and "ready to merge" not in second


def test_reports_are_the_windows_and_the_reachs_only(fresh):
    async def go():
        async with await db.connect(fresh) as conn:
            mine = await tasks.start(conn, tasks.Brief(instruction="mine", project={"name": "alpha"}))
            other = await tasks.start(conn, tasks.Brief(instruction="other", project={"name": "beta"}))
            await row(conn, mine, "task.delivered", at("11-01 23:00"), {"summary": "before the window"})
            await row(conn, mine, "task.delivered", at("11-02 09:00"), {"summary": "in the window"})
            await row(
                conn, mine, "task.ended", at("11-02 10:00"), {"kind": "step", "reason": "a step kept failing"}
            )
            await row(conn, other, "task.delivered", at("11-02 09:00"), {"summary": "another project's"})
            return await summary.reports(conn, [mine], at("11-02 00:00").date(), at("11-02 00:00").date())

    found = asyncio.run(go())
    lines = [line for day in found.values() for line in day]
    assert (
        len(lines) == 2
        and "in the window" in lines[0]
        and "ended (step) at 10:00: a step kept failing" in lines[1]
    )
