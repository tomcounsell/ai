"""What is true about a project over time (docs/memory.md, Facts; issue
#3684): dated facts that supersede one another, the entities they are
about under every name each has had, typed links between them, and how far
each source was read.

Each model stores the project (its spec's `repo`) and client, as `Record`
does, and the ledger its row came from. A fact, entity or link is named
across the store by `<ledger>/<row id>`, its ledger row's. Every row is
one unit, taken by `take` from plain data as `ingest.save` hands it over,
so a rebuild from the ledger restores the same facts, intervals, chains
and links, and a unit taken again writes nothing twice.

`prepare` turns one write a turn asked for into the rows to append, or
refuses it as bad input, reading what is stored; it writes nothing.
`read` answers what was true at a date, a fact's history, what a fact or
entity links to, and the sources. Popoto's validity intervals are
half-open: as of the instant a fact is superseded, its successor holds and
it does not.
"""

import hashlib
import math
import re
from datetime import UTC, datetime
from typing import Any

import popoto
from popoto.fields.constants import Defaults
from popoto.fields.supersession import SupersessionProtocol

from memory.recall import quote
from memory.records import ref, split, use

# The rows this module takes (`core/memory.py` adds them to its TYPES).
TYPES = (
    "fact.added",
    "fact.superseded",
    "fact.confirmed",
    "entity.added",
    "entity.aliased",
    "link.added",
    "source.read",
)
# How far `--related` walks by default, and at most.
DEPTH, MOST_DEPTH = 2, 6


class Fact(popoto.Model):
    """One claim about the project, true from `since` until a successor
    supersedes it (a merge supersedes several). `source` cites where it came from (`commit:<sha>`,
    `telegram:<chat>/<message>`, `<ledger>/<row>`); `reported` and
    `evidence` hold a claim that has both, and `why_differs` the reason."""

    key = popoto.KeyField()
    ledger = popoto.KeyField()
    project = popoto.KeyField()
    client = popoto.KeyField()
    kind = popoto.StringField()
    claim = popoto.StringField()
    reported = popoto.StringField(null=True)
    evidence = popoto.StringField(null=True)
    why_differs = popoto.StringField(null=True)
    source = popoto.StringField()
    source_at = popoto.FloatField()
    since = popoto.FloatField()
    supersedes = popoto.StringField(null=True)
    reason = popoto.StringField(null=True)
    about = popoto.ListField(null=True)
    # A merge (docs/memory.md, People): every fact it superseded, `supersedes` the first.
    merges = popoto.ListField(null=True)
    # A fact put back by undoing that merge.
    undoes = popoto.StringField(null=True)
    validity = popoto.ValidityField()

    class Meta:
        backend = "postgres"


class Confirmation(popoto.Model):
    """A person's answer confirming a fact: `answer` names its ledger row
    (`<ledger>/<id>`). A fact with none is inferred."""

    fact = popoto.KeyField()
    answer = popoto.StringField()
    by = popoto.StringField()
    at = popoto.FloatField()

    class Meta:
        backend = "postgres"


class Entity(popoto.Model):
    """A person, decision, event or concept of the project."""

    key = popoto.KeyField()
    ledger = popoto.KeyField()
    project = popoto.KeyField()
    client = popoto.KeyField()
    kind = popoto.StringField()
    name = popoto.StringField()

    class Meta:
        backend = "postgres"


class Alias(popoto.Model):
    """One name an entity has had, case and spaces folded: unique per
    project and client."""

    alias = popoto.KeyField()
    project = popoto.KeyField()
    client = popoto.KeyField()
    entity = popoto.StringField()
    name = popoto.StringField()

    class Meta:
        backend = "postgres"


class Link(popoto.Model):
    """A typed link between two facts or entities; `graph` holds the same
    edge for the bounded walk."""

    key = popoto.KeyField()
    ledger = popoto.KeyField()
    project = popoto.KeyField()
    client = popoto.KeyField()
    a = popoto.StringField()
    b = popoto.StringField()
    kind = popoto.StringField()
    source = popoto.StringField(null=True)
    graph = popoto.CoOccurrenceField()

    class Meta:
        backend = "postgres"


