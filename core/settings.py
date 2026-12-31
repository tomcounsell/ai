"""Typed settings: every path, tunable, seat, and price the kernel reads.

Each value has a default for this Mac and, where it varies by machine, a
`VALOR_*` environment override, read when `Settings()` is built. Secrets are
never values here: `pg_passfile` is the path of the kernel's libpq password
file, and libpq reads the file itself, so no password passes through this
process as a string.

`python -m core.settings` (or `python -m core settings`) prints every value
as a shell assignment (`SETTING_PGHOST=/tmp`), for a shell script to read.
"""

import getpass
import os
import shlex
import socket
import subprocess
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path

from core import channels

# Valor's own plugin, in the kernel's checkout (docs/plans/orchestration.md).
VALOR_PLUGIN = str(Path(__file__).resolve().parent.parent / "skills" / "valor")
# The real project specs: private, in the iCloud folder every Mac syncs, not
# in the public repository (docs/plans/private-projects.md).
VALOR_FOLDER = Path.home() / "Desktop" / "Valor"
PRIVATE_PROJECTS = str(VALOR_FOLDER / "projects")


def _env(name: str, default: str) -> str:
    """A setting from the environment; set empty is unset, so a launchd job
    or shell that exports `VALOR_PGPORT=` gets the default, not a crash."""
    return os.environ.get(name) or default


def _span(name: str, default: str) -> tuple[int, int]:
    """A port span from `LOW-HIGH`, so a machine running several kernels
    or test runs side by side gives each its own ports."""
    low, high = _env(name, default).split("-")
    return int(low), int(high)


def _passfile() -> str:
    return _env("VALOR_PG_PASSFILE", str(Path.home() / ".config" / "valor-kernel" / "pgpass"))


def _git() -> str:
    """The trusted git (`core/binaries.py`), or empty when there is none, in
    which case every kernel git call is refused."""
    from core import binaries

    return binaries.git() or ""


SCUTIL = "/usr/sbin/scutil"


def _host() -> str:
    """This Mac's one name: its computer name, which its launchd jobs'
    `VALOR_MACHINE` holds, so a process started without it (an ssh shell)
    names the same ledger, locks and routes. Not the network hostname,
    which macOS changes (a Mac read `Mac`, then its LocalHostName
    `Valor-the-Cowboy`, 2026-12-31); that only where there is no `scutil`."""
    try:
        name = subprocess.run(
            [SCUTIL, "--get", "ComputerName"], capture_output=True, text=True, check=False
        ).stdout.strip()
    except FileNotFoundError:
        name = ""
    return name or socket.gethostname().split(".")[0]


def _machine() -> str:
    """`VALOR_MACHINE`, or this Mac's computer name when it is unset or
    empty; `scutil` runs only then."""
    return os.environ.get("VALOR_MACHINE") or _host()


def _addresses(raw: str) -> tuple[str, ...]:
    return tuple(a.strip().lower() for a in raw.split(",") if a.strip())


def _operator_chat() -> str | None:
    """The operator chat, named as its channel names chats (Slack's ids
    uppercase): `local` whenever the operator channel is the local chat
    page, which has one chat, so the chat has one name."""
    channel = _env("VALOR_OPERATOR_CHANNEL", "telegram")
    if channel == "local":
        return "local"
    chat = _env("VALOR_OPERATOR_CHAT", "")
    row = channels.get(channel)
    return (row.normal(chat) if row is not None else chat) or None


