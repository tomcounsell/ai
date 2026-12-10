"""The backup's digests: streamed, and the same bytes the manifests written
before 2026-12-03 hashed with `string_agg`, which passed Postgres's 1 GB
string limit on the Delta and failed every nightly backup from 2026-11-09.
And the backup and a migrate taking turns on `db.SCHEMA_LOCK`."""

import dataclasses
import shutil
import subprocess
import tempfile
import threading
import time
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


# -- the backup and a migrate take turns on db.SCHEMA_LOCK (2026-12-10) ------------------------
#
# At 03:00 the backup exported its snapshot and read `events`; the update's
# migrate queued for ACCESS EXCLUSIVE (DROP TRIGGER) behind it; pg_dump's
# LOCK TABLE queued behind the migrate, and the backup waited on pg_dump in
# Python, so Postgres saw no cycle and every ledger query queued for hours.


def _owner(dsn: str) -> str:
    return settings.dsn(owner=True, database=psycopg.conninfo.conninfo_to_dict(dsn)["dbname"])


def _thread(fn, *args):
    """`fn(*args)` on a thread: the thread, and a list of what it returned or raised."""
    out: list = []

    def go():
        try:
            out.append(fn(*args))
        except BaseException as exc:  # noqa: BLE001  the test reads it
            out.append(exc)

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t, out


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
        t, migrated = _thread(db.migrate, name)
        t.join(15)
        finished = not t.is_alive()
        with psycopg.connect(_owner(fresh)) as dump_:
            dump_.execute("SET lock_timeout = '10s'")
            dump_.execute("LOCK TABLE public.documents, public.events IN ACCESS SHARE MODE")
        assert finished and len(migrated) == 1 and isinstance(migrated[0], str), migrated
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