class Source(popoto.Model):
    """One channel the project's facts are read from: when a read was last
    tried, when one last succeeded, and how far it got."""

    channel = popoto.KeyField()
    project = popoto.KeyField()
    client = popoto.KeyField()
    last_tried = popoto.FloatField()
    last_ok = popoto.FloatField(null=True)
    upto = popoto.StringField(null=True)

    class Meta:
        backend = "postgres"


# The models keyed by project, and the fields each derives from the others
# or from its chain.
KEYED = (Fact, Entity, Alias, Link, Source)
DERIVED = ("validity", "words", "graph")


def remake(rows: list[dict[str, Any]]) -> None:
    """Save each fact's fields again (its old row deleted), oldest first,
    each successor closing the fact it supersedes at its own `since`, so
    every chain, interval and head is as it was."""
    made: dict[str, Fact] = {}
    for v in sorted(rows, key=lambda v: (v["since"], v["ledger"], int(v["key"]))):
        new = Fact(**v, validity=v["since"])
        closes = [
            made.get(n) or fact(v["ledger"], v["project"], v["client"], n)
            for n in (v.get("merges") or [v["supersedes"]] if v["supersedes"] else [])
        ]
        _close(new, [o for o in closes if o is not None], v["since"])
        made[ref(v["ledger"], v["key"])] = new


def _close(new: Fact, old: list[Fact], at: float) -> None:
    """Save `new` closing each of `old` at `at`. Popoto keeps one back link
    per fact, which each close rewrites, so the first (`supersedes`) is
    closed last and the back link names it."""
    if not old:
        new.save()
        return
    SupersessionProtocol.save_and_invalidate(new, closes=old[-1], at=at)
    for o in reversed(old[:-1]):
        SupersessionProtocol.invalidate(o, at=at, superseded_by=new)


def fold(name: str) -> str:
    """An alias as stored: case and runs of space folded."""
    return " ".join(str(name).split()).casefold()


def when(value: Any) -> float:
    """Epoch seconds from a number or an ISO date or time (UTC when it
    names no zone)."""
    if isinstance(value, int | float):
        return float(value)
    try:
        t = datetime.fromisoformat(str(value).strip())
    except ValueError:
        raise ValueError(f"{value!r} is not a date (YYYY-MM-DD or an ISO time)") from None
    return t.timestamp() if t.tzinfo else t.replace(tzinfo=UTC).timestamp()


def day(t: float | None) -> str:
    if not t:
        return "never"
    d = datetime.fromtimestamp(t, UTC)
    return (
        d.strftime("%Y-%m-%d")
        if (d.hour, d.minute, d.second) == (0, 0, 0)
        else d.strftime("%Y-%m-%d %H:%M UTC")
    )


# -- naming -------------------------------------------------------------------------


def _ref(ledger: str, value: Any) -> tuple[str, str] | None:
    """A name's ledger and row id: `<ledger>/<id>`, or a bare id of this
    ledger; None for anything else."""
    text = str(value).strip()
    if text.isdigit():
        return ledger, text
    at, key = split(text)
    return (at, key) if at and key.isdigit() else None


def fact(ledger: str, project: str, client: str, name: Any) -> Fact | None:
    found = _ref(ledger, name)
    if found is None:
        return None
    hits = Fact.query.filter(ledger=found[0], key=found[1], project=project, client=client)
    return hits[0] if hits else None


def entity(ledger: str, project: str, client: str, name: Any) -> Entity | None:
    """The entity a name or alias resolves to, or its row name."""
    found = _ref(ledger, name)
    if found is not None:
        hits = Entity.query.filter(ledger=found[0], key=found[1], project=project, client=client)
        if hits:
            return hits[0]
    held = Alias.query.filter(alias=fold(name), project=project, client=client) if fold(name) else []
    if not held:
        return None
    at, key = split(held[0].entity)
    hits = Entity.query.filter(ledger=at, key=key, project=project, client=client)
    return hits[0] if hits else None


