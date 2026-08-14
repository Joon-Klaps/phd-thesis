#!/usr/bin/env python3
"""Convert thesis chapters to .docx for reviewers who work in Word.

The .docx is a one-way, disposable review surface. Nothing is ever converted
back: reviewers comment in Word, and `scripts/docx-comments.py` harvests those
comments into `reviews/`. The .tex sources stay the single source of truth.

Usage:
    .venv/bin/python scripts/tex-to-docx.py                 # every prose part
    .venv/bin/python scripts/tex-to-docx.py intro ch1       # named parts only
    .venv/bin/python scripts/tex-to-docx.py --list
"""

import argparse
import functools
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Parts in thesis.tex reading order. Each entry is (key, tex path, image dirs).
PARTS = [
    ("preface", "chapters/00_preface/00_preface.tex", []),
    ("abstract-nl", "chapters/01_abstract_nl/01_abstract_nl.tex", []),
    ("abstract", "chapters/01_abstract/01_abstract.tex", []),
    ("intro", "chapters/02_introduction/02_introduction.tex",
     ["chapters/02_introduction/image"]),
    ("ch1", "chapters/03_chapters/chapter1/chapter1.tex",
     ["chapters/03_chapters/chapter1/image"]),
    ("ch2", "chapters/03_chapters/chapter2/chapter2.tex",
     ["chapters/03_chapters/chapter2/image",
      "chapters/03_chapters/chapter2/nf-core-viralmetagenome-manuscript/Fig"]),
    ("ch3", "chapters/03_chapters/chapter3/chapter3.tex",
     ["chapters/03_chapters/chapter3/image"]),
    ("discussion", "chapters/04_discussion/04_discussion.tex",
     ["chapters/04_discussion/image"]),
    ("conclusion", "chapters/05_conclusion/05_conclusion.tex", []),
    ("appendix-ch1", "chapters/06_appendixes/appendix_ch1/appendix_ch1.tex", []),
    # The chapter 2 appendix shows the submodule's supplementary figures, which
    # live with the manuscript rather than beside the appendix.
    ("appendix-ch2", "chapters/06_appendixes/appendix_ch2/appendix_ch2.tex",
     ["chapters/06_appendixes/appendix_ch2/image",
      "chapters/03_chapters/chapter2/nf-core-viralmetagenome-manuscript/Fig"]),
    ("appendix-ch3", "chapters/06_appendixes/appendix_ch3/appendix_ch3.tex",
     ["chapters/06_appendixes/appendix_ch3/image"]),
    ("appendix-ai", "chapters/06_appendixes/appendix_ai/appendix_ai.tex",
     ["chapters/06_appendixes/appendix_ai/image"]),
]

# Raster formats Word displays natively, in order of preference.
RASTER = (".png", ".jpg", ".jpeg")
# Formats that need converting first. Word cannot show PDF or SVG inline.
CONVERTIBLE = (".pdf", ".svg", ".webp")
# Longest edge, in pixels, for any figure placed in the .docx.
MAX_PX = 1600
# Rasters bigger than this get downscaled rather than embedded as they are.
MAX_RASTER_BYTES = 700_000

# Thesis-specific macros that carry layout, not content. Pandoc would either
# drop them silently or spill their arguments into the text as a stray
# paragraph, so they are removed before conversion.
DROP_MACROS = [
    r"\\closechapteropener",
    r"\\chapteropenermotif(\[[^\]]*\])?",
    r"\\chapternomotif",
    r"\\nextchaptermotif\{[^}]*\}",
    r"\\graphicspath\{(?:[^{}]|\{[^{}]*\})*\}",
    r"\\glsresetall",
    r"\\clearpage",
    r"\\newpage",
]


def strip_comments(tex: str) -> str:
    """Remove LaTeX % comments, keeping escaped \\% intact.

    Joon's working notes live in % comments. A reviewer must never see them,
    and pandoc passes some of them through, so they go first.
    """
    out = []
    for line in tex.split("\n"):
        cut = None
        for i, ch in enumerate(line):
            if ch == "%" and (i == 0 or line[i - 1] != "\\"):
                cut = i
                break
        out.append(line if cut is None else line[:cut])
    return "\n".join(out)


