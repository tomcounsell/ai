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