def _node(ledger: str, project: str, client: str, name: Any) -> str:
    """A link end: a fact's or an entity's name."""
    found = fact(ledger, project, client, name) or entity(ledger, project, client, name)
    if found is None:
        raise ValueError(f"no fact or entity {name!r} in this project")
    return ref(found.ledger, found.key)


def _text(write: dict[str, Any], field: str) -> str:
    value = write.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{write.get('op')} needs {field}")
    return value


# -- writes -------------------------------------------------------------------------


def prepare(
    dsn: str, *, ledger: str, project: str, client: str, write: dict[str, Any]
) -> tuple[list[tuple[str, dict]], str | None]:
    """The rows one write appends, in order, each payload without its
    project, client, key or provenance; and the name the write resolves to
    when no row is needed (an entity already known, an alias it holds).
    A write that cannot be stored as asked raises ValueError."""
    use(dsn)
    op = write.get("op")
    if op in ("fact", "supersede"):
        since = when(write.get("since") if write.get("since") is not None else _text(write, "since"))
        payload = {
            "kind": _text(write, "kind"),
            "claim": _text(write, "claim"),
            "source": _text(write, "source"),
            "source_at": when(write["source_at"]) if write.get("source_at") is not None else since,
            "since": since,
            "about": [_entity_ref(ledger, project, client, n) for n in write.get("about") or []],
        }
        payload.update(
            {k: write[k] for k in ("reported", "evidence", "why_differs", "undoes") if write.get(k)}
        )
        if op == "fact":
            return [("fact.added", payload)], None
        asked = write.get("old")
        olds = []
        for name in dict.fromkeys(asked if isinstance(asked, list) else [_text(write, "old")]):
            old = fact(ledger, project, client, name)
            if old is None:
                raise ValueError(f"no fact {name!r} in this project")
            head = SupersessionProtocol.chain(old)[-1]
            if (head.ledger, head.key) != (old.ledger, old.key):
                raise ValueError(
                    f"{ref(old.ledger, old.key)} is superseded by {ref(head.ledger, head.key)}; supersede that"
                )
            if since < old.since:
                raise ValueError(
                    f"the new fact's date {day(since)} precedes the start of {ref(old.ledger, old.key)}, {day(old.since)}"
                )
            olds.append(ref(old.ledger, old.key))
        if not olds:
            raise ValueError("supersede needs old")
        payload.update(old=olds[0], reason=_text(write, "reason"))
        if len(olds) > 1:
            payload["merges"] = olds
        return [("fact.superseded", payload)], None
    if op == "unmerge":
        note = fact(ledger, project, client, write.get("fact", ""))
        if note is None:
            raise ValueError(f"no fact {write.get('fact')!r} in this project")
        name = ref(note.ledger, note.key)
        if not note.merges:
            raise ValueError(f"{name} is not a merge of several facts")
        head = SupersessionProtocol.chain(note)[-1]
        if (head.ledger, head.key) != (note.ledger, note.key):
            raise ValueError(f"{name} is superseded by {ref(head.ledger, head.key)}; undo that")
        since = max(when(write["since"]) if write.get("since") is not None else datetime.now(UTC).timestamp(),
                    note.since)  # fmt: skip
        out = []
        for n, source in enumerate(note.merges):
            was = fact(ledger, project, client, source)
            if was is None:
                raise ValueError(f"{name} merged {source}, which is not in this project")
            payload = {"kind": was.kind, "claim": was.claim, "source": was.source, "source_at": was.source_at,
                       "since": since, "about": list(was.about or []), "undoes": name,
                       **{k: getattr(was, k) for k in ("reported", "evidence", "why_differs") if getattr(was, k)}}  # fmt: skip
            if n == 0:
                out.append(
                    ("fact.superseded", {**payload, "old": name, "reason": f"undoes the merge {name}"})
                )
            else:
                out.append(("fact.added", payload))
        return out, None
    if op == "confirm":
        found = fact(ledger, project, client, write.get("fact", ""))
        if found is None:
            raise ValueError(f"no fact {write.get('fact')!r} in this project")
        answer = _ref(ledger, write.get("answer", ""))
        if answer is None:
            raise ValueError("confirm needs answer, the ledger row of the answer (<ledger>/<id>)")
        return [("fact.confirmed", {"fact": ref(found.ledger, found.key), "answer": ref(*answer),
                                    "by": write.get("by") or "tom"})], None  # fmt: skip
    if op == "entity":
        name, aliases = _text(write, "name"), [a for a in write.get("aliases") or [] if fold(a)]
        held = {ref(e.ledger, e.key) for n in [name, *aliases] if (e := entity(ledger, project, client, n))}
        if len(held) > 1:
            raise ValueError(f"{name!r} and its aliases name different entities: {', '.join(sorted(held))}")
        if not held:
            return [("entity.added", {"kind": _text(write, "kind"), "name": name, "aliases": aliases})], None
        (known,) = held
        new = [a for a in dict.fromkeys([name, *aliases]) if entity(ledger, project, client, a) is None]
        return [("entity.aliased", {"entity": known, "alias": a}) for a in new], known
    if op == "alias":
        found = entity(ledger, project, client, _text(write, "entity"))
        if found is None:
            raise ValueError(f"no entity {write['entity']!r} in this project")
        alias, own = _text(write, "alias"), ref(found.ledger, found.key)
        holder = entity(ledger, project, client, alias)
        if holder is not None and ref(holder.ledger, holder.key) != own:
            raise ValueError(f"{alias!r} already names {ref(holder.ledger, holder.key)} ({holder.name})")
        return ([] if holder is not None else [("entity.aliased", {"entity": own, "alias": alias})]), own
    if op == "link":
        a, b = (
            _node(ledger, project, client, _text(write, "a")),
            _node(ledger, project, client, _text(write, "b")),
        )
        if a == b:
            raise ValueError("a link joins two different facts or entities")
        return [
            (
                "link.added",
                {"a": a, "b": b, "kind": _text(write, "kind"), "source": write.get("source") or ""},
            )
        ], None
    if op == "source":
        payload = {
            "channel": _text(write, "channel"),
            "ok": bool(write.get("ok", True)),
            "upto": write.get("upto") or "",
        }
        if write.get("at") is not None:
            payload["at"] = when(write["at"])
        return [("source.read", payload)], None
    raise ValueError(
        f"no write {op!r}; one of fact, supersede, unmerge, confirm, entity, alias, link, source"
    )


