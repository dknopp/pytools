"""Fast checks (ruff, pylint, module length) and the slower test run.

Each check returns a list of problem lines; an empty list means it passed.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from project import Settings

SKIPPED_DIRS = {".venv", "venv", "env", "build", "dist", "__pycache__", "node_modules"}
OUTPUT_LIMIT = 40
PYTEST_NO_TESTS_COLLECTED = 5
RUFF_UNFORMATTED = re.compile(r"^(.+?):\d+:\d+: unformatted")
TOO_MANY_LINES_PRAGMA = "pylint: disable=too-many-lines"
PYLINT_USAGE_ERROR = 32
PYLINT_MESSAGE = re.compile(r"^\S.*:\d+:")
RUFF_SUMMARY = re.compile(r"^(Found \d+ error|\[\*\]|No fixes)|fix(es)? (is |are )?available")


def python_files(root: Path) -> list[Path]:
    """All .py files of the project, without virtualenvs, build output and hidden folders."""
    files = []
    for path in sorted(root.rglob("*.py")):
        parts = path.relative_to(root).parts[:-1]
        if any(part in SKIPPED_DIRS or part.startswith(".") for part in parts):
            continue
        files.append(path)
    return files


def find_ruff(root: Path) -> list[str] | None:
    """The command that runs ruff: the project's venv first, then PATH, then uvx."""
    for candidate in (root / ".venv" / "Scripts" / "ruff.exe", root / ".venv" / "bin" / "ruff"):
        if candidate.is_file():
            return [str(candidate)]
    if ruff := shutil.which("ruff"):
        return [ruff]
    if uvx := shutil.which("uvx"):
        return [uvx, "ruff"]
    return None


def find_pylint(root: Path) -> list[str] | None:
    """The project's pylint: its venv first, then PATH. None when it is not installed."""
    for candidate in (root / ".venv" / "Scripts" / "pylint.exe", root / ".venv" / "bin" / "pylint"):
        if candidate.is_file():
            return [str(candidate)]
    if pylint := shutil.which("pylint"):
        return [pylint]
    return None


def pylint_problems(root: Path, targets: list[str], settings: Settings) -> list[str]:
    """Run pylint with the project's [tool.pylint] config; skipped when the project has none.

    too-many-lines is left to module_length_problems, which also covers projects without pylint.
    """
    if not settings.pylint_configured:
        return []
    pylint = find_pylint(root)
    if pylint is None:
        return ["pylint not found: run `uv sync` in the project"]
    command = [*pylint, "--disable=too-many-lines", "--output-format=parseable", "--score=n", *targets]
    result = run(command, root)
    if result.returncode & PYLINT_USAGE_ERROR:
        return ["pylint could not run:", *output_lines(result)[:5]]
    return [line for line in output_lines(result) if PYLINT_MESSAGE.match(line)]


def project_env() -> dict[str, str]:
    """Environment for project tools: without the VIRTUAL_ENV of the uv script running pytools."""
    env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    return {**env, "NO_COLOR": "1"}


def run(command: list[str], root: Path) -> subprocess.CompletedProcess[str]:
    """Run a tool in the project folder and capture its output."""
    return subprocess.run(
        command,
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=project_env(),
    )


def output_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Non-empty lines of a finished command's stdout and stderr."""
    return [line for line in (result.stdout + result.stderr).splitlines() if line.strip()]


def ruff_problems(root: Path, targets: list[str]) -> list[str]:
    """ruff lint and format problems in `targets`."""
    ruff = find_ruff(root)
    if ruff is None:
        return ["ruff not found: run `uv sync` in the project, or install uv"]
    problems = []
    lint = run([*ruff, "check", "--output-format", "concise", "--force-exclude", *targets], root)
    if lint.returncode != 0:
        problems += [line for line in output_lines(lint) if not RUFF_SUMMARY.search(line)]
    problems += [f"{path}: would be reformatted by ruff format" for path in unformatted_files(ruff, root, targets)]
    return problems


def unformatted_files(ruff: list[str], root: Path, targets: list[str]) -> list[str]:
    """Files `ruff format` would change."""
    result = run([*ruff, "format", "--check", "--output-format", "concise", "--force-exclude", *targets], root)
    if result.returncode == 0:
        return []
    return [match.group(1) for line in output_lines(result) if (match := RUFF_UNFORMATTED.match(line))]


def module_length_problems(root: Path, files: list[Path], max_lines: int) -> list[str]:
    """Modules over the line limit, except those with a `# pylint: disable=too-many-lines` comment."""
    problems = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        count = len(text.splitlines())
        if count > max_lines and TOO_MANY_LINES_PRAGMA not in text:
            problems.append(f"{path.relative_to(root).as_posix()}: too many lines in module ({count}/{max_lines})")
    return problems


def fast_check(root: Path, settings: Settings, files: list[Path] | None = None) -> list[str]:
    """ruff lint, ruff format, pylint and module length, on `files` or the whole project."""
    files = python_files(root) if files is None else [path for path in files if path.is_file()]
    if not files:
        return []
    targets = [path.relative_to(root).as_posix() for path in files]
    problems = (
        ruff_problems(root, targets)
        + pylint_problems(root, targets, settings)
        + module_length_problems(root, files, settings.max_module_lines)
    )
    return limit(problems)


def has_tests(root: Path) -> bool:
    """True when the project has a test_*.py or *_test.py file."""
    return any(path.name.startswith("test_") or path.name.endswith("_test.py") for path in python_files(root))


def test_problems(root: Path) -> list[str]:
    """Run pytest through uv. Returns its failure output, or nothing when it passes."""
    if not has_tests(root):
        return []
    uv_path = shutil.which("uv")
    if uv_path is None:
        return ["uv not found: cannot run the tests"]
    result = run([uv_path, "run", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"], root)
    if result.returncode in (0, PYTEST_NO_TESTS_COLLECTED):
        return []
    return limit(["pytest failed:", *output_lines(result)[-OUTPUT_LIMIT:]])


def limit(problems: list[str]) -> list[str]:
    """At most OUTPUT_LIMIT problems, with a count of the rest."""
    if len(problems) <= OUTPUT_LIMIT:
        return problems
    return [*problems[:OUTPUT_LIMIT], f"... and {len(problems) - OUTPUT_LIMIT} more"]
