#!/usr/bin/env bash
# Runs a pytools Python script.
# By default uses `uv run --script`, which installs the script's declared
# dependencies (jinja2) into a cached environment. With --no-uv (used by the
# hooks, which need only the standard library and should start fast) it uses
# the first working interpreter. Windows "python"/"python3" may be Microsoft
# Store stubs, so each candidate is tested before use.
use_uv=1
if [ "$1" = "--no-uv" ]; then
  use_uv=0
  shift
fi
if [ "$use_uv" = 1 ] && command -v uv >/dev/null 2>&1; then
  exec uv run --quiet --script "$@"
fi
for cand in "py -3" python3 python; do
  if $cand -c "import sys" </dev/null >/dev/null 2>&1; then
    exec $cand "$@"
  fi
done
echo "pytools: no working Python 3 interpreter found (tried uv, py -3, python3, python)" >&2
exit 127
