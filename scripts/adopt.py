"""`main.py adopt`: bring an existing Python project up to the create-project template's standard.

Modes:

- report:   change nothing; show the config changes and what the new rules would flag.
- baseline: merge the config, format the code, and mark every existing violation as accepted
            (`# noqa` for ruff, `# pylint: disable=` for pylint), so only new code must follow the rules.
- fix:      merge the config, format the code and apply ruff's safe fixes; report what is left to fix.

baseline and fix then run `uv sync`, install the pre-commit hook, and record the result as the
starting point for pytools' deep-review trigger.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from adopt_config import (
    PRE_COMMIT_CONFIG,
    ConfigChanges,
    hook_snippet,
    merge_pyproject,
    missing_pre_commit_hooks,
    template_pre_commit_text,
)
from checks import (
    TOO_MANY_LINES_PRAGMA,
    find_pylint,
    find_ruff,
    module_length_problems,
    python_files,
    run,
    test_problems,
    unformatted_files,
)
from create_project import ProjectError, inside_git_repo, run_step
from project import load_settings, read_pyproject
from review_state import git, mark_reviewed

MODES = ("report", "baseline", "fix")
TOP_LIMIT = 10


@dataclass
class Violations:
    """What the rules flag in the project."""

    ruff: Counter[str] = field(default_factory=Counter)  # rule code -> count
    ruff_fixable: int = 0
    pylint: Counter[str] = field(default_factory=Counter)  # symbol -> count
    per_file: Counter[str] = field(default_factory=Counter)
    unformatted: list[str] = field(default_factory=list)
    too_long: list[str] = field(default_factory=list)
    pylint_messages: list[dict] = field(default_factory=list)

    @property
    def total(self) -> int:
        """Number of violations across all checks."""
        return sum(self.ruff.values()) + sum(self.pylint.values()) + len(self.unformatted) + len(self.too_long)


def tool(root: Path, finder, name: str) -> list[str]:
    """Command for a project tool: the finder's result, else `uvx <name>`."""
    command = finder(root)
    if command is not None:
        return command
    if uvx := shutil.which("uvx"):
        return [uvx, name]
    raise ProjectError(f"{name} not found: install uv")


def collect_violations(root: Path) -> Violations:
    """Run every check with the project's current config and count what it flags."""
    found = Violations()
    files = python_files(root)
    if not files:
        return found
    ruff = tool(root, find_ruff, "ruff")
    lint = run([*ruff, "check", "--output-format", "json", "--force-exclude", "."], root)
    for message in json.loads(lint.stdout or "[]"):
        found.ruff[message["code"] or "syntax-error"] += 1
        found.per_file[Path(message["filename"]).relative_to(root).as_posix()] += 1
        if message.get("fix") and message["fix"].get("applicability") == "safe":
            found.ruff_fixable += 1
    found.unformatted = unformatted_files(ruff, root, ["."])
    settings = load_settings(root)
    found.too_long = module_length_problems(root, files, settings.max_module_lines)
    if settings.pylint_configured:
        pylint = tool(root, find_pylint, "pylint")
        targets = [path.relative_to(root).as_posix() for path in files]
        result = run([*pylint, "--disable=too-many-lines", "--output-format=json", "--score=n", *targets], root)
        found.pylint_messages = json.loads(result.stdout or "[]")
        for message in found.pylint_messages:
            found.pylint[message["symbol"]] += 1
            found.per_file[Path(message["path"]).as_posix()] += 1
    return found


def describe(found: Violations) -> list[str]:
    """Report lines summarising the violations, most frequent first."""
    lines = [f"violations: {found.total}"]
    if found.ruff:
        lines.append(f"  ruff: {sum(found.ruff.values())} ({found.ruff_fixable} safely auto-fixable)")
        lines += [f"    {code}: {count}" for code, count in found.ruff.most_common(TOP_LIMIT)]
    if found.pylint:
        lines.append(f"  pylint: {sum(found.pylint.values())}")
        lines += [f"    {symbol}: {count}" for symbol, count in found.pylint.most_common(TOP_LIMIT)]
    if found.unformatted:
        lines.append(f"  files ruff format would change: {len(found.unformatted)}")
    if found.too_long:
        lines.append(f"  modules over the line limit: {len(found.too_long)}")
        lines += [f"    {problem}" for problem in found.too_long[:TOP_LIMIT]]
    if found.per_file:
        lines.append("  files with the most violations:")
        lines += [f"    {path}: {count}" for path, count in found.per_file.most_common(TOP_LIMIT)]
    return lines


def write_files(files: dict[Path, str]) -> None:
    """Write each file's new text with LF line endings."""
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")


@contextmanager
def previewed(files: dict[Path, str]):
    """Write the merged config for the length of the block, then put the originals back."""
    originals = {path: path.read_bytes() for path in files}
    try:
        write_files(files)
        yield
    finally:
        for path, content in originals.items():
            path.write_bytes(content)