def _until(predicate, seconds: float = 15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := predicate():
            return found
        time.sleep(0.05)
    return None


def _advisory_waiter(dsn: str):
    """The pid waiting on an advisory lock in this database, if one is."""
    with psycopg.connect(_owner(dsn), autocommit=True) as c:
        row = c.execute(
            "SELECT l.pid FROM pg_locks l JOIN pg_database d ON d.oid = l.database "
            "WHERE d.datname = current_database() AND l.locktype = 'advisory' AND NOT l.granted"
        ).fetchone()
        return row and row[0]


def _relation_locks(dsn: str, pid: int) -> int:
    with psycopg.connect(_owner(dsn), autocommit=True) as c:
        return c.execute(
            "SELECT count(*) FROM pg_locks WHERE pid = %s AND locktype = 'relation'", (pid,)
        ).fetchone()[0]


def _finish(dsn: str, *threads) -> None:
    """Join the threads; any still stuck (the 2026-12-10 cycle, on code
    without the lock) is ended by terminating the database's other sessions."""
    for t in threads:
        t.join(20)
    if any(t.is_alive() for t in threads):
        with psycopg.connect(_owner(dsn), autocommit=True) as c:
            c.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        for t in threads:
            t.join(30)


def _schema_of(path: Path) -> str:
    return subprocess.run(
        [str(Path(settings.pg_bin) / "pg_restore"), "--schema-only", "-f", "-", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


@pytest.fixture
def ledger(fresh, monkeypatch):
    """The module's freshly migrated database and its event count, with `backup` pointed at its
    cluster's data directory and at a short scratch directory for restores."""
    with psycopg.connect(_owner(fresh), autocommit=True) as c:
        data = c.execute("SHOW data_directory").fetchone()[0]
        c.execute("INSERT INTO events (task_id, type) VALUES ('t', 'note.made')")
        rows = c.execute("SELECT count(*) FROM events").fetchone()[0]
    scratch = Path(tempfile.mkdtemp(prefix="vb-", dir="/tmp"))
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setattr(
        backup, "settings", dataclasses.replace(settings, pg_data_dir=data, pg_scratch=str(scratch))
    )
    yield fresh, psycopg.conninfo.conninfo_to_dict(fresh)["dbname"], rows
    monkeypatch.undo()
    db.migrate(psycopg.conninfo.conninfo_to_dict(fresh)["dbname"])
    shutil.rmtree(scratch, ignore_errors=True)


def test_a_migrate_that_arrives_mid_dump_waits_for_it_and_the_dump_is_whole(ledger, tmp_path, monkeypatch):
    dsn, name, rows = ledger
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "pg_dump").write_text(
        f'#!/bin/sh\ntouch "{shim}/started"\nwhile [ ! -e "{shim}/go" ]; do sleep 0.05; done\n'
        f'exec "{Path(settings.pg_bin) / "pg_dump"}" "$@"\n'
    )
    (shim / "pg_dump").chmod(0o755)
    out = tmp_path / "dumps"
    out.mkdir()
    old = machine.constraint_name()
    dumping, dumped = _thread(
        lambda: backup.dump(backup_dir=out, database=name, dsn=_owner(dsn), pg_bin=str(shim), keep=3)
    )
    migrating = None
    try:
        assert _until(lambda: (shim / "started").exists()), dumped
        # A verdict-enum change: the migrate must take ACCESS EXCLUSIVE on events.
        monkeypatch.setattr(machine, "constraint_name", lambda: "events_verdict_in_enum_changed")
        migrating, migrated = _thread(db.migrate, name)
        waiter = _until(lambda: _advisory_waiter(dsn))
        assert waiter, "the migrate is not waiting on the schema lock"
        assert _relation_locks(dsn, waiter) == 0
        assert migrating.is_alive()
    finally:
        (shim / "go").touch()
        _finish(dsn, dumping, *([migrating] if migrating else []))
    assert len(dumped) == 1 and isinstance(dumped[0], tuple), dumped
    path, manifest, _ = dumped[0]
    assert len(migrated) == 1 and isinstance(migrated[0], str), migrated
    with psycopg.connect(_owner(dsn), autocommit=True) as c:
        assert c.execute(
            "SELECT conname FROM pg_constraint WHERE conname LIKE 'events_verdict_in_enum%%'"
        ).fetchall() == [("events_verdict_in_enum_changed",)]
    schema = _schema_of(path)
    for trigger in ("events_append_only", "events_no_truncate", "events_notify"):
        assert f"CREATE TRIGGER {trigger} " in schema
    assert old in schema and "events_verdict_in_enum_changed" not in schema
    assert manifest["events"]["rows"] == rows
    assert backup.restore(path, prefix="vr-")["match"]


def test_a_backup_that_arrives_mid_migrate_snapshots_after_it(ledger, tmp_path):
    dsn, name, rows = ledger
    holder = psycopg.connect(_owner(dsn))
    dumping = None
    try:
        holder.execute(db.SCHEMA_LOCK)
        holder.commit()
        holder.execute(
            f"ALTER TABLE events RENAME CONSTRAINT {machine.constraint_name()} TO events_verdict_in_enum_changed"
        )
        holder.execute("INSERT INTO events (task_id, type) VALUES ('t', 'note.made')")
        dumping, dumped = _thread(
            lambda: backup.dump(backup_dir=tmp_path, database=name, dsn=_owner(dsn), keep=3)
        )
        waiter = _until(lambda: _advisory_waiter(dsn))
        assert waiter, "the backup is not waiting on the schema lock"
        assert _relation_locks(dsn, waiter) == 0
        holder.commit()
    finally:
        holder.close()
        if dumping:
            _finish(dsn, dumping)
    assert len(dumped) == 1 and isinstance(dumped[0], tuple), dumped
    path, manifest, _ = dumped[0]
    assert manifest["events"]["rows"] == rows + 1
    schema = _schema_of(path)
    assert "events_verdict_in_enum_changed" in schema
    for trigger in ("events_append_only", "events_no_truncate", "events_notify"):
        assert f"CREATE TRIGGER {trigger} " in schema
    assert backup.restore(path, prefix="vr-")["match"]