def _entity_ref(ledger: str, project: str, client: str, name: str) -> str:
    found = entity(ledger, project, client, name)
    if found is None:
        raise ValueError(f"no entity {name!r} in this project; add it first")
    return ref(found.ledger, found.key)


def named(ledger: str, row_id: int, type_: str, payload: dict[str, Any]) -> str:
    """The name a row's write resolves to."""
    if type_ == "entity.aliased":
        return payload["entity"]
    if type_ == "fact.confirmed":
        return payload["fact"]
    if type_ == "source.read":
        return payload["channel"]
    return ref(ledger, str(row_id))


def _link(unit: dict[str, Any], key: str, a: str, b: str, kind: str, source: str) -> None:
    Link.create(key=key, ledger=unit["ledger"], project=unit["project"], client=unit["client"],
                a=a, b=b, kind=kind, source=source)  # fmt: skip
    Link._meta.fields["graph"].link(Link, a, b, initial_weight=Defaults.CO_OCCURRENCE_WEIGHT_CAP)


def take(unit: dict[str, Any]) -> None:
    """Store one row (`ingest.save` calls it, the backend installed)."""
    p, where = unit["payload"], {"project": unit["project"], "client": unit["client"]}
    key, ledger = str(unit["id"]), unit["ledger"]
    kind = unit["type"]
    if kind in ("fact.added", "fact.superseded"):
        new = Fact(
            key=key, ledger=ledger, **where, kind=p["kind"], claim=p["claim"], source=p["source"],
            source_at=float(p["source_at"]), since=float(p["since"]), about=list(p.get("about") or []),
            reported=p.get("reported"), evidence=p.get("evidence"), why_differs=p.get("why_differs"),
            supersedes=p.get("old"), reason=p.get("reason"), merges=p.get("merges"), undoes=p.get("undoes"),
            validity=float(p["since"]),
        )  # fmt: skip
        closes = [
            fact(ledger, unit["project"], unit["client"], n) for n in p.get("merges") or [p.get("old")] if n
        ]
        _close(new, [o for o in closes if o is not None], float(p["since"]))
        for n, target in enumerate(p.get("about") or []):
            _link(unit, f"{key}.{n}", ref(ledger, key), target, "about", p["source"])
    elif kind == "fact.confirmed":
        Confirmation.create(fact=p["fact"], answer=p["answer"], by=p.get("by") or "", at=float(unit["at"]))
    elif kind == "entity.added":
        Entity.create(key=key, ledger=ledger, **where, kind=p["kind"], name=p["name"])
        for name in [p["name"], *p.get("aliases", [])]:
            Alias.create(alias=fold(name), **where, entity=ref(ledger, key), name=name)
    elif kind == "entity.aliased":
        Alias.create(alias=fold(p["alias"]), **where, entity=p["entity"], name=p["alias"])
    elif kind == "link.added":
        _link(unit, key, p["a"], p["b"], p["kind"], p.get("source") or "")
    elif kind == "source.read":
        at = float(p.get("at") or unit["at"])
        was = Source.query.filter(channel=p["channel"], **where)
        was = was[0] if was else None
        Source.create(
            channel=p["channel"], **where, last_tried=at,
            last_ok=at if p.get("ok") else (was.last_ok if was else None),
            upto=(p.get("upto") or (was.upto if was else None)) if p.get("ok") else (was.upto if was else None),
        )  # fmt: skip


