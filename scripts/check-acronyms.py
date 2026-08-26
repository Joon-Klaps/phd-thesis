#!/usr/bin/env python3
r"""
scripts/check-acronyms.py

Audits the List of Abbreviations. For every ``\newacronym{LABEL}{SHORT}{LONG}``
defined in thesis.tex it counts how often SHORT is really used, so abbreviations
that appear once (or never) can be dropped from the list and written out in full
instead.

What it counts
    - body uses of SHORT in running prose: `LASV`, `(LASV)`, `[LASV]`, `CT-value`
    - figure uses, counted apart from prose: anything inside a figure, table or
      tikzpicture environment, plus every hit in the analysis notebooks, since an
      abbreviation may only ever be visible as an axis label or legend entry
    - a use swallowed by a longer abbreviation does not count: `PCR` inside
      `RT-PCR`, `LFHVG` inside `CRV-LFHVG`, `TNF` inside `TNF-R1`
    - an embedded use does not count either, and is reported with the word that
      swallowed it: `ss` inside `ssRNA`, `CT` inside `CTMC`
    - occurrences of the spelled-out LONG form (case-insensitive)

Which files
    Only the .tex files thesis.tex actually pulls in (\include, \input,
    \includechapter, \includeabstract, ...), plus every .ipynb under chapters/.
    Preambles, comments, citation keys, labels, refs, image paths and macro names
    are masked out first, so `\ss` in `Stra\ss e` is not read as an abbreviation.

Verdicts
    UNUSED         defined but never written anywhere
    SUBSUMED       only ever appears inside a longer abbreviation
    EMBEDDED-ONLY  only ever appears glued into a longer word
    ONCE / RARE    used fewer than --min times in the body text
    FIGURE-ONLY    rare in the body, but present in figures or notebooks

Usage
    python3 scripts/check-acronyms.py              # report
    make acr                                       # same, via the Makefile
    python3 scripts/check-acronyms.py CT LASV      # only these abbreviations
    python3 scripts/check-acronyms.py --all        # show contexts for everything
    python3 scripts/check-acronyms.py --first-use  # + chapters missing the full form
    python3 scripts/check-acronyms.py --undefined  # + capitals with no \newacronym
    python3 scripts/check-acronyms.py --strict     # exit 1 if anything is flagged
"""

import argparse
import bisect
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
THESIS = REPO_ROOT / "thesis.tex"
CHAPTERS_DIR = REPO_ROOT / "chapters"

# Back matter is a list of titles and dates, not thesis prose.
BACKMATTER = {"curriculum", "publications"}

# ------------------------------------------------------------------ tex input

ACRONYM_RE = re.compile(
    r"\\newacronym\s*\{([^{}]*)\}\s*\{([^{}]*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}"
)
# \includechapter{02_introduction} -> chapters/02_introduction/02_introduction.tex
DIR_INCLUDE_RE = re.compile(
    r"\\include(?:chapter|appendix|abstractnl|abstract|prefacenl|preface|cv"
    r"|publications|abbreviations|nomenclature)\s*\{([^{}]+)\}"
)
# \include{chapters/.../chapter1} and \input{...}
PATH_INCLUDE_RE = re.compile(r"\\(?:include|input)\s*\{([^{}]+)\}")

COMMENT_RE = re.compile(r"(?<!\\)%.*")
VERBATIM_RE = re.compile(
    r"\\begin\{(verbatim|lstlisting|minted|Verbatim)\}.*?\\end\{\1\}", re.S
)
ARG = r"\{(?:[^{}]|\{[^{}]*\})*\}"
STRIP_CMD_RE = re.compile(
    r"\\(?:cite[a-zA-Z]*|label|ref|autoref|c?ref|Cref|eqref|pageref|nameref"
    r"|includegraphics|input|include[a-zA-Z]*|url|href|bibliography[a-zA-Z]*"
    r"|graphicspath|newacronym|usepackage|documentclass|gls[a-zA-Z]*"
    r"|acr[a-zA-Z]*|hypersetup|(?:re)?newcommand|lstinputlisting)"
    r"\s*(?:\[[^\]]*\])?\s*(?:" + ARG + r")?\s*(?:" + ARG + r")?\s*(?:" + ARG + r")?"
)
# `\\` is a line break, everything else is a macro name; neither is prose.
MACRO_RE = re.compile(r"\\\\|\\[a-zA-Z@]+")

FLOAT_ENVS = {
    "figure", "figure*", "table", "table*", "tikzpicture", "sidewaysfigure",
    "sidewaystable", "wrapfigure", "algorithm", "longtable", "subfigure",
}
BEGIN_END_RE = re.compile(r"\\(begin|end)\s*\{([^{}]*)\}")

WORD = re.compile(r"[A-Za-z0-9_]")