def display(path: Path) -> str:
    """Repo-relative path where possible, absolute when --outdir points away."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


@functools.lru_cache(maxsize=1)
def label_map() -> dict[str, str]:
    """Label -> the text \\autoref would print, e.g. `ch:guinea` -> `Chapter 4`.

    Pandoc has no notion of \\autoref, so it emits the raw `[ch:guinea]`, which
    reads to a reviewer as a broken reference. LaTeX has already worked out both
    the number and the kind of thing each label points at, and left them in the
    per-chapter .aux files as
    `\\newlabel{ch:guinea}{{4}{89}{title}{chapter.4}{}}`. The fourth group names
    the counter, which is what turns a bare number into `Chapter 4`.
    """
    prefixes = {"chapter": "Chapter", "section": "Section",
                "subsection": "Section", "subsubsection": "Section",
                "figure": "Figure", "table": "Table", "equation": "Equation"}
    out: dict[str, str] = {}
    for aux in sorted(ROOT.glob("chapters/**/*.aux")) + sorted(ROOT.glob("*.aux")):
        text = aux.read_text(encoding="utf-8", errors="replace")
        for label, number, anchor in re.findall(
                r"\\newlabel\{([^}]*)\}\{\{([^{}]*)\}\{[^{}]*\}"
                r"\{(?:[^{}]|\{[^{}]*\})*\}\{([^.}]*)[.}]", text):
            prefix = prefixes.get(anchor)
            if prefix and number:
                out[label] = f"{prefix} {number}"
    return out


def resolve_autorefs(tex: str, labels: dict[str, str],
                     warnings: list[str]) -> str:
    """Replace \\autoref{label} with the text it renders to in the PDF."""
    def sub(m: re.Match) -> str:
        label = m.group(1).strip()
        if label in labels:
            return labels[label]
        warnings.append(f"unresolved \\autoref{{{label}}} "
                        "(build the thesis first so the .aux files are current)")
        return "the relevant chapter"

    return re.sub(r"\\autoref\s*\{([^}]*)\}", sub, tex)


def bib_key_map() -> dict[str, str]:
    """Lowercased citation key -> the key as spelled in allpapers.bib."""
    bib = ROOT / "allpapers.bib"
    if not bib.exists():
        return {}
    keys = re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,",
                      bib.read_text(encoding="utf-8", errors="replace"))
    return {k.lower(): k for k in keys}


def fix_citation_case(tex: str, keymap: dict[str, str]) -> str:
    """Match each cited key to the bib's own capitalisation.

    BibTeX resolves keys case-insensitively, so the thesis builds even where a
    \\citep disagrees with the entry on case. Pandoc's citeproc is strict and
    would render those as unresolved, so they are normalised here rather than
    edited in the thesis, where they are not actually wrong.
    """
    def fix_group(m: re.Match) -> str:
        keys = [k.strip() for k in m.group(2).split(",")]
        fixed = [keymap.get(k.lower(), k) for k in keys]
        return f"{m.group(1)}{{{','.join(fixed)}}}"

    return re.sub(r"(\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*)\{([^}]*)\}",
                  fix_group, tex)


def expand_inputs(tex: str, base: Path, depth: int = 0) -> str:
    """Inline \\input and \\include so later rewriting sees the whole chapter.

    Pandoc expands these itself, but only after this script has finished
    rewriting figure paths, so an \\input-ed file's figures would otherwise
    never be resolved. Chapter 2 pulls its entire body in from the
    nf-core/viralmetagenome submodule this way.
    """
    if depth > 5:
        return tex

    def replace(m: re.Match) -> str:
        name = m.group(2).strip()
        candidates = [ROOT / name, base / name]
        if not name.endswith(".tex"):
            candidates += [ROOT / f"{name}.tex", base / f"{name}.tex"]
        for path in candidates:
            if path.is_file():
                inner = strip_comments(path.read_text(encoding="utf-8"))
                return expand_inputs(inner, path.parent, depth + 1)
        return ""

    return re.sub(r"\\(input|include)\s*\{([^}]*)\}", replace, tex)


def render_tikz(body: str, cache: Path, tag: str) -> Path | None:
    """Compile one tikzpicture on its own and rasterise it.

    Pandoc cannot read TikZ. Left alone it emits a figure wrapper with an empty
    row, which is invalid OOXML and makes Word refuse the whole file, so these
    are turned into ordinary images before pandoc ever sees them.
    """
    import hashlib

    digest = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
    out = cache / f"tikz-{tag}-{digest}.png"
    if out.exists():
        return out

    preamble = "\n".join(
        line for line in (ROOT / "thesis.tex").read_text(encoding="utf-8").splitlines()
        if line.strip().startswith(("\\usetikzlibrary", "\\definecolor")))

    work = cache / "tikz"
    work.mkdir(parents=True, exist_ok=True)
    src = work / f"{digest}.tex"
    src.write_text(
        "\\documentclass[border=6pt]{standalone}\n"
        "\\usepackage{tikz}\n\\usepackage{amsmath,amssymb}\n"
        f"{preamble}\n"
        "\\begin{document}\n" + body + "\n\\end{document}\n",
        encoding="utf-8")

    build = subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
         "-output-directory", str(work), str(src)],
        capture_output=True, cwd=ROOT)
    pdf = src.with_suffix(".pdf")
    if build.returncode != 0 or not pdf.exists():
        return None

    render = subprocess.run(
        ["pdftoppm", "-png", "-r", "200", "-singlefile", str(pdf),
         str(out.with_suffix(""))], capture_output=True)
    return out if render.returncode == 0 and out.exists() else None


def replace_tikz(tex: str, cache: Path, tag: str, warnings: list[str]) -> str:
    """Swap every tikzpicture for a rendered image, or drop it if it will not build."""
    def sub(m: re.Match) -> str:
        image = render_tikz(m.group(0), cache, tag)
        if image is None:
            warnings.append("a TikZ diagram would not compile and was dropped")
            return "\\textit{[diagram omitted]}"
        return f"\\includegraphics[width=\\textwidth]{{{image}}}"

    return re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", sub, tex,
                  flags=re.S)


# Box commands that only centre or scale their content. The number is how many
# arguments come before the content group.
BOX_WRAPPERS = {"makebox": 0, "centerline": 0, "scalebox": 1, "resizebox": 2,
                "adjustbox": 1}


def unwrap_boxes(tex: str) -> str:
    """Remove sizing/centring boxes, keeping their content.

    \\makebox[\\textwidth][c]{...} around a tabular stops pandoc parsing the
    table entirely: it silently yields a table with no rows, which then becomes
    invalid OOXML. The box only affects print layout, so it is dropped.
    """
    for name, pre_args in BOX_WRAPPERS.items():
        pattern = re.compile(r"\\" + name + r"\*?")
        while True:
            m = pattern.search(tex)
            if not m:
                break
            i = m.end()
            # Skip optional [..] arguments and any mandatory ones that precede
            # the content group.
            consumed = 0
            while i < len(tex):
                while i < len(tex) and tex[i] in " \t\n":
                    i += 1
                if i < len(tex) and tex[i] == "[":
                    close = tex.find("]", i)
                    if close == -1:
                        break
                    i = close + 1
                elif i < len(tex) and tex[i] == "{" and consumed < pre_args:
                    i = skip_balanced(tex, i)
                    consumed += 1
                else:
                    break
            if i >= len(tex) or tex[i] != "{":
                # Not the shape we expected; neutralise the command and move on.
                tex = tex[:m.start()] + tex[m.end():]
                continue
            end = skip_balanced(tex, i)
            tex = tex[:m.start()] + tex[i + 1:end - 1] + tex[end:]
    return tex


def skip_balanced(tex: str, start: int) -> int:
    """Index just past the balanced {...} group starting at `start`."""
    depth = 0
    for j in range(start, len(tex)):
        if tex[j] == "{":
            depth += 1
        elif tex[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return len(tex)


def fix_column_types(tex: str) -> str:
    """Rewrite thesis column types into ones pandoc understands.

    thesis.tex defines L{width} as a ragged-right p{width}. Pandoc does not read
    \\newcolumntype, so a spec containing L{3cm} defeats its table parser and it
    emits an empty table, which Word then rejects.
    """
    def spec(m: re.Match) -> str:
        return m.group(1) + re.sub(r"[LCR]\{([^}]*)\}", r"p{\1}", m.group(2)) + "}"

    return re.sub(r"(\\begin\{(?:tabular|tabularx|longtable)\}(?:\[[^\]]*\])?"
                  r"(?:\{[^{}]*\})?\{)([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}",
                  spec, tex)


def convert_image(src: Path, cache: Path) -> Path | None:
    """Rasterise a PDF/SVG/WEBP figure into the cache dir, returning the PNG."""
    cache.mkdir(parents=True, exist_ok=True)
    dst = cache / (src.stem + ".png")
    # A previous run may have re-encoded the render as JPEG (see below), so
    # both extensions count as a cache hit.
    for cached in (dst, dst.with_suffix(".jpg")):
        if cached.exists() and cached.stat().st_mtime >= src.stat().st_mtime:
            return cached

    # Width is capped so a chapter full of vector figures still emails. At
    # MAX_PX a full-page figure is about 130 dpi on paper: comfortably legible
    # on screen, and roughly a hundredth the file size of a 200 dpi render.
    if src.suffix == ".pdf" and shutil.which("pdftoppm"):
        # -singlefile makes pdftoppm write dst exactly, with no page suffix.
        cmd = ["pdftoppm", "-png", "-scale-to-x", str(MAX_PX), "-scale-to-y", "-1",
               "-singlefile", str(src), str(dst.with_suffix(""))]
    elif shutil.which("magick"):
        cmd = ["magick", "-density", "150", str(src),
               "-resize", f"{MAX_PX}x{MAX_PX}>", "-strip", str(dst)]
    else:
        return None

    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0 or not dst.exists():
        return None

    return to_jpeg_if_large(dst)


def to_jpeg_if_large(png: Path) -> Path:
    """Re-encode an oversized PNG as JPEG, replacing it.

    Dense figures (maps, photographs, scanned forms) stay in the megabytes as
    PNG even after downscaling. Line art normally lands under the threshold and
    is left lossless.
    """
    if png.suffix.lower() != ".png" or png.stat().st_size <= MAX_RASTER_BYTES:
        return png
    if not shutil.which("magick"):
        return png

    jpg = png.with_suffix(".jpg")
    result = subprocess.run(
        ["magick", str(png), "-background", "white", "-flatten",
         "-quality", "82", str(jpg)], capture_output=True)
    if result.returncode != 0 or not jpg.exists():
        return png
    png.unlink()
    return jpg


def shrink_raster(src: Path, cache: Path) -> Path:
    """Downscale an oversized PNG/JPEG so the .docx stays emailable."""
    if src.stat().st_size <= MAX_RASTER_BYTES or not shutil.which("magick"):
        return src

    cache.mkdir(parents=True, exist_ok=True)
    dst = cache / (src.stem + "-small" + src.suffix)
    for cached in (dst, dst.with_suffix(".jpg")):
        if cached.exists() and cached.stat().st_mtime >= src.stat().st_mtime:
            return cached

    result = subprocess.run(
        ["magick", str(src), "-resize", f"{MAX_PX}x{MAX_PX}>", "-strip", str(dst)],
        capture_output=True)
    if result.returncode != 0 or not dst.exists():
        return src
    return to_jpeg_if_large(dst)


def resolve_image(name: str, dirs: list[Path], cache: Path) -> Path | None:
    """Find a Word-displayable file for an \\includegraphics argument.

    LaTeX resolves extensions itself, so the .tex usually names a figure with
    no suffix. Prefer an existing raster; fall back to rasterising the vector.
    """
    stem = Path(name)
    candidates = [stem] if stem.suffix else []
    candidates += [stem.with_suffix(ext) for ext in RASTER + CONVERTIBLE]

    for d in dirs:
        for cand in candidates:
            path = d / cand
            if not path.exists():
                continue
            if path.suffix.lower() in RASTER:
                return shrink_raster(path, cache)
            return convert_image(path, cache)
    return None


def preprocess(tex_path: Path, image_dirs: list[Path], cache: Path,
               keymap: dict[str, str]) -> tuple[str, list[str]]:
    """Rewrite a chapter's LaTeX into something pandoc reads cleanly."""
    tex = strip_comments(tex_path.read_text(encoding="utf-8"))
    tex = expand_inputs(tex, tex_path.parent)
    tex = fix_citation_case(tex, keymap)
    tex = unwrap_boxes(tex)
    tex = fix_column_types(tex)
    warnings: list[str] = []
    tex = replace_tikz(tex, cache, tex_path.stem, warnings)
    tex = resolve_autorefs(tex, label_map(), warnings)

    # \chapterpubinfo{title}{authors}{journal}{year}{doi} is an opener-page
    # layout macro; pandoc dumps all five arguments as one run-on paragraph.
    def pubinfo(m: re.Match) -> str:
        args = re.findall(r"\{((?:[^{}]|\{[^{}]*\})*)\}", m.group(0))
        if len(args) < 5:
            return ""
        return (f"\n\\textit{{Published as: {args[0]}. {args[1]}. "
                f"{args[2]}, {args[3]}. doi:{args[4]}}}\n\n")

    tex = re.sub(r"\\chapterpubinfo(?:\s*\{(?:[^{}]|\{[^{}]*\})*\}){5}",
                 pubinfo, tex)

    for macro in DROP_MACROS:
        tex = re.sub(macro, "", tex)

    # Point every figure at an absolute path to a raster Word can display.
    def fix_graphic(m: re.Match) -> str:
        opts, name = m.group(1) or "", m.group(2).strip()
        resolved = resolve_image(name, image_dirs, cache)
        if resolved is None:
            warnings.append(f"no displayable image for '{name}'")
            return f"\\textit{{[figure omitted: {name}]}}"
        return f"\\includegraphics{opts}{{{resolved}}}"

    tex = re.sub(r"\\includegraphics(\[[^\]]*\])?\{([^}]*)\}", fix_graphic, tex)

    return tex, warnings


