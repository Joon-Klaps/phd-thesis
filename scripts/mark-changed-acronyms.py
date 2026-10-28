#!/usr/bin/env python3
"""Mark added, changed and removed abbreviations in the List of Abbreviations.

Called by make-diff.sh on the marked-up tree, after latexdiff. The list is printed by
\\glsaddall from the \\newacronym entries in the preamble of thesis.tex, and latexdiff
does not mark anything in a preamble, so the list came out unmarked.

An entry is added when its label is new, and changed when its short or long form
differs; both print in blue. An entry removed since the base release is defined again
for the diff build only and prints in red with a strikethrough.

Usage: mark-changed-acronyms.py OLD_THESIS_TEX NEW_THESIS_TEX_BEFORE_LATEXDIFF THESIS_TEX_TO_PATCH

The second file must be the new thesis.tex as it was before latexdiff ran, which rewrites
the lines that changed and so hides them from the entry parser.
"""
import re
import sys
from pathlib import Path

NEWACRONYM = re.compile(r"^\\newacronym(?:\[[^\]]*\])?\{([^}]+)\}\{([^}]*)\}\{([^}]*)\}.*$", re.M)

PREAMBLE = r"""
% --- inserted by mark-changed-acronyms.py: mark the List of Abbreviations
\makeatletter
@@REMOVED@@
@@MARKS@@
\let\DIF@origglossentryname\glossentryname
\let\DIF@origglossentrydesc\glossentrydesc
\renewcommand*{\glossentryname}[1]{%
  \ifcsdef{DIFacr@removed@#1}{\textcolor{red}{\sout{\DIF@origglossentryname{#1}}}}%
  {\ifcsdef{DIFacr@added@#1}{\textcolor{blue}{\DIF@origglossentryname{#1}}}%
  {\DIF@origglossentryname{#1}}}}
\renewcommand*{\glossentrydesc}[1]{%
  \ifcsdef{DIFacr@removed@#1}{\textcolor{red}{\sout{\DIF@origglossentrydesc{#1}}}}%
  {\ifcsdef{DIFacr@added@#1}{\textcolor{blue}{\DIF@origglossentrydesc{#1}}}%
  {\DIF@origglossentrydesc{#1}}}}
\makeatother
"""


def entries(path: Path) -> dict[str, tuple[str, str, str]]:
    """label -> (short, long, the full \\newacronym line)."""
    text = path.read_text(encoding="utf-8")
    return {m[1]: (m[2], m[3], m[0]) for m in NEWACRONYM.finditer(text)}


def main() -> None:
    old_path, new_path, patch_path = (Path(a) for a in sys.argv[1:4])
    old, new = entries(old_path), entries(new_path)

    added = sorted(label for label in new if label not in old or new[label][:2] != old[label][:2])
    removed = sorted(label for label in old if label not in new)

    marks = "\n".join(f"\\csdef{{DIFacr@added@{label}}}{{}}" for label in added)
    marks += "\n" + "\n".join(f"\\csdef{{DIFacr@removed@{label}}}{{}}" for label in removed)
    removed_defs = "\n".join(old[label][2] for label in removed)

    text = patch_path.read_text(encoding="utf-8")
    block = PREAMBLE.replace("@@REMOVED@@", removed_defs).replace("@@MARKS@@", marks)
    patch_path.write_text(text.replace("\\begin{document}", block + "\\begin{document}", 1),
                          encoding="utf-8")

    print(f">> abbreviations: {len(added)} added or changed, {len(removed)} removed")
    for label in added:
        print(f"   + {label}")
    for label in removed:
        print(f"   - {label}")


if __name__ == "__main__":
    main()
