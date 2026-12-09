"""The test runner: breadth, then the project's suite at base, then at head.

`test_runner(port)` is the runner for `Check.TEST`. It asks the breadth
judgement first (about a cent, reused per candidate), so an outage in both
judgement legs costs no suite run. Then it runs the project's own suite
command (the spec's `suite` as it is now, never the candidate's choice)
twice: at the base (`test_base`: the task's fork point, or the newest
commit of its branch the candidate has merged) and at the candidate. Each
run gets:

- a git worktree of the commit from the kernel mirror under
  `checks/test-<role>-<sha>/repo` (`worktree`);
- fresh Postgres and Redis instances on the task's own ports
  (`workspace.check_services`), the task's own stopped meanwhile;
- the spec's setup;
- the check profile, its own process group, and a stop raced against it as
  for a turn. No command has a time limit: a stop ends a running one.

Each run appends `suite.ran`. A run with the same commit, role, command,
and environment digest, and no `cause`, is reused, so the base runs once per
task. `cause: "kernel"` (no checkout from the mirror, or a service that would
not start) is recorded nowhere and the runner returns `failed`, so the
branch reruns; `cause: "commit"` (setup failed, or no JUnit report and an exit code saying the runner itself failed) is the
commit's own fault.

The suite command's `{base}` and `{head}` are the two commits compared, the
same in both runs, so a project scopes its suite to the change as its own
CI does for a pull request; the run's `command` holds them, so a base run
is reused only for the same change. A suite that exits `NOT_HERE` (77)
says it cannot run, whole or in part, on this Mac (a crate that builds only
on Linux): no failure for that, the tests its report holds compared as
usual, and the last line it printed kept as the verdict's note.

The kernel compares the two runs by test id (`compare`) and records
`test.decided` with leg `kernel` (`verdicts.record_check`), which computes
the verdict.
"""

import ast
import asyncio
import contextlib
import dataclasses
import functools
import hashlib
import os
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from xml.parsers import expat

from core import db, git, judgement_sites, ledger, machine, runs, slot, tasks, verdicts, workspace
from core.machine import Check, State

SUITE = "suite.ran"
JUNIT = "tmp/junit.xml"
_DIR_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_DIRECTORY
NO_TESTS = "the suite ran no tests at head"
NO_TESTS_BOTH = "the suite ran no tests at base or at head"
BOTH_FAIL = "the whole suite fails at base and at head, with no per-test results to tell them apart"
NOT_HERE = 77
# Files at a commit's top level that pin what setup installs.
LOCKFILES = (
    "uv.lock",
    "pyproject.toml",
    "poetry.lock",
    "Pipfile.lock",
    "requirements.txt",
    "requirements-dev.txt",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    ".python-version",
    ".nvmrc",
)


def worktree(mirror: str | Path, sha: str, dest: Path) -> None:
    """A clean git worktree of `sha` from the kernel mirror at `dest`, its
    head detached. A worktree whose directory is gone is pruned first."""
    git.trusted(mirror, "worktree", "prune")
    git.trusted(mirror, "worktree", "add", "-q", "--detach", str(dest), sha)


# -- JUnit -------------------------------------------------------------------------


def _junit_tree(checks_dir: Path, name: str) -> tuple[ET.Element | None, str | None]:
    """The parsed JUnit report `keep_junit` kept for the check `name` under
    `checks_dir`, or (None, why not); see `read_junit`."""
    try:
        root = os.open(checks_dir, _DIR_FLAGS)
    except OSError as exc:
        return None, f"no checks directory ({exc.strerror})"
    try:
        body, why = workspace.read_turn_file(root, junit_kept(name))
    finally:
        os.close(root)
    if body is None:
        return None, why or f"no {JUNIT}"
    if why := _declares(body):
        return None, why
    try:
        return ET.fromstring(body), None
    except ET.ParseError as exc:
        return None, f"the JUnit report is not XML ({exc})"


def junit_kept(name: str) -> str:
    """Where the check `name`'s report is kept, beside its logs."""
    return f"{name}.junit.xml"


def keep_junit(check_dir: Path) -> None:
    """Move the report the suite wrote at `<check>/tmp/junit.xml` to
    `junit_kept` beside the check's logs, so it outlives the check's
    directory. `checks` and each directory below it are opened without
    following a link, and the rename moves a link as a link, so nothing
    outside is moved or read. No report, or a `tmp` that is not a plain
    directory, keeps nothing."""
    parent = os.open(check_dir.parent, _DIR_FLAGS)
    try:
        tmp, _why = workspace.open_turn_dir(parent, f"{check_dir.name}/{Path(JUNIT).parent}")
        if tmp is None:
            return
        try:
            with contextlib.suppress(FileNotFoundError):
                os.rename(Path(JUNIT).name, junit_kept(check_dir.name), src_dir_fd=tmp, dst_dir_fd=parent)
        finally:
            os.close(tmp)
    finally:
        os.close(parent)


