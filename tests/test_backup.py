"""The backup's digests: streamed, and the same bytes the manifests written
before 2026-12-03 hashed with `string_agg`, which passed Postgres's 1 GB
string limit on the Cowboy and failed every nightly backup from 2026-11-09."""

import dataclasses
import shutil
import tempfile
from pathlib import Path

import psycopg
import pytest

from core import backup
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
