"""A setting exported empty is unset: it takes its default (`core/settings._env`)."""

from core.settings import Settings


def test_empty_port_is_the_default(monkeypatch):
    monkeypatch.setenv("VALOR_PGPORT", "")
    monkeypatch.setenv("VALOR_SERVE_TICK_S", "")
    s = Settings()
    assert s.pgport == 5432 and s.serve_tick_s == 60.0


def test_set_and_unset(monkeypatch):
    monkeypatch.setenv("VALOR_PGPORT", "5433")
    assert Settings().pgport == 5433
    monkeypatch.delenv("VALOR_PGPORT")
    assert Settings().pgport == 5432


def test_empty_plugin_dirs_still_means_none(monkeypatch):
    monkeypatch.setenv("VALOR_PLUGIN_DIRS", "")
    assert len(Settings().plugin_dirs) == 1


def named(monkeypatch, computer: str | None, host: str = "Mac.local") -> list[list[str]]:
    """This Mac's `scutil` gives `computer` (None: there is no `scutil`)
    and its network hostname is `host`. Returns the commands run."""
    import socket
    import subprocess
    from types import SimpleNamespace

    ran = []

    def run(argv, **kw):
        ran.append(argv)
        if computer is None:
            raise FileNotFoundError(argv[0])
        return SimpleNamespace(stdout=computer + "\n")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(socket, "gethostname", lambda: host)
    return ran


def test_unset_machine_is_the_computer_name_not_the_hostname(monkeypatch):
    # The Cowboy, 2026-12-31: its jobs say "Valor the Cowboy", an ssh shell
    # read "Mac" from the hostname, and earlier its LocalHostName.
    ran = named(monkeypatch, "Valor the Cowboy")
    monkeypatch.delenv("VALOR_MACHINE", raising=False)
    monkeypatch.setenv("VALOR_MACHINE", "")
    s = Settings()
    assert (s.machine, s.default_machine) == ("Valor the Cowboy", "Valor the Cowboy")
    assert ran[0] == ["/usr/sbin/scutil", "--get", "ComputerName"]


def test_set_machine_wins_and_runs_no_scutil(monkeypatch):
    ran = named(monkeypatch, "Valor the Cowboy")
    monkeypatch.setenv("VALOR_MACHINE", "Valor the Pirate")
    monkeypatch.setenv("VALOR_DEFAULT_MACHINE", "Valor the Captain")
    s = Settings()
    assert (s.machine, s.default_machine, ran) == ("Valor the Pirate", "Valor the Captain", [])


def test_without_scutil_the_hostname(monkeypatch):
    named(monkeypatch, None, host="box.example")
    monkeypatch.delenv("VALOR_MACHINE", raising=False)
    assert Settings().machine == "box"
    named(monkeypatch, "", host="box.example")
    assert Settings().machine == "box"
