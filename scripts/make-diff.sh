#!/usr/bin/env bash
#
# make-diff.sh -- build a tracked-changes PDF of the thesis.
#
# Usage (normally via `make diff` / `make track`):
#   scripts/make-diff.sh [major|minor|patch]
#   scripts/make-diff.sh [1.0.0|0.1.0|0.0.1]
#   scripts/make-diff.sh vX.Y.Z          # explicit base tag
#
# The argument selects, by granularity, which release to compare the current
# working tree against:
#   (none) / patch / 0.0.1  -> latest tag of any kind
#   minor  / 0.1.0          -> latest vX.Y.0 (last minor milestone)
#   major  / 1.0.0          -> latest vX.0.0 (last major milestone)
#
# latexdiff is run per-file (the kulphd class hides chapters behind custom
# \includechapter macros that --flatten cannot expand), so the \include tree is
# left intact and each chapter's diffed source is compiled in place. Added text
# renders blue (plain), removed text red with strikethrough.
#
# Env toggles:
#   FAST=1    drop figures for a much faster build (draft graphicx)
#   NOOPEN=1  do not open the resulting PDF
#
set -euo pipefail

root=$(git rev-parse --show-toplevel)
cd "$root"

# Sync tags so "latest release" reflects what is actually published on origin.
git fetch --tags --quiet 2>/dev/null || true

sel="${1:-}"
pick() { git tag -l "$1" --sort=-v:refname | head -n1; }
case "$sel" in
  major | 1.0.0) base=$(pick 'v[0-9]*.0.0') ;;
  minor | 0.1.0) base=$(pick 'v[0-9]*.[0-9]*.0') ;;
  patch | 0.0.1 | "") base=$(pick 'v[0-9]*') ;;
  v*) base="$sel" ;;
  *)
    echo "error: unknown selector '$sel' (use major|minor|patch, 1.0.0|0.1.0|0.0.1, or vX.Y.Z)" >&2
    exit 2
    ;;
esac

if [[ -z "$base" ]]; then
  echo "error: no matching release tag found for '${sel:-patch}'. Run 'make release' first." >&2
  exit 3
fi
if ! git rev-parse -q --verify "refs/tags/$base" >/dev/null; then
  echo "error: tag '$base' does not exist." >&2
  exit 3
fi
echo ">> diffing working tree against release $base"

work=$(mktemp -d)
keep_work="${KEEP:-0}"
cleanup() { [[ "$keep_work" == 1 ]] || rm -rf "$work"; }
trap cleanup EXIT
[[ "$keep_work" == 1 ]] && echo ">> KEEP=1: work dir preserved at $work"
old="$work/old"
new="$work/new"
mkdir -p "$old" "$new"

# OLD: exactly the tagged source.
git archive "$base" | tar -x -C "$old"

# NEW: current working tree (uncommitted edits included), minus heavy/irrelevant
# trees and stale build artifacts so the diff build starts clean.
rsync -a \
  --exclude='.git/' \
  --exclude='.venv/' \
  --exclude='data/' \
  --exclude='.github/' \
  --exclude='design/' \
  --exclude='example/' \
  --exclude='example-thesis/' \
  --exclude='thesis*.pdf' \
  --exclude='*.aux' --exclude='**/*.aux' \
  --exclude='*.toc' --exclude='*.lof' --exclude='*.lot' \
  --exclude='*.out' --exclude='*.bbl' --exclude='*.blg' \
  --exclude='*.gls' --exclude='*.glo' --exclude='*.glg' \
  --exclude='*.acr' --exclude='*.acn' --exclude='*.alg' \
  --exclude='*.fls' --exclude='*.fdb_latexmk' --exclude='*.synctex.gz' \
  ./ "$new/"

# latexdiff options. Section/figure headings and captions ARE marked up: added
# text is colour-only (blue, no ulem) so it survives moving arguments, and
# deleted text keeps a red strikethrough. Keep markup out of tikz pictures, and
# treat citation/cross-ref and this thesis's custom macros as safe so their
# arguments are not split.
ldopts=(
  --type=UNDERLINE
  --encoding=utf8
  --math-markup=whole
  --graphics-markup=none
  --config "PICTUREENV=(?:picture|tikzpicture|DIFnomarkup)[\\w\\d*@]*"
  --append-safecmd=citep,citet,citealp,citealt,citeauthor,citeyear,cite,autoref,ref,eqref,label,gls,glspl,acrshort,acrlong,SI,nomenclature,bip,gb,msg,chapteropenermotif,chapterpubinfo
)

