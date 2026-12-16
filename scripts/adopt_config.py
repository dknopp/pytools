"""Merging the create-project template's tool config into an existing project.

Merge rules, applied key by key:

- a key the project lacks is added from the template;
- a list both have gets the template's missing items appended (rule lists such as ruff `select`);
- a scalar both have keeps the project's value, and the difference is reported;
- a project that already configures pylint keeps its own `[tool.pylint.main] disable`, so adopting
  never switches its existing pylint checks off.

tomlkit keeps the project's comments and layout.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from create_project import DEFAULT_DESCRIPTION, DEFAULT_PYTHON_VERSION, ProjectError, ProjectSpec, render_files

MANAGED_TOOLS = ("ruff", "pylint", "pytest")
RUFF_CONFIG_FILES = ("ruff.toml", ".ruff.toml")
PYLINT_CONFIG_FILES = ("pylintrc", ".pylintrc")
PRE_COMMIT_CONFIG = ".pre-commit-config.yaml"
PRE_COMMIT_ID = re.compile(r"^\s*-?\s*id:\s*['\"]?([\w.-]+)", re.MULTILINE)
# Our hook id -> ids that already do the same job in common configs
EQUIVALENT_HOOKS = {
    "ruff-format": {"ruff-format"},
    "ruff-check": {"ruff-check", "ruff"},
    "pylint": {"pylint"},
    "pytest": {"pytest"},
}


@dataclass
class ConfigChanges:
    """What a merge did, for the report."""

    added: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    files: dict[Path, str] = field(default_factory=dict)  # path -> new text

    @property
    def changed(self) -> bool:
        """True when the merge changes at least one file."""
        return bool(self.files)


def load_tomlkit():
    """Import tomlkit, with an install hint when it is missing."""
    try:
        import tomlkit  # noqa: PLC0415 - only adopt needs it
    except ImportError as error:
        raise ProjectError("tomlkit is not installed; install uv, or run `pip install tomlkit`") from error
    return tomlkit


def template_document():
    """The template's pyproject.toml, parsed with tomlkit (comments kept)."""
    spec = ProjectSpec(project_name="project", python_version=DEFAULT_PYTHON_VERSION, description=DEFAULT_DESCRIPTION)
    return load_tomlkit().parse(render_files(spec)[Path("pyproject.toml")].decode("utf-8"))


def merge_table(target, source, path: str, changes: ConfigChanges) -> None:
    """Merge `source` into `target` in place, following the module's merge rules."""
    for key, value in source.items():
        dotted = f"{path}.{key}" if path else key
        if key not in target:
            target[key] = value
            changes.added.append(dotted)
        elif isinstance(value, Mapping) and isinstance(target[key], Mapping):
            merge_table(target[key], value, dotted, changes)
        elif isinstance(value, list) and isinstance(target[key], list):
            missing = [item for item in value if item not in target[key]]
            if missing:
                target[key].extend(missing)
                changes.added.append(f"{dotted} += {[str(item) for item in missing]}")
        elif target[key] != value:
            changes.kept.append(f"{dotted} = {target[key]!r} (template: {value!r})")


def has_pytest_config_elsewhere(root: Path) -> str | None:
    """The file pytest reads its settings from instead of pyproject.toml, if any."""
    if (root / "pytest.ini").is_file():
        return "pytest.ini"
    for name, section in (("tox.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]")):
        path = root / name
        if path.is_file() and section in path.read_text(encoding="utf-8", errors="replace"):
            return name
    return None


