---
description: Bring an existing Python project up to the pytools standard - merge the create-project template's ruff, pylint and pytest config, add the pre-commit hooks, and handle the code that breaks the new rules.
argument-hint: "[--report | --fix] [--allow-dirty] [path]"
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" *)
---

Adopt the pytools standard in the existing Python project at `$ARGUMENTS` (the current directory if no path was given). Run every step without asking the user anything; report only when it is done.

Modes:

- `--report`: change nothing. Show the config changes and what the new rules would flag.
- no flag (baseline, the default): merge the config, run `ruff format`, and mark every existing violation as accepted with `# noqa: CODE` or `# pylint: disable=name` comments (and `# pylint: disable=too-many-lines` at the top of over-long modules), so only new code has to follow the rules.
- `--fix`: merge the config, run `ruff format` and ruff's safe fixes, then fix what is left (Step 3).

Except in `--report` mode, the script refuses to run on uncommitted changes unless `--allow-dirty` is given, then runs `uv sync`, adds or checks `.pre-commit-config.yaml`, installs the pre-commit hook, runs the tests, and records the result as the starting point for pytools' deep-review trigger.

## Step 1: pytools adopt script

The script has already run. Its output:

!`"${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" adopt $ARGUMENTS 2>&1 || true`

If it reports an `error:`, explain it and stop.

## Step 2: finish the config

- If the output has a line `ADD TO .pre-commit-config.yaml UNDER repos:`, add the YAML that follows it as a new entry under `repos:` in the project's `.pre-commit-config.yaml`, keeping its existing hooks.
- Do not edit `.pylintrc`, `pylintrc`, `pytest.ini`, `tox.ini` or `setup.cfg`: pass on the script's warnings about them to the user.

## Step 3: fix the remaining violations (`--fix` only)

Skip this step unless `--fix` was given. Otherwise, work through the files listed under `after:`, most violations first:

1. Fix the violations in the file without changing what the code does: use `logging` instead of `print()` outside CLI modules, `argparse` instead of reading `sys.argv`, docstrings on public classes, methods and functions, `pathlib` instead of `os.path`, and full-word names.
2. Do not rename public names (modules, classes, functions, methods or attributes without a leading `_`) that code outside the project may import. Mark those lines `# noqa: CODE` or `# pylint: disable=name` and list them in the report.
3. Re-check with this command (Bash tool), adding the path from `$ARGUMENTS` if one was given, until it reports no problems in the file:

   ```
   "${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" check --quick
   ```

When done, run (again with the path, if one was given) `"${CLAUDE_PLUGIN_ROOT}/scripts/run-python.sh" "${CLAUDE_PLUGIN_ROOT}/scripts/main.py" check` to confirm the tests still pass.

## Step 4: report

Report:

- the config changes, the project values that were kept, and any warnings;
- the violations before and after, and the test result;
- in baseline mode: that existing violations are now marked as accepted, and that `git grep -n -e "noqa" -e "pylint: disable"` lists them for later clean-up;
- in `--fix` mode: what was fixed, and the public names left unchanged;
- next steps: review the changes with `git diff`, then commit them as one commit (for example "Adopt pytools standard").

Do not commit anything.
