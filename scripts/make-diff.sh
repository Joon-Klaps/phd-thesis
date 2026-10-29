#!/usr/bin/env bash
#
# make-diff.sh -- build a tracked-changes PDF of the thesis.
#
# Usage (normally via `make diff` / `make track`):
#   scripts/make-diff.sh [major|minor|patch]
#   scripts/make-diff.sh [1.0.0|0.1.0|0.0.1]
#   scripts/make-diff.sh vX.Y.Z          # explicit base tag
#   scripts/make-diff.sh vX.Y.Z vA.B.C   # two releases against each other
#
# With one (or no) argument the current working tree is compared against a
# release, selected by granularity:
#   (none) / patch / 0.0.1  -> latest tag of any kind
#   minor  / 0.1.0          -> latest vX.Y.0 (last minor milestone)
#   major  / 1.0.0          -> latest vX.0.0 (last major milestone)
#
# With two arguments the working tree is not involved at all: both sides come
# from tagged releases. The order given does not matter, the older tag is always
# the base (its text renders as removed) and the newer one the target.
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
sel2="${2:-}"
pick() { git tag -l "$1" --sort=-v:refname | head -n1; }

# Turn a selector (granularity word or explicit tag) into a tag name.
resolve() {
  case "$1" in
    major | 1.0.0) pick 'v[0-9]*.0.0' ;;
    minor | 0.1.0) pick 'v[0-9]*.[0-9]*.0' ;;
    patch | 0.0.1 | "") pick 'v[0-9]*' ;;
    v*) printf '%s\n' "$1" ;;
    *)
      echo "error: unknown selector '$1' (use major|minor|patch, 1.0.0|0.1.0|0.0.1, or vX.Y.Z)" >&2
      return 2
      ;;
  esac
}

require_tag() {
  if [[ -z "$1" ]]; then
    echo "error: no matching release tag found for '${2:-patch}'. Run 'make release' first." >&2
    exit 3
  fi
  if ! git rev-parse -q --verify "refs/tags/$1" >/dev/null; then
    echo "error: tag '$1' does not exist." >&2
    exit 3
  fi
}

# target="" means "the current working tree".
target=""
if [[ -n "$sel2" ]]; then
  a=$(resolve "$sel")
  b=$(resolve "$sel2")
  require_tag "$a" "$sel"
  require_tag "$b" "$sel2"
  if [[ "$a" == "$b" ]]; then
    echo "error: both selectors resolve to $a; nothing to diff." >&2
    exit 2
  fi
  # Oldest release is always the base, so the argument order is irrelevant.
  base=$(git tag -l "$a" "$b" --sort=v:refname | head -n1)
  target=$(git tag -l "$a" "$b" --sort=v:refname | tail -n1)
  echo ">> diffing release $base against release $target"
else
  base=$(resolve "$sel")
  require_tag "$base" "$sel"
  echo ">> diffing working tree against release $base"
fi

work=$(mktemp -d)
keep_work="${KEEP:-0}"
cleanup() { [[ "$keep_work" == 1 ]] || rm -rf "$work"; }
trap cleanup EXIT
[[ "$keep_work" == 1 ]] && echo ">> KEEP=1: work dir preserved at $work"
old="$work/old"
new="$work/new"
mkdir -p "$old" "$new"

# Submodule paths, needed twice below: their content is absent from `git archive`
# of the main repo, and they must be excluded from the diff (see prune).
subpaths=()
while read -r _ path; do
  [[ -n "$path" ]] && subpaths+=("$path")
done < <(git config -f "$root/.gitmodules" --get-regexp 'submodule\..*\.path' 2>/dev/null)

# Restore each submodule's working files into an extracted tree: at the commit
# the given tag pins if that commit is available locally, otherwise from the
# current checkout.
populate_submodules() {
  local ref="$1" dest="$2" p sha
  for p in "${subpaths[@]:-}"; do
    [[ -n "$p" ]] || continue
    mkdir -p "$dest/$p"
    if sha=$(git rev-parse -q --verify "$ref:$p" 2>/dev/null) &&
      git -C "$root/$p" cat-file -e "$sha^{commit}" 2>/dev/null; then
      git -C "$root/$p" archive "$sha" | tar -x -C "$dest/$p"
    else
      echo ">> submodule $p: commit for $ref unavailable, using current checkout" >&2
      rsync -a --exclude='.git' "$root/$p/" "$dest/$p/"
    fi
  done
}

# OLD: exactly the tagged source, plus each submodule at the commit the tag pins, so
# the chapter text that lives in a submodule can be diffed like the rest.
git archive "$base" | tar -x -C "$old"
populate_submodules "$base" "$old"

