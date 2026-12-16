"""Tests for project detection and [tool.pytools] settings."""

from pathlib import Path

from project import (
    DEFAULT_PLAN_GATE,
    DEFAULT_REVIEW_THRESHOLD_LINES,
    PYLINT_DEFAULT_MAX_MODULE_LINES,
    find_project_root,
    load_settings,
    plan_is_checked,
    plan_skipped,
)


def add_config(root: Path, text: str) -> None:
    with (root / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write(text)


def test_finds_the_project_above_a_file(python_project: Path) -> None:
    nested = python_project / "package" / "module.py"
    assert find_project_root(nested) == python_project


def test_settings_default_when_unset(python_project: Path) -> None:
    settings = load_settings(python_project)
    assert settings.plan_gate == DEFAULT_PLAN_GATE
    assert settings.review_threshold_lines == DEFAULT_REVIEW_THRESHOLD_LINES
    assert settings.max_module_lines == PYLINT_DEFAULT_MAX_MODULE_LINES
    assert not settings.pylint_configured


def test_settings_are_read_from_pyproject(python_project: Path) -> None:
    add_config(
        python_project,
        '\n[tool.pytools]\nplan-gate = "BLOCK"\nreview-threshold-files = 2\n'
        "\n[tool.pylint.format]\nmax-module-lines = 600\n",
    )
    settings = load_settings(python_project)
    assert settings.plan_gate == "block"
    assert settings.review_threshold_files == 2
    assert settings.max_module_lines == 600
    assert settings.pylint_configured


def test_unknown_plan_gate_falls_back_to_the_default(python_project: Path) -> None:
    add_config(python_project, '\n[tool.pytools]\nplan-gate = "sometimes"\n')
    assert load_settings(python_project).plan_gate == DEFAULT_PLAN_GATE


def test_plan_needs_its_reference_check_section(python_project: Path) -> None:
    plan = python_project / ".pytools" / "plan.md"
    assert not plan_is_checked(python_project)
    plan.parent.mkdir()
    plan.write_text("# Plan\n## Goal\nShip it\n", encoding="utf-8")
    assert not plan_is_checked(python_project)
    plan.write_text("# Plan\n## Goal\nShip it\n## Reference check\n- done\n", encoding="utf-8")
    assert plan_is_checked(python_project)


def test_skip_plan_file_turns_the_gate_off(python_project: Path) -> None:
    assert not plan_skipped(python_project)
    (python_project / ".pytools").mkdir()
    (python_project / ".pytools" / "skip-plan").touch()
    assert plan_skipped(python_project)