def _case_id(case: ET.Element) -> str:
    name = case.get("name") or ""
    cls = case.get("classname") or case.get("file") or ""
    return f"{cls}::{name}" if cls else name


def read_junit(checks_dir: Path, name: str) -> tuple[dict[str, list[str]] | None, str | None]:
    """The per-test results the suite wrote at `<name>/tmp/junit.xml`, as
    `keep_junit` kept them beside the check's logs under the kernel-owned
    `checks_dir`: `checks_dir` opened with `O_NOFOLLOW | O_DIRECTORY`, the
    file read whole with `workspace.read_turn_file` (no link followed, no
    FIFO blocked on).
    A file holding a DOCTYPE or an entity declaration is refused. Returns
    ({passed, failed, errored, skipped: [test id]}, None) or (None, why
    not). A test id is `classname::name`."""
    tree, why = _junit_tree(checks_dir, name)
    if tree is None:
        return None, why
    out: dict[str, list[str]] = {"passed": [], "failed": [], "errored": [], "skipped": []}
    for case in tree.iter("testcase"):
        tid = _case_id(case)
        tags = {child.tag for child in case}
        if "error" in tags:
            out["errored"].append(tid)
        elif "failure" in tags:
            out["failed"].append(tid)
        elif "skipped" in tags:
            out["skipped"].append(tid)
        else:
            out["passed"].append(tid)
    return out, None


def junit_failures(checks_dir: Path, name: str) -> list[dict[str, str]]:
    """Each failed or errored case of the report `read_junit` reads, through
    the same no-follow read: `id`, `kind` (`failed` or `errored`), the
    element's `message` attribute and its text. Empty when the report
    cannot be read."""
    tree, _why = _junit_tree(checks_dir, name)
    if tree is None:
        return []
    out = []
    for case in tree.iter("testcase"):
        found = case.find("error")
        kind = "errored"
        if found is None:
            found, kind = case.find("failure"), "failed"
        if found is None:
            continue
        out.append(
            {
                "id": _case_id(case),
                "kind": kind,
                "message": found.get("message") or "",
                "text": found.text or "",
            }
        )
    return out


def _declares(body: bytes) -> str | None:
    """Why `body` is refused when it holds a DOCTYPE or an entity
    declaration, found by expat itself, so the file's own encoding (a BOM,
    UTF-16, an encoding declaration) is read as the parser reads it."""

    class Declared(Exception):
        pass

    def refuse(*_a):
        raise Declared

    p = expat.ParserCreate()
    p.StartDoctypeDeclHandler = refuse
    p.EntityDeclHandler = refuse
    try:
        p.Parse(body, True)
    except Declared:
        return "the JUnit report holds a DOCTYPE"
    except (expat.ExpatError, ValueError, LookupError) as exc:
        # ValueError and LookupError: an encoding name expat cannot read
        # (`utf-16-le` with no BOM, an unknown name).
        return f"the JUnit report is not XML ({exc})"
    return None


# -- what the diff removes ---------------------------------------------------------------


def _name(test_id: str) -> str:
    """The test's function name: the id's last part, parameters dropped."""
    return test_id.rsplit("::", 1)[-1].split("[", 1)[0]


def removed_definitions(mirror: str | Path, base: str, head: str) -> Callable[[str], bool]:
    """A predicate: does the diff from `base` to `head` remove the
    definition of this test id?

    For an id that maps to a Python file in the base tree (its classname's
    dotted prefix as a path): the file was deleted; or a line defining the
    test's function or one of its classes was removed and not added back in
    the same file; or the id carries parameters and the diff touches what
    feeds that test's parameters at base (a dropped case, see
    `_feeds_parametrize`). Any other id is removed when a line the diff
    removes holds its name."""
    deleted: set[str] = set()
    changed: set[str] = set()
    for line in git.trusted(mirror, "diff", "--no-renames", "--name-status", base, head).splitlines():
        status, _, path = line.partition("\t")
        changed.add(path)
        if status == "D":
            deleted.add(path)
    removed: dict[str, list[str]] = {}
    added: dict[str, list[str]] = {}
    # Per file, the base lines the diff removes and the base lines after
    # which it inserts.
    touched: dict[str, tuple[set[int], set[int]]] = {}
    path = None
    diff = git.trusted(mirror, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "-U0", base, head)
    for line in diff.splitlines():
        if line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            continue
        if line.startswith("diff --git "):
            path = line.split(" b/", 1)[-1]
            continue
        if path and line.startswith("@@ "):
            start, _, count = line.split()[1][1:].partition(",")
            first, n = int(start), int(count or "1")
            lost, after = touched.setdefault(path, (set(), set()))
            if n:
                lost.update(range(first, first + n))
            else:
                after.add(first)
            continue
        if path and line.startswith("-"):
            removed.setdefault(path, []).append(line[1:])
        elif path and line.startswith("+"):
            added.setdefault(path, []).append(line[1:])
    base_files = set(git.trusted(mirror, "ls-tree", "-r", "--name-only", base).splitlines())
    every_removed = [x for lines in removed.values() for x in lines]

    def defines(lines: list[str], name: str) -> bool:
        pattern = re.compile(rf"^\s*(async\s+def|def|class)\s+{re.escape(name)}\b")
        return any(pattern.match(x) for x in lines)

    def located(test_id: str) -> tuple[str, list[str]] | None:
        cls = test_id.rsplit("::", 1)[0] if "::" in test_id else ""
        if cls.endswith(".py") and cls in base_files:
            return cls, []
        parts = cls.split(".") if cls else []
        for k in range(len(parts), 0, -1):
            candidate = "/".join(parts[:k]) + ".py"
            if candidate in base_files:
                return candidate, parts[k:]
        return None

    @functools.cache
    def read(p: str) -> str | None:
        try:
            return git.trusted(mirror, "show", f"{base}:{p}", strip=False)
        except git.GitError:
            return None

    def gone(test_id: str) -> bool:
        name = _name(test_id)
        where = located(test_id)
        if where is None:
            return any(name in x for x in every_removed)
        path, classes = where
        if path in deleted:
            return True
        lost = removed.get(path, [])
        back = added.get(path, [])
        for n in (name, *classes):
            if defines(lost, n) and not defines(back, n):
                return True
        if "[" not in test_id.rsplit("::", 1)[-1]:
            return False
        spans, files = _feeds_parametrize(read, path, classes, name, base_files)
        if files & changed:
            return True
        for where_, lo, hi in spans:
            lines, after = touched.get(where_, (set(), set()))
            if lines & set(range(lo, hi + 1)) or any(lo <= n < hi for n in after):
                return True
        return False

    return gone