if [[ -n "$target" ]]; then
  # NEW: the other tagged release, plus submodule content so it can compile.
  git archive "$target" | tar -x -C "$new"
  populate_submodules "$target" "$new"
else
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
fi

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

# Submodules are absent from `git archive` of the main repo (populate_submodules
# restores them on both sides). The main loop prunes them: a submodule holds scripts,
# archives and old drafts that are not part of the thesis. Only the files the thesis
# \input{}s from a submodule are diffed, in the second loop below.
prune=()
for path in "${subpaths[@]:-}"; do
  [[ -n "$path" ]] && prune+=(-path "./$path" -prune -o)
done

cp "$new/thesis.tex" "$work/thesis.new-before-latexdiff.tex"

cd "$new"
# The chapter text that lives in a submodule (chapter 3 pulls its abstract and body in
# with \input{}) is diffed against the same file at the commit the base tag pins. The
# list is collected first, while the \input lines are still unmarked.
sub_inputs=()
for path in "${subpaths[@]:-}"; do
  [[ -n "$path" ]] || continue
  while IFS= read -r name; do
    rel="${name%.tex}.tex"
    [[ -f "$new/$rel" ]] && sub_inputs+=("./$rel")
  done < <(find . "${prune[@]}" -type f -name '*.tex' -print0 |
    xargs -0 grep -hoE '\\input\{'"$path"'/[^}]+\}' 2>/dev/null | sed -E 's/^\\input\{//; s/\}$//' | sort -u)
done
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

# Second loop: the submodule inputs found above.
for f in "${sub_inputs[@]:-}"; do
  [[ -n "$f" ]] || continue
  rel="${f#./}"
  src="$old/$rel"
  [[ -f "$src" ]] || src="$empty"
  if latexdiff "${ldopts[@]}" "$src" "$f" >"$f.__diff__" 2>>"$work/latexdiff.log"; then
    mv "$f.__diff__" "$f"
    echo ">> diffed submodule input $rel"
  else
    echo "warning: latexdiff failed on $rel (keeping current version)" >&2
    diff_fail=1
    rm -f "$f.__diff__"
  fi
done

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
#  4. Mark the short caption in \caption[short]{long}. latexdiff only marks the
#     long argument, but the short one is what the List of Figures and List of
#     Tables print, so a new or retitled float stayed black there. When the bold
#     title that opens the long argument carries added text, wrap the short one
#     in \DIFaddFL as well (skipped if it is already marked).
{ find . "${prune[@]}" -type f -name '*.tex' ! -name '_*_build.tex' -print0
  for f in "${sub_inputs[@]:-}"; do [[ -n "$f" ]] && printf '%s\0' "$f"; done; } |
  xargs -0 perl -0777 -pi -e '
    s/\\uwave\{#1\}/#1/g;
    s/\\DIF(?:add|del)(?:FL)?\{\s*\\chapteropenermotif\s*\}/\\chapteropenermotif/g;
    s/(^%DIFDELCMD[^\n]*\n)(?:[ \t]*\n)+(?=%DIFDELCMD)/$1/gm;
    s#\\caption\[((?:[^\[\]{}]|(\{(?:[^{}]|(?2))*\}))*)\]\{(\\textbf(\{(?:[^{}]|(?4))*\}))#
      my ($short, $long) = ($1, $3);
      ($long =~ /\\DIFadd/ and $short !~ /\\DIF/)
        ? "\\caption[\\DIFaddFL{$short}]{$long" : "\\caption[$short]{$long"
    #ge;
  '

# latexdiff only sees text, so a figure whose image file was redrawn without a
# caption change would go unmarked. Frame in blue every figure whose file differs
# (by MD5) from the base release, or is new.
# Gitignored (generated) images are absent from the release, so only tracked
# files can count as new; the list says which those are.
if [[ -n "$target" ]]; then
  git -C "$root" ls-tree -r --name-only "$target" >"$work/tracked.txt"
else
  git -C "$root" ls-files >"$work/tracked.txt"
fi
python3 -I "$root/scripts/frame-changed-graphics.py" "$old" "$new" "$work/tracked.txt"

# The List of Abbreviations is built from \newacronym entries in the preamble of
# thesis.tex, which latexdiff does not mark: colour the added entries, strike the
# removed ones.
python3 -I "$root/scripts/mark-changed-acronyms.py" "$old/thesis.tex" "$work/thesis.new-before-latexdiff.tex" "$new/thesis.tex"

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

out="$root/thesis-diff-${base}${target:+-to-${target}}.pdf"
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
