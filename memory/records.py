"""What memory holds, and the one backend it holds it in.

Every model is popoto's, on its Postgres backend in the schema `memory`,
connected as memory's own role. No Redis: each model names the `postgres`
backend, and `use` installs it before any read or write.

The store may be shared by the four Macs (docs/machine.md, The shared
memory store), so every record and every taken row names its `ledger`, the
kernel database it came from (`<machine>/<database>`): ledger ids are only
unique within one. A record is named across the store by `ref`,
`<ledger>/<key>`.
"""

import popoto
from popoto.backends import get_backend, reset_bindings, set_backend
from popoto.backends.postgres import PostgresBackend, close_pools

SCHEMA = "memory"

_dsn: str | None = None


class Record(popoto.Model):
    """One raw entry: a row's words, or one text entry of a turn's
    transcript. `key` is `<ledger id>.<entry index>` within its `ledger`, so
    saving a row's records again overwrites them. It carries the client and
    the project of the task it came from. `meta` holds what the label is
    rendered from (origin, task, turn, provenance, correction number) and
    `ledger_at`, the row's time in epoch seconds."""

    key = popoto.KeyField()
    ledger = popoto.KeyField()
    client = popoto.KeyField()
    project = popoto.KeyField()
    ledger_id = popoto.SortedField(type=int, partition_by="project")
    origin = popoto.StringField()
    text = popoto.StringField()
    words = popoto.BM25Field(source="text")
    meta = popoto.DictField()

    class Meta:
        backend = "postgres"


class Ingested(popoto.Model):
    """One per ledger row taken, saved after its records."""

    ledger = popoto.KeyField()
    ledger_id = popoto.KeyField()

    class Meta:
        backend = "postgres"


class Standard(popoto.Model):
    """A record Valor has judged a standard of working: recalled for any
    client's task. Made from a `memory.marked` ledger row."""

    record = popoto.KeyField()

    class Meta:
        backend = "postgres"


class Confined(popoto.Model):
    """A record a correction named as a client fact found in another
    client's Brief: recalled for its own client's tasks only, mark or no
    mark. Made from that `correction.recorded` row."""

    record = popoto.KeyField()

    class Meta:
        backend = "postgres"


class ChatTurn(popoto.Model):
    """One message of a chat, in its own words: a person's, or one Valor
    sent. `agent_id` is `<ledger>|<chat>|<project>|<client>`, so a thread
    only ever holds one project's and client's turns. Never a recall
    candidate: it is popoto's consolidation's input (`chats.py`), which
    also writes its facts here, kind `fact`, with no thread."""

    uid = popoto.AutoKeyField()
    agent_id = popoto.KeyField()
    thread = popoto.KeyField(default="")
    mid = popoto.KeyField(default="")
    row = popoto.IntField(default=0)
    content = popoto.StringField(default="")
    speaker = popoto.StringField(null=True, default=None)
    occurred_at = popoto.DatetimeField(null=True, default=None)
    memory_kind = popoto.StringField(default="turn")
    derived_from = popoto.ListField(default=list)
    _memory_speaker_field = "speaker"
    _memory_time_field = "occurred_at"
    _memory_thread_field = "thread"
    _memory_order_field = "occurred_at"
    _memory_kind_field = "memory_kind"
    _memory_sources_field = "derived_from"

    class Meta:
        backend = "postgres"


class ChatThread(popoto.Model):
    """One thread of `ChatTurn`s: its chat, project and client, its last
    turn's ledger id and time, the last turn it was consolidated at
    (`done`), and the keys of the `chat_fact` Records it wrote, which the
    next consolidation replaces."""

    ledger = popoto.KeyField()
    agent_id = popoto.KeyField()
    thread = popoto.KeyField()
    chat = popoto.StringField(default="")
    project = popoto.StringField(default="")
    client = popoto.StringField(default="")
    last_id = popoto.IntField(default=0)
    last_at = popoto.FloatField(default=0.0)
    done = popoto.IntField(default=0)
    keys = popoto.ListField(default=list)

    class Meta:
        backend = "postgres"


class Moved(popoto.Model):
    """A project whose repo moved: its rows are kept under `to`, and any
    row taken later for `project` is too. Made from a `memory.moved` row."""

    project = popoto.KeyField()
    to = popoto.StringField()

    class Meta:
        backend = "postgres"


def moved(project: str) -> str:
    """The project `project`'s rows are kept under, after every recorded
    move. A move drops the record of a move away from its own `to`, so the
    walk always ends."""
    while hits := Moved.query.filter(project=project):
        project = hits[0].to
    return project


def ref(ledger: str, key: str) -> str:
    """A record's name across the store."""
    return f"{ledger}/{key}"


def split(name: str) -> tuple[str, str]:
    """`ref`'s inverse: the ledger and the key."""
    ledger, _, key = str(name).rpartition("/")
    return ledger, key


def use(dsn: str) -> PostgresBackend:
    """Install the backend for `dsn`, replacing one installed for another
    database."""
    global _dsn
    if _dsn != dsn:
        reset()
        set_backend(PostgresBackend(dsn=dsn, schema=SCHEMA))
        _dsn = dsn
    return get_backend()


def reset() -> None:
    """Forget the installed backend, its cached tables, and its pools."""
    global _dsn
    set_backend(None)
    reset_bindings()
    close_pools()
    _dsn = None
