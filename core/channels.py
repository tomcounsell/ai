"""The facts each channel's bridge port differs in, one row per channel.

`core/bridge.py`, `core/intake.py` and `core/workspace.py` read this
table instead of each asking
`if channel == ...`. It imports nothing from `core`, so any of them may
import it.

A row says:

- `verified`: whether every record on the channel is verified, because
  the platform authenticates the sender (Telegram's MTProto, Slack's
  socket, the local bridge's token); an email record is not, and an
  iMessage record only when it came over iMessage, not SMS.
- `replies`: whether Tom replies to a message there, so his DM there is
  his own chat (`intake._toms_own`) and an exact `stop` binds.
- `threaded`: whether a reply names its thread's root, not the message it
  answers (Slack), so binding falls back to the newest of Valor's posts
  in the thread.
- `reacts`: whether Valor can put a reaction on a message there (Telegram,
  Slack), so a message bound to a task gets one (`core/reactions.py`).
- `chat`: the pattern of the id in a project's `chats` entry
  (`<channel>:<id>`), or None when a project cannot list one (the local
  chat has one chat, Tom's).
- `case`: how a `chats` id is normalised before it is stored and
  compared: kept as written, lowercased, or uppercased.
- `hint`: the entry's shape, for a refusal.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Channel:
    name: str
    verified: bool
    replies: bool
    threaded: bool
    reacts: bool
    chat: str | None
    case: str  # "keep", "lower", or "upper"
    hint: str

    def normal(self, ident: str) -> str:
        """`ident` as this channel stores and compares a chat id."""
        if self.case == "lower":
            return ident.lower()
        if self.case == "upper":
            return ident.upper()
        return ident

    def listable(self, ident: str) -> bool:
        """Whether `ident` is a chat id a project's `chats` may name."""
        return self.chat is not None and re.fullmatch(self.chat, self.normal(ident)) is not None


CHANNELS: dict[str, Channel] = {
    "telegram": Channel(
        name="telegram",
        verified=True,
        replies=True,
        threaded=False,
        reacts=True,
        chat=r".+",
        case="keep",
        hint="telegram:<chat id>",
    ),
    "email": Channel(
        name="email",
        verified=False,
        replies=False,
        threaded=False,
        reacts=False,
        chat=r".+",
        case="lower",
        hint="email:<sender address>",
    ),
    "local": Channel(
        name="local",
        verified=True,
        replies=True,
        threaded=False,
        reacts=False,
        chat=None,
        case="keep",
        hint="",
    ),
    # A Slack id is `<team>/<channel>` for a channel and `<team>/<user>`
    # for a DM, both as Slack writes them: capitals and digits; a project
    # lists `<team>/*` for every DM and group DM in the workspace no spec
    # lists by id, and `<team>/#*` for every channel Valor is a member of
    # there that no spec lists (Tom, 2026-12-03: "No more restricting to a
    # defined list"). Slack only: Telegram and iMessage read listed chats.
    "slack": Channel(
        name="slack",
        verified=True,
        replies=True,
        threaded=True,
        reacts=True,
        chat=r"[A-Z0-9]+/(?:[A-Z0-9]+|\*|#\*)",
        case="upper",
        hint="slack:<team id>/<channel or user id, * for every DM, or #* for every channel>",
    ),
    # An iMessage id is the other person's handle for a 1:1 (an email
    # lowercased, a phone in E.164, as the bridge writes it) or a group's
    # chat guid (`any;+;chat...`), kept exactly, since Messages is sent to
    # by it. Apple authenticates an iMessage sender but not an SMS one, so
    # a record is verified by its service (`core.intake.VERIFY`).
    "imessage": Channel(
        name="imessage",
        verified=True,
        replies=True,
        threaded=False,
        reacts=False,
        chat=r".+",
        case="keep",
        hint="imessage:<handle, or a group's chat guid>",
    ),
    # A WhatsApp id is a 1:1's other person's phone in E.164 (`+<digits>`)
    # or a group's jid (`<id>@g.us`), as the WhatsApp bridge writes them.
    # Signal's protocol authenticates the sending account.
    "whatsapp": Channel(
        name="whatsapp",
        verified=True,
        replies=True,
        threaded=False,
        reacts=False,
        chat=r"\+\d+|[\d-]+@g\.us",
        case="keep",
        hint="whatsapp:<+phone, or a group's id@g.us>",
    ),
}


def group(channel: str, chat_id: str) -> bool:
    """A Telegram group (a negative id), a Slack channel (`<team>/C..`
    or `/G..`), an iMessage group (a chat guid, `;+;`) or a WhatsApp group
    (`@g.us`); never a DM."""
    if channel == "telegram":
        return chat_id.startswith("-")
    if channel == "slack":
        return chat_id.partition("/")[2][:1] in ("C", "G")
    if channel == "imessage":
        return ";+;" in chat_id
    if channel == "whatsapp":
        return chat_id.endswith("@g.us")
    return False


def get(name: str) -> Channel | None:
    return CHANNELS.get(name)


def hints() -> str:
    """Every listable entry shape, for a refusal."""
    return " or ".join(c.hint for c in CHANNELS.values() if c.chat is not None)
