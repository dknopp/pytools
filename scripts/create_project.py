"""Deterministic Python project generator used by `main.py create`.

Every file under templates/project/ is copied into the new project:

- a `.j2` file is rendered with Jinja2 and written without the `.j2` suffix;
- any other file is copied byte for byte.

The same inputs always produce the same files: nothing depends on the clock,
git config, the network or the installed tool versions. `setup_project` then
runs `git init` and `uv run pre-commit install`, which do use the network.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent / "templates" / "project"
TEMPLATE_SUFFIX = ".j2"

DEFAULT_PYTHON_VERSION = "3.12"
DEFAULT_DESCRIPTION = "Add your description here"

# PEP 508 project name, starting with a letter.
PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*$")
PYTHON_VERSION_PATTERN = re.compile(r"^3\.\d+$")


class ProjectError(Exception):
    """Raised when the project cannot be created; the message is shown to the user."""


@dataclass(frozen=True)
class ProjectSpec:
    """Validated inputs for a new project, as the templates use them."""

    project_name: str
    python_version: str
    description: str

    @classmethod
    def from_inputs(cls, name: str, python_version: str, description: str) -> ProjectSpec:
        """Validate the user's inputs and normalise the project name."""
        if not PROJECT_NAME_PATTERN.match(name):
            raise ProjectError(
                f"invalid project name {name!r}: use letters, digits, '-', '_' or '.', starting with a letter"
            )
        if not PYTHON_VERSION_PATTERN.match(python_version):
            raise ProjectError(f"invalid Python version {python_version!r}: expected something like 3.12")
        return cls(
            project_name=re.sub(r"[-_.]+", "-", name).lower(),
            python_version=python_version,
            description=description.strip() or DEFAULT_DESCRIPTION,
        )


def render_files(spec: ProjectSpec) -> dict[Path, bytes]:
    """Return {relative path: content} for every file of the new project."""
    try:
        import jinja2  # noqa: PLC0415 - only `create` needs it
    except ImportError as error:
        raise ProjectError("jinja2 is not installed; install uv, or run `pip install jinja2`") from error

    environment = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,
    )
    variables = vars(spec)
    files: dict[Path, bytes] = {}
    for source in sorted(path for path in TEMPLATE_DIR.rglob("*") if path.is_file()):
        relative = source.relative_to(TEMPLATE_DIR)
        if source.suffix == TEMPLATE_SUFFIX:
            template = environment.get_template(relative.as_posix())
            files[relative.with_suffix("")] = template.render(variables).encode("utf-8")
        else:
            files[relative] = source.read_bytes()
    return files


def create_project(parent: Path, spec: ProjectSpec) -> list[Path]:
    """Write the project into parent/<project_name>; return the files written."""
    root = parent / spec.project_name
    if root.exists():
        raise ProjectError(f"{root} already exists")
    files = render_files(spec)  # render everything before writing anything
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.replace(b"\r\n", b"\n"))
    return [root / relative for relative in files]


def run_step(command: list[str], root: Path) -> str | None:
    """Run one setup command in `root`; return its error output, or None on success."""
    try:
        result = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env={key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"},
        )
    except OSError as error:
        return str(error)
    if result.returncode == 0:
        return None
    return (result.stderr or result.stdout).strip() or f"exit code {result.returncode}"


def inside_git_repo(root: Path) -> bool:
    """True when `root` is inside a git working tree."""
    return run_step(["git", "rev-parse", "--is-inside-work-tree"], root) is None


def setup_project(root: Path) -> list[str]:
    """Initialise git (unless already in a repository) and install the pre-commit hooks.

    Returns a line per step. Raises ProjectError if a step fails.
    """
    if shutil.which("git") is None:
        raise ProjectError("git not found: install git, then run `git init && uv run pre-commit install`")
    if shutil.which("uv") is None:
        raise ProjectError("uv not found: install uv, then run `uv run pre-commit install`")
    if inside_git_repo(root):
        # pre-commit reads .pre-commit-config.yaml from the repository root, so it can't be installed here.
        return [
            "git: already inside a git repository; left it as it is",
            (
                "pre-commit: not installed, because this project is not the repository root. Move the hooks in "
                ".pre-commit-config.yaml into the root config to use them"
            ),
        ]
    steps = []
    if error := run_step(["git", "init", "--quiet"], root):
        raise ProjectError(f"git init failed: {error}")
    steps.append("git: initialised a new repository")
    # `uv run` creates the virtual environment and installs the dev group first.
    if error := run_step(["uv", "run", "pre-commit", "install"], root):
        raise ProjectError(f"`uv run pre-commit install` failed: {error}")
    steps.append("pre-commit: installed the git hook (ruff format --check, ruff check, pylint, pytest)")
    return steps
