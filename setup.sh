#!/bin/sh
set -eu
cd "$(dirname "$0")"
base="$(pwd -P)"
uv sync --locked
for folder in "$HOME/.agents/skills" "$HOME/.claude/skills"; do
  mkdir -p "$folder"
  dest="$folder/code-factory"
  if [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
    ln -s "$base/skills/code-factory" "$dest"
  elif [ "$(readlink "$dest" || true)" != "$base/skills/code-factory" ]; then
    echo "Existing skill at $dest left unchanged" >&2
    exit 1
  fi
done
if command -v codex >/dev/null && ! codex mcp get code-factory >/dev/null 2>&1; then
  codex mcp add code-factory -- "$base/.venv/bin/python" "$base/factory.py" serve
fi
if command -v claude >/dev/null && ! claude mcp get code-factory >/dev/null 2>&1; then
  claude mcp add -s user code-factory -- "$base/.venv/bin/python" "$base/factory.py" serve
fi
