#!/usr/bin/env python3
"""Harvest Word comments and tracked changes from a reviewed .docx.

Companion to scripts/tex-to-docx.py. A reviewer marks up the .docx; this reads
the markup back out into a plain-text review file under reviews/, following the
naming convention in reviews/CLAUDE.md. The .docx itself is then throwaway.

Each comment is reported with the text it was attached to, and, where it can be
found, the line in the .tex source that text came from.

Usage:
    .venv/bin/python scripts/docx-comments.py reviews/word/intro.docx
    .venv/bin/python scripts/docx-comments.py reviews/word/*.docx -o reviews/MK0.3.0.md
"""

import argparse
import re
import sys
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Commands whose arguments are not prose and must not enter the search index.
DROP_WITH_ARG = {
    "citep", "citet", "cite", "citealp", "citeauthor", "citeyear",
    "label", "ref", "autoref", "cref", "eqref", "pageref", "nameref",
    "includegraphics", "input", "include", "bibliography", "gls", "acrshort",
    "newacronym", "index", "nomenclature", "footnotemark",
}

MIN_PHRASE_WORDS = 5


def qn(tag: str) -> str:
    return W + tag


def para_text(node: ET.Element) -> str:
    """Concatenate the visible text of a w:p, including deleted runs."""
    parts = []
    for t in node.iter():
        if t.tag in (qn("t"), qn("delText")) and t.text:
            parts.append(t.text)
        elif t.tag == qn("tab"):
            parts.append(" ")
        elif t.tag == qn("br"):
            parts.append(" ")
    return "".join(parts)


def load_comments(z: zipfile.ZipFile) -> dict:
    """Map comment id -> {author, date, text} from word/comments.xml."""
    if "word/comments.xml" not in z.namelist():
        return {}

    root = ET.fromstring(z.read("word/comments.xml"))
    comments = {}
    for c in root.iter(qn("comment")):
        cid = c.get(qn("id"))
        paras = [para_text(p).strip() for p in c.iter(qn("p"))]
        comments[cid] = {
            "author": c.get(qn("author")) or "unknown",
            "date": (c.get(qn("date")) or "")[:10],
            "text": "\n\n".join(p for p in paras if p),
        }
    return comments


def walk_document(z: zipfile.ZipFile, comments: dict) -> list[dict]:
    """Walk the body in order, collecting comment anchors and tracked changes.

    Word records a comment as a start marker, the commented runs, and an end
    marker, all as siblings in the run stream. Anchor text is therefore whatever
    text is passed between the two markers, which means tracking open ranges
    while walking rather than looking at any single element.
    """
    root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(qn("body"))
    if body is None:
        return []

    entries = []
    open_ranges: dict[str, list[str]] = {}
    seen: set[str] = set()
    heading = None
    in_ins = False
    pending = {"del": [], "ins": []}

    def flush_edit():
        """Emit a tracked-change entry once a run of edits ends."""
        removed = "".join(pending["del"]).strip()
        added = "".join(pending["ins"]).strip()
        pending["del"], pending["ins"] = [], []
        if removed or added:
            entries.append({
                "kind": "edit", "heading": heading,
                "author": None, "date": None,
                "removed": removed, "added": added,
            })

    for node in body.iter():
        tag = node.tag

        if tag == qn("p"):
            style = node.find(f"{qn('pPr')}/{qn('pStyle')}")
            if style is not None and (style.get(qn("val")) or "").startswith("Heading"):
                flush_edit()
                heading = para_text(node).strip() or heading
            continue

        if tag == qn("commentRangeStart"):
            open_ranges.setdefault(node.get(qn("id")), [])

        elif tag == qn("commentRangeEnd"):
            cid = node.get(qn("id"))
            anchor = "".join(open_ranges.pop(cid, [])).strip()
            meta = comments.get(cid, {})
            seen.add(cid)
            entries.append({
                "kind": "comment", "heading": heading, "id": cid,
                "author": meta.get("author", "unknown"),
                "date": meta.get("date", ""),
                "anchor": anchor,
                "text": meta.get("text", ""),
            })

        elif tag == qn("ins"):
            in_ins = True

        elif tag in (qn("t"), qn("delText")):
            text = node.text or ""
            for buf in open_ranges.values():
                buf.append(text)
            if tag == qn("delText"):
                pending["del"].append(text)
            elif in_ins:
                pending["ins"].append(text)
            elif pending["del"] or pending["ins"]:
                # Plain text after an edit closes it off.
                flush_edit()
            in_ins = False

    flush_edit()

    # A comment on a zero-length selection leaves no range markers in the body;
    # keep it anyway, unanchored, so nothing the reviewer wrote is lost.
    for cid, meta in comments.items():
        if cid not in seen:
            entries.append({
                "kind": "comment", "heading": None, "id": cid,
                "author": meta["author"], "date": meta["date"],
                "anchor": "", "text": meta["text"],
            })

    return entries


