"""Finding a Python project and reading its pytools settings.

Settings live in the project's pyproject.toml:

    [tool.pytools]
    plan-gate = "warn"            # "off", "warn" or "block"
    review-threshold-lines = 200  # changed .py lines that call for a deep review
    review-threshold-files = 5    # or changed .py files
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

PROJECT_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg")
STATE_DIR = ".pytools"
PLAN_FILE = "plan.md"
PLAN_CHECK_HEADING = "## Reference check"
SKIP_PLAN_FILE = "skip-plan"

PLAN_GATE_MODES = ("off", "warn", "block")
DEFAULT_PLAN_GATE = "warn"
DEFAULT_REVIEW_THRESHOLD_LINES = 200
DEFAULT_REVIEW_THRESHOLD_FILES = 5
PYLINT_DEFAULT_MAX_MODULE_LINES = 1000


@dataclass(frozen=True)
class Settings:
    """A project's pytools settings, with defaults for anything unset."""

    plan_gate: str = DEFAULT_PLAN_GATE
    review_threshold_lines: int = DEFAULT_REVIEW_THRESHOLD_LINES
    review_threshold_files: int = DEFAULT_REVIEW_THRESHOLD_FILES
    max_module_lines: int = PYLINT_DEFAULT_MAX_MODULE_LINES
    pylint_configured: bool = False


def find_project_root(start: Path) -> Path | None:
    """Return the nearest folder at or above `start` that looks like a Python project."""
    folder = start if start.is_dir() else start.parent
    for candidate in (folder, *folder.parents):
        if any((candidate / marker).is_file() for marker in PROJECT_MARKERS):
            return candidate
    return None


def read_pyproject(root: Path) -> dict:
    """The project's pyproject.toml as a dict; empty when missing or invalid."""
    path = root / "pyproject.toml"
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def load_settings(root: Path) -> Settings:
    """Read the [tool.pytools] and pylint settings from pyproject.toml."""
    tools = read_pyproject(root).get("tool", {})
    pytools = tools.get("pytools", {})
    plan_gate = str(pytools.get("plan-gate", DEFAULT_PLAN_GATE)).lower()
    return Settings(
        plan_gate=plan_gate if plan_gate in PLAN_GATE_MODES else DEFAULT_PLAN_GATE,
        review_threshold_lines=int(pytools.get("review-threshold-lines", DEFAULT_REVIEW_THRESHOLD_LINES)),
        review_threshold_files=int(pytools.get("review-threshold-files", DEFAULT_REVIEW_THRESHOLD_FILES)),
        max_module_lines=int(
            tools.get("pylint", {}).get("format", {}).get("max-module-lines", PYLINT_DEFAULT_MAX_MODULE_LINES)
        ),
        pylint_configured="pylint" in tools,
    )


def state_dir(root: Path) -> Path:
    """The project's .pytools folder."""
    return root / STATE_DIR


def plan_is_checked(root: Path) -> bool:
    """True when .pytools/plan.md exists and has its reference check section."""
    plan = state_dir(root) / PLAN_FILE
    try:
        text = plan.read_text(encoding="utf-8")
    except OSError:
        return False
    return any(line.strip().startswith(PLAN_CHECK_HEADING) for line in text.splitlines())


def plan_skipped(root: Path) -> bool:
    """True when .pytools/skip-plan turns the plan gate off."""
    return (state_dir(root) / SKIP_PLAN_FILE).exists()