def _pi() -> str:
    # Homebrew's prefix, which every turn profile denies writing: a PATH
    # lookup could land on a directory a turn can write.
    return "/opt/homebrew/bin/pi"


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens, as the provider's pricing page lists
    them, and the day they were checked against it."""

    input: float
    output: float
    cache_write: float  # the five-minute write
    cache_write_1h: float
    cache_read: float
    checked: date
    # US dollars per thousand server-side web searches
    # (`usage.server_tool_use.web_search_requests`).
    web_search_per_1k: float = 10.00


# Checked against https://platform.claude.com/docs/en/about-claude/pricing.
# A model absent here is forwarded and charged at the highest rates of its
# family (`claude-haiku`), or of every entry when its family has none, its
# charge marked `unpriced`. A dated id (`claude-haiku-4-5-20251001`) takes its undated entry.
PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8.00, 40.00, 10.00, 16.00, 0.20, date(2026, 11, 16)),
    "claude-opus-5-6": Price(4.00, 20.00, 5.00, 8.00, 0.20, date(2026, 12, 23)),
    "claude-opus-5-5": Price(4.00, 20.00, 5.00, 8.00, 0.20, date(2026, 10, 1)),
    "claude-opus-5": Price(5.00, 25.00, 6.25, 10.00, 0.50, date(2026, 10, 1)),
    "claude-opus-4-8": Price(5.00, 25.00, 6.25, 10.00, 0.50, date(2026, 10, 1)),
    "claude-sonnet-5-6": Price(2.00, 10.00, 2.50, 4.00, 0.10, date(2026, 12, 23)),
    "claude-sonnet-5-5": Price(2.00, 10.00, 2.50, 4.00, 0.10, date(2026, 12, 23)),
    "claude-sonnet-5": Price(2.00, 10.00, 2.50, 4.00, 0.20, date(2026, 10, 1)),
    # Haiku 5.5 rates hold to 100K input tokens; past that, $0.50 input and $2.50 output.
    "claude-haiku-5-5": Price(0.10, 0.50, 0.125, 0.20, 0.01, date(2026, 10, 15)),
    "claude-haiku-4-5": Price(1.00, 5.00, 1.25, 2.00, 0.10, date(2026, 10, 1)),
}


@dataclass(frozen=True)
class OpenAIRates:
    """US dollars per million tokens at one service tier: input, cached
    input (a cache read), a cache write, and output."""

    input: float
    cached: float
    cache_write: float
    output: float


@dataclass(frozen=True)
class OpenAIPrice:
    """One OpenAI model's prices: per service tier, the rates up to the
    long-context threshold and the rates for a whole request whose input is
    above it; the model's context window and maximum output; the day they
    were checked."""

    tiers: dict[str, tuple[OpenAIRates, OpenAIRates]]
    long_context_above: int
    context_window: int
    max_output: int
    checked: date


# Checked against https://developers.openai.com/api/docs/pricing and
# https://developers.openai.com/api/docs/models/gpt-6.1-sol. Kept apart from
# `PRICES`, so the Anthropic route never prices an OpenAI model. A model
# absent here is forwarded and charged at its family's highest rates (every
# entry's when its family has none), marked `unpriced`; a tier absent from its
# entry is forwarded and charged at the highest tier.
OPENAI_PRICES: dict[str, OpenAIPrice] = {
    "gpt-6.1-sol": OpenAIPrice(
        tiers={
            "default": (OpenAIRates(2.00, 0.10, 2.50, 10.00), OpenAIRates(4.00, 0.20, 5.00, 15.00)),
            "flex": (OpenAIRates(1.00, 0.05, 1.25, 5.00), OpenAIRates(2.00, 0.10, 2.50, 7.50)),
            "fast": (OpenAIRates(4.00, 0.20, 5.00, 20.00), OpenAIRates(8.00, 0.40, 10.00, 30.00)),
        },
        long_context_above=272_000,
        context_window=1_050_000,
        max_output=128_000,
        checked=date(2026, 10, 3),
    ),
}


@dataclass(frozen=True)
class GeminiPrice:
    """US dollars per million tokens for a Gemini model, by modality, as
    https://ai.google.dev/gemini-api/docs/pricing lists them on the paid
    tier, and the day they were checked. Thinking is billed as text out."""

    text_in: float
    audio_in: float
    text_out: float
    audio_out: float
    checked: date


# A Meet call's Live session (task f65b0b74), the model that writes its state, and the
# one that summarises it (docs/plans/gemini-live.md). `gemini-3.8-flash` doubles on
# 2027-01-01. `gemini-3.1-pro-preview`'s rates hold to 200K input tokens; past that,
# $4.00 in and $18.00 out.
GEMINI_PRICES: dict[str, GeminiPrice] = {
    "gemini-live-1": GeminiPrice(0.75, 3.00, 4.50, 12.00, date(2026, 12, 29)),
    "gemini-3.8-flash": GeminiPrice(0.75, 0.75, 3.75, 3.75, date(2026, 11, 25)),
    "gemini-3.1-pro-preview": GeminiPrice(2.00, 2.00, 12.00, 12.00, date(2026, 11, 5)),
}
CALL_CONTEXT = 32_000  # tokens: a call's turn is given the call so far up to about this (`call.CALL_SO_FAR`)

# Tier names the API accepts for a priced tier.
OPENAI_TIER_ALIASES: dict[str, str] = {"priority": "fast"}


@dataclass(frozen=True)
class OpenAIToolFee:
    """A hosted tool OpenAI bills per call: US dollars per thousand calls,
    the output item type each call shows as, and the day it was checked."""

    usd_per_1k: float
    item: str
    checked: date


# Same page. A tool type matches its line exactly or by a dated or preview
# suffix (`web_search_preview`). A tool billed by something the response
# does not count (a container session, an image model's own rates) has no
# line; a request using it is forwarded, its charge marked `unpriced` with
# the tool named, and those fees are not counted.
OPENAI_TOOL_FEES: dict[str, OpenAIToolFee] = {
    "web_search": OpenAIToolFee(10.00, "web_search_call", date(2026, 10, 3)),
    "file_search": OpenAIToolFee(2.50, "file_search_call", date(2026, 10, 3)),
}
# Tools billed only as the model's tokens. `shell` is here only with a
# local environment; a hosted one runs in a billed container.
OPENAI_TOKEN_TOOLS = frozenset({"function", "custom", "mcp", "computer_use_preview", "local_shell"})
# Hosted tools that can sample the model several times in one call.
OPENAI_LOOPING_TOOLS = frozenset({"web_search", "file_search", "mcp"})


# The seats a model fills: the harness that runs it and its pinned id, never
# a floating alias, since a ledger row has to describe a fixed thing.
# `reviewer_openai` is the blind verifier's second seat, on Pi; the id is the
# one the gateway's OpenAI price table pins (m3-openai-route.md). Editing
# this is a change inside the trust boundary, reviewed like kernel code.
# `chat` is every chat session's turn (`tasks.turn_model`), and `reviewer`
# code review, both on Opus 5.5 (Tom, 2026-12-03: Fable cost twice as much
# a call for results Opus matched, docs/research/effort-levels.md). Opus 5.6
# stays off them: in replays it cost 47% more and softened a security review
# (2026-12-23, docs/research/opus-5-6.md).
SEATS: dict[str, tuple[str, str]] = {
    "frontier": ("claude_code", "claude-opus-5-5"),
    "chat": ("claude_code", "claude-opus-5-5"),
    "reviewer": ("claude_code", "claude-opus-5-5"),
    "light": ("claude_code", "claude-haiku-5-5"),
    "reviewer_openai": ("pi", "gpt-6.1-sol"),
}


# The effort level (`claude --effort`) turns run at: a task's own turns by
# the seat that started it (`frontier`, read once into `Brief.effort`), a
# chat turn by `chat`, and a fresh turn by its stage (`critique`, `docs`,
# `review`), read when it runs. A name absent here passes none and runs at
# Claude Code's default, medium on Fable 5.2 and Opus 5.5 (measured
# 2026-11-17). The call worker, routines, the advisor and `gateway.ask` take
# none. Chat is unset (medium): in replays Fable low did not tie medium
# (docs/research/effort-levels.md).
EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT: dict[str, str] = {}
# The level every Claude Code call on a model runs at when its turn names
# none, so a change of Claude Code's default cannot move it: "Keep Opus on
# Medium all the time" (Tom, 2026-11-17).
MODEL_EFFORT: dict[str, str] = {"claude-opus-5-6": "medium", "claude-opus-5-5": "medium"}


def model_effort(model: str) -> list[str]:
    """The `--effort` arguments a call on `model` takes when its turn names no level."""
    return ["--effort", MODEL_EFFORT[model]] if model in MODEL_EFFORT else []


def seat_effort(name: str) -> dict[str, str]:
    """The harness entry giving `name`'s effort level, or nothing."""
    return {"effort": EFFORT[name]} if name in EFFORT else {}


