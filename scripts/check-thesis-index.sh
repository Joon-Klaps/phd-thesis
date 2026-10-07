#!/usr/bin/env bash
# Run check-thesis-index.py inside the literature-rag environment. Set LITERATURE_RAG_REPO if the repository lives elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
rag="${LITERATURE_RAG_REPO:-$HOME/Desktop/School/PhD/git_repos/literature-rag}"
if [ ! -d "$rag" ]; then
  echo "thesis-index: literature-rag not found at $rag (set LITERATURE_RAG_REPO); skipping." >&2
  exit 0
fi
unset VIRTUAL_ENV
THESIS_REPO="$(dirname "$here")" exec uv --directory "$rag" run python "$here/check-thesis-index.py"