def _feeds_parametrize(
    read: Callable[[str], str | None], path: str, classes: list[str], name: str, base_files: set[str]
) -> tuple[list[tuple[str, int, int]], set[str]]:
    """What feeds the parameters of the test function `name` (inside
    `classes`) in `path`, read at base through `read`. The seeds:

    - the `parametrize` decorators on the function and its classes, and
      each `pytestmark` binding in its module or classes that parametrizes;
    - the `params=` decorator of every fixture the test requests (by
      argument, `usefixtures`, or `autouse`), followed through the
      fixtures those request, found in its classes, its module, and the
      `conftest.py` of its directory and of each one above it;
    - each `pytest_generate_tests` in those places.

    From each seed, the binding in its module or class of every name it
    uses (a binding inside an `if`, `try`, `with` or loop there is that
    whole statement), followed through those bindings' own names.

    Returned: the line spans (file, first, last) of the seeds and bindings,
    and the base files they draw on, a module a used name is imported from
    or a file a string in them names (a case file). A line removed inside a
    span, or inserted between two of its lines, touches it; an insertion
    just after the span's last line does not."""
    places: list[tuple[str, list[list[ast.stmt]]]] = []
    tree = _parse(read(path))
    if tree is None:
        return [], set()
    scopes: list[list[ast.stmt]] = [tree.body]
    decorators: list[ast.expr] = []
    for cls in classes:
        found = [n for n in scopes[-1] if isinstance(n, ast.ClassDef) and n.name == cls]
        if not found:
            return [], set()
        decorators += found[0].decorator_list
        scopes.append(found[0].body)
    func = [
        n for n in scopes[-1] if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
    ]
    places.append((path, scopes))
    parts = path.split("/")[:-1]
    for k in range(len(parts), -1, -1):
        conftest = "/".join([*parts[:k], "conftest.py"])
        if conftest in base_files and (other := _parse(read(conftest))) is not None:
            places.append((conftest, [other.body]))

    seeds: list[tuple[str, ast.AST]] = []
    wanted: list[str] = []
    marks = [s for scope in scopes for s in scope if "pytestmark" in _binds(s)]
    for node in [*decorators, *(d for f in func for d in f.decorator_list), *marks]:
        text = ast.unparse(node)
        if "parametrize" in text:
            seeds.append((path, node))
        if "usefixtures" in text:
            wanted += [
                c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)
            ]
    for f in func:
        wanted += [a.arg for a in (*f.args.posonlyargs, *f.args.args, *f.args.kwonlyargs)]
    fixtures: dict[str, list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, ast.expr]]] = {}
    for where, place_scopes in places:
        for scope in place_scopes:
            for stmt in scope:
                if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if stmt.name == "pytest_generate_tests":
                    seeds.append((where, stmt))
                for d in stmt.decorator_list:
                    if "fixture" not in ast.unparse(d):
                        continue
                    kw = {k.arg: k.value for k in d.keywords} if isinstance(d, ast.Call) else {}
                    named = kw.get("name")
                    called = named.value if isinstance(named, ast.Constant) else stmt.name
                    fixtures.setdefault(called, []).append((where, stmt, d))
                    if "autouse" in kw:
                        wanted.append(called)
    asked: set[str] = set()
    while wanted:
        fixture = wanted.pop()
        if fixture in asked:
            continue
        asked.add(fixture)
        for where, stmt, d in fixtures.get(fixture, []):
            if isinstance(d, ast.Call) and any(k.arg == "params" for k in d.keywords):
                seeds.append((where, d))
            wanted += [a.arg for a in (*stmt.args.posonlyargs, *stmt.args.args, *stmt.args.kwonlyargs)]

    bindings: dict[str, dict[str, list[ast.stmt]]] = {}
    for where, place_scopes in places:
        for scope in place_scopes:
            for stmt in scope:
                for bound in _binds(stmt):
                    bindings.setdefault(where, {}).setdefault(bound, []).append(stmt)
    spans: list[tuple[str, int, int]] = []
    files: set[str] = set()
    seen: set[tuple[str, str]] = set()
    todo = seeds
    while todo:
        where, node = todo.pop()
        here = where.rsplit("/", 1)[0] + "/" if "/" in where else ""
        spans.append((where, node.lineno, node.end_lineno or node.lineno))
        for sub in ast.walk(node):
            if isinstance(sub, (ast.Import, ast.ImportFrom)):
                files |= _module_files(sub, here) & base_files
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                files |= {
                    f for f in base_files if f in (sub.value, here + sub.value) or f.endswith("/" + sub.value)
                }
            elif isinstance(sub, ast.Name) and (where, sub.id) not in seen:
                seen.add((where, sub.id))
                todo += [(where, b) for b in bindings.get(where, {}).get(sub.id, [])]
    return spans, files