def make_reference_doc(cache: Path, line_numbers: bool) -> Path | None:
    """Pandoc's default reference.docx, optionally with Word line numbering on.

    Continuous line numbers give a reviewer who writes prose feedback (rather
    than anchored comments) a way to say exactly where they mean.
    """
    if not line_numbers:
        return None

    import zipfile

    ref = cache / "reference.docx"
    base = cache / "reference-base.docx"
    cache.mkdir(parents=True, exist_ok=True)
    with base.open("wb") as fh:
        subprocess.run(["pandoc", "--print-default-data-file", "reference.docx"],
                       stdout=fh, check=True)

    with zipfile.ZipFile(base) as zin, zipfile.ZipFile(ref, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                lnum = '<w:sectPr><w:lnNumType w:countBy="1" w:restart="continuous"/></w:sectPr>'
                xml = xml.replace("<w:sectPr />", lnum).replace("<w:sectPr/>", lnum)
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    return ref


def stage(part: tuple, cache: Path, keymap: dict[str, str]) -> tuple | None:
    """Preprocess one part and write it to the cache, ready for pandoc."""
    key, tex_rel, img_rels = part
    tex_path = ROOT / tex_rel
    if not tex_path.exists():
        print(f"  skip {key}: {tex_rel} not found")
        return None

    # Some chapters name figures relative to the repo root rather than relying
    # on \graphicspath, so ROOT and the chapter's own dir are searched too.
    image_dirs = [ROOT / d for d in img_rels if (ROOT / d).is_dir()]
    image_dirs += [ROOT, tex_path.parent]
    processed, warnings = preprocess(tex_path, image_dirs, cache, keymap)

    staged = cache / f"{key}.tex"
    staged.write_text(processed, encoding="utf-8")

    for w in warnings:
        print(f"  warn {key}: {w}")
    return staged, image_dirs


def run_pandoc(staged: list[Path], image_dirs: list[Path], out: Path,
               reference: Path | None, toc: bool) -> bool:
    """Convert one or more staged .tex files into a single .docx.

    Passing several inputs at once is what merges the thesis into one document:
    pandoc parses them as one stream, so headings number continuously and
    citeproc emits a single merged reference list at the end.
    """
    seen, resource = set(), [str(ROOT)]
    for d in image_dirs:
        if str(d) not in seen:
            seen.add(str(d))
            resource.append(str(d))

    cmd = [
        "pandoc", "-f", "latex", "-t", "docx",
        "--citeproc", f"--bibliography={ROOT / 'allpapers.bib'}",
        "--metadata", "reference-section-title=References",
        "--resource-path", ":".join(resource),
        "--wrap=none",
        *[str(s) for s in staged], "-o", str(out),
    ]
    if reference:
        cmd += [f"--reference-doc={reference}"]
    if toc:
        # A clickable table of contents is the only practical way to move
        # around a document this long in Word.
        cmd += ["--toc", "--toc-depth=2"]

    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FAIL {out.name}: {result.stderr.strip().splitlines()[:3]}")
        return False

    missing = sorted(set(re.findall(r"citation (\S+) not found", result.stderr)))
    if missing:
        print(f"  warn: citation keys missing from allpapers.bib: {', '.join(missing)}")

    repaired = repair_docx(out)
    if repaired:
        print(f"  note: removed {repaired} empty table wrapper(s) pandoc left behind")

    size = out.stat().st_size / 1e6
    print(f"  ok   {display(out)} ({size:.1f} MB)")
    return True


def repair_docx(path: Path) -> int:
    """Strip tables that contain no cells, and return how many were removed.

    Pandoc wraps a figure it cannot render in a table whose single row has no
    cells. Word treats a cell-less row as unreadable content and refuses to open
    the file at all, so anything this script failed to convert would take the
    whole document down with it. This is the last line of defence: the causes
    are fixed upstream, and this guarantees the output still opens if a new one
    appears.
    """
    import zipfile

    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}

    doc = parts["word/document.xml"].decode("utf-8")
    cleaned, removed = re.subn(
        r"<w:tbl>(?:(?!</w:tbl>).)*?</w:tbl>",
        lambda m: "" if "<w:tc>" not in m.group(0) else m.group(0),
        doc, flags=re.S)
    # subn counts every match, so recount to report only what was dropped.
    removed = len(re.findall(r"<w:tbl>(?:(?!</w:tbl>).)*?</w:tbl>", doc, re.S)) \
        - len(re.findall(r"<w:tbl>(?:(?!</w:tbl>).)*?</w:tbl>", cleaned, re.S))
    if not removed:
        return 0

    parts["word/document.xml"] = cleaned.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(infos[name], data)
    return removed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parts", nargs="*", help="part keys to build (default: all)")
    ap.add_argument("--outdir", default="reviews/word")
    ap.add_argument("--list", action="store_true", help="list part keys and exit")
    ap.add_argument("--no-line-numbers", action="store_true",
                    help="omit Word's continuous line numbering")
    ap.add_argument("--split", action="store_true",
                    help="one .docx per part instead of a single document")
    ap.add_argument("--no-toc", action="store_true",
                    help="omit the table of contents from the combined document")
    args = ap.parse_args()

    if args.list:
        for key, tex, _ in PARTS:
            print(f"{key:12s} {tex}")
        return 0

    if not shutil.which("pandoc"):
        print("pandoc not found (brew install pandoc)", file=sys.stderr)
        return 1

    selected = PARTS
    if args.parts:
        known = {p[0] for p in PARTS}
        unknown = [p for p in args.parts if p not in known]
        if unknown:
            print(f"unknown part(s): {', '.join(unknown)}", file=sys.stderr)
            print(f"known: {', '.join(sorted(known))}", file=sys.stderr)
            return 1
        selected = [p for p in PARTS if p[0] in args.parts]

    outdir = ROOT / args.outdir
    outdir.mkdir(parents=True, exist_ok=True)
    cache = ROOT / ".docx-cache"
    cache.mkdir(exist_ok=True)

    reference = make_reference_doc(cache, not args.no_line_numbers)

    print(f"Converting {len(selected)} part(s) to {args.outdir}/")
    keymap = bib_key_map()
    prepared = [(p[0], stage(p, cache, keymap)) for p in selected]
    prepared = [(key, s) for key, s in prepared if s]
    if not prepared:
        print("nothing to convert", file=sys.stderr)
        return 1

    if args.split:
        ok = sum(run_pandoc([s], dirs, outdir / f"{key}.docx", reference, False)
                 for key, (s, dirs) in prepared)
        target = f'"{args.outdir}/*.docx"'
    else:
        # Parts are staged in thesis reading order, so pandoc concatenates them
        # into one document with the chapters in the right sequence.
        name = "thesis" if len(prepared) == len(PARTS) else "-".join(k for k, _ in prepared)
        out = outdir / f"{name}.docx"
        all_dirs = [d for _, (_, dirs) in prepared for d in dirs]
        ok = int(run_pandoc([s for _, (s, _) in prepared], all_dirs, out,
                            reference, not args.no_toc))
        target = display(out)

    total = len(prepared) if args.split else 1
    print(f"\n{ok}/{total} document(s) built.")
    print("Send to the reviewer. When it comes back with comments:")
    print(f"  make comments DOCX={target} WHO=XX")
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
