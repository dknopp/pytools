# /// script
# requires-python = ">=3.11"
# dependencies = ["jinja2>=3.1", "tomlkit>=0.13"]
# ///
"""pytools command line, called by the plugin's commands and hooks.

    main.py create <name> [--python 3.12] [--description TEXT]   /pytools:create-project
    main.py check [--quick] [path]                               /pytools:check-project
    main.py mark-reviewed [path]                                 end of a deep /pytools:check-project
    main.py adopt [--report | --fix] [--allow-dirty] [path]      /pytools:adopt
    main.py hook <session-start|pre-edit|post-edit|stop>         hooks/hooks.json

The working directory is the user's project. Whatever create/check print is
handed to Claude. `check` exits 1 when it finds problems.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from adopt import adopt
from checks import fast_check, test_problems
from create_project import (
    DEFAULT_DESCRIPTION,
    DEFAULT_PYTHON_VERSION,
    ProjectError,
    ProjectSpec,
    create_project,
    setup_project,
)
from hook_handlers import HANDLERS, run_hook
from project import find_project_root, load_settings
from review_state import mark_reviewed


def create(name: str, python_version: str, description: str) -> int:
    """Create a project in the current directory, then set up git and pre-commit."""
    try:
        spec = ProjectSpec.from_inputs(name, python_version, description)
        written = create_project(Path.cwd(), spec)
    except ProjectError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    root = Path.cwd() / spec.project_name
    print(f"pytools create: created {root} (Python {spec.python_version})")
    for path in written:
        print(f"- {path.relative_to(root).as_posix()}")
    try:
        steps = setup_project(root)
    except ProjectError as error:
        print(f"error: the files were created, but setup failed: {error}", file=sys.stderr)
        return 1
    for step in steps:
        print(step)
    return 0


def resolve_root(path: str) -> Path | None:
    """The project at or above `path`, or None after printing an error."""
    root = find_project_root(Path(path).resolve())
    if root is None:
        print(f"error: no Python project (pyproject.toml, setup.py or setup.cfg) at or above {Path(path).resolve()}")
    return root


def check(path: str, quick: bool) -> int:
    """Run the quick or deep automated checks and print the result."""
    root = resolve_root(path)
    if root is None:
        return 1
    mode = "quick" if quick else "deep"
    problems = fast_check(root, load_settings(root))
    if not quick:
        problems += test_problems(root)
    if not problems:
        print(f"pytools check ({mode}): no problems found in {root}")
        return 0
    print(f"pytools check ({mode}): {len(problems)} problem(s) in {root}")
    for problem in problems:
        print(f"- {problem}")
    return 1


def reviewed(path: str) -> int:
    """Record the current code as deep-reviewed."""
    root = resolve_root(path)
    if root is None:
        return 1
    tree = mark_reviewed(root)
    if tree is None:
        print(f"pytools: {root} is not a git repository, so review progress is not tracked")
        return 0
    print(f"pytools: recorded the deep review of {root}")
    return 0


def run_adopt(path: str, mode: str, allow_dirty: bool) -> int:
    """Run adopt on the project at or above `path`."""
    root = resolve_root(path)
    if root is None:
        return 1
    try:
        report = adopt(root, mode, allow_dirty)
    except ProjectError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(report))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run the chosen command."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="pytools")
    commands = parser.add_subparsers(dest="command", required=True)
    create_parser = commands.add_parser("create")
    create_parser.add_argument("name")
    create_parser.add_argument("--python", default=DEFAULT_PYTHON_VERSION, help="minimum Python version")
    create_parser.add_argument("--description", default=DEFAULT_DESCRIPTION)
    check_parser = commands.add_parser("check")
    check_parser.add_argument("--quick", action="store_true", help="fast checks only, no tests")
    check_parser.add_argument("path", nargs="?", default=".")
    reviewed_parser = commands.add_parser("mark-reviewed")
    reviewed_parser.add_argument("path", nargs="?", default=".")
    adopt_parser = commands.add_parser("adopt")
    adopt_mode = adopt_parser.add_mutually_exclusive_group()
    adopt_mode.add_argument("--report", action="store_const", const="report", dest="mode", help="change nothing")
    adopt_mode.add_argument("--fix", action="store_const", const="fix", dest="mode", help="auto-fix, no baseline")
    adopt_parser.add_argument("--allow-dirty", action="store_true", help="run with uncommitted changes")
    adopt_parser.add_argument("path", nargs="?", default=".")
    hook_parser = commands.add_parser("hook")
    hook_parser.add_argument("event", choices=sorted(HANDLERS))
    args = parser.parse_args(argv)

    if args.command == "create":
        return create(args.name, args.python, args.description)
    if args.command == "check":
        return check(args.path, args.quick)
    if args.command == "mark-reviewed":
        return reviewed(args.path)
    if args.command == "adopt":
        return run_adopt(args.path, args.mode or "baseline", args.allow_dirty)
    return run_hook(args.event)


if __name__ == "__main__":
    sys.exit(main())
