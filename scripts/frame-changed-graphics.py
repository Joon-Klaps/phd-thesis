#!/usr/bin/env python3
"""Draw a blue frame around every figure whose image file changed since the base release.

Called by make-diff.sh on the marked-up tree, after latexdiff. latexdiff compares
text only (--graphics-markup=none), so a figure redrawn without its caption changing
would not show up in the tracked-changes PDF.

An image counts as changed when its MD5 differs from the file at the same path in the
old tree. A tracked path that is absent from the old tree counts as changed unless its
MD5 already exists elsewhere in the old tree (a moved or renamed file). Untracked
(gitignored, generated) images are absent from every release, so they are compared only
when the old tree happens to hold them. Files inside submodules are skipped, because the
old tree holds no copy of them.

Every \\includegraphics call that resolves to a changed file is replaced by
\\DIFchangedgraphic, defined in the preamble of thesis.tex, which draws the frame on
top of the image without changing its size.

Usage: frame-changed-graphics.py OLD_DIR NEW_DIR TRACKED_LIST [SUBMODULE_PATH ...]
TRACKED_LIST is a file with one git-tracked path per line, relative to the tree root.
"""
import hashlib
import re
import sys
from pathlib import Path

IMAGE_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".svg", ".eps")

INCLUDE = re.compile(r"\\includegraphics(?P<star>\*?)(?P<opts>\[[^\]]*\])?\{(?P<name>[^}]+)\}")
GRAPHICSPATH = re.compile(r"\\graphicspath\{((?:\s*\{[^}]*\}\s*%?\s*)+)\}")

PREAMBLE = r"""
% --- inserted by frame-changed-graphics.py: blue frame on figures whose file changed
\makeatletter
\newcommand{\DIFchangedgraphic}[2][]{%
  \begin{tikzpicture}[baseline=(DIFg.south),inner sep=0pt,outer sep=0pt]
    \node (DIFg) {\includegraphics[#1]{#2}};
    \draw[blue,line width=1.5pt] (DIFg.south west) rectangle (DIFg.north east);
  \end{tikzpicture}}
\makeatother
"""


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def images_under(root: Path, skip: list[Path]):
    for path in root.rglob("*"):
        if path.suffix.lower() in IMAGE_EXTENSIONS and path.is_file():
            if not any(path.is_relative_to(s) for s in skip):
                yield path


def changed_images(old: Path, new: Path, tracked: set[str], skip: list[Path]) -> set[Path]:
    """Paths relative to the tree root of every image that differs from the old tree."""
    old_hashes = {md5(p) for p in images_under(old, [])}
    changed = set()
    for path in images_under(new, skip):
        rel = path.relative_to(new)
        counterpart = old / rel
        if counterpart.is_file():
            if md5(counterpart) != md5(path):
                changed.add(rel)
        elif str(rel) in tracked and md5(path) not in old_hashes:
            changed.add(rel)
    return changed


def search_dirs(tex: Path, text: str, new: Path) -> list[Path]:
    """Directories a bare image name can resolve against, relative to the tree root."""
    here = tex.parent.relative_to(new)
    dirs = [here / "image", here, Path(".")]
    for block in GRAPHICSPATH.findall(text):
        dirs += [Path(d.strip()) for d in re.findall(r"\{([^}]*)\}", block)]
    return dirs


def resolves_to_changed(name: str, dirs: list[Path], changed: set[Path]) -> bool:
    given = Path(name)
    stems = [given] if given.suffix.lower() in IMAGE_EXTENSIONS else [
        given.with_name(given.name + ext) for ext in IMAGE_EXTENSIONS]
    return any(d / s in changed for d in dirs for s in stems)


def frame_in(tex: Path, new: Path, changed: set[Path]) -> int:
    text = tex.read_text(encoding="utf-8")
    dirs = search_dirs(tex, text, new)
    count = 0

    def replace(match: re.Match) -> str:
        nonlocal count
        if match["star"] or not resolves_to_changed(match["name"], dirs, changed):
            return match[0]
        count += 1
        return "\\DIFchangedgraphic%s{%s}" % (match["opts"] or "", match["name"])

    updated = INCLUDE.sub(replace, text)
    if count:
        tex.write_text(updated, encoding="utf-8")
    return count


def main() -> None:
    old, new = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    tracked = set(Path(sys.argv[3]).read_text(encoding="utf-8").splitlines())
    skip = [new / p for p in sys.argv[4:] if p]
    changed = changed_images(old, new, tracked, skip)

    framed = 0
    for tex in new.rglob("*.tex"):
        if tex.name.startswith("_") or any(tex.is_relative_to(s) for s in skip):
            continue
        if tex.name != "thesis.tex" and "\\includegraphics" not in tex.read_text(encoding="utf-8"):
            continue
        framed += frame_in(tex, new, changed)

    preamble_file = new / "thesis.tex"
    text = preamble_file.read_text(encoding="utf-8")
    preamble_file.write_text(text.replace("\\begin{document}", PREAMBLE + "\\begin{document}", 1),
                             encoding="utf-8")

    print(f">> {len(changed)} changed image file(s), {framed} figure(s) framed")
    for rel in sorted(changed):
        print(f"   {rel}")


if __name__ == "__main__":
    main()
