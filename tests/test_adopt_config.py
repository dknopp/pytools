"""Tests for merging the template config into an existing project."""

import tomllib
from pathlib import Path

import tomlkit

from adopt_config import ConfigChanges, hook_snippet, merge_pyproject, merge_table, missing_pre_commit_hooks
from create_project import ProjectSpec, create_project

LEGACY_PYPROJECT = """[project]
name = "legacy"
version = "1.0.0"

# House style
[tool.ruff]
line-length = 100  # narrower than the template

[tool.ruff.lint]
select = ["E", "F"]
"""


def write_pyproject(root: Path, text: str) -> None:
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def merged_pyproject(changes: ConfigChanges, root: Path) -> dict:
    return tomllib.loads(changes.files[root / "pyproject.toml"])


def test_merge_adds_missing_keys_extends_lists_and_keeps_values() -> None:
    target = tomlkit.parse('size = 1\nrules = ["A"]\n')
    source = tomlkit.parse('size = 2\nrules = ["A", "B"]\nextra = true\n')
    changes = ConfigChanges()
    merge_table(target, source, "", changes)
    assert target["size"] == 1
    assert list(target["rules"]) == ["A", "B"]
    assert target["extra"] is True
    assert changes.kept == ["size = 1 (template: 2)"]


def test_project_values_and_comments_are_kept(python_project: Path) -> None:
    write_pyproject(python_project, LEGACY_PYPROJECT)
    changes = merge_pyproject(python_project)
    text = changes.files[python_project / "pyproject.toml"]
    assert "# narrower than the template" in text
    assert "# House style" in text
    config = merged_pyproject(changes, python_project)
    assert config["tool"]["ruff"]["line-length"] == 100
    assert config["tool"]["ruff"]["lint"]["select"][:2] == ["E", "F"]
    assert "T20" in config["tool"]["ruff"]["lint"]["select"]
    assert "ruff" in config["dependency-groups"]["dev"]
    assert not (python_project / "pyproject.toml").read_text(encoding="utf-8").count("T20")


def test_existing_pylint_checks_are_not_switched_off(python_project: Path) -> None:
    write_pyproject(python_project, '[project]\nname = "legacy"\n\n[tool.pylint.main]\ndisable = ["C0114"]\n')
    changes = merge_pyproject(python_project)
    assert merged_pyproject(changes, python_project)["tool"]["pylint"]["main"]["disable"] == ["C0114"]
    assert any("checks stay on" in warning for warning in changes.warnings)


def test_ruff_settings_go_into_ruff_toml(python_project: Path) -> None:
    (python_project / "ruff.toml").write_text('line-length = 110\n[lint]\nselect = ["E"]\n', encoding="utf-8")
    changes = merge_pyproject(python_project)
    ruff = tomllib.loads(changes.files[python_project / "ruff.toml"])
    assert ruff["line-length"] == 110
    assert "T20" in ruff["lint"]["select"]
    assert "ruff" not in merged_pyproject(changes, python_project)["tool"]


def test_pylintrc_is_left_alone_with_a_warning(python_project: Path) -> None:
    (python_project / ".pylintrc").write_text("[MAIN]\n", encoding="utf-8")
    changes = merge_pyproject(python_project)
    assert "pylint" not in merged_pyproject(changes, python_project)["tool"]
    assert any(".pylintrc" in warning for warning in changes.warnings)


def test_no_project_table_skips_the_dev_tools(python_project: Path) -> None:
    write_pyproject(python_project, "[tool.black]\nline-length = 100\n")
    changes = merge_pyproject(python_project)
    assert "dependency-groups" not in merged_pyproject(changes, python_project)
    assert any("no [project] table" in warning for warning in changes.warnings)


def test_a_template_project_needs_no_changes(tmp_path: Path) -> None:
    create_project(tmp_path, ProjectSpec.from_inputs("fresh", "3.12", ""))
    changes = merge_pyproject(tmp_path / "fresh")
    assert not changes.changed
    assert not changes.warnings


def test_existing_ruff_hooks_count_as_ours(python_project: Path) -> None:
    assert missing_pre_commit_hooks(python_project) is None
    (python_project / ".pre-commit-config.yaml").write_text(
        "repos:\n  - repo: https://github.com/astral-sh/ruff-pre-commit\n    hooks:\n"
        "      - id: ruff\n      - id: ruff-format\n",
        encoding="utf-8",
    )
    assert missing_pre_commit_hooks(python_project) == ["pylint", "pytest"]


def test_hook_snippet_has_only_the_requested_hooks() -> None:
    snippet = hook_snippet(["pytest"])
    assert snippet.startswith("  - repo: local\n")
    assert "id: pytest" in snippet
    assert "id: pylint" not in snippet
    assert "id: ruff" not in snippet