def _parse(source: str | None) -> ast.Module | None:
    if source is None:
        return None
    try:
        return ast.parse(source)
    except SyntaxError, ValueError:
        return None


def _binds(stmt: ast.stmt) -> list[str]:
    """The names a module or class level statement binds, an `if`, `try`,
    `with` or loop counted with every name bound inside it."""
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [stmt.name]
    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".", 1)[0] for a in stmt.names]
    if isinstance(
        stmt, (ast.If, ast.Try, ast.TryStar, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)
    ):
        targets: list[ast.AST] = []
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            targets.append(stmt.target)
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            targets += [i.optional_vars for i in stmt.items if i.optional_vars is not None]
        inner = [*stmt.body, *getattr(stmt, "orelse", []), *getattr(stmt, "finalbody", [])]
        for h in getattr(stmt, "handlers", []):
            inner += h.body
        return [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)] + [
            b for s in inner for b in _binds(s)
        ]
    targets = (
        stmt.targets
        if isinstance(stmt, ast.Assign)
        else [stmt.target]
        if isinstance(stmt, (ast.AnnAssign, ast.AugAssign))
        else []
    )
    return [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)]


def _module_files(node: ast.Import | ast.ImportFrom, here: str) -> set[str]:
    """The paths an import's modules may live at, relative to the
    repository root: an absolute import from the root or from the importing
    file's directory `here` (pytest's rootdir insertion), a relative one
    from `here`'s ancestor its level names."""
    if isinstance(node, ast.Import):
        mods, prefixes = [a.name for a in node.names], {"", here}
    else:
        base_mod = node.module or ""
        mods = ([base_mod] if base_mod else []) + [f"{base_mod}.{a.name}".lstrip(".") for a in node.names]
        if node.level:
            parts = [p for p in here.split("/") if p]
            kept = parts[: max(len(parts) - node.level + 1, 0)]
            prefixes = {"/".join(kept) + "/" if kept else ""}
        else:
            prefixes = {"", here}
    out: set[str] = set()
    for prefix in prefixes:
        for mod in mods:
            stem = prefix + mod.replace(".", "/")
            out |= {stem + ".py", stem + "/__init__.py"}
    return out


# -- comparing base and head --------------------------------------------------------


def _fails(run: dict[str, Any]) -> bool:
    return bool(run.get("cause")) or run.get("exit") not in (0, NOT_HERE)


def command_for(command: str, base: str, head: str) -> str:
    """The suite command with the change's commits in place of `{base}` and
    `{head}`; `{junit}` stays for the run to fill."""
    return command.replace("{base}", base).replace("{head}", head)