# -- reads --------------------------------------------------------------------------


def _shown(
    f: Fact, successors: dict[str, Fact], confirmed: dict[str, Confirmation], names: dict[str, str]
) -> dict:
    name = ref(f.ledger, f.key)
    after = successors.get(name)
    c = confirmed.get(name)
    out = {
        "fact": name, "kind": f.kind, "claim": f.claim, "source": f.source, "source_at": day(f.source_at),
        "since": day(f.since), "until": day(after.since) if after else None,
        "superseded_by": ref(after.ledger, after.key) if after else None,
        "supersedes": f.supersedes, "reason": f.reason,
        "status": "confirmed" if c else "inferred", "confirmed_by": c.answer if c else None,
        "about": [names.get(a, a) for a in f.about or []],
        **{k: getattr(f, k) for k in ("reported", "evidence", "why_differs") if getattr(f, k)},
        **({"merges": f.merges} if f.merges else {}), **({"undoes": f.undoes} if f.undoes else {}),
    }  # fmt: skip
    out["entry"] = entry(out)
    return out


def entry(f: dict[str, Any]) -> str:
    """One fact as text: its label, then its claim quoted as data."""
    span = f"since {f['since']}" + (
        f", until {f['until']} (superseded by {f['superseded_by']})" if f["until"] else ""
    )
    status = f"confirmed by {f['confirmed_by']}" if f["status"] == "confirmed" else "inferred"
    label = f"- fact {f['fact']} [{f['kind']}], {span}, {status}; source {f['source']} ({f['source_at']})"
    if f.get("about"):
        label += f"; about {', '.join(f['about'])}"
    body = quote(f["claim"])
    for k in ("reported", "evidence", "why_differs"):
        if f.get(k):
            body += f"\n  {k}:\n{quote(f[k])}"
    if f.get("reason"):
        body += f"\n  superseding {f['supersedes']} because:\n{quote(f['reason'])}"
    return f"{label}:\n{body}"


def _context(
    project: str, client: str
) -> tuple[list[Fact], dict[str, Fact], dict[str, Confirmation], dict[str, str]]:
    facts = list(Fact.query.filter(project=project, client=client))
    successors = {o: f for f in facts for o in (f.merges or [f.supersedes] if f.supersedes else [])}
    names = {ref(f.ledger, f.key) for f in facts}
    confirmed = {c.fact: c for c in Confirmation.query.all() if c.fact in names}
    entities = {ref(e.ledger, e.key): e.name for e in Entity.query.filter(project=project, client=client)}
    return facts, successors, confirmed, entities


