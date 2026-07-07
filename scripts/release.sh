#!/usr/bin/env bash
#
# release.sh -- cut a versioned thesis release.
#
# Usage (normally via `make release`):
#   scripts/release.sh [major|minor|patch]
#   scripts/release.sh [1.0.0|0.1.0|0.0.1]
#
# The argument selects which semver component to bump relative to the latest
# vX.Y.Z tag. No argument means a patch bump. It is NOT the literal next
# version: `1.0.0` means "major bump", `0.1.0` "minor bump", `0.0.1` "patch".
#
# Steps: compute new version -> clean build -> tag -> push tag -> gh release
# with the compiled PDF attached and auto-generated notes.
#
# Env toggles:
#   ALLOW_DIRTY=1  build/tag even with uncommitted changes (tag still points at HEAD)
#   DRY_RUN=1      print the tag/push/publish commands instead of running them
#
set -euo pipefail

root=$(git rev-parse --show-toplevel)
cd "$root"

# Sync tags from the remote so the next version is computed against everything
# already published (a tag may exist on origin but not yet locally).
git fetch --tags --quiet 2>/dev/null || true

bump="${1:-}"
case "$bump" in
  major | 1.0.0) level=major ;;
  minor | 0.1.0) level=minor ;;
  patch | 0.0.1 | "") level=patch ;;
  *)
    echo "error: unknown bump '$bump' (use major|minor|patch or 1.0.0|0.1.0|0.0.1)" >&2
    exit 2
    ;;
esac

latest=$(git tag -l 'v[0-9]*' --sort=-v:refname | head -n1)
if [[ -z "$latest" ]]; then
  M=0 m=0 p=0
  echo ">> no existing release tag; starting from v0.0.0"
else
  IFS=. read -r M m p <<<"${latest#v}"
  echo ">> latest release: $latest"
fi

case "$level" in
  major) M=$((M + 1)); m=0; p=0 ;;
  minor) m=$((m + 1)); p=0 ;;
  patch) p=$((p + 1)) ;;
esac
new="v${M}.${m}.${p}"

if git rev-parse -q --verify "refs/tags/$new" >/dev/null; then
  echo "error: tag $new already exists" >&2
  exit 3
fi
echo ">> new release ($level bump): $new"

if [[ -n "$(git status --porcelain)" ]]; then
  if [[ "${ALLOW_DIRTY:-0}" != 1 ]]; then
    echo "error: working tree has uncommitted changes." >&2
    echo "       Commit them first, or re-run with ALLOW_DIRTY=1 (tag will point at HEAD)." >&2
    git status --short >&2
    exit 4
  fi
  echo "warning: building a release from a dirty working tree (ALLOW_DIRTY=1); tag points at HEAD." >&2
fi

echo ">> building thesis.pdf ..."
make --no-print-directory OPEN_PDF=0 all
asset="thesis-${new}.pdf"
cp thesis.pdf "$asset"
echo ">> built $asset"

if [[ "${DRY_RUN:-0}" == 1 ]]; then
  echo "[dry-run] git tag -a $new -m \"Release $new\""
  echo "[dry-run] git push origin $new"
  echo "[dry-run] gh release create $new $asset --title $new --generate-notes"
  echo "[dry-run] nothing was tagged, pushed, or published."
  exit 0
fi

git tag -a "$new" -m "Release $new"
git push origin "$new"
gh release create "$new" "$asset" --title "$new" --generate-notes
echo ">> published release $new (asset: $asset)"