def compare(
    base: dict[str, Any], head: dict[str, Any], deleted: Callable[[str], bool]
) -> dict[str, list[str]]:
    """The test verdict's lists from two `suite.ran` payloads:

    - `failures`: ids failing or erroring at head that did not fail at base,
      and every id that passed at base and is absent or skipped at head,
      unless the diff removes its definition; a head run the commit broke
      (`cause: commit`) is a failure itself, and so is a head whose report
      has no passed, failed or skipped test (`NO_TESTS`: nothing ran, or collection errored) unless base's report
      has none either; with no per-test result on
      either side, a head that fails while the base passes;
    - `deleted_at_head`: ids passing at base, absent at head, whose
      definition the diff removes;
    - `failing_at_base`: ids failing or erroring at base and at head, the
      note `NO_TESTS_BOTH` when neither report has a test that ran, or,
      with no per-test result on either side, the note `BOTH_FAIL` when the
      suite fails at both: a base already red is not the candidate's
      failure; and a head that exits `NOT_HERE` adds its `why`, what could
      not run on this Mac."""
    failures: list[str] = []
    deleted_at_head: list[str] = []
    failing_at_base: list[str] = []
    bt, ht = base.get("tests"), head.get("tests")
    here = [f"not run on this Mac: {head.get('why')}"] if head.get("exit") == NOT_HERE else []
    if head.get("cause") == "commit":
        failures.append(head.get("why") or "the suite could not run at head")
    if bt is None and ht is None:
        both = _fails(head) and _fails(base)
        if _fails(head) and not failures and not both:
            failures.append(f"the suite exited {head.get('exit')} at head and {base.get('exit')} at base")
        noted = [BOTH_FAIL] if both else []
        return {"failures": failures, "deleted_at_head": [], "failing_at_base": noted + here}
    base_reported = bt is not None
    bt = bt or {"passed": [], "failed": [], "errored": [], "skipped": []}
    base_pass = set(bt["passed"])
    base_fail = set(bt["failed"]) | set(bt["errored"])
    if ht is None:
        head_pass: set[str] = set()
        head_fail: set[str] = set()
        if not failures and head.get("exit") not in (0, None):
            failures.append(f"the suite exited {head.get('exit')} at head with no per-test results")
    else:
        if not (ht["passed"] or ht["failed"] or ht["skipped"]):
            if base_reported and not (bt["passed"] or bt["failed"] or bt["skipped"]):
                failing_at_base.append(NO_TESTS_BOTH)
            elif not here:
                failures.append(NO_TESTS)
        head_pass = set(ht["passed"])
        head_fail = set(ht["failed"]) | set(ht["errored"])
    failures += sorted(head_fail - base_fail)
    failing_at_base += sorted(head_fail & base_fail)
    present = head_pass | head_fail | (set(ht["skipped"]) if ht else set())
    for tid in sorted(base_pass - head_pass - head_fail):
        if tid not in present and deleted(tid):
            deleted_at_head.append(tid)
        else:
            failures.append(tid)
    return {
        "failures": failures,
        "deleted_at_head": deleted_at_head,
        "failing_at_base": failing_at_base + here,
    }


# -- one suite run ------------------------------------------------------------------------


def environment_digest(
    mirror: str | Path, sha: str, project: dict[str, Any], bin_dir: Path, task_env: dict[str, str]
) -> str:
    """What a run's result depends on besides the commit's code: the
    lockfiles at the commit, the setup commands, the spec's env, the
    repository's `.env` (`workspace.repo_env` for the task's `task_env`;
    only this hash of it is recorded), and the bytes of each file in the
    work directory's `bin/`."""
    h = hashlib.sha256()
    listing = git.trusted(mirror, "ls-tree", sha, "--", *LOCKFILES)
    h.update(listing.encode())
    h.update(repr(list(project.get("setup") or ())).encode())
    h.update(repr(sorted((project.get("env") or {}).items())).encode())
    found = workspace.repo_env(task_env)
    if found:
        h.update(repr(sorted(found.items())).encode())
    if bin_dir.is_dir():
        for p in sorted(bin_dir.iterdir()):
            h.update(p.name.encode() + b"\0")
            if p.is_symlink():
                h.update(b"link:" + os.readlink(p).encode())
            elif p.is_file():
                h.update(p.read_bytes())
    return h.hexdigest()


def reusable(rows: list[dict], sha: str, command: str, digest: str, role: str) -> dict | None:
    """The latest `suite.ran` with this commit, role, command, and digest and
    no `cause`. The role is in the key, so a head run of one check never
    stands in for another's."""
    for r in reversed(rows):
        p = r["payload"]
        if (
            r["type"] == SUITE
            and p.get("commit") == sha
            and p.get("role") == role
            and p.get("command") == command
            and p.get("digest") == digest
            and not p.get("cause")
        ):
            return r
    return None


class _Stopped(Exception):
    pass


async def _race(argv: list[str], *, cwd: Path, env: dict[str, str], mark: str,
                stop: asyncio.Task, out: Path) -> tuple[int, str, int]:  # fmt: skip
    """Run `argv` in its own process group, its output to `out` (a file the
    kernel opened outside the check directory), raced against the stop and
    waited on by its exit, never by its output. Returns (exit code, output
    tail, peak summed footprint, sampled once a second). Raises `_Stopped`
    after killing the group on a stop."""
    fd = os.open(out, os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=fd,
            stderr=fd,
            start_new_session=True,
        )
        finished = asyncio.create_task(proc.wait())
        peak = 0
        try:
            while True:
                done, _ = await asyncio.wait(
                    {finished, stop}, timeout=1.0, return_when=asyncio.FIRST_COMPLETED
                )
                if finished in done:
                    code = proc.returncode
                    break
                if stop in done:
                    runs._kill_group(proc.pid)
                    await finished
                    raise _Stopped
                pids = await asyncio.to_thread(workspace._group, proc.pid)
                peak = max(peak, sum(workspace.footprint(p) for p in pids))
        finally:
            if not finished.done():
                runs._kill_group(proc.pid)
            await asyncio.to_thread(runs.reap, mark, proc.pid)
        size = os.fstat(fd).st_size
        tail = os.pread(fd, 4000, max(0, size - 4000)).decode(errors="replace")
    finally:
        os.close(fd)
    return code, tail, peak