def audit(z: zipfile.ZipFile, comments: dict, entries: list[dict]) -> tuple[dict, list[str]]:
    """Reconcile what the .docx contains against what the report will say.

    The point is that a silent partial extraction is worse than an obvious
    failure: a reviewer's comment that never reaches the report looks, to
    everyone downstream, exactly like a comment they never wrote. So every
    comment and every tracked edit in the file is accounted for here rather
    than trusted.
    """
    problems: list[str] = []

    emitted_ids = {e["id"] for e in entries if e["kind"] == "comment"}
    missing = sorted(set(comments) - emitted_ids, key=lambda c: (len(c), c))
    for cid in missing:
        who = comments[cid].get("author", "unknown")
        problems.append(f"comment id {cid} by {who} is in the file but not in the report")

    # Footnotes and endnotes are separate parts. The walker only reads the body,
    # so markup placed in a note would otherwise vanish without trace; scanning
    # them here turns that silent loss into a reported one.
    scanned = [p for p in ("word/document.xml", "word/footnotes.xml",
                           "word/endnotes.xml") if p in z.namelist()]

    anchored: set[str] = set()
    raw_edits: list[str] = []
    for part in scanned:
        xml = z.read(part).decode("utf-8", errors="replace")
        anchored |= set(re.findall(r'<w:commentReference w:id="(\d+)"', xml))

        # Tracked changes are merged into runs when adjacent, so counts cannot
        # be compared directly. Check instead that every edited fragment
        # survives somewhere in the report.
        for node in ET.fromstring(xml).iter():
            if node.tag in (qn("ins"), qn("del")):
                text = "".join(t.text or "" for t in node.iter()
                               if t.tag in (qn("t"), qn("delText"))).strip()
                if text:
                    raw_edits.append(text)

    # An anchor pointing at a comment that carries no text means the .docx is
    # inconsistent; report it rather than emitting a blank entry silently.
    for cid in sorted(anchored - set(comments), key=lambda c: (len(c), c)):
        problems.append(f"comment id {cid} is anchored in the text but has no content")

    emitted_edits = " ␟ ".join(
        e.get("removed", "") + " " + e.get("added", "")
        for e in entries if e["kind"] == "edit")
    lost = [t for t in raw_edits if t not in emitted_edits]
    for text in lost[:5]:
        problems.append(f"tracked edit not in the report: {text[:60]!r}")
    if len(lost) > 5:
        problems.append(f"...and {len(lost) - 5} further tracked edits missing")

    counts = {
        "comments_in_file": len(comments),
        "comments_reported": len(emitted_ids),
        "edits_in_file": len(raw_edits),
        "edits_reported": sum(1 for e in entries if e["kind"] == "edit"),
    }
    return counts, problems


