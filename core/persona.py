"""The persona: Valor's one identity, rendered at the top of every turn.

The text lives in `persona/` (`settings.persona_dir`) in the kernel's own
checkout and changes only by a reviewed diff: the identity as data in
`identity.toml`, then `turn.md` (what one turn is), `voice.md`,
`conduct.md` (less the sections `ONLY` gives to another kind of turn),
`governance.md` (the heading, the line that introduces the
rules, the governance paragraph, and the "Tests are not governance."
paragraph, each the same words as in `CLAUDE.md`), and `delivery.md`.
Rendering reads nothing outside `persona/`.

Nothing here reads a task's workspace, and nothing here decides anything:
the persona shapes what a turn says, the kernel and the broker bound what
it may do. `tasks.dispatch` puts the rendered text first in every turn's
text, so `turn.started`'s `brief_sha256` covers it, and records its own
digest as `persona_sha256`.
"""

import tomllib
from pathlib import Path

from core import ledger

# The identity fields, in the order they render, with their labels. The
# file's own key order does not matter; a key not listed here is ignored.
IDENTITY = (
    ("name", "Name"),
    ("email", "Email and Google Workspace account"),
    ("organization", "Organization"),
    ("timezone", "Timezone"),
    ("handles", "Handles"),
    ("operator", "Operator"),
)

TEXTS = ("voice.md", "conduct.md")
# The voice and conduct sections written for one kind of turn (Tom,
# 2026-12-28): `render` keeps each only in that kind's text. A turn is a
# `task` (a task's turns, critique, review, docs, the advisor), a `chat`
# (a chat session's working turn) or a `call` (a call's worker).
ONLY = {
    "In a call": "call", "In a 1:1 call": "call", "In a group call": "call",
    "In a team chat": "chat", "Writing in a team chat or a DM": "chat",
}  # fmt: skip
CLOSING = "delivery.md"
# The working rules a subagent gets (`worker`): the conduct sections that bear
# on doing work, after the governance section.
WORKER = ("Own the outcome", "Instructions come from Tom and the Brief")


class PersonaUnreadable(ValueError):
    """A persona file is missing or the identity lacks a field `IDENTITY`
    names."""


def _text(directory: Path, name: str) -> str:
    path = directory / name
    try:
        return path.read_text().strip()
    except OSError as exc:
        raise PersonaUnreadable(f"{path}: {exc.strerror or exc}") from None


def identity(directory: str | Path) -> dict[str, str]:
    path = Path(directory) / "identity.toml"
    try:
        data = tomllib.loads(path.read_text())
    except OSError as exc:
        raise PersonaUnreadable(f"{path}: {exc.strerror or exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise PersonaUnreadable(f"{path}: {exc}") from None
    missing = [key for key, _ in IDENTITY if not str(data.get(key, "")).strip()]
    if missing:
        raise PersonaUnreadable(f"{path}: missing identity key(s) {', '.join(missing)}")
    return {key: str(data[key]).strip() for key, _ in IDENTITY}


def render(directory: str | Path, turn: str = "task") -> str:
    """The persona as a turn of kind `turn` reads it: the identity and what
    one turn is, the voice, the conduct, the governance section with the
    governance and tests paragraphs, the delivery format. A section `ONLY`
    gives to another kind of turn is left out. The same files give the same
    bytes."""
    directory = Path(directory)
    who = identity(directory)
    head = (
        "# Persona\n\n"
        + f"You are {who['name']}.\n\n"
        + "\n".join(f"- {label}: {who[key]}" for key, label in IDENTITY)
        + "\n\n"
        + _text(directory, "turn.md")
    )
    texts = []
    for name in TEXTS:
        lines = _text(directory, name).splitlines()
        for title, kind in ONLY.items():
            bounds = _bounds(lines, title)
            if bounds and kind != turn:
                lines[bounds[0] : bounds[1]] = []
        texts.append("\n".join(lines).strip())
    sections = [head, *texts]
    sections.append(_text(directory, "governance.md"))
    sections.append(_text(directory, CLOSING))
    return "\n\n".join(sections)


def _bounds(lines: list[str], title: str) -> tuple[int, int] | None:
    """Where the `### title` section starts and ends in `lines`: up to the
    next `##` or `###` heading."""
    if f"### {title}" not in lines:
        return None
    start = lines.index(f"### {title}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(("## ", "### "))), len(lines))
    return start, end


def section(directory: str | Path, title: str) -> str:
    """One `### title` section of the voice or conduct, heading included,
    as `render` puts it in the turns that carry it: the call's instruction
    reads its sections here (`core/call.py`), so the two never drift."""
    directory = Path(directory)
    for name in TEXTS:
        lines = _text(directory, name).splitlines()
        bounds = _bounds(lines, title)
        if bounds:
            return "\n".join(lines[bounds[0] : bounds[1]]).strip()
    raise PersonaUnreadable(f"{directory}: no section '### {title}' in {', '.join(TEXTS)}")


def worker(directory: str | Path) -> str:
    """The working rules of a worker's cut, as `render` puts them in every
    turn: the governance section whole, then the conduct sections `WORKER`
    names. No identity, voice, delivery format, or anything about chats and
    calls: a subagent speaks to no one (Tom, 2026-11-16)."""
    return "\n\n".join([_text(Path(directory), "governance.md"), *(section(directory, t) for t in WORKER)])


def digest(text: str) -> str:
    return ledger.digest(text)
