#!/usr/bin/env bash
# The submission run: check the entry, run all 29 dev tasks with the harness
# exactly as committed, export artifacts/, and validate them.
#
#   bash scripts/final_run.sh ../ple ../ple/local.env
#
# Before running it: commit every change (code AND docs). The exported
# manifest.json hashes all tracked files; editing anything other than README,
# LICENSE or CHANGELOG afterwards makes the kit warn that the harness changed
# after the artifacts were made.
set -euo pipefail

PLE="${1:?usage: final_run.sh <path to google-research/ple> [env file]}"
ENV_FILE="${2:-}"
ENTRY="$(cd "$(dirname "$0")/.." && pwd)"
ENV_ARGS=()
if [ -n "$ENV_FILE" ]; then ENV_ARGS=(--env-file "$(cd "$(dirname "$ENV_FILE")" && pwd)/$(basename "$ENV_FILE")"); fi

if [ -n "$(git -C "$ENTRY" status --porcelain -- . ':!artifacts')" ]; then
  echo "Commit your changes first (git status shows uncommitted files)." >&2
  exit 1
fi

cd "$PLE"
echo "== 1/4 kit check (build, model, listen, smoke, mcp)"
uv run python -m kit check "$ENTRY" "${ENV_ARGS[@]}"

echo "== 2/4 dev set: all 29 tasks, exporting artifacts/"
uv run python eval/run.py "$ENTRY" "${ENV_ARGS[@]}"

echo "== 3/4 kit artifacts"
uv run python -m kit artifacts "$ENTRY"

echo "== 4/4 done. Now commit and push everything together:"
echo "   git -C \"$ENTRY\" add -A && git -C \"$ENTRY\" commit -m 'Dev-set artifacts' && git -C \"$ENTRY\" push"
echo "   git -C \"$ENTRY\" rev-parse HEAD   # the 40-character SHA for the top of the Kaggle Writeup"