def flatten_tex(tex: str) -> tuple[str, list[int]]:
    """Flatten LaTeX to searchable prose, with a char -> source line map.

    Citations, labels and cross-references are dropped with their arguments so
    a phrase that spans one still matches. Formatting commands lose the command
    token but keep their content, which is what the reviewer actually read.
    """
    out: list[str] = []
    lines: list[int] = []
    line = 1
    i, n = 0, len(tex)

    def skip_group(start: int) -> int:
        """Return the index just past a balanced {...} beginning at start."""
        if start >= n or tex[start] != "{":
            return start
        depth, j = 0, start
        while j < n:
            if tex[j] == "{":
                depth += 1
            elif tex[j] == "}":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return n

    while i < n:
        ch = tex[i]

        if ch == "\n":
            line += 1
            out.append(" ")
            lines.append(line)
            i += 1
        elif ch == "%" and (i == 0 or tex[i - 1] != "\\"):
            while i < n and tex[i] != "\n":
                i += 1
        elif ch == "\\":
            m = re.match(r"\\([a-zA-Z]+)\*?", tex[i:])
            if not m:
                i += 2  # an escaped character such as \% or \&
                continue
            name = m.group(1)
            j = i + m.end()
            while j < n and tex[j] in " \t":
                j += 1
            if j < n and tex[j] == "[":  # optional argument
                close = tex.find("]", j)
                j = close + 1 if close != -1 else j
            if name in DROP_WITH_ARG:
                j = skip_group(j)
                line += tex.count("\n", i, j)
            else:
                line += tex.count("\n", i, j)
            i = j
        elif ch in "{}$&~":
            i += 1
        else:
            out.append(ch)
            lines.append(line)
            i += 1

    return "".join(out), lines


def fold(text: str) -> str:
    """Lowercase and strip accents so both sides of a match compare equal.

    The .tex writes accents as commands (\\'e\\'en), which flattening reduces to
    bare letters, while Word holds the composed character (een). Folding both to
    unaccented lowercase is what lets a Dutch or French phrase match at all.
    """
    import unicodedata

    text = (text.replace("’", "'").replace("‘", "'")
                .replace("“", '"').replace("”", '"')
                .replace("–", "-").replace("—", "-")
                .replace(" ", " "))
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


class TexIndex:
    """Searchable, flattened view of the thesis .tex sources."""

    def __init__(self, paths: list[Path]):
        self.entries = []
        for p in paths:
            flat, linemap = flatten_tex(p.read_text(encoding="utf-8"))
            norm, nmap = [], []
            for idx, c in enumerate(flat):
                if c.isspace():
                    if norm and norm[-1] == " ":
                        continue
                    norm.append(" ")
                else:
                    folded = fold(c)
                    # Folding can drop a character entirely (a bare combining
                    # mark), which would desynchronise the line map.
                    norm.append(folded if folded else c.lower())
                nmap.append(linemap[idx])
            self.entries.append((p, "".join(norm), nmap))

    def _find(self, needle: str) -> str | None:
        for path, hay, nmap in self.entries:
            pos = hay.find(needle)
            if pos != -1 and pos < len(nmap):
                return f"{path.relative_to(ROOT)}:{nmap[pos]}"
        return None

    def locate(self, anchor: str) -> str | None:
        """Find where an anchor's longest citation-free phrase lives in the .tex."""
        for phrase in candidate_phrases(anchor):
            words = re.sub(r"\s+", " ", fold(phrase)).strip().split()
            if len(words) < MIN_PHRASE_WORDS:
                continue

            hit = self._find(" ".join(words))
            if hit:
                return hit

            # The whole phrase can fail on a single word the two sides spell
            # differently, so slide a short window along it and take the first
            # window that does match.
            width = MIN_PHRASE_WORDS + 2
            for start in range(0, len(words) - width + 1):
                hit = self._find(" ".join(words[start:start + width]))
                if hit:
                    return hit
        return None


def candidate_phrases(anchor: str) -> list[str]:
    """Longest-first word runs from the anchor, with rendered citations removed.

    Pandoc turns \\citep{Frame1970} into "(Frame et al. 1970)", which has no
    counterpart in the .tex, so those spans are cut before matching.
    """
    text = re.sub(r"\([^()]*\d{4}[^()]*\)", "|", anchor)
    text = re.sub(r"\s*[|]\s*", " | ", text)
    chunks = [c.strip() for c in text.split("|")]
    chunks = [c for c in chunks if len(c.split()) >= MIN_PHRASE_WORDS]
    return sorted(chunks, key=lambda c: -len(c.split()))