# The model windows a chat session compacts against, by pinned id. Claude
# Code's calls on the frontier seat reached 947,155 input tokens before a
# compaction (docs/harnesses.md), so it has the 1M window.
WINDOWS = {
    "claude-opus-5-6": 1_000_000,
    "claude-sonnet-5-6": 1_000_000,
    "claude-opus-5-5": 1_000_000,
    "claude-fable-5-2": 1_000_000,
}
# A chat session is reminded of its context size as it passes each of these,
# and compacted for it past `FORCE` (Tom, 2026-10-17), on a 1M window.
REMIND = (150_000, 250_000, 350_000, 450_000, 550_000, 600_000)
FORCE = 650_000


def compaction(model: str) -> tuple[tuple[int, ...], int] | None:
    """A chat session's reminders and forced compaction on `model`, scaled to
    a window under 1M; None for a model `WINDOWS` does not list."""
    if model not in WINDOWS:
        return None
    scale = min(WINDOWS[model], 1_000_000)
    return tuple(r * scale // 1_000_000 for r in REMIND), FORCE * scale // 1_000_000


@dataclass(frozen=True)
class JudgementPrice:
    """US dollars per million tokens for a judgement leg's model, the day
    they were checked, and where."""

    input: float
    output: float
    checked: date
    source: str


# The judgement legs' pinned models (docs/judgement-layer.md). Changing
# either is a new calibration record before it routes work.
JEV_MODEL = "jev-1.13.0"
# Google's Decisions API (https://aistudio.google.com/docs/decisions-api,
# beta on `v1beta`, read 2026-11-16): asked beside Jev on every judgement,
# answering where Jev abstains or fails (docs/plans/gemini-decisions-fallback.md).
GEMINI_DECISION_MODEL = "gemini-decision-1"

# Kept apart from `PRICES`, so the gateway never prices a model it would
# forward to Anthropic.
JUDGEMENT_PRICES: dict[str, JudgementPrice] = {
    JEV_MODEL: JudgementPrice(0.042, 0.0, date(2026, 10, 2), "https://docs.typesafe.ai/models"),
    GEMINI_DECISION_MODEL: JudgementPrice(
        0.10, 0.0, date(2026, 11, 16), "https://aistudio.google.com/docs/pricing"
    ),
}

# The endpoints each leg defaults to. Only these receive a real key; any
# other endpoint must be on loopback and gets a fixed placeholder key
# (`core.judgement.endpoint_key`).
JEV_URL = "https://api.typesafe.ai/v1/systemone"
GEMINI_DECISIONS_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
# The variable the kernel's judgement key file holds; Gemini's key is the
# Meet key (`Settings.google_keyfile`).
JEV_KEY = "TYPESAFE_API_KEY"


def resolve_seat(name: str) -> tuple[str, str]:
    """A seat name's harness and pinned model id. A name that is no seat is
    a model id, run on Claude Code."""
    return SEATS.get(name, ("claude_code", name))


def resolve_model(name: str) -> str:
    """A seat name's pinned id, or the name itself."""
    return resolve_seat(name)[1]


@dataclass(frozen=True)
class Settings:
    # -- Postgres: the machine cluster holding the kernel's databases --------
    pghost: str = field(default_factory=lambda: _env("VALOR_PGHOST", "/tmp"))
    pgport: int = field(default_factory=lambda: int(_env("VALOR_PGPORT", "5432")))
    database: str = field(default_factory=lambda: _env("VALOR_DB", "valor_rebuild"))
    test_database: str = field(default_factory=lambda: _env("VALOR_TEST_DB", "valor_rebuild_test"))
    kernel_role: str = "valor_kernel"
    # Memory's own role, which owns the schema `memory` and nothing else
    # (docs/data.md, Roles), and whether memory runs: `on`, or `off` for the
    # back-out (docs/plans/b1-memory.md).
    memory_role: str = field(default_factory=lambda: _env("VALOR_MEMORY_ROLE", "valor_memory"))
    memory: str = field(default_factory=lambda: _env("VALOR_MEMORY", "on"))
    # The memory store's own connection string, apart from the kernel's: the
    # shared Postgres the four Macs reach (docs/machine.md, The shared memory
    # store), its host chosen with a second Mac's install. Empty means the
    # schema `memory` in the kernel database this Mac's kernel is connected to.
    memory_dsn: str = field(default_factory=lambda: _env("VALOR_MEMORY_DSN", ""))
    owner_role: str = field(default_factory=lambda: _env("VALOR_PG_OWNER", getpass.getuser()))
    # Programs the kernel runs, by fixed path.
    pg_bin: str = field(default_factory=lambda: _env("VALOR_PG_BIN", "/opt/homebrew/opt/postgresql@18/bin"))
    pg_data_dir: str = field(default_factory=lambda: _env("VALOR_PG_DATA", "/opt/homebrew/var/postgresql@18"))
    pg_passfile: str = field(default_factory=_passfile)
    # Where `core/backup.py` makes its scratch clusters, which run outside
    # any sandbox: inside the kernel key directory, which a turn's profile
    # denies.
    pg_scratch: str = field(
        default_factory=lambda: _env("VALOR_PG_SCRATCH", str(Path(_passfile()).parent / "run"))
    )
    # The per-effect lock files (`core.performing`). By default in the kernel
    # key directory, beside `pg_passfile`; the test suite points it at its own
    # temporary directory.
    performing_dir: str = field(
        default_factory=lambda: _env(
            "VALOR_PERFORMING_DIR",
            str(Path(_env("VALOR_PG_PASSFILE", str(Path.home() / ".config" / "valor-kernel" / "pgpass"))).parent
                / "performing"),
        )
    )  # fmt: skip
    # Each person's page as last written (`core/memory.py` `pages`), in the
    # kernel key directory, which a turn's profile denies: the pages are
    # every project's people, and a turn reads only its own project's.
    pages_dir: str = field(
        default_factory=lambda: _env("VALOR_PAGES", str(Path(_passfile()).parent / "pages"))
    )

    # -- the model provider ---------------------------------------------------
    upstream: str = field(default_factory=lambda: _env("VALOR_UPSTREAM", "https://api.anthropic.com"))
    openai_upstream: str = field(
        default_factory=lambda: _env("VALOR_OPENAI_UPSTREAM", "https://api.openai.com")
    )
    # Valor.app's executable, which every launchd job runs its command
    # through so macOS privacy grants hold across Python upgrades
    # (`core/permissions.py`).
    launcher: str = field(
        default_factory=lambda: str(Path.home() / "Applications/Valor.app/Contents/MacOS/valor-run")
    )
    claude: str = field(default_factory=lambda: _env("VALOR_CLAUDE", str(Path.home() / ".local/bin/claude")))
    # The plugins a workspace turn loads (`--plugin-dir`, each that exists):
    # Valor's own (`skills/valor` in the kernel's checkout: the web agent, its
    # guard, Valor's skills) always first, then by default the yudame
    # marketplace clone, which the vault's nightly brew job pulls.
    plugin_dirs: tuple[str, ...] = field(
        default_factory=lambda: (
            (VALOR_PLUGIN,)
            + tuple(
                d
                # Read raw: set empty means no plugins beyond Valor's own.
                for d in os.environ.get(
                    "VALOR_PLUGIN_DIRS",
                    ":".join(
                        str(Path.home() / ".claude/plugins/marketplaces/yudame/plugins" / p)
                        for p in ("yudame", "yudame-dev")
                    ),
                ).split(":")
                if d and d != VALOR_PLUGIN
            )
        )
    )
    # The operator's own Claude Code config, whose user MCP servers (the
    # logged-in browser among them) a workspace turn loads (`--mcp-config`):
    # the turn's own config directory holds none.
    claude_json: str = field(
        default_factory=lambda: _env("VALOR_CLAUDE_JSON", str(Path.home() / ".claude.json"))
    )
    # Chrome's own folder, whose `Local State` names each profile's account,
    # and byob's list of its bridges, one per profile running its extension:
    # a turn's browser is the bridge of its account's profile (docs/browser.md).
    chrome_dir: str = field(
        default_factory=lambda: _env(
            "VALOR_CHROME_DIR", str(Path.home() / "Library" / "Application Support" / "Google" / "Chrome")
        )
    )
    byob_registry: str = field(
        default_factory=lambda: _env("VALOR_BYOB_REGISTRY", str(Path.home() / ".byob" / "bridges.json"))
    )
    # Pi, and the node that runs it: both run inside the turn's sandbox, and
    # `node` is named by an absolute path inside Homebrew's prefix, which every
    # turn profile denies writing, and is never looked up on a PATH. The
    # WhatsApp bridge runs its child with the same node.
    pi: str = field(default_factory=lambda: _env("VALOR_PI", _pi()))
    node: str = field(default_factory=lambda: _env("VALOR_NODE", "/opt/homebrew/bin/node"))
    # The Codex CLI, as its standalone installer links it.
    codex: str = field(default_factory=lambda: _env("VALOR_CODEX", str(Path.home() / ".local/bin/codex")))
    # The uv a rollout runs outside the sandbox to sync the kernel's own
    # checkout (`core/rollout.py`), named the same way: inside Homebrew's
    # prefix, never looked up on a PATH.
    uv: str = field(default_factory=lambda: _env("VALOR_UV", "/opt/homebrew/bin/uv"))
    # Google Workspace's CLI, as Valor's Google account (valor@yuda.me); the
    # `hours` routine writes calendars with it, from a launchd job whose PATH
    # does not hold Homebrew's bin.
    gws: str = field(default_factory=lambda: _env("VALOR_GWS", "/opt/homebrew/bin/gws"))

    # -- the headless browser `look` runs: one fixed Playwright build, never
    # the newest in the cache (a turn cannot write that cache) ---------------
    browser: str = field(
        default_factory=lambda: _env(
            "VALOR_BROWSER",
            str(
                Path.home()
                / "Library/Caches/ms-playwright/chromium_headless_shell-1208"
                / "chrome-headless-shell-mac-arm64/chrome-headless-shell"
            ),
        )
    )

    # -- git, as the kernel runs it (core/binaries.py) ---------------------------
    git_bin: str = field(default_factory=lambda: _env("VALOR_GIT", _git()))

    # -- the judgement legs ----------------------------------------------------
    jev_url: str = field(default_factory=lambda: _env("VALOR_JEV_URL", JEV_URL))
    gemini_url: str = field(default_factory=lambda: _env("VALOR_GEMINI_DECISIONS_URL", GEMINI_DECISIONS_URL))
    jev_timeout_s: float = 10.0
    gemini_timeout_s: float = 10.0
    # The send check (core/send_check.py), on for chat turns since Tom's Desk of 2026-12-31
    # ("Switch on with the done field"); `VALOR_SEND_CHECK=off` turns it off.
    send_check: bool = field(default_factory=lambda: _env("VALOR_SEND_CHECK", "on") != "off")
    # Where `python -m core judgement-keys` copies the keys from.
    vault_env: str = field(
        default_factory=lambda: _env("VALOR_VAULT_ENV", str(Path.home() / "Desktop" / "Valor" / ".env"))
    )

    # -- backups: the volume's name is the single character U+F028 ------------
    backup_dir: str = field(
        default_factory=lambda: _env("VALOR_BACKUP_DIR", str(Path.home() / "valor-backups"))
    )
    backup_keep: int = field(default_factory=lambda: int(_env("VALOR_BACKUP_KEEP", "30")))
    log_dir: str = field(
        default_factory=lambda: _env("VALOR_LOG_DIR", str(Path.home() / "Library" / "Logs" / "valor"))
    )

    # -- the stage files a turn's Brief renders (skills/sdlc) -----------------
    stages_dir: str = field(
        default_factory=lambda: _env(
            "VALOR_STAGES", str(Path(__file__).resolve().parent.parent / "skills" / "sdlc")
        )
    )

    # -- the persona every turn renders first (persona/) ----------------------
    persona_dir: str = field(
        default_factory=lambda: _env("VALOR_PERSONA", str(Path(__file__).resolve().parent.parent / "persona"))
    )

    # -- routines: the directories of toml files the kernel's own checkout
    # holds (routines/), the rolling period their spending is reported over,
    # and the loopback port of the status page (outside the dev, Postgres,
    # and Redis spans a turn's sandbox reaches) ------------------------------
    routines_dir: str = field(
        default_factory=lambda: _env(
            "VALOR_ROUTINES", str(Path(__file__).resolve().parent.parent / "routines")
        )
    )
    routine_period_days: int = field(default_factory=lambda: int(_env("VALOR_ROUTINE_PERIOD_DAYS", "30")))
    ui_port: int = field(default_factory=lambda: int(_env("VALOR_UI_PORT", "8790")))

    # -- kernel workspaces: one directory per task, outside ~/src (which the
    # turn sandbox denies); project specs; per-task service ports ----------
    work_dir: str = field(default_factory=lambda: _env("VALOR_WORK", str(Path.home() / "valor-tasks")))
    projects_dir: str = field(default_factory=lambda: _env("VALOR_PROJECTS", PRIVATE_PROJECTS))
    # Each Mac's waits on Tom, for the main Mac's Items tab of Tom's Desk (`core/desk.py`).
    asks_dir: str = field(default_factory=lambda: _env("VALOR_ASKS", str(VALOR_FOLDER / "asks")))
    pg_ports: tuple[int, int] = field(default_factory=lambda: _span("VALOR_PG_PORTS", "5440-5599"))
    redis_ports: tuple[int, int] = field(default_factory=lambda: _span("VALOR_REDIS_PORTS", "6400-6499"))
    # How many turns (or checks) run at once on this machine (`core/slot.py`).
    # Set from docs/machine.md's RAM plan with the verification VM gone: a
    # turn with its work, cluster, and Redis is about 4,450 MB over a 4,356 MB
    # resident base, so two fit 16 GB with about 2.6 GB of cache and three do not.
    max_turns: int = field(default_factory=lambda: int(_env("VALOR_MAX_TURNS", "2")))

    # -- the resident kernel and the bridges (docs/plans/m2-1-port.md) -------
    # This machine's name: the kernel's and the turn slot's lock keys, and
    # which project chats this machine's bridges receive.
    machine: str = field(default_factory=_machine)
    # The owner of a chat whose project spec names no machine.
    default_machine: str = field(
        default_factory=lambda: os.environ.get("VALOR_DEFAULT_MACHINE") or _machine()
    )
    # Who the operator is: Tom's Telegram user id and his email addresses
    # (comma-separated; the first is his primary one).
    operator_telegram_id: str | None = field(
        default_factory=lambda: _env("VALOR_OPERATOR_TELEGRAM_ID", "") or None
    )
    operator_email: tuple[str, ...] = field(
        default_factory=lambda: _addresses(_env("VALOR_OPERATOR_EMAIL", ""))
    )
    # Tom's Slack ids, `<team id>/<user id>` (comma-separated, one per
    # workspace he is a member of), as Slack writes them: uppercase.
    operator_slack_ids: tuple[str, ...] = field(
        default_factory=lambda: tuple(a.upper() for a in _addresses(_env("VALOR_OPERATOR_SLACK_IDS", "")))
    )
    # Tom's iMessage handles (comma-separated): his phone in E.164 and his
    # Apple ID emails, lowercased, as the iMessage bridge writes a handle.
    operator_imessage: tuple[str, ...] = field(
        default_factory=lambda: _addresses(_env("VALOR_OPERATOR_IMESSAGE", ""))
    )
    # Tom's WhatsApp numbers (comma-separated), in E.164 as the WhatsApp
    # bridge writes a 1:1's chat id.
    operator_whatsapp: tuple[str, ...] = field(
        default_factory=lambda: _addresses(_env("VALOR_OPERATOR_WHATSAPP", ""))
    )
    # The Macs this one watches over ssh (`routines/watch`), comma-separated
    # hostnames: on the main Mac the other three, on one other the main Mac.
    watch: tuple[str, ...] = field(default_factory=lambda: _addresses(_env("VALOR_WATCH", "")))
    # The weekly restart's walk (`core/restart.py`), comma-separated machine
    # names, the walker last; set in the walker's `weekly_restart` job only.
    restart_order: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            n.strip() for n in _env("VALOR_RESTART_ORDER", "").split(",") if n.strip()
        )
    )
    # Where the update routine copies the Valor folder each night, a folder
    # in a git vault (`core/snapshot.py`); set on one Mac, the main Mac.
    snapshot_dir: str | None = field(default_factory=lambda: _env("VALOR_SNAPSHOT_DIR", "") or None)
    # Where operator notices go: the channel, and the chat on it (the
    # Telegram group "Valor rebuild", by its -100... id; `local` for the
    # local chat page; `<team id>/<channel id>` on Slack).
    operator_channel: str = field(default_factory=lambda: _env("VALOR_OPERATOR_CHANNEL", "telegram"))
    operator_chat: str | None = field(default_factory=_operator_chat)
    # Where the bridges write inbound files, by channel, named by sha256.
    inbound_dir: str = field(
        default_factory=lambda: _env("VALOR_INBOUND", str(Path.home() / "valor-inbound"))
    )
    # How often the kernel and the bridges wake with no notification: a
    # wake interval, not a limit.
    serve_tick_s: float = field(default_factory=lambda: float(_env("VALOR_SERVE_TICK_S", "60")))

    # -- the email bridge (bridges/email): Valor's mailbox, read and sent by
    # one process of its own; Tom's addresses are `operator_email` ---------
    email_address: str = field(default_factory=lambda: _env("VALOR_EMAIL_ADDRESS", ""))
    # Unseen mail dated before this day (YYYY-MM-DD) is never received.
    email_since: str = field(default_factory=lambda: _env("VALOR_EMAIL_SINCE", ""))
    imap_host: str = field(default_factory=lambda: _env("VALOR_IMAP_HOST", "imap.gmail.com"))
    imap_port: int = field(default_factory=lambda: int(_env("VALOR_IMAP_PORT", "993")))
    smtp_host: str = field(default_factory=lambda: _env("VALOR_SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: int(_env("VALOR_SMTP_PORT", "587")))
    # A CA file for the mail servers' certificates; unset, the system's.
    mail_cafile: str = field(default_factory=lambda: _env("VALOR_MAIL_CAFILE", ""))

    # -- the iMessage bridge (bridges/imessage): the `imsg` CLI, which reads
    # Messages' database and sends through Messages: its notarized release,
    # unzipped into ~/.local/lib/imsg (docs/bridges/imessage.md) ------------
    imsg: str = field(default_factory=lambda: _env("VALOR_IMSG", str(Path.home() / ".local/lib/imsg/imsg")))

    # -- the local chat bridge (bridges/local): one page on 127.0.0.1 ------
    # Outside DEV_PORTS (8000 to 8009, which a turn reaches,
    # core/workspace.py) and the Postgres and Redis spans above, so no turn
    # can connect to it.
    local_port: int = field(default_factory=lambda: int(_env("VALOR_LOCAL_PORT", "8711")))
    # Where the Telegram and Slack bridges answer a turn's history reads
    # (`core.bridge.reads`), on 127.0.0.1.
    telegram_read_port: int = field(default_factory=lambda: int(_env("VALOR_TELEGRAM_READ_PORT", "8712")))
    slack_read_port: int = field(default_factory=lambda: int(_env("VALOR_SLACK_READ_PORT", "8713")))
    # The voice process (`tools/voice.py`), on 127.0.0.1: the bridges'
    # transcripts. A turn speaks with the present skill's `tts.py` in the
    # call's voice (`call_voice`, below), Kokoro's files below its fallback
    # with no Gemini key; each turn's env carries both (`YUDAME_TTS_VOICE`,
    # `KOKORO_MODELS_DIR`), so Valor has one voice, one setting.
    voice_port: int = field(default_factory=lambda: int(_env("VALOR_VOICE_PORT", "8714")))
    asr_model: str = field(default_factory=lambda: _env("VALOR_ASR_MODEL", "nemo-parakeet-tdt-0.6b-v3"))
    tts_model_dir: str = field(
        default_factory=lambda: _env("VALOR_TTS_MODEL_DIR", str(Path.home() / ".cache" / "kokoro-onnx"))
    )
    # A Google Meet call (docs/plans/meet.md): the Chrome profile a call
    # joins with, signed in once per Mac as Valor's own account, and Tom's
    # name as a call shows it, which tells his words apart there.
    meet_profile: str = field(
        default_factory=lambda: _env(
            "VALOR_MEET_PROFILE",
            str(Path.home() / "Library" / "Application Support" / "Valor" / "meet-chrome"),
        )
    )
    operator_name: str = field(default_factory=lambda: _env("VALOR_OPERATOR_NAME", "Tom Counsell"))
    # A call is one Gemini Live session that hears, answers and speaks in one
    # of its voices (task f65b0b74), a text model writes the call's state
    # (`call_notes_model`), and Gemini summarises it (docs/plans/gemini-live.md).
    # The call is saved in Yudame Tools' meeting store, whose app backs it up to Drive.
    call_model: str = field(default_factory=lambda: _env("VALOR_CALL_MODEL", "gemini-live-1"))
    call_notes_model: str = field(default_factory=lambda: _env("VALOR_CALL_NOTES_MODEL", "gemini-3.8-flash"))
    call_voice: str = field(default_factory=lambda: _env("VALOR_CALL_VOICE", "Alnilam"))
    summary_model: str = field(default_factory=lambda: _env("VALOR_SUMMARY_MODEL", "gemini-3.1-pro-preview"))
    # The paid Gemini key, "Gemini API Key Yudame Tools" in 1Password's
    # Yudame Secrets (Tom, 2026-11-05: m-valor's GOOGLE_API_KEY ran out of credit).
    google_key_ref: str = field(
        default_factory=lambda: _env(
            "VALOR_GOOGLE_KEY_REF", "op://Yudame Secrets/kqait3v3v2cetorscsbf3wwcti/credential"
        )
    )
    # The OpenRouter key chat facts are extracted with, the "OPENROUTER_API_KEY"
    # item of 1Password's Valor env (2026-12-31: the vault .env's ran out of credit).
    openrouter_key_ref: str = field(
        default_factory=lambda: _env(
            "VALOR_OPENROUTER_KEY_REF", "op://Valor env/i2h6v7ctzrjbrhtafn2obbqw2q/credential"
        )
    )
    meetings_store: str = field(
        default_factory=lambda: _env(
            "VALOR_MEETINGS_STORE",
            str(Path.home() / "Library" / "Application Support" / "YudameTools" / "Meetings"),
        )
    )

    # -- tunables -------------------------------------------------------------
    # Bytes per token for the gateway's input estimate, the worst case a
    # call with no reported usage is charged. An underestimate charges less
    # than the invoice, so it leans high: English and JSON run above 3, and
    # a lock file's hashes run near 1.5 on both judgement legs.
    bytes_per_token: int = 2
    # Seconds between SIGTERM and SIGKILL when reaping a turn's processes.
    reap_grace_s: float = 2.0

    @property
    def judgement_keyfile(self) -> str:
        """The judgement legs' keys, in the kernel key directory beside the
        database password file. Derived from `pg_passfile`, never its own
        setting, so the turn sandbox profiles' deny (derived from the same
        directory) cannot drift from it."""
        return str(Path(self.pg_passfile).parent / "judgement-keys")

    @property
    def github_keyfile(self) -> str:
        """The GitHub push token (`GITHUB_PUSH_TOKEN`), in the kernel key
        directory, written by `python -m core github-key` and read only by
        the kernel: the merge performer, the rollout's fetch, provisioning's
        and the tip's fetch, and the conditions routine's fetch. Derived from `pg_passfile` as the
        judgement keys are."""
        return str(Path(self.pg_passfile).parent / "github-keys")

    @property
    def mail_keyfile(self) -> str:
        """The mail bridge's IMAP and SMTP logins, in the kernel key
        directory (`python -m bridges.email keys`)."""
        return str(Path(self.pg_passfile).parent / "mail-keys")

    @property
    def claude_token_file(self) -> str:
        """A long-lived Claude token (`claude setup-token`), in the kernel key
        directory, which the gateway sends upstream in place of the dummy a
        turn carries. Absent, the gateway reads the Keychain login."""
        return str(Path(self.pg_passfile).parent / "claude-token")

    @property
    def openai_keyfile(self) -> str:
        """The kernel's OpenAI key (`OPENAI_API_KEY=`), in the kernel key
        directory, which the gateway sends upstream on the OpenAI route.
        Absent, the route forwards the turn's own key."""
        return str(Path(self.pg_passfile).parent / "openai-key")

    @property
    def google_keyfile(self) -> str:
        """The Gemini API key (`GOOGLE_API_KEY=`) a call speaks and is
        summarised with, in the kernel key directory, written by `python -m
        core google-key` from `google_key_ref`."""
        return str(Path(self.pg_passfile).parent / "google-key")

    @property
    def sentry_dsn_file(self) -> str:
        """The `valor` Sentry project's DSN, in the kernel key directory,
        written once per Mac (docs/rollout.md). Absent, nothing reports."""
        return str(Path(self.pg_passfile).parent / "sentry-dsn")

    @property
    def local_tokenfile(self) -> str:
        """The local chat page's token, in the kernel key directory, made
        by the local bridge when it starts. Derived from `pg_passfile` as
        the other keys are."""
        return str(Path(self.pg_passfile).parent / "local-token")

    @property
    def pg_socket(self) -> str:
        """The machine cluster's Unix socket, as configured."""
        return f"{self.pghost}/.s.PGSQL.{self.pgport}"

    @property
    def pg_socket_real(self) -> str:
        """The same socket with symlinks resolved (`/tmp` is `/private/tmp`)."""
        return f"{os.path.realpath(self.pghost)}/.s.PGSQL.{self.pgport}"

    def dsn(
        self,
        *,
        owner: bool = False,
        memory: bool = False,
        database: str | None = None,
        host: str | None = None,
        port: int | None = None,
        passfile: str | None = None,
    ) -> str:
        """A connection string for the kernel role, the owner's, or memory's.
        It names the password file and never holds a password."""
        role = self.owner_role if owner else self.memory_role if memory else self.kernel_role
        return (
            f"host={host or self.pghost} port={port or self.pgport} "
            f"dbname={database or self.database} user={role} "
            f"passfile={passfile or self.pg_passfile}"
        )

    def as_shell(self) -> str:
        """Every value as `SETTING_NAME=value`, quoted for a POSIX shell."""
        values = {f.name: getattr(self, f.name) for f in fields(self)}
        values["pg_socket"] = self.pg_socket
        values["pg_socket_real"] = self.pg_socket_real
        return "\n".join(f"SETTING_{k.upper()}={shlex.quote(str(v))}" for k, v in values.items())


settings = Settings()


if __name__ == "__main__":
    print(settings.as_shell())
