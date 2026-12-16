"""Tests for the hook handlers, fed with hook events as Claude Code sends them."""

import json
from pathlib import Path

import pytest

from hook_handlers import BLOCK, is_small_edit, is_test_file, post_edit, pre_edit, session_start, stop


def set_config(root: Path, text: str) -> None:
    with (root / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write(text)


def write_event(root: Path, relative: str, session: str = "session-one") -> dict:
    return {"session_id": session, "tool_name": "Write", "tool_input": {"file_path": str(root / relative)}}


def hook_output(capsys: pytest.CaptureFixture[str]) -> dict:
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"] if out else {}


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("tests/helpers.py", True),
        ("app/test_models.py", True),
        ("app/models_test.py", True),
        ("conftest.py", True),
        ("app/models.py", False),
        ("app/contest.py", False),
    ],
)
def test_test_files_are_recognised(tmp_path: Path, relative: str, expected: bool) -> None:
    assert is_test_file(tmp_path / relative, tmp_path) is expected


def test_small_edits_are_recognised() -> None:
    small = {"tool_name": "Edit", "tool_input": {"old_string": "a", "new_string": "b\nc"}}
    large = {"tool_name": "Edit", "tool_input": {"old_string": "a", "new_string": "b\nc\nd\ne"}}
    assert is_small_edit(small)
    assert not is_small_edit(large)
    assert not is_small_edit({"tool_name": "Write", "tool_input": {"content": "a"}})


def test_session_start_describes_the_workflow(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert session_start({"cwd": str(python_project)}) == 0
    context = hook_output(capsys)["additionalContext"]
    assert "/pytools:plan" in context
    assert "Plan gate: warn" in context


def test_plan_gate_warns_once_per_session(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pre_edit(write_event(python_project, "app/models.py"))
    assert "Run /pytools:plan first" in hook_output(capsys)["additionalContext"]
    pre_edit(write_event(python_project, "app/models.py"))
    assert hook_output(capsys) == {}
    pre_edit(write_event(python_project, "app/models.py", session="session-two"))
    assert "additionalContext" in hook_output(capsys)


def test_plan_gate_blocks_when_configured(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    set_config(python_project, '\n[tool.pytools]\nplan-gate = "block"\n')
    pre_edit(write_event(python_project, "app/models.py"))
    assert hook_output(capsys)["permissionDecision"] == "deny"


@pytest.mark.parametrize("relative", ["tests/test_models.py", "README.md"])
def test_plan_gate_ignores_tests_and_other_files(
    python_project: Path, capsys: pytest.CaptureFixture[str], relative: str
) -> None:
    set_config(python_project, '\n[tool.pytools]\nplan-gate = "block"\n')
    pre_edit(write_event(python_project, relative))
    assert hook_output(capsys) == {}


def test_a_checked_plan_opens_the_gate(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    set_config(python_project, '\n[tool.pytools]\nplan-gate = "block"\n')
    (python_project / ".pytools").mkdir()
    (python_project / ".pytools" / "plan.md").write_text("## Goal\nx\n## Reference check\n- ok\n", encoding="utf-8")
    pre_edit(write_event(python_project, "app/models.py"))
    assert hook_output(capsys) == {}


def test_post_edit_reports_problems_to_claude(python_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (python_project / "models.py").write_text("value=1\n", encoding="utf-8")
    assert post_edit(write_event(python_project, "models.py")) == BLOCK
    assert "would be reformatted" in capsys.readouterr().err


def test_stop_lets_claude_stop_when_already_continuing(python_project: Path) -> None:
    assert stop({"cwd": str(python_project), "stop_hook_active": True}) == 0


def test_stop_asks_for_a_deep_review_after_significant_work(
    git_project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_config(git_project, "\n[tool.pytools]\nreview-threshold-files = 1\n")
    (git_project / "service.py").write_text('"""Service."""\n\nLIMIT = 3\n', encoding="utf-8")
    assert stop({"cwd": str(git_project), "stop_hook_active": False}) == BLOCK
    assert "Run /pytools:check-project now" in capsys.readouterr().err


def test_stop_reports_fast_check_problems_first(git_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (git_project / "service.py").write_text("LIMIT=3\n", encoding="utf-8")
    assert stop({"cwd": str(git_project), "stop_hook_active": False}) == BLOCK
    assert "fast check found problems" in capsys.readouterr().err
