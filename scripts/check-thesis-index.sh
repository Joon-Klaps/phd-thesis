#!/usr/bin/env bash
# Check that the literature-rag thesis index matches the chapters. With --refresh, reindex when it is behind and check again; without it the script only reports. Set LITERATURE_RAG_REPO if the repository lives elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
rag="${LITERATURE_RAG_REPO:-$HOME/Desktop/School/PhD/git_repos/literature-rag}"
if [ ! -d "$rag" ]; then
  echo "thesis-index: literature-rag not found at $rag (set LITERATURE_RAG_REPO); skipping." >&2
  exit 0
fi
unset VIRTUAL_ENV
export LITERATURE_RAG_PROJECT="$(dirname "$here")"

run() { uv --directory "$rag" run "$@"; }

if run python "$here/check-thesis-index.py"; then
  exit 0
fi
[ "${1:-}" = "--refresh" ] || exit 1

echo "thesis-index: reindexing (literature-rag-chunk && literature-rag-build)"
run literature-rag-chunk
run literature-rag-build
run python "$here/check-thesis-index.py"
