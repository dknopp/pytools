"""Hook handlers. Each reads the hook's JSON event and returns an exit code.

    session-start  SessionStart  adds the workflow to Claude's context
    pre-edit       PreToolUse    plan gate before a .py file is written or edited
    post-edit      PostToolUse   fast checks on the edited .py file
    stop           Stop          fast checks on changed files; asks for a deep review after significant work

Exit 2 sends stderr to Claude. JSON on stdout with exit 0 is read by Claude Code.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from checks import fast_check
from project import (
    PLAN_CHECK_HEADING,
    PLAN_FILE,
    SKIP_PLAN_FILE,
    STATE_DIR,
    find_project_root,
    load_settings,
    plan_is_checked,
    plan_skipped,
)
from review_state import changes_since_review, plan_reminder_due

BLOCK = 2
SMALL_EDIT_LINES = 3

WORKFLOW = f"""This is a Python project using the pytools workflow:
1. Plan first: before writing or restructuring Python code, run /pytools:plan. It writes {STATE_DIR}/{PLAN_FILE} \
and checks the plan against python-clean-architecture's references.
2. Code: pytools runs ruff check, ruff format --check, pylint and a module-length check after every .py edit; \
fix what it reports. Git commits run ruff format --check, ruff check, pylint and pytest through pre-commit.
3. Review: after significant work, pytools asks for /pytools:check-project (the deep review). Run it without \
asking the user any questions, then report.
Plan gate: {{plan_gate}}. Review threshold: {{lines}} changed lines or {{files}} changed .py files."""


def read_event() -> dict:
    """The hook event JSON from stdin; empty when it can't be read."""
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


def event_root(event: dict) -> Path | None:
    """The Python project the event's working directory belongs to."""
    start = event.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()
    return find_project_root(Path(start))


def edited_python_file(event: dict) -> Path | None:
    """The .py file a Write or Edit event changes, if any."""
    file_path = (event.get("tool_input") or {}).get("file_path")
    if not file_path or not file_path.endswith(".py"):
        return None
    return Path(file_path)


def is_test_file(path: Path, root: Path) -> bool:
    """True for test modules and files under a tests/ folder."""
    try:
        folders = path.relative_to(root).parts[:-1]
    except ValueError:
        folders = ()
    return (
        path.name.startswith("test_")
        or path.name.endswith("_test.py")
        or path.name == "conftest.py"
        or "tests" in folders
    )


def is_small_edit(event: dict) -> bool:
    """True for an Edit that replaces at most SMALL_EDIT_LINES lines."""
    if event.get("tool_name") != "Edit":
        return False
    tool_input = event.get("tool_input") or {}
    sizes = (len(str(tool_input.get(key, "")).splitlines()) for key in ("old_string", "new_string"))
    return all(size <= SMALL_EDIT_LINES for size in sizes)


def emit(event_name: str, **fields: str) -> None:
    """Print hook-specific JSON output for Claude Code."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event_name, **fields}}))


def complain(header: str, problems: list[str], footer: str) -> int:
    """Print problems to stderr for Claude; return the blocking exit code."""
    print(header, file=sys.stderr)
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    print(footer, file=sys.stderr)
    return BLOCK


def session_start(event: dict) -> int:
    """SessionStart: add the workflow description to Claude's context."""
    root = event_root(event)
    if root is None:
        return 0
    settings = load_settings(root)
    context = WORKFLOW.format(
        plan_gate=settings.plan_gate,
        lines=settings.review_threshold_lines,
        files=settings.review_threshold_files,
    )
    emit("SessionStart", additionalContext=context)
    return 0


def pre_edit(event: dict) -> int:
    """PreToolUse: remind about, or deny, .py edits without a checked plan."""
    path = edited_python_file(event)
    root = find_project_root(path) if path else None
    if path is None or root is None:
        return 0
    settings = load_settings(root)
    if settings.plan_gate == "off" or is_test_file(path, root) or is_small_edit(event):
        return 0
    if plan_is_checked(root) or plan_skipped(root):
        return 0
    message = (
        f"pytools: no checked plan for this work. Run /pytools:plan first: it writes {STATE_DIR}/{PLAN_FILE} "
        f"with a '{PLAN_CHECK_HEADING}' section. To skip planning in this project, create "
        f"{STATE_DIR}/{SKIP_PLAN_FILE}."
    )
    if settings.plan_gate == "block":
        emit("PreToolUse", permissionDecision="deny", permissionDecisionReason=message)
        return 0
    if plan_reminder_due(root, str(event.get("session_id", ""))):
        emit("PreToolUse", additionalContext=message)
    return 0


def post_edit(event: dict) -> int:
    """PostToolUse: run the fast checks on the edited .py file."""
    path = edited_python_file(event)
    root = find_project_root(path) if path else None
    if path is None or root is None:
        return 0
    problems = fast_check(root, load_settings(root), [path])
    if not problems:
        return 0
    return complain(
        f"pytools fast check found problems in {path.name}:",
        problems,
        "Fix them before moving on (ruff check --fix and ruff format can fix many).",
    )


def stop(event: dict) -> int:
    """Stop: check changed files, and ask for a deep review after significant work."""
    if event.get("stop_hook_active"):
        return 0  # already continuing because of a stop hook: let Claude stop
    root = event_root(event)
    if root is None:
        return 0
    changes = changes_since_review(root)
    if changes is None or not changes.files:
        return 0
    settings = load_settings(root)
    problems = fast_check(root, settings, changes.files)
    if problems:
        return complain(
            "pytools fast check found problems in the Python files changed since the last review:",
            problems,
            "Fix them, then finish.",
        )
    significant = (
        changes.lines >= settings.review_threshold_lines or len(changes.files) >= settings.review_threshold_files
    )
    if not significant:
        return 0
    print(
        f"pytools: {changes.lines} changed lines in {len(changes.files)} Python files since the last deep review. "
        "Run /pytools:check-project now (use the Skill tool with pytools:check-project). Do not ask the user "
        "anything until it is done; then report its findings.",
        file=sys.stderr,
    )
    return BLOCK


HANDLERS = {
    "session-start": session_start,
    "pre-edit": pre_edit,
    "post-edit": post_edit,
    "stop": stop,
}


def run_hook(name: str) -> int:
    """Run the handler for a hook event name."""
    return HANDLERS[name](read_event())
