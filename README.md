# pytools

A Claude Code plugin that steers work in Python projects through a plan → check → code → review workflow. It depends on the [python-clean-architecture](https://github.com/MKToronto/python-clean-architecture) plugin for the architecture references and the deep design review.

## Workflow

| Stage | Command | Hook |
|---|---|---|
| Context | — | `SessionStart`: in a Python project, tells Claude about the workflow |
| Plan, and check the plan | `/pytools:plan <what to build>`: writes `.pytools/plan.md`, checks it against python-clean-architecture's references, and adds a `## Reference check` section | `PreToolUse` (Write/Edit): plan gate for `.py` files (see below) |
| Code, with fast checks | `/pytools:check-project --quick [path]` | `PostToolUse` (Write/Edit): ruff lint, ruff format, pylint (if the project configures it) and module length on the edited `.py` file; problems go back to Claude |
| Deep review | `/pytools:check-project [path]`: fast checks + pytest, then `python-clean-architecture:check-quality`, then records the review. Runs without asking the user anything | `Stop`: fast checks on the `.py` files changed since the last deep review; once the change is significant, asks Claude to run the deep review |

Other command: `/pytools:create-project <name> [--python 3.12] [--description TEXT]` renders `scripts/templates/project/` into a minimal uv project: pyproject.toml (ruff, pylint, pytest, pre-commit), a placeholder test, a pre-commit config that runs ruff format --check, ruff check, pylint and pytest, README, .gitignore and .python-version. The same inputs always give the same files. It then runs `git init` (unless the folder is already inside a git repository) and `uv run pre-commit install`.

## Existing projects

`/pytools:adopt [--report | --fix] [--allow-dirty] [path]` brings an existing project up to the same standard:

- **Config:** merges the template's ruff, pylint and pytest settings and dev tools into its `pyproject.toml` (or its `ruff.toml`), keeping comments. Keys it lacks are added, rule lists are extended, and its own values (such as `line-length`) are kept.
- **Hooks:** adds `.pre-commit-config.yaml`, or the missing hooks to an existing one, then runs `uv sync` and `uv run pre-commit install`.
- **Existing code**, by mode:
  - `--report`: changes nothing; shows the config changes and what the rules would flag.
  - baseline (default): runs `ruff format`, then marks every existing violation as accepted (`# noqa`, `# pylint: disable=`), so only new code must follow the rules. `git grep -n -e noqa -e "pylint: disable"` lists them later.
  - `--fix`: runs `ruff format` and ruff's safe fixes, then Claude fixes the rest file by file, without renaming public names.
- **Safety:** refuses to run on uncommitted changes (unless `--allow-dirty`), so its changes can be reviewed and committed on their own.

## Code rules

`create-project` and `adopt` configure ruff and pylint to enforce:

| Rule | How |
|---|---|
| No `print()` outside CLI modules; use `logging` | ruff `T20`, allowed in `**/cli.py`, `**/cli/**` and `**/__main__.py` |
| Command-line arguments only through `argparse` | ruff `TID251` bans `sys.argv`, `getopt` and `optparse` |
| Docstrings on public classes, methods and functions | ruff `D101`, `D102`, `D103` (not required on test functions) |
| Readable names | pylint `invalid-name`: snake_case, at least 3 characters (a few short names such as `id`, `db` and `x` are allowed; single letters are allowed in comprehensions and lambdas). pylint `disallowed-name`: vague names and abbreviations such as `tmp`, `data`, `cfg` and `idx` |

The deep review (`python-clean-architecture:check-quality`) also judges naming, which no linter can fully check.

## Settings

In the project's `pyproject.toml`:

```toml
[tool.pytools]
plan-gate = "warn"            # "off"; "warn" (reminds Claude once per session); "block" (denies the edit)
review-threshold-lines = 200  # changed .py lines since the last deep review that trigger it
review-threshold-files = 5    # or changed .py files
```

- **Plan gate exemptions:** test files and small edits (3 lines or fewer) are never gated. Create `.pytools/skip-plan` to turn the gate off for one project.
- **Module length:** the limit is read from `[tool.pylint.format] max-module-lines` (pylint's default of 1000 if unset).
- **Git:** change tracking needs a git repository. The working tree is snapshotted through a temporary index, so your index and stash are untouched. `.pytools/state.json` holds the last reviewed tree, and `.pytools/.gitignore` keeps it out of git.

## Layout

```
.claude-plugin/plugin.json       manifest, with the python-clean-architecture dependency
.claude-plugin/marketplace.json  local marketplace; allows the cross-marketplace dependency
skills/plan/SKILL.md             /pytools:plan
skills/check-project/SKILL.md    /pytools:check-project
skills/create-project/SKILL.md   /pytools:create-project
skills/adopt/SKILL.md            /pytools:adopt
hooks/hooks.json                 SessionStart, PreToolUse, PostToolUse, Stop
scripts/run-python.sh            runs scripts with `uv run --script`; --no-uv uses plain Python (hooks)
scripts/main.py                  CLI: create, check, mark-reviewed, adopt, hook <event>
scripts/hook_handlers.py         the four hook handlers
scripts/checks.py                ruff, module length, pytest
scripts/review_state.py          git snapshots and change measurement since the last review
scripts/project.py               project detection and [tool.pytools] settings
scripts/create_project.py        the project generator
scripts/adopt.py                 adopt: modes, violation counts, baseline
scripts/adopt_config.py          adopt: merging the template config (tomlkit)
scripts/templates/project/       project templates (`.j2` files are rendered with Jinja2)
tests/                           pytest suite for the scripts
pyproject.toml                   development config (Claude Code does not read it)
```

## Install

```
claude plugin marketplace add MKToronto/python-clean-architecture
claude plugin marketplace add dknopp/pytools
claude plugin install pytools@pytools
```

The repository is private: the marketplace add only works where git can sign in to its GitHub account (for example after `gh auth login`). Installing pytools also installs python-clean-architecture, which it depends on.

Needs [uv](https://docs.astral.sh/uv/) and git.

For local development, load a checkout without installing it:

```
git clone https://github.com/dknopp/pytools.git
claude --plugin-dir ./pytools
```

With `--plugin-dir`, the python-clean-architecture plugin must be installed separately.

## Developing pytools

The plugin follows its own standard: `pyproject.toml` carries the same ruff, pylint and pytest config that `/pytools:adopt` merges into other projects. Two settings are its own:

- `scripts/main.py` and `scripts/hook_handlers.py` may `print()`, because that is how commands and hooks talk to Claude Code;
- the scripts import each other by module name, so pytest's `pythonpath` and ruff's `src` include `scripts`.

```
uv sync
uv run pre-commit install
uv run pytest
uv run pre-commit run --all-files
```

The scripts' runtime dependencies are listed twice: in `pyproject.toml` for development, and in the script header of `scripts/main.py`, which `run-python.sh` uses when the plugin runs. Keep them in step.
