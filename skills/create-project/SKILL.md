---
description: Create a new minimal uv Python project with ruff, pylint, pytest and pre-commit git hooks.
argument-hint: "<project-name> [--python 3.12] [--description TEXT]"
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" *)
---

Create a new Python project in the current directory from: `$ARGUMENTS`

## Step 1: pytools create script

The pytools script has already run. It writes the project files from templates (the same inputs always give the same files), then runs `git init` (unless the folder is already inside a git repository) and `uv run pre-commit install`, which also creates `.venv` and `uv.lock`. Its output:

!`"${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" create $ARGUMENTS 2>&1 || true`

If it reports an error:

- Nothing was created (invalid name or Python version, or the folder already exists): explain the error and stop.
- `the files were created, but setup failed`: keep the files. Explain the cause and give the user the command to finish setup by hand, such as `uv run pre-commit install` in the project folder. If uv could not find or use the requested Python version, suggest `uv python install <version>`, or `uv python install --reinstall <version>` if it is installed but broken.

## Step 2: report

Finish with a short summary:

- the project folder and the files created;
- whether git was initialised and the pre-commit hook installed. If the project is inside an existing repository, say that the hooks in its `.pre-commit-config.yaml` need to move into the repository root's config to run;
- what runs on every commit: `ruff format --check`, `ruff check`, `pylint` and `pytest`;
- the code rules the project enforces: logging instead of `print()` outside CLI modules (`cli.py`, `cli/`, `__main__.py`), `argparse` for command-line arguments, docstrings on public classes, methods and functions, and readable names of at least 3 characters;
- how to work on it: `uv add <package>`, `uv run pytest`, `uv run ruff check`, `uv run ruff format`, `uv run pre-commit run --all-files`;
- that `tests/test_placeholder.py` exists only so the test suite is never empty, and can be deleted once there are real tests.

Do not add or change any files yourself.