async def _setup(checkout: Path, harness: dict[str, Any], commands: list[str], mark: str,
                 stop: asyncio.Task, out: Callable[[str], Path]) -> dict[str, Any]:  # fmt: skip
    """The spec's setup once in `checkout`; stops at the first failure. Each
    command's output goes to its own file, `out(f"setup-{n}")`."""
    ran: list[dict[str, Any]] = []
    for command in commands:
        n = len(ran)
        step = f"{mark}-{n}"
        argv, env = workspace.setup_command(harness, step, command)
        path = out(f"setup-{n}")
        code, tail, _ = await _race(argv, cwd=checkout, env=env, mark=step, stop=stop, out=path)
        ran.append({"command": command, "exit": code, "tail": tail[-1500:], "output": path.name})
        if code != 0:
            return {"ok": False, "commands": ran}
    return {"ok": True, "commands": ran}


# A ruff concise line: `path:line:col: RULE message`. The message is dropped.
RUFF_LINE = re.compile(r"^(?P<path>[^\n]+?):(?P<line>\d+):(?P<col>\d+): (?P<rule>[A-Za-z][A-Za-z0-9-]*)")


RUFF_CHECK = re.compile(r"\bruff check\b")


def lint_command(project: dict[str, Any]) -> str | None:
    """The spec's lint command as the kernel runs it: for kind `python-uv`
    each `ruff check` invocation gets `--output-format concise` right after
    it, so its lines can be read as locations and no other command in a
    compound line gets the flag."""
    command = project.get("lint")
    if command and project.get("kind") == "python-uv":
        return RUFF_CHECK.sub(r"\g<0> --output-format concise", command)
    return command


def lint_locations(lines: Iterable[str]) -> list[dict[str, Any]]:
    """Path, line, and rule of each ruff concise line in `lines`; every other
    line, and every message, dropped."""
    out = []
    for raw in lines:
        m = RUFF_LINE.match(raw.rstrip("\r\n"))
        if m:
            out.append({"path": m["path"], "line": int(m["line"]), "rule": m["rule"]})
    return out


async def _lint(project: dict[str, Any], checkout: Path, harness: dict[str, Any], mark: str,
                stop: asyncio.Task, out: Path) -> dict[str, Any] | None:  # fmt: skip
    """The spec's lint in `checkout` under the check's profile and mark:
    None with no lint command; else the command, exit code, and duration,
    and for kind `python-uv` the ruff locations read from the whole output
    file."""
    command = lint_command(project)
    if not command:
        return None
    started = time.monotonic()
    argv = workspace.sandboxed(Path(harness["sandbox_profile"]), mark, "/bin/bash", "-c", command)
    env = {**workspace.turn_environment(harness), runs.TURN_ENV: mark}
    code, _tail, _peak = await _race(argv, cwd=checkout, env=env, mark=mark, stop=stop, out=out)
    record: dict[str, Any] = {
        "command": command,
        "exit": code,
        "duration_s": round(time.monotonic() - started, 1),
    }
    if project.get("kind") == "python-uv":
        record["locations"] = await asyncio.to_thread(_lint_file, out)
    return record


def _lint_file(path: Path) -> list[dict[str, Any]]:
    """The ruff locations in the whole output file, read line by line."""
    with path.open(encoding="utf-8", errors="replace", newline="") as f:
        return lint_locations(f)