def format_report(sources: list[tuple[Path, list[dict]]], index: TexIndex,
                  who: str, version: str, tally: dict, problems: list[str]) -> str:
    total = sum(len(e) for _, e in sources)
    authors = sorted({e["author"] for _, es in sources for e in es
                      if e["kind"] == "comment" and e.get("author")})

    lines = [
        f"# Review from {who} on thesis v{version}",
        "",
        f"Extracted {date.today().isoformat()} from Word markup with "
        "`scripts/docx-comments.py`.",
    ]
    if authors:
        lines.append(f"Comment authors as recorded by Word: {', '.join(authors)}.")
    lines += [
        f"{total} item(s) across {len(sources)} file(s).",
        "",
        f"Completeness: {tally['comments_reported']}/{tally['comments_in_file']} "
        f"comments and {tally['edits_reported']} entries covering "
        f"{tally['edits_in_file']} tracked edit(s) in the source file(s).",
        "",
    ]
    if problems:
        lines += ["> **Incomplete extraction.** The following were found in the "
                  "Word file but are missing from this report:", ""]
        lines += [f"> - {p}" for p in problems]
        lines.append("")

    counter = 0
    for path, entries in sources:
        if not entries:
            continue
        lines += [f"## {path.stem}", "", f"Source document: `{path}`", ""]
        heading = object()
        for e in entries:
            if e["heading"] != heading:
                heading = e["heading"]
                lines += [f"### {heading or 'Untitled section'}", ""]
            counter += 1

            if e["kind"] == "comment":
                stamp = " ".join(x for x in (e["author"], e["date"]) if x)
                lines.append(f"**{counter}.** ({stamp})")
                lines.append("")
                if e["anchor"]:
                    lines += [f"> {e['anchor']}", ""]
                    loc = index.locate(e["anchor"])
                    if loc:
                        lines += [f"`{loc}`", ""]
                lines += [e["text"] or "_(empty comment)_", ""]
            else:
                lines.append(f"**{counter}.** (tracked edit)")
                lines.append("")
                if e["removed"]:
                    lines += [f"- removed: ~~{e['removed']}~~"]
                if e["added"]:
                    lines += [f"- added: **{e['added']}**"]
                lines.append("")
                probe = e["removed"] or e["added"]
                loc = index.locate(probe)
                if loc:
                    lines += [f"`{loc}`", ""]

    if total == 0:
        lines += ["_No comments or tracked changes found in the supplied "
                  "file(s). Check the reviewer saved the .docx with their "
                  "markup rather than accepting or discarding it first._", ""]

    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("docx", nargs="+", type=Path)
    ap.add_argument("-o", "--out", type=Path,
                    help="output .md (default: print to stdout)")
    ap.add_argument("--who", default="reviewer",
                    help="reviewer name for the report header")
    ap.add_argument("--version", default="unreleased",
                    help="thesis version the review was given on")
    args = ap.parse_args()

    tex_paths = [p for p in sorted(ROOT.glob("chapters/**/*.tex"))
                 if "archive-text" not in p.parts]
    index = TexIndex(tex_paths)

    # Arguments are quoted by the Makefile so filenames with spaces survive,
    # which means any wildcard arrives unexpanded and is glob-ed here instead.
    paths: list[Path] = []
    for arg in args.docx:
        if any(ch in str(arg) for ch in "*?["):
            matched = sorted(Path().glob(str(arg)))
            if not matched:
                print(f"no files match: {arg}", file=sys.stderr)
                return 1
            paths.extend(matched)
        else:
            paths.append(arg)

    sources = []
    tally = {k: 0 for k in ("comments_in_file", "comments_reported",
                            "edits_in_file", "edits_reported")}
    problems: list[str] = []
    for path in paths:
        if not path.exists():
            print(f"missing: {path}", file=sys.stderr)
            return 1
        with zipfile.ZipFile(path) as z:
            comments = load_comments(z)
            entries = walk_document(z, comments)
            counts, issues = audit(z, comments, entries)
            sources.append((path, entries))
            for k, v in counts.items():
                tally[k] += v
            problems += [f"{path.name}: {p}" for p in issues]

    report = format_report(sources, index, args.who, args.version, tally, problems)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        found = sum(len(e) for _, e in sources)
        print(f"{found} item(s) -> {args.out}")
        print(f"checked: {tally['comments_reported']}/{tally['comments_in_file']} "
              f"comments, {tally['edits_in_file']} tracked edit(s) covered by "
              f"{tally['edits_reported']} entries")
    else:
        print(report)

    if problems:
        # The report is still written, with the gaps recorded in it, but the
        # non-zero exit stops this passing unnoticed through a make run.
        print("\nINCOMPLETE — not everything in the Word file reached the report:",
              file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