def blank(chars, start, end):
    for i in range(start, end):
        if chars[i] != "\n":
            chars[i] = " "


def mask_comments(text):
    chars = list(text)
    for m in COMMENT_RE.finditer(text):
        blank(chars, *m.span())
    return "".join(chars)


def mask(text):
    """Blank preamble, comments, citation keys, paths and macro names.

    Offsets are preserved, so line numbers still line up with the file.
    """
    text = mask_comments(text)
    chars = list(text)
    start = text.find(r"\begin{document}")
    if start != -1:
        blank(chars, 0, start)
        text = "".join(chars)
    for pattern in (VERBATIM_RE, STRIP_CMD_RE, MACRO_RE):
        for m in pattern.finditer(text):
            blank(chars, *m.span())
    return "".join(chars)


def float_spans(text):
    """Spans of figure/table/tikz environments, from comment-masked text."""
    spans, stack = [], []
    for m in BEGIN_END_RE.finditer(text):
        kind, env = m.group(1), m.group(2)
        if env not in FLOAT_ENVS:
            continue
        if kind == "begin":
            stack.append(m.start())
        elif stack:
            start = stack.pop()
            if not stack:
                spans.append((start, m.end()))
    return spans


def pretty_chapter(path):
    """Short chapter label for a file below chapters/."""
    try:
        parts = path.relative_to(REPO_ROOT).parts
    except ValueError:
        return path.stem
    if not parts or parts[0] != "chapters":
        return path.stem
    name = parts[1]
    if name in ("03_chapters", "06_appendixes") and len(parts) > 2:
        name = parts[2]
    name = re.sub(r"^\d+_", "", name)
    return name.replace("chapter", "ch").replace("appendix_", "app_")


def resolve(arg, base):
    """Turn an \\include/\\input argument into an existing .tex path."""
    for candidate in (REPO_ROOT / arg, base.parent / arg):
        for p in (candidate, candidate.with_suffix(".tex")):
            if p.suffix == ".tex" and p.is_file():
                return p.resolve()
    return None


def collect_tex(root=THESIS, backmatter=False):
    """Walk the include tree. Returns [(path, chapter, masked, floats), ...]."""
    found, seen = [], set()

    def visit(path, chapter):
        if path in seen or not path.is_file():
            return
        seen.add(path)
        label = chapter or pretty_chapter(path)
        raw = path.read_text(encoding="utf-8", errors="replace")
        if backmatter or label not in BACKMATTER:
            found.append((path, label, mask(raw), float_spans(mask_comments(raw))))
        stripped = COMMENT_RE.sub("", raw)
        for m in DIR_INCLUDE_RE.finditer(stripped):
            child = CHAPTERS_DIR / m.group(1) / f"{m.group(1)}.tex"
            if child.is_file():
                visit(child.resolve(), chapter or pretty_chapter(child))
        for m in PATH_INCLUDE_RE.finditer(stripped):
            child = resolve(m.group(1), path)
            if child:
                visit(child, chapter or pretty_chapter(child))

    visit(root.resolve(), None)
    return found


def collect_notebooks():
    """Markdown and code source of every analysis notebook under chapters/."""
    out = []
    for nb in sorted(CHAPTERS_DIR.rglob("*.ipynb")):
        if any(p in (".venv", ".ipynb_checkpoints", "archive-text") for p in nb.parts):
            continue
        try:
            doc = json.loads(nb.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, OSError):
            continue
        chunks = []
        for cell in doc.get("cells", []):
            if cell.get("cell_type") in ("code", "markdown"):
                src = cell.get("source", [])
                chunks.append("".join(src) if isinstance(src, list) else str(src))
        out.append((nb, pretty_chapter(nb), "\n".join(chunks)))
    return out


# --------------------------------------------------------------- the matching


def classify(text, shorts, floats=()):
    """
    Every occurrence of every SHORT in one file, labelled

        use       a real use of the abbreviation in running prose
        float     a use inside a figure, table or tikzpicture
        part-of   swallowed by a longer abbreviation (`PCR` in `RT-PCR`)
        embedded  glued into a longer word (`ss` in `ssRNA`), reported with it
    """
    spans = {s: [m.span() for m in re.finditer(re.escape(s), text)] for s in shorts}
    clean = defaultdict(list)
    result = defaultdict(list)

    def is_embedded(s, e):
        left = text[s - 1] if s else ""
        right = text[e] if e < len(text) else ""
        return bool((left and WORD.match(left)) or (right and WORD.match(right)))

    for short, hits in spans.items():
        clean[short] = [(s, e) for s, e in hits if not is_embedded(s, e)]

    for short, hits in spans.items():
        for s, e in hits:
            if is_embedded(s, e):
                a, b = s, e
                while a > 0 and WORD.match(text[a - 1]):
                    a -= 1
                while b < len(text) and WORD.match(text[b]):
                    b += 1
                result[short].append(("embedded", s, text[a:b]))
                continue
            swallowed = next(
                (
                    other
                    for other in shorts
                    if other != short
                    and len(other) > len(short)
                    and any(s2 <= s and e2 >= e for s2, e2 in clean[other])
                ),
                None,
            )
            if swallowed:
                result[short].append(("part-of", s, swallowed))
            elif any(fs <= s < fe for fs, fe in floats):
                result[short].append(("float", s, None))
            else:
                result[short].append(("use", s, None))
    return result