async def suite(ctx, lay: workspace.Layout, b: tasks.Brief, sha: str, role: str, stop: asyncio.Task,
                *, digest: str, lint: bool = False, change: tuple[str, str] | None = None) -> dict[str, Any]:  # fmt: skip
    """One run at `sha` of the change `change` (base, head; `sha` alone by
    default): checkout, fresh services, setup,
    the suite, and with `lint` the spec's lint after it in the same
    checkout (`lint` in the payload: None when the spec has none, or when
    setup failed and nothing ran). Returns the `suite.ran` payload. Raises
    `_Stopped` on a stop."""
    project = b.project or {}
    command = command_for(project.get("suite") or "true", *(change or (sha, sha)))
    started = time.monotonic()
    name = f"test-{role}-{sha[:12]}"
    # An earlier run's report at this commit is never read as this run's.
    await asyncio.to_thread(workspace.rmtree, lay.checks / junit_kept(name))
    async with workspace.fresh(lay.checks / name) as check_dir:
        checkout = check_dir / "repo"

        def out(step: str) -> Path:
            return lay.checks / f"{check_dir.name}.{step}.out"

        mark = f"test-{ctx.task_id}-{role}"
        payload: dict[str, Any] = {
            "commit": sha,
            "role": role,
            "command": command,
            "digest": digest,
            "exit": None,
            "tests": None,
            "junit": None,
            "duration_s": 0.0,
            "tail": "",
            "peak_footprint": 0,
            "setup": None,
            "cause": None,
            "why": None,
        }
        if lint:
            payload["lint"] = None

        def done(**kw) -> dict[str, Any]:
            payload.update(kw, duration_s=round(time.monotonic() - started, 1))
            return payload

        try:
            await asyncio.to_thread(worktree, b.mirror, sha, checkout)
        except git.GitError as exc:
            # The mirror holds the commit, so a checkout that fails is the kernel's.
            return done(cause="kernel", why=f"no checkout of {sha[:12]} from the mirror: {exc}")
        services = workspace.check_services(lay, check_dir, project, ctx.task_id)
        try:
            # A failed start has already cleaned up inside `check_services`.
            env = await asyncio.to_thread(services.__enter__)
        except Exception as exc:  # noqa: BLE001  a service step failing is the kernel's, never the commit's
            return done(cause="kernel", why=f"the check's services did not start: {exc}")
        try:
            names = list(project.get("services") or ())
            ports = [int((project.get("ports") or {})[n]) for n in names]
            harness = workspace.check_harness(
                lay, check_dir, ports, env, services=True, project=project.get("name")
            )
            commands = list(project.get("setup") or ())
            setup = await _setup(checkout, harness, commands, f"{mark}-setup", stop, out)
            payload["setup"] = setup
            if not setup["ok"]:
                last = setup["commands"][-1]
                return done(
                    exit=last["exit"], tail=last["tail"], cause="commit",
                    why=f"setup failed at {role}: {last['command']} exited {last['exit']}",
                )  # fmt: skip
            junit = check_dir / JUNIT
            argv = workspace.sandboxed(Path(harness["sandbox_profile"]), mark, "/bin/bash", "-c",
                                       command.replace("{junit}", str(junit)))  # fmt: skip
            run_env = {**workspace.turn_environment(harness), runs.TURN_ENV: mark}
            code, tail, peak = await _race(
                argv, cwd=checkout, env=run_env, mark=mark, stop=stop, out=out("suite")
            )
            if lint:
                lint_out = lay.checks / f"{check_dir.name}.lint.out"
                payload["lint"] = await _lint(project, checkout, harness, f"{mark}-lint", stop, lint_out)
        finally:
            await asyncio.to_thread(services.__exit__, None, None, None)
        await asyncio.to_thread(keep_junit, check_dir)
        tests, why = await asyncio.to_thread(read_junit, lay.checks, check_dir.name)
        cause = None
        reason = None
        if code == NOT_HERE:
            reason = next((line for line in reversed(tail.splitlines()) if line.strip()), "no reason given")
        elif tests is None and code not in (0, 1):
            cause, reason = "commit", f"no JUnit report ({why}) and the suite exited {code} at {role}"
        return done(
            exit=code, tests=tests, junit=why, tail=tail, peak_footprint=peak, cause=cause, why=reason
        )


# -- base and head runs -------------------------------------------------------------------


def test_base(b: tasks.Brief, rebase_tip: str | None, head: str) -> str:
    """The commit the head's suite run is compared with: the task's fork
    point, or, when the head has since merged its branch past it, the
    newest commit of the branch (fetched now) the head holds. A head that
    merged main after a rename is compared with main after the rename, so
    the base runs under the setup the spec gives now. A head the branch
    already holds is compared with its fork point, never with itself."""
    fork = git.fork_point(b.mirror, b.base_sha, rebase_tip, head)
    tip = workspace.fetch_tip(workspace.Spec.load(b.project["name"]), b.mirror)
    merged = git.trusted(b.mirror, "merge-base", tip, head)
    return merged if merged != head and git.ancestry(b.mirror, fork, merged)[0] else fork


async def base_and_head(ctx, lay: workspace.Layout, b: tasks.Brief, stop: asyncio.Task, base: str, head: str,
                        head_role: str, *, lint: bool = False) -> dict[str, Any]:  # fmt: skip
    """The base run at `base` and the head run at `head` under `head_role`, each a
    usable `suite.ran` reused or run and appended. Returns {"ran": {"base":
    row, "head": row}} or a runner result (`stopped`, `lock lost`, or
    `failed` on a `kernel` cause). Raises `_Stopped` on a stop."""
    bin_dir = lay.root.parent / "bin"
    command = (b.project or {}).get("suite") or "true"
    ran: dict[str, dict[str, Any]] = {}
    for key, role, sha in (("base", "base", base), ("head", head_role, head)):
        digest = await asyncio.to_thread(
            environment_digest, b.mirror, sha, b.project or {}, bin_dir, b.harness.get("env", {})
        )
        async with await db.connect(ctx.dsn) as conn:
            rows = await ledger.read(conn, ctx.task_id)
            if await tasks.is_stopped(conn, ctx.task_id):
                return {"status": "stopped"}
        kept = reusable(rows, sha, command_for(command, base, head), digest, role)
        if kept is not None:
            ran[key] = kept
            continue
        if not await ctx.alive():
            return {"status": "lock lost"}
        payload = await suite(ctx, lay, b, sha, role, stop, digest=digest, lint=lint and key == "head",
                              change=(base, head))  # fmt: skip
        if payload["cause"] == "kernel":
            return {"status": "failed", "turn": {"result": payload["why"]}}
        if not await ctx.alive():
            return {"status": "lock lost"}
        async with await db.connect(ctx.dsn) as conn, conn.transaction():
            await ledger.lock(conn, f"task:{ctx.task_id}")
            if await tasks.is_stopped(conn, ctx.task_id):
                return {"status": "stopped"}
            event_id, why = await ledger.try_append(conn, ctx.task_id, SUITE, payload)
        if event_id is None:
            return {"status": "failed", "turn": {"result": f"the {SUITE} row: {ledger.UNSTORABLE}: {why}"}}
        ran[key] = {"id": event_id, "payload": payload}
    return {"ran": ran}


