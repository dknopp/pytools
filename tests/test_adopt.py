"""Tests for adopt's baseline steps and config preview."""

from pathlib import Path

import pytest

from adopt import baseline_pylint, baseline_too_long, previewed
from checks import TOO_MANY_LINES_PRAGMA


def message(path: str, line: int, symbol: str) -> dict:
    return {"path": path, "line": line, "symbol": symbol}


def test_pylint_baseline_marks_each_flagged_line(tmp_path: Path) -> None:
    (tmp_path / "module.py").write_text("n = 1\ntmp = 2\nfine = 3\n", encoding="utf-8")
    messages = [
        message("module.py", 1, "invalid-name"),
        message("module.py", 2, "disallowed-name"),
        message("module.py", 2, "invalid-name"),
    ]
    skipped = baseline_pylint(tmp_path, messages)
    assert skipped == []
    assert (tmp_path / "module.py").read_text(encoding="utf-8").split("\n") == [
        "n = 1  # pylint: disable=invalid-name",
        "tmp = 2  # pylint: disable=disallowed-name,invalid-name",
        "fine = 3",
        "",
    ]


def test_pylint_baseline_skips_backslash_continuations(tmp_path: Path) -> None:
    source = "n = 1 + \\\n    2\n"
    (tmp_path / "module.py").write_text(source, encoding="utf-8")
    skipped = baseline_pylint(tmp_path, [message("module.py", 1, "invalid-name")])
    assert skipped == ["module.py:1 (line continues with a backslash)"]
    assert (tmp_path / "module.py").read_text(encoding="utf-8") == source


def test_long_module_pragma_goes_below_the_shebang(tmp_path: Path) -> None:
    (tmp_path / "tool.py").write_text("#!/usr/bin/env python\nVALUE = 1\n", encoding="utf-8")
    baseline_too_long(tmp_path, ["tool.py: too many lines in module (700/600)"])
    lines = (tmp_path / "tool.py").read_text(encoding="utf-8").split("\n")
    assert lines[:3] == ["#!/usr/bin/env python", f"# {TOO_MANY_LINES_PRAGMA}", "VALUE = 1"]


def test_preview_puts_the_original_back_even_after_an_error(tmp_path: Path) -> None:
    config = tmp_path / "pyproject.toml"
    config.write_text("original\n", encoding="utf-8")
    with pytest.raises(RuntimeError), previewed({config: "merged\n"}):
        assert config.read_text(encoding="utf-8") == "merged\n"
        raise RuntimeError
    assert config.read_text(encoding="utf-8") == "original\n"