def read(dsn: str, *, ledger: str, project: str, client: str, query: dict[str, Any]) -> dict[str, Any]:
    """`as_of` (a date; default now) and `kind`: the facts true then.
    `history`: a fact's supersession chain, oldest first. `related`: what a
    fact or entity links to, within `depth` hops. `sources`: every source.
    Another project's or client's fact or entity is "no such fact"."""
    use(dsn)
    where = {"project": project, "client": client}
    _, successors, confirmed, names = _context(project, client)
    if query.get("sources"):
        return {"sources": [
            {"channel": s.channel, "last_tried": day(s.last_tried), "last_ok": day(s.last_ok), "upto": s.upto or ""}
            for s in sorted(Source.query.filter(**where), key=lambda s: s.channel)
        ]}  # fmt: skip
    if query.get("history"):
        found = fact(ledger, project, client, query["history"])
        if found is None:
            raise ValueError(f"no fact {query['history']!r} in this project")
        return {"facts": [_shown(f, successors, confirmed, names) for f in SupersessionProtocol.chain(found)]}
    if query.get("related"):
        return _related(ledger, project, client, query, successors, confirmed, names)
    if query.get("as_of"):
        at = when(query["as_of"])
        held = Fact.query.filter(**where, validity__as_of=at)
    else:
        held = Fact.query.filter(**where, validity__current=True)
    held = [f for f in held if not query.get("kind") or fold(f.kind) == fold(query["kind"])]
    return {
        "facts": [
            _shown(f, successors, confirmed, names) for f in sorted(held, key=lambda f: (f.since, int(f.key)))
        ]
    }


def _related(ledger, project, client, query, successors, confirmed, names) -> dict[str, Any]:
    seed = _node(ledger, project, client, query["related"])
    try:
        depth = max(1, min(int(query.get("depth") or DEPTH), MOST_DEPTH))
    except ValueError:
        raise ValueError(f"depth {query['depth']!r} is not a number") from None
    reached = Link._meta.fields["graph"].propagate(Link, [seed], depth=depth)
    links = [l for l in Link.query.filter(project=project, client=client) if seed in (l.a, l.b)]
    found = []
    for name, weight in sorted(reached.items(), key=lambda kv: (-kv[1], kv[0])):
        hops = round(
            math.log(Defaults.CO_OCCURRENCE_WEIGHT_CAP * weight, Defaults.CO_OCCURRENCE_DECAY_PER_HOP)
        )
        if (f := fact(ledger, project, client, name)) is not None:
            found.append({"hops": hops, **_shown(f, successors, confirmed, names)})
        elif (e := entity(ledger, project, client, name)) is not None:
            aliases = sorted(
                a.name for a in Alias.query.filter(project=project, client=client) if a.entity == name
            )
            found.append({"hops": hops, "entity": name, "kind": e.kind, "name": e.name, "aliases": aliases,
                          "entry": f"- entity {name} [{e.kind}] {e.name}" + (f" (also {', '.join(a for a in aliases if a != e.name)})" if len(aliases) > 1 else "")})  # fmt: skip
    return {
        "seed": seed,
        "links": [
            {"a": names.get(l.a, l.a), "b": names.get(l.b, l.b), "kind": l.kind, "source": l.source}
            for l in links
        ],
        "related": found,
    }


# -- people -------------------------------------------------------------------------

