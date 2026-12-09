"""Sentry reporting (docs/plans/sentry.md): `init` starts only with a DSN in
the key file, tags the component, and a step that raises in the kernel is
captured once."""

import asyncio
import dataclasses
import json
import uuid

import pytest
import sentry_sdk

from core import sentry, serve
from core.machine import State
from core.settings import settings
from tests import scripted
from tests.bridges import new_task
from tests.test_serve import only, ticks

pytestmark = pytest.mark.spend(usd=0)


def keyfile(monkeypatch, tmp_path, text):
    path = tmp_path / "sentry-dsn"
    if text is not None:
        path.write_text(text)
    monkeypatch.setattr(
        sentry, "settings", dataclasses.replace(settings, pg_passfile=str(tmp_path / "pg-pass"))
    )


@pytest.mark.parametrize("text", [None, "", "\n"])
def test_init_without_a_dsn_calls_nothing(monkeypatch, tmp_path, text):
    keyfile(monkeypatch, tmp_path, text)
    calls = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    assert sentry.init("kernel") is False
    assert calls == []


def test_init_with_a_dsn_passes_it_and_tags_the_component(monkeypatch, tmp_path):
    keyfile(monkeypatch, tmp_path, "https://key@example.invalid/1\n")
    calls, tags = [], {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", tags.__setitem__)
    assert sentry.init("voice") is True
    assert calls[0]["dsn"] == "https://key@example.invalid/1"
    assert calls[0]["server_name"] == settings.machine
    assert calls[0]["include_local_variables"] is False
    assert tags == {"component": "voice"}


def test_an_event_carries_frames_but_not_the_message_a_frame_held(monkeypatch, tmp_path):
    keyfile(monkeypatch, tmp_path, "https://key@example.invalid/1\n")
    envelopes = []

    class Collect(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope)

    real = sentry_sdk.init
    monkeypatch.setattr(
        sentry_sdk, "init", lambda **kw: real(**kw, transport=Collect, default_integrations=False)
    )
    marker = uuid.uuid4().hex

    def handle(text):
        raise ValueError("the bridge failed")

    try:
        assert sentry.init("whatsapp") is True
        try:
            handle(marker)
        except ValueError as e:
            sentry_sdk.capture_exception(e)
        sentry_sdk.flush()
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)

    [event] = [item.payload.json for env in envelopes for item in env.items if item.type == "event"]
    frames = event["exception"]["values"][0]["stacktrace"]["frames"]
    assert [f["function"] for f in frames][-1] == "handle"
    assert not any("vars" in f for f in frames)
    assert marker not in json.dumps(event)


def test_a_step_that_raises_in_the_kernel_is_captured_once(fresh, monkeypatch):
    captured = []
    monkeypatch.setattr(sentry_sdk, "capture_exception", captured.append)

    async def raising(ctx):
        raise RuntimeError("the step raised")

    async def go():
        a = await new_task(fresh)
        await scripted.run_judge(fresh, a, "precise")
        await ticks(only(serve.Kernel(None, {State.PLAN: raising}, None, fresh), a), fresh, 1)

    asyncio.run(go())
    assert [str(e) for e in captured] == ["the step raised"]


def test_the_sentry_routine_loads_like_the_others():
    from core import routines

    r = routines.load("sentry")
    assert r.runner == "task" and r.project == "valor"
