---
description: Plan the architecture and code for a change in a Python project, then check the plan against python-clean-architecture's references. Use before writing new Python code or restructuring existing code.
argument-hint: "<what to build or change>"
---

Plan this work in the current Python project: $ARGUMENTS

Work through every step without asking the user questions, unless the request is too ambiguous to plan at all.

## Step 1: understand

Read the parts of the project the work touches: its structure, the modules involved, and how they depend on each other.

## Step 2: write the plan

Write `.pytools/plan.md` in the project root (the folder with `pyproject.toml`), replacing any earlier plan. Use these sections:

- `## Goal`: what the change does and why.
- `## Data`: the data structures first (dataclasses, Pydantic models, enums, value objects).
- `## Modules and layers`: each module to add or change, its single responsibility, and which layer it belongs to.
- `## Dependencies`: what depends on what, the abstractions (Protocols, Callables) between them, and where concrete implementations are wired together.
- `## Patterns`: any design pattern used and why it is the simplest fit.
- `## Files`: the files to create or change. Keep each module under the project's `max-module-lines` limit (in `[tool.pylint.format]`).
- `## Tests`: what to test and how, without real external services.

Plan code that fits the project's lint rules: `logging` instead of `print()` outside CLI modules, `argparse` for command-line arguments, docstrings on public classes, methods and functions, and full-word names.

## Step 3: check the plan against the references

Use the Skill tool to load `python-clean-architecture:clean-architecture`. From the reference files it lists, read the ones relevant to this plan. Always read `references/design-principles.md` and `references/code-quality.md`; add others by topic, such as `references/layered-architecture.md`, `references/project-organization.md`, `references/domain-modeling.md`, `references/dependency-injection.md`, `references/error-handling.md`, or a file under `references/patterns/` for each pattern in the plan.

The references are written around FastAPI's three layers (routers, operations, database). For other kinds of project, such as a library or a command-line tool, apply the same principles without forcing that layout. Revise the plan wherever it conflicts with them. Then add a final section that starts with exactly this heading:

```
## Reference check
```

In it, list each reference file you read, what it changed in the plan (or "no changes"), and any trade-off you accepted on purpose.

If the `python-clean-architecture` plugin is not available, say so, and do not add the `## Reference check` section.

## Step 4: report

Give the user a short summary of the plan and the changes the reference check made. If the user asked you to build something, continue with the implementation, following the plan. While you code, pytools checks each `.py` file you edit with ruff and the module-length limit: fix what it reports as you go.
