"""Tests for the deterministic project generator."""

import tomllib
from pathlib import Path

import pytest

import create_project
from conftest import run_git
from create_project import ProjectError, ProjectSpec, render_files, setup_project
from create_project import create_project as create

EXPECTED_FILES = {
    Path(".gitignore"),
    Path(".pre-commit-config.yaml"),
    Path(".python-version"),
    Path("pyproject.toml"),
    Path("README.md"),
    Path("tests/test_placeholder.py"),
}


def make_spec(name: str = "demo-app") -> ProjectSpec:
    return ProjectSpec.from_inputs(name, "3.12", "A demo")


def test_name_is_normalised() -> None:
    assert ProjectSpec.from_inputs("My.Cool_App", "3.13", "").project_name == "my-cool-app"


def test_empty_description_gets_the_default() -> None:
    assert ProjectSpec.from_inputs("demo", "3.12", "  ").description == create_project.DEFAULT_DESCRIPTION


@pytest.mark.parametrize("name", ["9lives", "has space", "trailing-", "", "dots..twice"])
def test_invalid_names_are_rejected(name: str) -> None:
    with pytest.raises(ProjectError, match="invalid project name"):
        ProjectSpec.from_inputs(name, "3.12", "")


@pytest.mark.parametrize("version", ["2.7", "3", "3.12.1", "latest"])
def test_invalid_python_versions_are_rejected(version: str) -> None:
    with pytest.raises(ProjectError, match="invalid Python version"):
        ProjectSpec.from_inputs("demo", version, "")


def test_rendering_is_deterministic() -> None:
    assert render_files(make_spec()) == render_files(make_spec())


def test_renders_every_template_file() -> None:
    assert set(render_files(make_spec())) == EXPECTED_FILES


def test_pyproject_uses_the_inputs_and_the_code_rules() -> None:
    pyproject = tomllib.loads(render_files(make_spec())[Path("pyproject.toml")].decode("utf-8"))
    assert pyproject["project"]["name"] == "demo-app"
    assert pyproject["project"]["requires-python"] == ">=3.12"
    assert pyproject["project"]["description"] == "A demo"
    assert {"T20", "D101", "D102", "D103", "N", "PTH"} <= set(pyproject["tool"]["ruff"]["lint"]["select"])
    assert "sys.argv" in pyproject["tool"]["ruff"]["lint"]["flake8-tidy-imports"]["banned-api"]
    assert "build-system" not in pyproject


def test_creates_files_with_lf_line_endings(tmp_path: Path) -> None:
    written = create(tmp_path, make_spec())
    assert {path.relative_to(tmp_path / "demo-app") for path in written} == EXPECTED_FILES
    assert all(b"\r\n" not in path.read_bytes() for path in written)


def test_refuses_an_existing_folder(tmp_path: Path) -> None:
    (tmp_path / "demo-app").mkdir()
    with pytest.raises(ProjectError, match="already exists"):
        create(tmp_path, make_spec())


def test_setup_leaves_an_existing_repository_alone(git_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(create_project.shutil, "which", lambda program: program)
    inner = git_project / "inner"
    inner.mkdir()
    steps = setup_project(inner)
    assert steps[0].startswith("git: already inside a git repository")
    assert "pre-commit: not installed" in steps[1]
    assert not (inner / ".git").exists()
    assert run_git(git_project, "status", "--porcelain") == ""


def test_setup_needs_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(create_project.shutil, "which", lambda program: None)
    with pytest.raises(ProjectError, match="git not found"):
        setup_project(tmp_path)
