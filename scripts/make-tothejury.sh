#!/usr/bin/env bash
#
# make-tothejury.sh -- build the A4 "to the jury" version of the thesis.
#
# kulphd.cls fixes the page at 160x240mm with a 120x180mm text block
# regardless of this option; `tothejury` only changes what paper the PDF is
# cropped to (A4 media instead of the booklet media), which is what KU
# Leuven's jury-submission format requires. Nothing reflows: same line
# breaks, same page count, just more white margin.
#
# `final` and `tothejury` cannot be combined -- `final` unconditionally sets
# \kulphd@tothejuryfalse regardless of what else is passed -- so this builds
# an isolated copy of the working tree with `final` swapped for `tothejury`
# in thesis.tex, rather than touching the real thesis.tex or thesis.pdf.
#
# Usage: make tothejury
# Env toggles:
#   FAST=1    drop figures for a much faster build (draft graphicx)
#   NOOPEN=1  do not open the resulting PDF
#   KEEP=1    keep the isolated work dir after the build (for debugging)
set -euo pipefail

root=$(git rev-parse --show-toplevel)
cd "$root"

work=$(mktemp -d)
keep_work="${KEEP:-0}"
cleanup() { [[ "$keep_work" == 1 ]] || rm -rf "$work"; }
trap cleanup EXIT
[[ "$keep_work" == 1 ]] && echo ">> KEEP=1: work dir preserved at $work"

echo ">> building A4 jury version in an isolated copy..."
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
  ./ "$work/"

perl -pi -e 's/\[final,/[tothejury,/' "$work/thesis.tex"
if ! grep -q '\[tothejury,' "$work/thesis.tex"; then
  echo "error: could not find '[final,' in thesis.tex to swap for tothejury" >&2
  exit 4
fi

if [[ "${FAST:-0}" == 1 ]]; then
  perl -pi -e 's/(\\documentclass)/\\PassOptionsToPackage{draft}{graphicx}\n$1/' "$work/thesis.tex"
fi

cd "$work"
latexmk -pdf -pdflatex="pdflatex -interaction=nonstopmode -file-line-error" thesis || true

out="$root/thesis-A4.pdf"
if [[ -f thesis.pdf ]]; then
  cp thesis.pdf "$out"
  echo ">> wrote $out"
  if [[ "${NOOPEN:-0}" != 1 ]]; then
    open "$out" 2>/dev/null || true
  fi
else
  echo "error: the A4 build produced no PDF." >&2
  tail -n 40 thesis.log 2>/dev/null >&2 || true
  keep_work=1
  echo "       build dir kept for debugging: $work" >&2
  exit 5
fi
