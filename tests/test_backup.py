"""The backup's digests: streamed, and the same bytes the manifests written
before 2026-12-03 hashed with `string_agg`, which passed Postgres's 1 GB
string limit on the Delta and failed every nightly backup from 2026-11-09."""

import dataclasses
import shutil
import tempfile
import threading
from pathlib import Path

import psycopg
import pytest

from core import backup, db, machine
from core.settings import settings

# The formula every manifest before 2026-12-03 was written with.
STRING_AGG = {
    "events": (
        "SELECT count(*), COALESCE(max(id), 0), encode(sha256(convert_to(COALESCE(string_agg("
        "id::text || '|' || task_id || '|' || type || '|' || payload::text || '|' || at::text, "
        "E'\\n' ORDER BY id), ''), 'UTF8')), 'hex') FROM events"
    ),
    "documents": (
        "SELECT count(*), 0, encode(sha256(convert_to(COALESCE(string_agg("
        "kind || '|' || id || '|' || body::text || '|' || created_at::text, "
        "E'\\n' ORDER BY kind, id), ''), 'UTF8')), 'hex') FROM documents"
    ),
}

SCHEMA = """
CREATE TABLE documents (kind text NOT NULL, id text NOT NULL, body jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY (kind, id));
CREATE TABLE events (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, task_id text NOT NULL,
    type text NOT NULL, payload jsonb NOT NULL DEFAULT '{}'::jsonb, at timestamptz NOT NULL DEFAULT clock_timestamp());
"""


def old(conn) -> dict:
    conn.execute("SET TIME ZONE 'UTC'")
    out = {}
    for table, query in STRING_AGG.items():
        rows, max_id, digest = conn.execute(query).fetchone()
        out[table] = {"rows": rows, "sha256": digest}
        if table == "events":
            out[table]["max_id"] = max_id
    return out


def fill(conn, n: int) -> None:
    for i in range(n):
        conn.execute(
            "INSERT INTO events (task_id, type, payload) VALUES (%s, 'note.made', %s::jsonb)",
            (f"t{i % 3}", f'{{"text": "café ✓ 日本 {i}", "n": {i}}}'),
        )
        conn.execute(
            "INSERT INTO documents (kind, id, body) VALUES ('note', %s, %s::jsonb)",
            (f"d{i}", '{"who": "Zoë"}'),
        )


@pytest.fixture
def cluster(monkeypatch):
    """A scratch cluster holding the two tables, its directory short
    enough for a socket path (macOS refuses one past 103 bytes). A turn's
    `LC_CTYPE=C.UTF-8` is no macOS locale, and a postmaster started under
    it stops at startup, so the locale is set."""
    monkeypatch.setenv("LC_ALL", "C")
    scratch = Path(tempfile.mkdtemp(prefix="vb-", dir="/tmp"))
    monkeypatch.setattr(backup, "settings", dataclasses.replace(settings, pg_scratch=str(scratch)))
    c = backup.start_cluster()
    monkeypatch.setattr(backup, "settings", dataclasses.replace(backup.settings, pg_data_dir=str(c.data)))
    with psycopg.connect(c.dsn(), autocommit=True) as conn:
        conn.execute("CREATE DATABASE ledger_src")
    with psycopg.connect(c.dsn("ledger_src")) as conn:
        conn.execute(SCHEMA)
    yield c
    backup.stop_cluster(c)
    shutil.rmtree(scratch, ignore_errors=True)


def test_digests_are_the_string_agg_digests_on_empty_and_multibyte_tables(cluster):
    with psycopg.connect(cluster.dsn("ledger_src")) as conn:
        assert backup.digests(conn) == old(conn)
        assert backup.digests(conn)["events"]["rows"] == 0
        fill(conn, 12)
        conn.commit()
        assert backup.digests(conn) == old(conn)


def test_digests_stream_past_one_batch(cluster, monkeypatch):
    monkeypatch.setattr(backup, "DIGEST_BATCH", 5)
    with psycopg.connect(cluster.dsn("ledger_src")) as conn:
        fill(conn, 23)
        conn.commit()
        got = backup.digests(conn)
        assert got == old(conn)
        assert got["events"] == {"rows": 23, "sha256": got["events"]["sha256"], "max_id": 23}