# A person's page (docs/memory.md, People): who they are and how to work with them, never what is
# owed, asked or held. `culture`, `hours` (working hours and zone), `style` (how they like to be
# written to) and `rules` (rules of engagement) are its own kinds.
PAGE = ("team", "role", "organisation", "culture", "hours", "style", "rules", "trust")
# A dossier's fact kinds, in the order it shows them; any other kind follows.
DOSSIER = (*PAGE, "decision", "question", "delivered")
# The kinds that say who a person is, so a description matches them.
WHO = ("team", "role", "organisation")
# Words a description drops before matching: filler, and the words of asking.
FILLER = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "at",
        "in",
        "on",
        "for",
        "to",
        "from",
        "with",
        "and",
        "or",
        "who",
        "whom",
        "whose",
        "that",
        "this",
        "is",
        "was",
        "are",
        "were",
        "be",
        "been",
        "our",
        "their",
        "his",
        "her",
        "its",
        "my",
        "your",
        "me",
        "us",
        "them",
        "they",
        "he",
        "she",
        "it",
        "person",
        "people",
        "someone",
        "guy",
        "one",
        "what",
        "which",
        "know",
        "about",
        "do",
        "does",
        "did",
        "has",
        "have",
        "had",
        # Asking for the whole team (Tom's wordings, call pxz-exmv-icy, 2026-11-16).
        "so",
        "you",
        "any",
        "all",
        "anyone",
        "everyone",
        "everybody",
        "here",
        "team",
        "project",
        "record",
        "dossier",
        "list",
    ]
)
# Most dossiers a lookup returns.
PEOPLE = 5


def _words(text: str) -> set[str]:
    """Text's words, case folded, a plural `s` stripped, and filler (as
    written or stripped) and single letters dropped."""
    out = set()
    for w in re.findall(r"\w+", str(text).casefold()):
        one = w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        if len(w) > 1 and w not in FILLER and one not in FILLER:
            out.add(one)
    return out


def _roster(project: str, client: str, internal: tuple[str, ...]):
    """The project's people (entities of kind `person`) by name, their
    aliases (as written), their live facts, and whether each is internal:
    a live `team` fact whose claim is `internal`, or a name in `internal`."""
    where = {"project": project, "client": client}
    persons = {ref(e.ledger, e.key): e for e in Entity.query.filter(**where) if fold(e.kind) == "person"}
    aliases: dict[str, list[str]] = {}
    for a in Alias.query.filter(**where):
        if a.entity in persons:
            aliases.setdefault(a.entity, []).append(a.name)
    live: dict[str, list[Fact]] = {}
    for f in Fact.query.filter(**where, validity__current=True):
        for a in f.about or []:
            if a in persons:
                live.setdefault(a, []).append(f)
    ours = {fold(n) for n in internal if fold(n)}

    def inside(name: str) -> bool:
        team = [f for f in live.get(name, []) if fold(f.kind) == "team"]
        if team:
            return fold(max(team, key=lambda f: f.since).claim) == "internal"
        return any(fold(a) in ours for a in aliases.get(name, []))

    return persons, aliases, live, inside


