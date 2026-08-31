#!/usr/bin/env bash
#
# make-turnitin.sh -- build a Turnitin-safe copy of the thesis.
#
# Turnitin fails to generate a Similarity Report ("Your Session Has Expired",
# or "There was an issue loading your Similarity Report") when a submission
# takes too long to process. Their first named cause is dense vector images,
# and the print thesis is full of them: two figures alone (the chapter 1
# decision surface and the chapter 3 phylogeography map) carry ~1.5 million
# path-drawing operations between them, and five more figures are embedded as
# JPEGs at 2500-4000 ppi. Turnitin's own advice is to replace vector images
# with raster ones, which is exactly what this script does -- for the
# submission copy only. thesis.tex, thesis.pdf and the figure sources are
# never touched; the work happens in an isolated copy of the tree.
#
# Two passes:
#   1. Before the build, every figure .pdf whose vector density exceeds
#      MAXOPS path operations is rendered to a PNG at the same basename and
#      the .pdf is deleted. No \includegraphics in this thesis carries an
#      explicit extension, so graphicx falls through .pdf -> .png on its own
#      and the raster is picked up with no edit to any .tex file.
#   2. After the build, Ghostscript downsamples every remaining raster to
#      DPI and recompresses the file.
#
# The text layer is checked after the Ghostscript pass; if it lost more than
# 2% of its words the un-processed build is kept instead, because a submission
# with a damaged text layer is worse than a large one.
#
# Output: thesis-turnitin-<tag>.pdf, where <tag> is the latest git tag, with a
# trailing '+' when HEAD is not exactly that tag or the tree is dirty -- so the
# filename always says which version was uploaded.
#
# Usage: make turnitin
# Env toggles:
#   MAXOPS=25000  path-operation threshold above which a figure is rasterised
#   PXWIDTH=2400  pixel width of a rasterised figure (~500 ppi at 120mm)
#   DPI=300       resolution rasters are downsampled to in the final PDF
#   NOGS=1        skip the Ghostscript pass (rasterise figures only)
#   NOOPEN=1      do not open the resulting PDF
#   KEEP=1        keep the isolated work dir after the build (for debugging)
set -euo pipefail

MAXOPS="${MAXOPS:-25000}"
PXWIDTH="${PXWIDTH:-2400}"
DPI="${DPI:-300}"

root=$(git rev-parse --show-toplevel)
cd "$root"

command -v gs >/dev/null || { echo "error: ghostscript (gs) is required" >&2; exit 2; }
[[ -x .venv/bin/python ]] || { echo "error: .venv/bin/python not found" >&2; exit 2; }

# Version label: the latest tag, marked '+' when the PDF is not exactly it.
tag=$(git describe --tags --abbrev=0 2>/dev/null || echo untagged)
if [[ -n "$(git status --porcelain)" ]] || \
   [[ "$(git rev-parse HEAD)" != "$(git rev-parse "$tag^{commit}" 2>/dev/null || echo none)" ]]; then
  tag="${tag}+"
fi
out="$root/thesis-turnitin-${tag}.pdf"

work=$(mktemp -d)
keep_work="${KEEP:-0}"
cleanup() { [[ "$keep_work" == 1 ]] || rm -rf "$work"; }
trap cleanup EXIT
[[ "$keep_work" == 1 ]] && echo ">> KEEP=1: work dir preserved at $work"

echo ">> building Turnitin copy of $tag in an isolated copy..."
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

# ---- pass 1: rasterise the dense vector figures -----------------------------
# List every figure .pdf in the copy whose path-operation count is over MAXOPS.
# Counted over the page content streams plus nested form XObjects, which is
# where an embedded matplotlib or ggplot figure keeps its geometry.
echo ">> scanning figures for vector density (threshold ${MAXOPS} path ops)..."
dense=$("$root/.venv/bin/python" - "$work" "$MAXOPS" <<'PY'
import glob, os, re, sys
from pypdf import PdfReader
from pypdf.generic import StreamObject

work, maxops = sys.argv[1], int(sys.argv[2])
PATH = re.compile(rb'(?<![A-Za-z0-9])(?:re|m|l|c|v|y)(?![A-Za-z0-9])')

def path_ops(fn):
    ops = 0
    def walk(obj, depth=0):
        nonlocal ops
        o = obj.get_object()
        if not isinstance(o, StreamObject) or o.get("/Subtype") == "/Image":
            return
        try:
            ops += len(PATH.findall(o.get_data()))
        except Exception:
            return
        if depth < 6:
            res = o.get("/Resources")
            if res is not None:
                xo = res.get_object().get("/XObject")
                if xo is not None:
                    for v in xo.get_object().values():
                        walk(v, depth + 1)
    try:
        reader = PdfReader(fn)
    except Exception:
        return 0
    for page in reader.pages:
        try:
            contents = page.get_contents()
            if contents is not None:
                ops += len(PATH.findall(contents.get_data()))
        except Exception:
            pass
        res = page.get("/Resources")
        if res is not None:
            xo = res.get_object().get("/XObject")
            if xo is not None:
                for v in xo.get_object().values():
                    walk(v)
    return ops

for fn in sorted(glob.glob(os.path.join(work, "chapters/**/image/*.pdf"), recursive=True)):
    n = path_ops(fn)
    if n > maxops:
        print(f"{n}\t{fn}")
PY
)