@contextlib.asynccontextmanager
async def stop_heard(ctx):
    """A task that finishes when a stop for this task is heard, with its
    listening connection, for one run's lifetime."""
    listener = await db.connect(ctx.dsn)
    stop = None
    try:
        await listener.execute(f"LISTEN {tasks.STOP_CHANNEL}")
        stop = asyncio.create_task(runs._heard(listener, ctx.task_id, asyncio.Event(), ctx.dsn))
        yield stop
    finally:
        if stop is not None:
            stop.cancel()
        await listener.close()


# -- the runner ---------------------------------------------------------------------------


def test_runner(port):
    """The runner for `Check.TEST`. The check holds a turn slot
    (`core/slot.py`) throughout, so a suite counts against `max_turns`."""

    async def run(ctx) -> dict[str, Any]:
        async with slot.held(ctx.task_id, ctx.dsn):
            return await _run(ctx)

    async def _run(ctx) -> dict[str, Any]:
        async with await db.connect(ctx.dsn) as conn:
            rows = await ledger.read(conn, ctx.task_id)
            f = machine.fold(rows)
            if f.state is State.STOPPED:
                return {"status": "stopped", "state": await tasks.status(conn, ctx.task_id)}
            if f.state is not State.CHECKS or Check.TEST in f.checks:
                return {"status": "moved"}
            b = await tasks.brief(conn, ctx.task_id)
            state = await tasks.status(conn, ctx.task_id)

        def failed(why: str) -> dict[str, Any]:
            return {"status": "failed", "state": state, "turn": {"result": why}}

        if not b.mirror:
            return failed("the test runner runs only in a workspace the kernel provisioned")
        try:
            b = dataclasses.replace(b, project=workspace.commands_now(b.project))
        except workspace.Refused as exc:
            return failed(f"the project spec: {exc}")
        candidate = f.candidate
        try:
            breadth_id = await judgement_sites.breadth(port, ctx.dsn, ctx.task_id)
        except tasks.TaskStopped:
            return {"status": "stopped"}
        except judgement_sites.Unusable as exc:
            return failed(f"breadth: {exc}")
        async with await db.connect(ctx.dsn) as conn:
            rows = await ledger.read(conn, ctx.task_id)
        try:
            judgement_sites.breadth_outcome(rows, breadth_id, candidate)
        except judgement_sites.Unanswered as exc:
            return failed(str(exc))
        except judgement_sites.Unusable as exc:
            return failed(f"breadth: {exc}")

        lay = workspace.Layout(Path(b.mirror).parent)
        command = (b.project or {}).get("suite") or "true"
        try:
            base_sha = await asyncio.to_thread(test_base, b, f.rebase_tip, candidate.sha)
        except (git.GitError, workspace.Refused) as exc:
            return failed(f"the fork point: {exc}")
        try:
            async with stop_heard(ctx) as stop:
                got = await base_and_head(ctx, lay, b, stop, base_sha, candidate.sha, "head")
        except _Stopped:
            return {"status": "stopped"}
        if "ran" not in got:
            return {**got, "state": state} if got["status"] == "failed" else got
        ran = got["ran"]

        base, head = ran["base"], ran["head"]
        try:
            deleted = await asyncio.to_thread(removed_definitions, b.mirror, base_sha, candidate.sha)
        except git.GitError as exc:
            return failed(f"the diff: {exc}")
        lists = compare(base["payload"], head["payload"], deleted)
        if not await ctx.alive():
            return {"status": "lock lost"}
        try:
            async with await db.connect(ctx.dsn) as conn:
                await verdicts.record_check(
                    conn,
                    ctx.task_id,
                    Check.TEST,
                    None,
                    breadth=breadth_id,
                    command=command,
                    failures=lists["failures"],
                    deleted_at_head=lists["deleted_at_head"],
                    failing_at_base=lists["failing_at_base"],
                    suites=[base["id"], head["id"]],
                    leg="kernel",
                )
        except verdicts.VerdictRefused as exc:
            async with await db.connect(ctx.dsn) as conn:
                if await tasks.is_stopped(conn, ctx.task_id):
                    return {"status": "stopped"}
            return failed(f"verdict refused: {exc}")
        return {"status": "moved"}

    return run
