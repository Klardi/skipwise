#!/bin/sh
# PostToolUse hook: format and lint a Python file right after the agent edits it.
# Exit code 2 sends the remaining lint errors back to the agent so it fixes them.
file=$(python3 -c 'import json, sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))')
case "$file" in
  *.py) ;;
  *) exit 0 ;;
esac
[ -f "$file" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
uv run --quiet ruff format "$file" >/dev/null 2>&1
if ! output=$(uv run --quiet ruff check --fix "$file" 2>&1); then
  echo "$output" >&2
  exit 2
fi
exit 0