def baseline_pylint(root: Path, messages: list[dict]) -> list[str]:
    """Add `# pylint: disable=...` to each line pylint flags. Returns lines it could not mark."""
    by_file: dict[str, dict[int, set[str]]] = {}
    for message in messages:
        by_file.setdefault(message["path"], {}).setdefault(message["line"], set()).add(message["symbol"])
    skipped = []
    for relative, flagged in by_file.items():
        path = root / relative
        lines = path.read_text(encoding="utf-8").split("\n")
        for number, symbols in flagged.items():
            line = lines[number - 1]
            if line.rstrip().endswith("\\"):
                skipped.append(f"{relative}:{number} (line continues with a backslash)")
                continue
            lines[number - 1] = f"{line.rstrip()}  # pylint: disable={','.join(sorted(symbols))}"
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return skipped


def baseline_too_long(root: Path, problems: list[str]) -> None:
    """Put `# pylint: disable=too-many-lines` at the top of each over-long module."""
    for problem in problems:
        path = root / problem.split(":", 1)[0]
        lines = path.read_text(encoding="utf-8").split("\n")
        position = 0
        while position < len(lines) and lines[position].startswith(("#!", "# -*-", "# coding")):
            position += 1
        lines.insert(position, f"# {TOO_MANY_LINES_PRAGMA}")
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def working_tree_dirty(root: Path) -> bool:
    """True when tracked files have uncommitted changes."""
    status = git(root, "status", "--porcelain", "--untracked-files=no")
    return bool(status)


def setup_tools(root: Path, has_project_table: bool) -> list[str]:
    """uv sync, pre-commit config and hook. Returns report lines."""
    lines = []
    if has_project_table and shutil.which("uv"):
        error = run_step(["uv", "sync"], root)
        lines.append(f"uv sync: {'failed: ' + error if error else 'done'}")
    missing = missing_pre_commit_hooks(root)
    if missing is None:
        (root / PRE_COMMIT_CONFIG).write_text(template_pre_commit_text(), encoding="utf-8", newline="\n")
        lines.append(f"pre-commit: added {PRE_COMMIT_CONFIG}")
    elif missing:
        lines.append(f"pre-commit: {PRE_COMMIT_CONFIG} exists but lacks these hooks: {', '.join(missing)}")
        lines.append("ADD TO .pre-commit-config.yaml UNDER repos:")
        lines.append(hook_snippet(missing))
    toplevel = git(root, "rev-parse", "--show-toplevel")
    if toplevel is None:
        lines.append("pre-commit: not installed, because the project is not a git repository")
    elif Path(toplevel).resolve() != root.resolve():
        lines.append("pre-commit: not installed, because the project is not the git repository root")
    elif has_project_table:
        error = run_step(["uv", "run", "pre-commit", "install"], root)
        lines.append(f"pre-commit install: {'failed: ' + error if error else 'done'}")
    return lines


def adopt(root: Path, mode: str, allow_dirty: bool) -> list[str]:
    """Run adopt in `mode` and return its report. Raises ProjectError when it cannot run."""
    changes: ConfigChanges = merge_pyproject(root)
    report = [f"pytools adopt ({mode}): {root}"]
    report += ["config added:", *[f"  {item}" for item in changes.added]] if changes.added else ["config: no changes"]
    if changes.kept:
        report += ["config kept (project's value differs from the template):", *[f"  {item}" for item in changes.kept]]
    report += [f"warning: {warning}" for warning in changes.warnings]

    if mode == "report":
        with previewed(changes.files):
            report += ["with the merged config:", *describe(collect_violations(root))]
        return report

    if inside_git_repo(root) and working_tree_dirty(root) and not allow_dirty:
        raise ProjectError(
            "the working tree has uncommitted changes. Commit or stash them first, so adopt's changes "
            "can be reviewed on their own, or pass --allow-dirty"
        )

    write_files(changes.files)
    report += setup_tools(root, has_project_table="project" in read_pyproject(root))
    ruff = tool(root, find_ruff, "ruff")
    before = collect_violations(root)
    report += ["before:", *describe(before)]
    run([*ruff, "format", "--force-exclude", "."], root)
    if mode == "fix":
        run([*ruff, "check", "--fix", "--force-exclude", "."], root)
        run([*ruff, "format", "--force-exclude", "."], root)
    else:
        run([*ruff, "check", "--add-noqa", "--force-exclude", "."], root)
        skipped = baseline_pylint(root, collect_violations(root).pylint_messages)
        baseline_too_long(root, collect_violations(root).too_long)
        run([*ruff, "format", "--force-exclude", "."], root)
        report += [f"could not mark: {item}" for item in skipped]
    after = collect_violations(root)
    report += ["after:", *describe(after)]
    report += test_problems(root) or ["pytest: passed (or no tests)"]
    if mark_reviewed(root) is not None:
        report.append("recorded this state as the starting point for pytools' deep-review trigger")
    return report
