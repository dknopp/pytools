---
description: Check a Python project's code quality and architecture. Use when the user asks to check, lint or review a Python project, or when a pytools hook asks for a deep review.
argument-hint: "[--quick] [path]"
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" *)
---

Check the Python project at `$ARGUMENTS` (the current directory if no path was given; the project is the nearest folder at or above it with a `pyproject.toml`, `setup.py` or `setup.cfg`). Run every step without asking the user anything; report only when it is done.

## Step 1: automated checks

The pytools check script has already run `ruff check`, `ruff format --check`, `pylint` (when the project has a `[tool.pylint]` config) and the module-length limit (`[tool.pylint.format] max-module-lines`) on the whole project and, unless `--quick` was given, `pytest`. Its output:

!`"${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" check $ARGUMENTS 2>&1 || true`

If `--quick` was given, skip to Step 4: a quick check does not count as a deep review.

## Step 2: design review

Use the Skill tool to run `python-clean-architecture:check-quality`, passing only the path from `$ARGUMENTS` (or nothing, for the current directory), and follow it through.

If that skill is not available, say that the python-clean-architecture plugin is missing or disabled, and continue with the automated results only.

## Step 3: record the review

Run this with the Bash tool, adding the path from `$ARGUMENTS` if one was given:

```
"${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" mark-reviewed
```

It records the current state of the code as reviewed, so the pytools `Stop` hook stops asking for a deep review until enough new code is written. Record it even when the review found problems. In a folder that is not a git repository it only reports that review progress is not tracked.

## Step 4: report

Report the automated findings first, grouped by check (ruff lint, formatting, pylint, module length, tests), then the design review findings. Do not change any code unless the user asks.