def merge_pyproject(root: Path) -> ConfigChanges:
    """Work out the merged pyproject.toml (and ruff.toml if the project uses one). Writes nothing."""
    tomlkit = load_tomlkit()
    changes = ConfigChanges()
    pyproject_path = root / "pyproject.toml"
    if not pyproject_path.is_file():
        raise ProjectError(f"{root} has no pyproject.toml; create one (`uv init --bare`) and run adopt again")
    original = pyproject_path.read_text(encoding="utf-8")
    document = tomlkit.parse(original)
    template = template_document()
    template_tools = template["tool"]
    tools = document.setdefault("tool", tomlkit.table(is_super_table=True))

    ruff_file = next((root / name for name in RUFF_CONFIG_FILES if (root / name).is_file()), None)
    if ruff_file is not None:
        # ruff reads ruff.toml instead of pyproject.toml: merge the ruff settings there, without the tool.ruff prefix.
        ruff_original = ruff_file.read_text(encoding="utf-8")
        ruff_document = tomlkit.parse(ruff_original)
        merge_table(ruff_document, template_tools["ruff"], ruff_file.name, changes)
        if tomlkit.dumps(ruff_document) != ruff_original:
            changes.files[ruff_file] = tomlkit.dumps(ruff_document)
    else:
        merge_table(tools, {"ruff": template_tools["ruff"]}, "tool", changes)

    pylint_file = next((name for name in PYLINT_CONFIG_FILES if (root / name).is_file()), None)
    if pylint_file is not None:
        changes.warnings.append(
            f"pylint reads {pylint_file}, not pyproject.toml: copy the [tool.pylint] settings from the template "
            "into it by hand. Until then pytools does not run pylint here."
        )
    else:
        pylint_template = template_tools["pylint"]
        existing_disable = tools.get("pylint", {}).get("main", {}).get("disable", [])
        if "pylint" in tools and "all" not in existing_disable:
            pylint_template = tomlkit.parse(tomlkit.dumps({"pylint": pylint_template}))["pylint"]
            pylint_template["main"].pop("disable", None)
            changes.warnings.append(
                "the project already configures pylint, so its checks stay on: the template's "
                '`disable = ["all"]` was not added, and pylint may report more than in a new project'
            )
        merge_table(tools, {"pylint": pylint_template}, "tool", changes)

    pytest_elsewhere = has_pytest_config_elsewhere(root)
    if pytest_elsewhere is not None:
        changes.warnings.append(
            f"pytest reads its settings from {pytest_elsewhere}: add `pythonpath = . src` there if tests "
            "cannot import the project's code"
        )
    else:
        merge_table(tools, {"pytest": template_tools["pytest"]}, "tool", changes)

    if "project" in document:
        merge_table(document, {"dependency-groups": template["dependency-groups"]}, "", changes)
    else:
        changes.warnings.append(
            "pyproject.toml has no [project] table, so the dev tools were not added and uv cannot manage "
            "this project: install ruff, pylint, pytest and pre-commit your own way"
        )

    merged = tomlkit.dumps(document)
    if merged != original:
        changes.files[pyproject_path] = merged
    return changes


def missing_pre_commit_hooks(root: Path) -> list[str] | None:
    """Our hook ids missing from the project's pre-commit config; None if it has no config."""
    path = root / PRE_COMMIT_CONFIG
    if not path.is_file():
        return None
    present = set(PRE_COMMIT_ID.findall(path.read_text(encoding="utf-8", errors="replace")))
    return [hook for hook, equivalents in EQUIVALENT_HOOKS.items() if not equivalents & present]


def template_pre_commit_text() -> str:
    """Text of the template's .pre-commit-config.yaml."""
    from create_project import TEMPLATE_DIR  # noqa: PLC0415

    return (TEMPLATE_DIR / PRE_COMMIT_CONFIG).read_text(encoding="utf-8")


def hook_snippet(hook_ids: list[str]) -> str:
    """The YAML for our local hooks with these ids, ready to add under `repos:`."""
    blocks = re.split(r"(?m)^(?=      - id: )", template_pre_commit_text().split("    hooks:\n", 1)[1])
    chosen = [block.rstrip() for block in blocks if any(block.startswith(f"      - id: {hook}\n") for hook in hook_ids)]
    return "  - repo: local\n    hooks:\n" + "\n".join(chosen)
