#!/bin/sh
set -eu
cd "$(dirname "$0")"
bundle=$(mktemp -d)
trap 'rm -rf "$bundle"' EXIT
cp claude/Dockerfile worker.py claude_worker.py model_runtime.py suite_v1.py suite_p1.py suites.py roles.json "$bundle/"
railway up "$bundle" --path-as-root --service claude-runner --environment production --detach
