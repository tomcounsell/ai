"""A project's own plugins (projects/README.md, `plugins`): the spec's
directories load beside `settings.plugin_dirs` on that project's turns and
no other's, read live each turn, a missing one skipped; the update routine
fast-forwards the checkouts they sit in."""

import dataclasses
import os
import subprocess
import tomllib
from pathlib import Path

from core import __main__, workspace
from core.settings import settings
from harnesses import claude_code, codex, pi
from tests import bridges
from tests.test_accessory_tools import SPEC, mcp_config, turn_argv


def plugin_dirs(argv):
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--plugin-dir"]


def test_a_projects_plugins_reach_its_turns_and_no_others_and_leave_when_removed(tmp_path):
    projects, keys = tmp_path / "projects", tmp_path / "keys"
    projects.mkdir(), keys.mkdir()
    onboarding = tmp_path / "src" / "method" / "onboarding"
    (onboarding / "skills").mkdir(parents=True)
    missing = tmp_path / "src" / "never-cloned"
    (projects / "acme.toml").write_text(SPEC + f'plugins = ["{onboarding}", "{missing}"]\n')
    (projects / "other.toml").write_text(bridges.VALOR_SPEC.replace("valor", "other"))
    (projects / "gone.toml").write_text("name = ")
    claude_json = tmp_path / ".claude.json"
    claude_json.write_text("{}")
    with bridges.configure(projects_dir=str(projects), pg_passfile=str(keys / "pgpass"),
                           claude_json=str(claude_json)):  # fmt: skip
        everyone = [d for d in settings.plugin_dirs if os.path.isdir(d)]
        # This project's turn: everyone's plugins first, then its own; the missing one skipped.
        assert plugin_dirs(turn_argv(tmp_path, "acme")) == [*everyone, str(onboarding)]
        # Another project's, a turn with no project, a spec that does not load: everyone's only.
        assert plugin_dirs(turn_argv(tmp_path, "other")) == everyone
        assert plugin_dirs(turn_argv(tmp_path)) == everyone
        argv = turn_argv(tmp_path, "gone")
        assert plugin_dirs(argv) == everyone and mcp_config(argv) == {}
        # The setup run removes the line: the next turn has no such plugin.
        (projects / "acme.toml").write_text(SPEC)
        assert plugin_dirs(turn_argv(tmp_path, "acme")) == everyone


def test_pi_and_codex_load_a_projects_plugin_skills_after_everyones(tmp_path, monkeypatch):
    for d in ("valor", "own/valor", "own/onboarding"):
        (tmp_path / d / "skills").mkdir(parents=True)
    replaced = dataclasses.replace(settings, claude_json=str(tmp_path / "none.json"),
                                   plugin_dirs=(str(tmp_path / "valor"),))  # fmt: skip
    for module in (claude_code, pi, codex):
        monkeypatch.setattr(module, "settings", replaced)
    harness = workspace.check_harness(workspace.Layout(tmp_path), workspace.fresh_dir(tmp_path / "c"), [], {})
    own = (str(tmp_path / "own/valor"), str(tmp_path / "own/onboarding"), str(tmp_path / "own/missing"))
    harness = {**harness, "plugin_dirs": own}
    argv = pi.workspace_turn("p", cwd=".", harness=harness)("http://h:1", "b", "t").argv
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "--skill"] == [
        str(tmp_path / d / "skills") for d in ("valor", "own/valor", "own/onboarding")
    ]
    codex.workspace_turn("p", cwd=".", harness=harness)("http://h:1/t/k", "b", "t")
    links = Path(harness["codex_home"]) / "skills"
    # One link per name: a project plugin named like one of everyone's is the second, and skipped.
    assert {p.name: os.readlink(p) for p in links.iterdir() if p.is_symlink()} == {
        "valor": str(tmp_path / "valor" / "skills"),
        "onboarding": str(tmp_path / "own/onboarding/skills"),
    }
    # Another project's turn: its links are gone.
    codex.workspace_turn("p", cwd=".", harness={**harness, "plugin_dirs": ()})("http://h:1/t/k", "b", "t")
    assert [p.name for p in links.iterdir() if p.is_symlink()] == ["valor"]


def test_plugins_parse_a_list_or_one_path_and_expand_home():
    spec = workspace.Spec.from_dict(tomllib.loads(SPEC + 'plugins = ["~/src/m/onboarding", "/nowhere"]\n'))
    assert spec.plugins == (os.path.expanduser("~/src/m/onboarding"), "/nowhere")
    assert workspace.Spec.from_dict(tomllib.loads(SPEC + 'plugins = "~/x"\n')).plugins == (
        os.path.expanduser("~/x"),
    )
    assert workspace.Spec.from_dict(tomllib.loads(SPEC)).plugins == ()


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def test_the_update_routine_fast_forwards_a_plugins_checkout_and_leaves_a_plain_dir(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    (origin / "onboarding").mkdir()
    (origin / "onboarding" / "SKILL.md").write_text("one\n")
    git(origin, "add", "-A")
    git(origin, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "one")
    clone = tmp_path / "src" / "method"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    (origin / "onboarding" / "SKILL.md").write_text("two\n")
    git(origin, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "two")
    plain = tmp_path / "plain"
    plain.mkdir()
    spec = workspace.Spec.from_dict(
        tomllib.loads(SPEC + f'plugins = ["{clone / "onboarding"}", "{plain}", "{tmp_path / "gone"}"]\n')
    )
    pulls = __main__.pull_plugins([spec, spec])
    assert len(pulls) == 2 and all(p.wait(60) is not None for p in pulls)
    assert (clone / "onboarding" / "SKILL.md").read_text() == "two\n"
    assert list(plain.iterdir()) == []
