"""A task's Postgres is given time to shut down and to recover (VALOR-PH,
#3689): a fast shutdown whose checkpoint outlasts a minute is waited for,
not reaped mid-checkpoint, and a start that has crash recovery to run is
waited for, not refused while the server comes up. `pg_ctl` is a fake that
reads its `-t` and needs a set number of seconds, so nothing sleeps.
Live spend: none."""

import subprocess

import pytest

from core import runs, workspace

pytestmark = pytest.mark.spend(usd=0)


class PgCtl:
    """`pg_ctl` needing `needs` seconds for `stop` or `start`; `running`
    is the server's state, `status` answers from it."""

    def __init__(self, needs: dict[str, float], running: bool):
        self.needs, self.running, self.calls = needs, running, []

    def __call__(self, lay, task_id, *argv):
        word = argv[-1]
        self.calls.append(word)
        ok = True
        if word == "status":
            ok = self.running
        elif word in ("start", "stop"):
            ok = self.needs.get(word, 0) <= float(argv[argv.index("-t") + 1])
            if ok:
                self.running = word == "start"
        return subprocess.CompletedProcess(list(argv), 0 if ok else 1, "", "")


@pytest.fixture
def lay(tmp_path):
    lay = workspace.Layout(tmp_path / "w")
    (lay.pg / "data").mkdir(parents=True)
    return lay


def use(monkeypatch, fake):
    monkeypatch.setattr(workspace, "_service_run", fake)


def test_a_shutdown_checkpoint_past_a_minute_is_waited_for_not_reaped(lay, monkeypatch):
    (lay.pg / "data" / "postmaster.pid").write_text("4242\n")
    lay.profiles.mkdir(parents=True)
    (lay.profiles / "service.sb").write_text("")
    fake = PgCtl({"stop": 90}, running=True)
    use(monkeypatch, fake)
    monkeypatch.setattr(runs, "sandboxed_pids", lambda *a: [4242])
    monkeypatch.setattr(runs, "commands", lambda pids: {4242: "postgres"})
    reaped = []
    monkeypatch.setattr(runs, "reap_sandboxed", lambda *a: reaped)
    got = workspace.stop_services("t1", lay)
    assert fake.calls == ["stop"] and not fake.running
    assert got == [{"pid": 4242, "command": "postgres", "signal": "stopped"}]


def test_a_start_with_crash_recovery_past_a_minute_comes_up(lay, monkeypatch):
    fake = PgCtl({"start": 82}, running=False)  # 27 s of sync and 54 s of redo, observed
    use(monkeypatch, fake)
    workspace._start_postgres(lay, "t1")
    assert fake.calls == ["status", "start"] and fake.running


def test_a_start_that_never_gets_ready_is_still_refused(lay, monkeypatch):
    use(monkeypatch, PgCtl({"start": float("inf")}, running=False))
    with pytest.raises(workspace.Refused, match="postgres.log"):
        workspace._start_postgres(lay, "t1")


def test_a_running_server_is_not_started_again(lay, monkeypatch):
    fake = PgCtl({}, running=True)
    use(monkeypatch, fake)
    workspace._start_postgres(lay, "t1")
    assert fake.calls == ["status"]