def long_form_regex(long):
    body = r"[\s~-]+".join(re.escape(w) for w in long.split())
    return re.compile(r"(?<![A-Za-z])" + body + r"s?(?![A-Za-z])", re.I)


def line_index(text):
    return [m.start() for m in re.finditer(r"\n", text)]


def line_of(index, pos):
    return bisect.bisect_right(index, pos) + 1


def context(raw, pos, width=55):
    start = raw.rfind("\n", 0, pos) + 1
    end = raw.find("\n", pos)
    end = len(raw) if end == -1 else end
    line, col = raw[start:end].strip(), pos - start
    if len(line) > 2 * width:
        line = "..." + line[max(0, col - width) : col + width] + "..."
    return line


# ------------------------------------------------------------------ reporting

STATUSES = ["UNUSED", "SUBSUMED", "EMBEDDED-ONLY", "ONCE", "RARE", "FIGURE-ONLY", "ok"]
CAPS = {"use": 8, "float": 3, "part-of": 3, "embedded": 3}


def build_parser():
    ap = argparse.ArgumentParser(description="Audit the List of Abbreviations.")
    ap.add_argument("only", nargs="*", help="only report on these short forms")
    ap.add_argument("--all", action="store_true", help="show contexts for every entry")
    ap.add_argument("--first-use", action="store_true",
                    help="also flag chapters that never spell the full form out")
    ap.add_argument("--undefined", action="store_true",
                    help="also list capitalised tokens with no \\newacronym entry")
    ap.add_argument("--min", type=int, default=2, metavar="N",
                    help="uses an abbreviation needs to earn its place (default 2)")
    ap.add_argument("--backmatter", action="store_true",
                    help="also scan the CV and publication list")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when an abbreviation is flagged")
    return ap


