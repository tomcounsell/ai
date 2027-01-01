"""Orchestration (docs/plans/orchestration.md): the web reached only through
Valor's web agent, subagents to any depth, and the Brief in every subagent."""

import json
import re
import subprocess
import sys
from pathlib import Path

import psycopg

from core import guards
from core.settings import VALOR_PLUGIN, settings
from harnesses import claude_code

HOOK = Path(VALOR_PLUGIN) / "hooks" / "web_only.py"


def hook(call: dict) -> dict | None:
    done = subprocess.run(
        [sys.executable, HOOK], input=json.dumps(call), capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout) if done.stdout.strip() else None


def test_only_the_web_agent_reaches_the_web():
    assert hook({"tool_name": "WebFetch", "agent_type": "valor:web"}) is None
    # A call the hook cannot read is denied, and a hook that fails at all blocks (exit 2).
    unread = subprocess.run(
        [sys.executable, HOOK], input="not json", capture_output=True, text=True, check=True
    )
    assert json.loads(unread.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    command = json.loads((Path(VALOR_PLUGIN) / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"][0]
    failed = command["hooks"][0]["command"].replace("${CLAUDE_PLUGIN_ROOT}", "/nonexistent")
    assert (
        subprocess.run(
            ["sh", "-c", failed], input="{}", capture_output=True, text=True, check=False
        ).returncode
        == 2
    )
    for caller in ({}, {"agent_type": "general-purpose"}, {"agent_type": "web"}):
        out = hook({"tool_name": "WebSearch", **caller})["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and "valor:web" in out["permissionDecisionReason"]
    front = (Path(VALOR_PLUGIN) / "agents" / "web.md").read_text().split("---")[1]
    tools = next(line for line in front.splitlines() if line.startswith("tools:"))
    assert {t.strip() for t in tools.removeprefix("tools:").split(",")} == {
        "WebFetch",
        "WebSearch",
        "mcp__web__read_page",
    }
    registered = json.loads((Path(VALOR_PLUGIN) / "hooks" / "hooks.json").read_text())["hooks"]
    assert registered["PreToolUse"][0]["matcher"] == "WebFetch|WebSearch"


def test_the_web_agent_tries_web_pages_on_a_refused_or_empty_page():
    # Yudame Tools' Web Pages (docs/harnesses.md, The web agent): a 402, a 403
    # or an empty page from WebFetch sends the agent to `read_page`.
    body = (Path(VALOR_PLUGIN) / "agents" / "web.md").read_text().split("---", 2)[2]
    line = next(line for line in body.splitlines() if "read_page" in line)
    assert all(word in line for word in ("WebFetch", "402", "403", "empty"))


def test_the_web_agent_reads_a_long_page_in_parts_with_no_file_access():
    # docs/harnesses.md, The web agent: `read_page` returns a long page in parts,
    # each footer naming the next; the agent holds no Read (Tom, 2026-12-18, desk answer).
    body = (Path(VALOR_PLUGIN) / "agents" / "web.md").read_text().split("---", 2)[2]
    line = next(line for line in body.splitlines() if "part" in line and "not the page" in line)
    assert "read_page" in line
    assert not re.search(r"\bRead\b", body) and "saved to a file" not in body


def test_the_web_agent_runs_on_sonnet_and_quotes_the_page_for_every_fact():
    # docs/harnesses.md, The web agent (Tom, 2026-12-28, thread 1798041512.183639):
    # Sonnet 5.5, a quoted passage and URL per fact, and read_page's own text where
    # the exact words matter, since WebFetch answers through a summarizing model.
    _, front, body = (Path(VALOR_PLUGIN) / "agents" / "web.md").read_text().split("---", 2)
    assert "model: claude-sonnet-5-5" in front.splitlines()
    returned = next(line for line in body.splitlines() if line.startswith("Return findings"))
    assert all(words in returned for words in ("for every fact", "quoted word for word", "URL"))
    exact = next(line for line in body.splitlines() if "exact words matter" in line)
    assert all(words in exact for words in ("read_page", "parts", "figures", "tables", "WebFetch", "summar"))
    assert "rests only on a WebFetch or search summary" in exact


def test_a_granted_change_to_a_guard_is_its_own_row_once(dsn):
    with psycopg.connect(dsn) as conn:
        grant = conn.execute(
            "SELECT payload FROM events WHERE type = 'guard.granted' AND payload->>'guard_id' = 'web.agent_only'"
        ).fetchone()[0]
        amended = [
            r[0] for r in conn.execute("SELECT payload FROM events WHERE type = 'guard.amended'").fetchall()
        ]
    # The grant row is untouched: no amendment inside it.
    assert "amended" not in grant
    # The web agent's model change, then every guard's term (Tom, 2026-12-30), once each.
    assert sorted((a["guard_id"], a["at"]) for a in amended) == sorted(
        [("web.agent_only", "2026-12-28")] + [(g["guard_id"], guards.TERMS_AT) for g in guards.SEEDED]
    )
    (web,) = [a for a in amended if a["at"] == "2026-12-28"]
    assert "claude-sonnet-5-5" in web["change"] and "1798041512.183639" in web["note"]
    assert web["provenance"] == {
        "by": "tom",
        "via": "docs/plans/efb15a3a-web-agent-sonnet.md, Grant",
        "role_played": False,
        "at": "2026-12-28",
    }
    with psycopg.connect(
        settings.dsn(owner=True, database=psycopg.conninfo.conninfo_to_dict(dsn)["dbname"])
    ) as conn:
        assert guards.seed(conn) == 0


def test_the_web_guard_is_ledgered_with_its_grant_and_term(dsn):
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT payload FROM events WHERE type = 'guard.granted' ORDER BY payload->>'guard_id'"
        ).fetchall()
    by_id = {r[0]["guard_id"]: r[0] for r in rows}
    assert set(by_id) == {g["guard_id"] for g in guards.SEEDED}
    web = by_id["web.agent_only"]
    # No guard expires by the calendar; each has its term by what is at stake.
    assert (web["granted_at"], web["term"], web["mission_items"]) == ("2026-10-16", "permanent", [4])
    assert all(g["term"] in ("permanent", "trial") and "expires" not in g for g in by_id.values())
    assert "#3648" in web["incident"] and web["provenance"]["at"] == "2026-10-16"
    room = by_id["update.room"]
    assert (room["granted_at"], room["term"], room["mission_items"]) == ("2026-10-20", "permanent", [1])
    assert room["source"] == room["provenance"]["via"] == "docs/plans/update.md, Grant"
    assert room["firing_record"] is False and room["provenance"]["at"] == "2026-10-20"
    restated = by_id["build.restated"]
    assert (restated["granted_at"], restated["mission_items"]) == ("2026-10-30", [1])
    assert "d0ec204a0" in restated["incident"] and restated["provenance"]["at"] == "2026-10-30"
    listed = by_id["mail.listed_senders"]
    assert (listed["granted_at"], listed["term"], listed["mission_items"]) == ("2026-12-04", "permanent", [6])
    assert "1796397849.410209" in listed["note"] and listed["firing_record"] is False
    sends = by_id["send.sessions_only"]
    assert (sends["granted_at"], sends["term"], sends["mission_items"]) == ("2026-11-01", "permanent", [6])
    assert "Sentry routine" in sends["incident"] and "impersonating you" in sends["note"]
    assert sends["source"] == sends["provenance"]["via"] == "docs/plans/one-voice.md, Grant"
    mail = by_id["mail.sessions_only"]
    assert (mail["granted_at"], mail["term"], mail["mission_items"]) == ("2026-11-01", "permanent", [6])
    assert "gmail.modify" in mail["incident"] and '"Agreed"' in mail["note"]
    assert mail["firing_record"] is False
    assert mail["source"] == mail["provenance"]["via"] == "docs/plans/one-voice-mail.md, Grant"
    hold = by_id["nightly.hold"]
    assert (hold["granted_at"], hold["mission_items"]) == ("2026-11-13", [6])
    assert "2026-11-13" in hold["incident"] and "tailscale access" in hold["note"]
    assert (
        hold["source"] == hold["provenance"]["via"] == "docs/plans/a4601299-db-self-recovery.md, Governance"
    )
    assert "firing_record" not in hold  # its `watch.held` rows are its firings
    # Tom's grant of 2026-12-30 (DM thread 1798619625.579599, 08:47 UTC): both permanent, no expiry.
    for g in ("answer.verbatim", "answer.reach"):
        got = by_id[g]
        assert (got["granted_at"], got["term"], got["mission_items"]) == ("2026-12-30", "permanent", [1])
        assert (
            "expires" not in got and "c1e44ed9e87d" in got["incident"] and "1798619625.579599" in got["note"]
        )
        assert (
            got["source"]
            == got["provenance"]["via"]
            == "docs/plans/d985751b-verbatim-answers.md, Request and grant"
        )
    # Tom's grant of 2027-01-01 (#valor-dev thread 1798735437.000429, 09:05 UTC): three, permanent.
    for g in ("invite.listed_organizer", "invite.inviter_present", "email.thread_listed"):
        got = by_id[g]
        assert (got["granted_at"], got["term"], got["mission_items"]) == ("2027-01-01", "permanent", [1])
        assert "expires" not in got and "2026-12-31" in got["incident"] and "always present" in got["note"]
        assert got["source"] == got["provenance"]["via"] == "docs/plans/d88aebc6-listed-inviters-and-threads.md, Grant"


def test_a_turn_loads_valors_plugin_first_and_gives_every_subagent_the_workers_cut():
    assert settings.plugin_dirs[0] == VALOR_PLUGIN
    made = claude_code.workspace_turn("p", cwd=".", harness={"sandbox_profile": "turn"})
    argv_env = made("http://h:1", "the whole text", "t", subagent="the brief\nwith lines")
    argv = argv_env.argv
    assert argv[argv.index("--plugin-dir") + 1] == VALOR_PLUGIN
    assert argv_env.env["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] == claude_code.SPAWN_DEPTH
    start = json.loads(argv_env.env["VALOR_SUBAGENT_START"])["hookSpecificOutput"]
    assert start["hookEventName"] == "SubagentStart"
    assert start["additionalContext"].endswith("\n\nthe brief\nwith lines")
    assert "the whole text" not in start["additionalContext"]
    assert json.loads(argv[argv.index("--settings") + 1]) == {
        "disableAllHooks": False,
        "attribution": {"commit": "", "pr": ""},
    }
    assert "--disallowedTools" not in argv


def test_every_subagent_but_the_web_agent_opens_with_the_brief():
    start = Path(VALOR_PLUGIN) / "hooks" / "subagent_start.py"

    def opens(agent_type: str) -> str:
        env = {"VALOR_SUBAGENT_START": claude_code.subagent_start("Brief ü")}
        call = json.dumps({"hook_event_name": "SubagentStart", "agent_type": agent_type})
        return subprocess.run(
            [sys.executable, start], input=call, env=env, capture_output=True, text=True, check=True
        ).stdout

    assert json.loads(opens("general-purpose"))["hookSpecificOutput"]["additionalContext"].endswith("Brief ü")
    assert opens("valor:web") == ""


def test_valor_researcher_runs_its_own_runner_with_keys_from_valors_vault():
    """docs/plans/researcher.md: `valor:researcher` names its runner under its
    plugin root, which a turn loads, and keeps every run in the synced folder;
    each of the six research keys is a reference into Valor's vault."""
    plugin = Path(VALOR_PLUGIN)
    agent = (plugin / "agents" / "researcher.md").read_text()
    front, prompt = agent.split("---")[1], agent.split("---", 2)[2]
    assert "name: researcher" in front.splitlines() and "not yudame:researcher" in front
    assert "`${CLAUDE_PLUGIN_ROOT}/skills/deep-research/run.py`" in prompt and "plugins/cache" not in prompt
    assert "--out ~/Desktop/Valor/research/" in prompt
    assert (plugin / "skills" / "deep-research" / "run.py").is_file()
    refs = dict(
        line.split("=", 1)
        for line in (plugin / "skills" / "deep-research" / "keys.env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    assert set(refs) == {
        "PERPLEXITY_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY",
        "GROK_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY",
    }  # fmt: skip
    # Valor's vault, but Gemini's paid key, which Tom keeps in Yudame Secrets (2026-11-05).
    assert all(ref.startswith("op://m-valor/") for k, ref in refs.items() if k != "GEMINI_API_KEY")
    assert refs["GEMINI_API_KEY"] == settings.google_key_ref


def test_the_mac_app_agent_alone_reads_bamas_skills():
    """docs/plans/mac-app.md: BAMA's skills are vendored beside Valor's plugin
    skills, read by path from `valor:mac-app`'s prompt, and listed to no session."""
    agent = (Path(VALOR_PLUGIN) / "agents" / "mac-app.md").read_text()
    front, prompt = agent.split("---")[1], agent.split("---", 2)[2]
    assert "name: mac-app" in front.splitlines()
    description = next(line for line in front.splitlines() if line.startswith("description:"))
    assert all(word in description for word in ("building", "changing", "packaging", "Mac app"))
    bama = Path(VALOR_PLUGIN) / "bama"
    vendored = {p.parent.relative_to(bama / "skills").as_posix() for p in bama.glob("skills/*/*/SKILL.md")}
    named = set(re.findall(r"`((?:start|plan|code|design|ship)/[a-z-]+)`", prompt))
    assert len(vendored) == 21 and named == vendored
    assert (bama / "specs" / "window-snapper.md").is_file()
    assert (bama / "LICENSE").read_text().startswith("MIT License\n\nCopyright (c) 2026 Dave Ebbelaar")
    # docs/plans/bama-recopy.md: one pin, named alike in the prompt and the Imports entry.
    readme = (Path(VALOR_PLUGIN).parent / "README.md").read_text()
    pin = re.findall(r"vendored at commit ([0-9a-f]{40})", prompt)
    assert len(pin) == 1 and f"copied verbatim at commit {pin[0]}" in readme
    # By content, not name: the yudame plugin's `research` skill shares a name
    # with BAMA's `plan/research` and is not BAMA's.
    texts = {p.read_text() for p in bama.glob("skills/*/*/SKILL.md")}
    for plugin in settings.plugin_dirs:
        listed = Path(plugin) / "skills"
        assert not texts & {p.read_text() for p in listed.glob("*/SKILL.md")}, plugin
