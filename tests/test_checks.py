"""Tests for the fast checks."""

from pathlib import Path

from checks import (
    OUTPUT_LIMIT,
    TOO_MANY_LINES_PRAGMA,
    find_ruff,
    limit,
    module_length_problems,
    python_files,
    unformatted_files,
)


def test_python_files_skip_virtualenvs_and_hidden_folders(tmp_path: Path) -> None:
    for relative in ("app/main.py", ".venv/lib/site.py", ".hidden/secret.py", "build/out.py", "notes.txt"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert python_files(tmp_path) == [tmp_path / "app" / "main.py"]


def test_long_modules_are_reported_unless_marked(tmp_path: Path) -> None:
    long_module = tmp_path / "long.py"
    long_module.write_text("VALUE = 1\n" * 11, encoding="utf-8")
    assert module_length_problems(tmp_path, [long_module], 10) == ["long.py: too many lines in module (11/10)"]
    long_module.write_text(f"# {TOO_MANY_LINES_PRAGMA}\n" + "VALUE = 1\n" * 11, encoding="utf-8")
    assert module_length_problems(tmp_path, [long_module], 10) == []


def test_limit_keeps_a_count_of_the_rest() -> None:
    problems = [f"problem {number}" for number in range(OUTPUT_LIMIT + 5)]
    limited = limit(problems)
    assert len(limited) == OUTPUT_LIMIT + 1
    assert limited[-1] == "... and 5 more"


def test_unformatted_files_are_found(tmp_path: Path) -> None:
    (tmp_path / "messy.py").write_text("value=1\n", encoding="utf-8")
    (tmp_path / "tidy.py").write_text("value = 1\n", encoding="utf-8")
    ruff = find_ruff(tmp_path)
    assert ruff is not None
    assert unformatted_files(ruff, tmp_path, ["messy.py", "tidy.py"]) == ["messy.py"]