def main():
    args = build_parser().parse_args()

    entries = [
        (m.group(1), m.group(2), m.group(3))
        for m in ACRONYM_RE.finditer(THESIS.read_text(encoding="utf-8", errors="replace"))
    ]
    shorts = [s for _, s, _ in entries]  # always match against all of them
    if args.only:
        wanted = {o.lower() for o in args.only}
        entries = [e for e in entries if e[0].lower() in wanted or e[1].lower() in wanted]
        if not entries:
            sys.exit(f"No \\newacronym entry matches {', '.join(args.only)}")

    tex_files = collect_tex(backmatter=args.backmatter)
    notebooks = collect_notebooks()
    long_res = {s: long_form_regex(l) for _, s, l in entries}

    hits = defaultdict(list)       # short -> [(kind, where, line, context, token)]
    per_chapter = defaultdict(lambda: defaultdict(int))
    long_hits = defaultdict(lambda: defaultdict(int))

    for path, chapter, text, floats in tex_files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        idx = line_index(text)
        where = path.relative_to(REPO_ROOT)
        for short, found in classify(text, shorts, floats).items():
            for kind, pos, token in found:
                hits[short].append((kind, where, line_of(idx, pos), context(raw, pos), token))
                if kind == "use":
                    per_chapter[short][chapter] += 1
        for short in long_res:
            for _ in long_res[short].finditer(text):
                long_hits[short][chapter] += 1

    for path, chapter, text in notebooks:
        idx = line_index(text)
        where = path.relative_to(REPO_ROOT)
        for short, found in classify(text, shorts).items():
            for kind, pos, _ in found:
                if kind == "use":
                    hits[short].append(("figure", where, line_of(idx, pos), context(text, pos), None))

    rows = []
    for label, short, long in entries:
        kinds = defaultdict(int)
        for kind, *_ in hits[short]:
            kinds[kind] += 1
        body = kinds["use"]
        in_figures = kinds["float"] + kinds["figure"]
        longn = sum(long_hits[short].values())
        if not any(kinds.values()):
            status = "UNUSED"
        elif body == 0 and in_figures == 0 and kinds["part-of"]:
            status = "SUBSUMED"
        elif body == 0 and in_figures == 0:
            status = "EMBEDDED-ONLY"
        elif body < args.min and in_figures:
            status = "FIGURE-ONLY"
        elif body < args.min:
            status = "ONCE" if body == 1 else "RARE"
        else:
            status = "ok"
        rows.append(dict(label=label, short=short, long=long, body=body,
                         figures=in_figures, longn=longn, status=status))

    print(f"Abbreviations defined in thesis.tex: {len(rows)}")
    print(f"Scanned {len(tex_files)} .tex files and {len(notebooks)} notebooks")
    print("USES = running prose, FIG = figures/tables/notebooks, FULL = spelled out\n")

    head = f"{'SHORT':<12}{'USES':>5}{'FIG':>5}{'FULL':>6}  {'CHAPTERS':<34}STATUS"
    print(head)
    print("-" * len(head))
    for r in sorted(rows, key=lambda r: (STATUSES.index(r["status"]), r["body"],
                                         r["short"].lower())):
        chapters = ",".join(
            f"{c}:{n}"
            for c, n in sorted(per_chapter[r["short"]].items(), key=lambda kv: -kv[1])
        ) or "-"
        if len(chapters) > 33:
            chapters = chapters[:30] + "..."
        print(f"{r['short']:<12}{r['body']:>5}{r['figures']:>5}{r['longn']:>6}  "
              f"{chapters:<34}{'' if r['status'] == 'ok' else r['status']}")

    flagged = [r for r in rows if r["status"] != "ok"]
    if flagged:
        print(f"\n{len(flagged)} abbreviation(s) used fewer than {args.min} times "
              f"in running prose\n")
    for r in rows if args.all else flagged:
        print(f"  {r['short']}  ({r['label']}, {r['long']}) -- {r['status']}")
        shown, skipped = defaultdict(int), defaultdict(int)
        rank = {"use": 0, "float": 1, "figure": 2, "part-of": 3, "embedded": 4}
        for kind, where, line, ctx, token in sorted(
            hits[r["short"]], key=lambda h: rank.get(h[0], 5)
        ):
            if shown[kind] >= CAPS.get(kind, 3):
                skipped[kind] += 1
                continue
            shown[kind] += 1
            extra = f" [{token}]" if token else ""
            print(f"      {kind:<10}{where}:{line}{extra}\n                 {ctx}")
        for kind, n in skipped.items():
            print(f"      {kind:<10}... and {n} more")
        if r["longn"]:
            spelled = ", ".join(f"{c}:{n}" for c, n in long_hits[r["short"]].items())
            print(f"      full form written out {r['longn']}x ({spelled})")
        print()

    if args.first_use:
        print("Chapters that use an abbreviation without ever spelling it out")
        print("-" * 62)
        missing = 0
        for _, short, _ in entries:
            for chapter, n in sorted(per_chapter[short].items()):
                if long_hits[short].get(chapter):
                    continue
                first = next((h for h in hits[short] if h[0] == "use"
                              and pretty_chapter(REPO_ROOT / h[1]) == chapter), None)
                where = f"{first[1]}:{first[2]}" if first else ""
                print(f"  {short:<12}{chapter:<14}{n:>3} use(s)   {where}")
                missing += 1
        print(f"\n  {missing} chapter/abbreviation pair(s) with no full form\n")

    if args.undefined:
        known = {s.upper() for s in shorts} | {l.upper() for l, _, _ in entries}
        stop = {"AND", "THE", "FOR", "NOT", "II", "III", "IV", "VI", "VII", "IX",
                "XI", "XII", "PDF", "CSV", "TSV", "JSON", "YAML", "OK"}
        counts, first_seen = defaultdict(int), {}
        token_re = re.compile(r"(?<![A-Za-z0-9\\])[A-Z][A-Z0-9]{1,}(?![A-Za-z0-9])")
        roman_re = re.compile(r"[IVXLC]+")
        accession_re = re.compile(r"[A-Z]{1,2}[0-9]{4,}")
        for path, chapter, text, _ in tex_files:
            covered = [m.span() for s in shorts for m in re.finditer(re.escape(s), text)]
            for m in token_re.finditer(text):
                tok = m.group(0)
                if tok.upper() in known or tok in stop:
                    continue
                if roman_re.fullmatch(tok) or accession_re.fullmatch(tok):
                    continue
                # `SARS` inside `SARS-CoV-2`, `PAI` inside `PAI-1`: already defined
                if any(a <= m.start() and b >= m.end() for a, b in covered):
                    continue
                counts[tok] += 1
                first_seen.setdefault(tok, f"{path.relative_to(REPO_ROOT)}")
        print("Capitalised tokens with no \\newacronym entry (2 or more uses)")
        print("-" * 62)
        for tok, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            if n >= 2:
                print(f"  {tok:<14}{n:>4}   {first_seen[tok]}")
        print()

    bad = ("UNUSED", "SUBSUMED", "EMBEDDED-ONLY", "ONCE", "RARE")
    return 1 if args.strict and any(r["status"] in bad for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
