"""Tests for change tracking since the last deep review."""

from pathlib import Path

from conftest import run_git
from review_state import changes_since_review, mark_reviewed, plan_reminder_due


def test_untracked_python_files_count_as_changes(git_project: Path) -> None:
    (git_project / "service.py").write_text("ONE = 1\nTWO = 2\n", encoding="utf-8")
    (git_project / "notes.txt").write_text("not python\n", encoding="utf-8")
    changes = changes_since_review(git_project)
    assert changes is not None
    assert changes.lines == 2
    assert changes.files == [git_project / "service.py"]


def test_marking_reviewed_resets_the_count(git_project: Path) -> None:
    (git_project / "service.py").write_text("ONE = 1\n", encoding="utf-8")
    assert mark_reviewed(git_project) is not None
    changes = changes_since_review(git_project)
    assert changes is not None
    assert changes.files == []
    (git_project / "service.py").write_text("ONE = 1\nTWO = 2\n", encoding="utf-8")
    assert changes_since_review(git_project).lines == 1


def test_snapshots_leave_the_index_alone(git_project: Path) -> None:
    (git_project / "service.py").write_text("ONE = 1\n", encoding="utf-8")
    run_git(git_project, "add", "service.py")
    before = run_git(git_project, "ls-files", "--stage")
    (git_project / "service.py").write_text("ONE = 1\nTWO = 2\n", encoding="utf-8")
    (git_project / "extra.py").write_text("THREE = 3\n", encoding="utf-8")
    mark_reviewed(git_project)
    changes_since_review(git_project)
    assert run_git(git_project, "ls-files", "--stage") == before
    assert run_git(git_project, "stash", "list") == ""


def test_no_tracking_without_git(python_project: Path) -> None:
    assert changes_since_review(python_project) is None
    assert mark_reviewed(python_project) is None


def test_plan_reminder_is_due_once_per_session(python_project: Path) -> None:
    assert plan_reminder_due(python_project, "session-one")
    assert not plan_reminder_due(python_project, "session-one")
    assert plan_reminder_due(python_project, "session-two")