def pages(dsn: str, *, project: str, client: str, internal: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Each of the project's people with what their page is written from:
    their live `PAGE` facts, in that order, oldest first within a kind, as
    `entry` prints them (`shown`: each as `read` gives it), and a `digest` of those facts that changes when
    one does. `aliases` are every name they go by, folded."""
    use(dsn)
    persons, aliases, live, inside = _roster(project, client, internal)
    _, successors, confirmed, names = _context(project, client)
    order = {k: i for i, k in enumerate(PAGE)}
    out = []
    for name, e in persons.items():
        facts = sorted((f for f in live.get(name, []) if fold(f.kind) in order),
                       key=lambda f: (order[fold(f.kind)], f.since, int(f.key)))  # fmt: skip
        team = "internal" if inside(name) else "external"
        said = [e.name, team, *(f"{f.kind}|{f.since}|{f.claim}" for f in facts)]
        shown = [_shown(f, successors, confirmed, names) for f in facts]
        out.append({
            "person": name, "name": e.name, "team": team,
            "aliases": sorted({fold(a) for a in [e.name, *aliases.get(name, [])]}),
            # A page says how to work with them, not why a fact was superseded.
            "facts": [entry({**s, "reason": None}) for s in shown], "shown": shown,
            "digest": hashlib.sha256("\n".join(said).encode()).hexdigest()[:24],
        })  # fmt: skip
    return out


# What is owed and asked: open loops, which belong as tasks and waits, not on a page (Tom, 2026-12-30).
LOOPS = ("owed", "ask")


def loops(dsn: str, *, ledger: str, project: str, client: str) -> dict[str, Any]:
    """The project's `LOOPS` facts taken from `ledger` alone: those still
    live, as `entry` prints them with the entities they are about
    (`about_ids`), and how many are closed (superseded)."""
    use(dsn)
    mine = [
        f for f in Fact.query.filter(project=project, client=client, ledger=ledger) if fold(f.kind) in LOOPS
    ]
    live = {ref(f.ledger, f.key) for f in Fact.query.filter(project=project, client=client, ledger=ledger,
                                                              validity__current=True)}  # fmt: skip
    _, successors, confirmed, names = _context(project, client)
    shown = [
        {**_shown(f, successors, confirmed, names), "about_ids": list(f.about or [])}
        for f in sorted(mine, key=lambda f: int(f.key))
    ]
    return {
        "live": [s for s in shown if s["fact"] in live],
        "closed": sum(s["fact"] not in live for s in shown),
    }


def people(
    dsn: str, *, ledger: str, project: str, client: str, about: str, internal: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The dossiers of the project's people (entities of kind `person`) a
    name, alias or loose description fits, best first, at most `PEOPLE`.
    An exact name or alias returns that person alone. Otherwise each query
    word (`_words`: `FILLER` dropped) scores once per person, by where it
    best appears: a name or alias 3, a live `team`, `role` or
    `organisation` claim 2, any other live claim about them 0.5; an
    internal person scores 0.5 more, and a person no word fits is no match.
    A description that names no one (every word filler: "who's on this
    team", "everyone") is the roster: every person, internal first, then by
    name, each entry only who they are (`WHO` kinds). Internal: a live `team` fact whose claim is `internal`, or a name in
    `internal` (the operator's). Each dossier holds the person's live facts,
    `DOSSIER` kinds first, oldest first within a kind."""
    use(dsn)
    persons, aliases, live, inside = _roster(project, client, internal)
    _, successors, confirmed, names = _context(project, client)
    exact = entity(ledger, project, client, about) if fold(about) else None
    asked, roster = _words(about), False
    if exact is not None and ref(exact.ledger, exact.key) in persons:
        chosen = [ref(exact.ledger, exact.key)]
    elif not asked:
        roster = True
        chosen = sorted(persons, key=lambda n: (not inside(n), fold(persons[n].name)))
    else:
        scored = []
        for name, e in persons.items():
            score = 0.0
            for w in asked:
                if any(w in _words(a) for a in aliases.get(name, [])):
                    score += 3
                elif any(w in _words(f.claim) for f in live.get(name, []) if fold(f.kind) in WHO):
                    score += 2
                elif any(w in _words(f.claim) for f in live.get(name, [])):
                    score += 0.5
            if score:
                scored.append((-(score + (0.5 if inside(name) else 0)), e.name, name))
        chosen = [n for *_, n in sorted(scored)[:PEOPLE]]

    def dossier(name: str) -> dict[str, Any]:
        e, team = persons[name], "internal" if inside(name) else "external"
        order = {k: i for i, k in enumerate(DOSSIER)}
        facts = sorted(
            (f for f in live.get(name, []) if not roster or fold(f.kind) in WHO),
            key=lambda f: (order.get(fold(f.kind), len(DOSSIER)), f.since, int(f.key)),
        )
        shown = [_shown(f, successors, confirmed, names) for f in facts]
        also = sorted(a for a in aliases.get(name, []) if a != e.name)
        head = f"## {e.name} ({team}; person {name}" + (f"; also {', '.join(also)}" if also else "") + ")"
        body = "\n".join(s["entry"] for s in shown) or "(no facts about them yet)"
        return {"person": name, "name": e.name, "aliases": also, "team": team, "facts": shown,
                "entry": f"{head}\n{body}"}  # fmt: skip

    return {"people": [dossier(n) for n in chosen]}