empty="$work/empty.tex"
: >"$empty"

# Submodules are versioned independently and are absent from `git archive` of the
# main repo, so diffing them against the tag would mark every line as added.
# Prune them: their working-tree content is kept as-is (unmarked).
prune=()
while read -r _ path; do
  [[ -n "$path" ]] && prune+=(-path "./$path" -prune -o)
done < <(git config -f "$root/.gitmodules" --get-regexp 'submodule\..*\.path' 2>/dev/null)

cd "$new"
diff_fail=0
while IFS= read -r -d '' f; do
  rel="${f#./}"
  src="$old/$rel"
  [[ -f "$src" ]] || src="$empty" # file new since the release -> mark all as added
  if latexdiff "${ldopts[@]}" "$src" "$f" >"$f.__diff__" 2>>"$work/latexdiff.log"; then
    mv "$f.__diff__" "$f"
  else
    echo "warning: latexdiff failed on $rel (keeping current version)" >&2
    diff_fail=1
    rm -f "$f.__diff__"
  fi
done < <(find . "${prune[@]}" -type f -name '*.tex' ! -name '_*_build.tex' -print0)

# Post-process the marked-up sources:
#  1. Added text is blue only -- drop ulem's wavy underline (\uwave) from the
#     generated \DIFaddtex definition. Deletions keep the red strikethrough.
#  2. Unwrap display-only commands from the inline markup: ulem cannot span the
#     \par and centred box inside \chapteropenermotif, so latexdiff wrapping it
#     in \DIFadd{}/\DIFdel{} breaks the build. It sits alone in its marker, so
#     strip the wrapper and leave it bare between \DIFaddbegin/\DIFaddend.
#  3. Drop blank lines wedged between latexdiff's %DIFDELCMD (deleted-source)
#     lines. When a figure is deleted/merged next to a caption, such a blank line
#     can land inside a still-open \caption{...} and end its paragraph early.
find . "${prune[@]}" -type f -name '*.tex' ! -name '_*_build.tex' -print0 |
  xargs -0 perl -0777 -pi -e '
    s/\\uwave\{#1\}/#1/g;
    s/\\DIF(?:add|del)(?:FL)?\{\s*\\chapteropenermotif\s*\}/\\chapteropenermotif/g;
    s/(^%DIFDELCMD[^\n]*\n)(?:[ \t]*\n)+(?=%DIFDELCMD)/$1/gm;
  '

echo ">> compiling marked-up thesis ..."
# -f (force): latexdiff markup can still trip an occasional LaTeX error in a
# complex document; keep going so all passes run and citations/refs resolve. The
# resulting PDF carries the diff everywhere it worked.
if [[ "${FAST:-0}" == 1 ]]; then
  printf '\\PassOptionsToPackage{draft}{graphicx}\n\\input{thesis}\n' >_diff_build.tex
  latexmk -pdf -f -pdflatex="pdflatex -interaction=nonstopmode -file-line-error" -jobname=thesis _diff_build.tex || true
  rm -f _diff_build.tex
else
  latexmk -pdf -f -pdflatex="pdflatex -interaction=nonstopmode -file-line-error" thesis || true
fi

out="$root/thesis-diff-${base}.pdf"
if [[ -f thesis.pdf ]]; then
  cp thesis.pdf "$out"
  echo ">> wrote $out"
  [[ "$diff_fail" == 1 ]] && echo "   (some files could not be diffed; see $work/latexdiff.log)"
  if [[ "${NOOPEN:-0}" != 1 ]]; then
    open "$out" 2>/dev/null || true
  fi
else
  echo "error: the marked-up build produced no PDF." >&2
  echo "       latexdiff log: $work/latexdiff.log" >&2
  tail -n 40 thesis.log 2>/dev/null >&2 || true
  keep_work=1
  echo "       build dir kept for debugging: $new" >&2
  exit 5
fi
