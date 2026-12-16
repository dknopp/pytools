"""Tests for the command line."""

from pathlib import Path

import pytest

import main


def test_create_writes_the_project_and_runs_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "setup_project", lambda root: [f"setup ran in {root.name}"])
    assert main.main(["create", "Demo_App", "--python", "3.13"]) == 0
    assert (tmp_path / "demo-app" / "pyproject.toml").is_file()
    assert "setup ran in demo-app" in capsys.readouterr().out


def test_create_reports_invalid_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main.main(["create", "9lives"]) == 1
    assert "invalid project name" in capsys.readouterr().err


def test_quick_check_passes_on_a_clean_project(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (python_project / "service.py").write_text('"""Service."""\n\nLIMIT = 3\n', encoding="utf-8")
    assert main.main(["check", "--quick", str(python_project)]) == 0
    assert "no problems found" in capsys.readouterr().out


def test_check_needs_a_python_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main.main(["check", str(tmp_path)]) == 1
    assert "no Python project" in capsys.readouterr().out


def test_adopt_report_changes_nothing(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    original = (python_project / "pyproject.toml").read_text(encoding="utf-8")
    assert main.main(["adopt", "--report", str(python_project)]) == 0
    assert "pytools adopt (report)" in capsys.readouterr().out
    assert (python_project / "pyproject.toml").read_text(encoding="utf-8") == original