def test_a_dump_restores_and_matches_its_manifest(cluster, tmp_path):
    with psycopg.connect(cluster.dsn("ledger_src")) as conn:
        fill(conn, 7)
    path, manifest, _ = backup.dump(
        backup_dir=tmp_path, database="ledger_src", dsn=cluster.dsn("ledger_src"), keep=3
    )
    assert manifest["events"]["rows"] == 7 and manifest["documents"]["rows"] == 7
    summary = backup.restore(path, prefix="vr-")
    assert summary["match"] and summary["events"] == 7


# -- the backup and a migrate at 03:00 (task 99962267) ----------------------------------------


def _owner(dsn: str) -> str:
    return settings.dsn(owner=True, database=psycopg.conninfo.conninfo_to_dict(dsn)["dbname"])


def _migrating(name: str):
    """`db.migrate(name)` on a thread: the thread and what it raised."""
    raised: list[BaseException] = []

    def go():
        try:
            db.migrate(name)
        except BaseException as exc:  # noqa: BLE001  the test reads it
            raised.append(exc)

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t, raised


def test_a_migrate_during_the_backup_finishes_and_pg_dumps_lock_is_granted(fresh):
    """2026-12-10 03:00: `dump` exported its snapshot and read `events`;
    the rollout's migrate queued for ACCESS EXCLUSIVE (DROP TRIGGER) behind
    it; pg_dump's LOCK TABLE queued behind the migrate. Nothing moved for
    eight hours. Migrate now takes no lock a reader blocks, so it ends
    while the backup's read is open, and pg_dump's lock is granted."""
    name = psycopg.conninfo.conninfo_to_dict(fresh)["dbname"]
    backup_ = psycopg.connect(_owner(fresh))
    backup_.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    try:
        backup_.execute("SELECT pg_export_snapshot()")
        backup.digests(backup_)
        t, raised = _migrating(name)
        t.join(15)
        finished = not t.is_alive()
        with psycopg.connect(_owner(fresh)) as dump_:
            dump_.execute("SET lock_timeout = '10s'")
            dump_.execute("LOCK TABLE public.documents, public.events IN ACCESS SHARE MODE")
        assert finished and raised == []
    finally:
        backup_.rollback()
        backup_.close()
    with psycopg.connect(_owner(fresh), autocommit=True) as c:
        c.execute("SET statement_timeout = '10s'")
        c.execute("INSERT INTO events (task_id, type) VALUES ('t', 'note.made')")
        for refused in ("UPDATE events SET type = 'x'", "DELETE FROM events", "TRUNCATE events"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(refused)
        triggers = c.execute(
            "SELECT tgname FROM pg_trigger WHERE tgrelid = 'events'::regclass AND NOT tgisinternal ORDER BY 1"
        ).fetchall()
    assert [r[0] for r in triggers] == ["events_append_only", "events_no_truncate", "events_notify"]


def test_a_migrate_that_needs_a_strong_lock_behind_an_open_read_fails_within_its_lock_timeout(
    fresh, monkeypatch
):
    """A verdict-enum change takes ACCESS EXCLUSIVE: behind the backup it
    fails in `MIGRATE_LOCK_TIMEOUT_S`, and the rollout tries it again at
    its next tick, instead of queuing every reader of the ledger."""
    name = psycopg.conninfo.conninfo_to_dict(fresh)["dbname"]
    reader = psycopg.connect(_owner(fresh))
    try:
        reader.execute("SELECT count(*) FROM events")
        monkeypatch.setattr(machine, "constraint_name", lambda: "events_verdict_in_enum_changed")
        t, raised = _migrating(name)
        t.join(db.MIGRATE_LOCK_TIMEOUT_S + 10)
        assert not t.is_alive() and [type(e) for e in raised] == [psycopg.errors.LockNotAvailable]
    finally:
        reader.rollback()
        reader.close()
        t.join(30)
    db.migrate(name)
    monkeypatch.undo()
    db.migrate(name)
