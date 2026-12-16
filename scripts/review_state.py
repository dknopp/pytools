"""How much Python code changed since the last deep review.

A snapshot of the working tree (tracked and untracked files, respecting
.gitignore) is written as a git tree object through a temporary index, so the
user's real index and stash are never touched. The tree of the last deep review
is kept in .pytools/state.json. Without git, there is no change tracking.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from project import state_dir

STATE_FILE = "state.json"
STATE_GITIGNORE = "state.json\nskip-plan\n"


@dataclass(frozen=True)
class Changes:
    """Python changes since the last deep review."""

    lines: int = 0
    files: list[Path] = field(default_factory=list)


def git(root: Path, *args: str, env: dict[str, str] | None = None, stdin: str = "") -> str | None:
    """Run git in `root`; return stripped stdout, or None if git failed or is missing."""
    executable = shutil.which("git")
    if executable is None:
        return None
    result = subprocess.run(
        [executable, *args],
        cwd=root,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=env,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def is_git_repo(root: Path) -> bool:
    """True when `root` is inside a git working tree."""
    return git(root, "rev-parse", "--is-inside-work-tree") == "true"


def snapshot(root: Path) -> str | None:
    """Write the current working tree as a git tree object; return its id."""
    real_index = git(root, "rev-parse", "--path-format=absolute", "--git-path", "index")
    toplevel = git(root, "rev-parse", "--show-toplevel")
    if real_index is None or toplevel is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        index = Path(folder) / "index"
        if Path(real_index).is_file():
            shutil.copyfile(real_index, index)  # reuse its stat cache so unchanged files are not re-hashed
        env = {**os.environ, "GIT_INDEX_FILE": str(index)}
        if git(Path(toplevel), "add", "--all", env=env) is None:
            return None
        return git(Path(toplevel), "write-tree", env=env)


def read_state(root: Path) -> dict:
    """The project's .pytools/state.json; empty when missing or invalid."""
    try:
        return json.loads((state_dir(root) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_state(root: Path, state: dict) -> None:
    """Write .pytools/state.json, creating .pytools/.gitignore on first use."""
    folder = state_dir(root)
    folder.mkdir(exist_ok=True)
    gitignore = folder / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(STATE_GITIGNORE, encoding="utf-8")
    (folder / STATE_FILE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def baseline(root: Path) -> str | None:
    """Tree of the last deep review; else the last commit; else the empty tree."""
    reviewed = read_state(root).get("reviewed_tree")
    if reviewed and git(root, "cat-file", "-e", f"{reviewed}^{{tree}}") is not None:
        return reviewed
    head = git(root, "rev-parse", "--verify", "--quiet", "HEAD^{tree}")
    return head or git(root, "hash-object", "-t", "tree", "--stdin")


def changes_since_review(root: Path) -> Changes | None:
    """Python changes since the last deep review, or None when they can't be measured."""
    if not is_git_repo(root):
        return None
    base, current = baseline(root), snapshot(root)
    if base is None or current is None:
        return None
    numstat = git(root, "diff-tree", "-r", "--numstat", "--relative", base, current, "--", "*.py")
    if numstat is None:
        return None
    lines, files = 0, []
    for row in numstat.splitlines():
        added, deleted, path = row.split("\t", 2)
        lines += sum(int(count) for count in (added, deleted) if count.isdigit())
        files.append(root / path)
    return Changes(lines=lines, files=files)


def mark_reviewed(root: Path) -> str | None:
    """Record the current working tree as deep-reviewed; return the tree id."""
    if not is_git_repo(root):
        return None
    tree = snapshot(root)
    if tree is not None:
        write_state(root, {**read_state(root), "reviewed_tree": tree})
    return tree


def plan_reminder_due(root: Path, session_id: str) -> bool:
    """True the first time it is asked in a session; records the session."""
    state = read_state(root)
    if state.get("plan_reminded_session") == session_id:
        return False
    write_state(root, {**state, "plan_reminded_session": session_id})
    return True