if [[ -z "$dense" ]]; then
  echo "   no figure exceeded the threshold"
else
  while IFS=$'\t' read -r ops fig; do
    [[ -n "$fig" ]] || continue
    # Render at whatever resolution puts PXWIDTH pixels across the figure's
    # own width, so the output is the same size whatever scale it was authored at.
    wpt=$(pdfinfo "$fig" | awk '/^Page size/{print $3; exit}')
    res=$(awk -v px="$PXWIDTH" -v w="$wpt" 'BEGIN{printf "%.2f", px/(w/72.0)}')
    png="${fig%.pdf}.png"
    printf '   rasterising %-46s %10s ops -> %s px @ %s dpi\n' \
      "$(basename "$fig")" "$ops" "$PXWIDTH" "$res"
    gs -q -dNOPAUSE -dBATCH -dSAFER -sDEVICE=png16m -r"$res" \
       -dTextAlphaBits=4 -dGraphicsAlphaBits=4 -o "$png" "$fig"
    rm -f "$fig"
  done <<< "$dense"
fi

# ---- build ------------------------------------------------------------------
cd "$work"
echo ">> compiling..."
# $success_cmd in .latexmkrc opens Skim on the built file; suppress it so the
# throwaway copy in the temp dir is never what gets shown.
# This is a cold build in an empty dir, so it needs more passes than the
# incremental one .latexmkrc is tuned for: pdflatex, bibtex, makeglossaries,
# then several more before the refs and the page numbers stop moving.
latexmk -pdf -e '$success_cmd=""' -e '$max_repeat=8' \
  -pdflatex="pdflatex -interaction=nonstopmode -file-line-error" thesis || true

if [[ ! -f thesis.pdf ]]; then
  echo "error: the Turnitin build produced no PDF." >&2
  tail -n 40 thesis.log 2>/dev/null >&2 || true
  keep_work=1
  echo "       build dir kept for debugging: $work" >&2
  exit 5
fi

words_before=$(pdftotext thesis.pdf - 2>/dev/null | wc -w | tr -d ' ')

# ---- pass 2: downsample the remaining rasters -------------------------------
if [[ "${NOGS:-0}" != 1 ]]; then
  echo ">> downsampling rasters to ${DPI} dpi..."
  gs -q -dNOPAUSE -dBATCH -dSAFER -sDEVICE=pdfwrite \
     -dCompatibilityLevel=1.7 \
     -dDetectDuplicateImages=true \
     -dAutoRotatePages=/None \
     -dEmbedAllFonts=true -dSubsetFonts=true \
     -dDownsampleColorImages=true -dColorImageDownsampleType=/Bicubic \
     -dColorImageResolution="$DPI" -dColorImageDownsampleThreshold=1.0 \
     -dDownsampleGrayImages=true -dGrayImageDownsampleType=/Bicubic \
     -dGrayImageResolution="$DPI" -dGrayImageDownsampleThreshold=1.0 \
     -dDownsampleMonoImages=true -dMonoImageDownsampleType=/Subsample \
     -dMonoImageResolution=$((DPI * 2)) -dMonoImageDownsampleThreshold=1.0 \
     -o thesis-gs.pdf thesis.pdf

  words_after=$(pdftotext thesis-gs.pdf - 2>/dev/null | wc -w | tr -d ' ')
  # Ghostscript rewrites every font it re-embeds. If that damaged the text
  # layer, Turnitin has nothing to match on, so keep the plain build instead.
  keep_gs=$(awk -v a="$words_after" -v b="$words_before" \
    'BEGIN{print (b>0 && a >= b*0.98) ? 1 : 0}')
  if [[ "$keep_gs" == 1 ]]; then
    mv thesis-gs.pdf thesis.pdf
    echo "   text layer intact (${words_after} of ${words_before} words)"
  else
    rm -f thesis-gs.pdf
    echo "   WARNING: Ghostscript pass dropped text (${words_after} vs ${words_before} words)."
    echo "            Keeping the un-processed build; rasterised figures are still applied."
  fi
fi

cp thesis.pdf "$out"

# ---- report -----------------------------------------------------------------
before=$(stat -f%z "$root/thesis.pdf" 2>/dev/null || echo 0)
after=$(stat -f%z "$out")
echo
echo ">> wrote $out"
awk -v b="$before" -v a="$after" 'BEGIN{
  if (b > 0) printf ">> %.1f MB -> %.1f MB (%.0f%% smaller)\n", b/1048576, a/1048576, (1-a/b)*100;
  else       printf ">> %.1f MB\n", a/1048576;
}'
echo ">> pages: $(pdfinfo "$out" | awk '/^Pages/{print $2}'), words: $(pdftotext "$out" - 2>/dev/null | wc -w | tr -d ' ')"

if [[ "${NOOPEN:-0}" != 1 ]]; then
  open "$out" 2>/dev/null || true
fi
