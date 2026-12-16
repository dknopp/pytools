"""Shared fixtures: throwaway Python projects, with or without git."""

import shutil
import subprocess
from pathlib import Path

import pytest


def run_git(root: Path, *args: str) -> str:
    """Run git in `root` and return its stdout."""
    result = subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)
    return result.stdout


@pytest.fixture
def python_project(tmp_path: Path) -> Path:
    """A minimal Python project folder with a pyproject.toml."""
    root = tmp_path / "sample"
    root.mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "sample"\nversion = "0.1.0"\n', encoding="utf-8")
    return root


@pytest.fixture
def git_project(python_project: Path) -> Path:
    """The minimal project as a git repository with one commit."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    run_git(python_project, "init", "--quiet")
    run_git(python_project, "config", "user.name", "pytools tests")
    run_git(python_project, "config", "user.email", "tests@example.invalid")
    run_git(python_project, "config", "core.autocrlf", "false")
    run_git(python_project, "add", "--all")
    run_git(python_project, "commit", "--quiet", "--message", "initial")
    return python_project
