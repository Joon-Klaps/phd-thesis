#!/usr/bin/env python3
"""Build the defence crossword from croswords.tsv and write it as LaTeX.

Every row above the first blank line of the TSV goes into the puzzle; rows below it are reserves. The script searches for a compact, connected grid, picks one cell per answer whose letters spell SOLUTION in order, and writes two files next to this script: crossword.tex (clues on a verso, empty grid on the facing recto) and crossword_solution.tex (the filled grid, printed upside down). The search is seeded, so the same TSV always gives the same grid.

Run from the repository root:  python chapters/00_preface/crossword/make_crossword.py
"""

from __future__ import annotations

import csv
import random
import re
import sys
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
TSV = HERE.parent / "croswords.tsv"
SOLUTION = "IT'S DR KLAPS"  # only the letters get a box; a space becomes a gap and an apostrophe is printed between two boxes
SOLUTION_LETTERS = re.sub(r"[^A-Z]", "", SOLUTION)
MAX_SIDE = 15  # cells; 15 cells of 8 mm fill the 120 mm text block
SOLUTION_SCALE = 0.7  # the upside-down solution page is printed smaller than the puzzle
TRIALS = 15000
SEED = 2026

ACROSS, DOWN = (0, 1), (1, 0)  # (row step, column step)


# ---------------------------------------------------------------- reading the clues


@dataclass
class Entry:
    answer: str  # letters only, upper case
    clue: str  # as typed in the TSV


def read_entries(path: Path) -> list[Entry]:
    """Return the rows above the first blank line, skipping the header."""
    entries = []
    with path.open(encoding="utf-8") as handle:
        rows = csv.reader(handle, delimiter="\t")
        header = next(rows)
        clue_col, answer_col = header.index("Clue"), header.index("Answer")
        for row in rows:
            if not any(cell.strip() for cell in row):
                break  # the blank line separates the puzzle from the reserves
            answer = re.sub(r"\(.*\)", "", row[answer_col]).strip().upper()
            entries.append(Entry(answer=re.sub(r"[^A-Z]", "", answer), clue=row[clue_col].strip()))
    return entries


# ---------------------------------------------------------------- building a grid


@dataclass
class Placement:
    entry: Entry
    row: int
    col: int
    step: tuple[int, int]

    def cells(self) -> list[tuple[int, int]]:
        dr, dc = self.step
        return [(self.row + i * dr, self.col + i * dc) for i in range(len(self.entry.answer))]


class Grid:
    """Letters keyed by (row, col) on an unbounded plane, plus the direction(s) of the words through each cell."""

    def __init__(self) -> None:
        self.letters: dict[tuple[int, int], str] = {}
        self.through: dict[tuple[int, int], set[tuple[int, int]]] = {}
        self.placements: list[Placement] = []

    def bounds(self) -> tuple[int, int, int, int]:
        rows = [r for r, _ in self.letters]
        cols = [c for _, c in self.letters]
        return min(rows), max(rows), min(cols), max(cols)

    def crossings(self, p: Placement) -> int | None:
        """Number of existing letters the placement reuses, or None when it breaks a crossword rule."""
        dr, dc = p.step
        word = p.entry.answer
        before = (p.row - dr, p.col - dc)
        after = (p.row + len(word) * dr, p.col + len(word) * dc)
        if before in self.letters or after in self.letters:
            return None  # the word would run on into another one
        shared = 0
        for (r, c), letter in zip(p.cells(), word):
            if (r, c) in self.letters:
                if self.letters[(r, c)] != letter or p.step in self.through[(r, c)]:
                    return None
                shared += 1
            elif (r + dc, c + dr) in self.letters or (r - dc, c - dr) in self.letters:
                return None  # a new letter may not touch a parallel word
        return shared

    def fits(self, p: Placement) -> bool:
        cells = p.cells() + list(self.letters)
        height = max(r for r, _ in cells) - min(r for r, _ in cells) + 1
        width = max(c for _, c in cells) - min(c for _, c in cells) + 1
        return height <= MAX_SIDE and width <= MAX_SIDE

    def place(self, p: Placement) -> None:
        for cell, letter in zip(p.cells(), p.entry.answer):
            self.letters[cell] = letter
            self.through.setdefault(cell, set()).add(p.step)
        self.placements.append(p)

    def candidates(self, entry: Entry) -> list[tuple[int, Placement]]:
        """All legal placements of an entry that cross the grid, with their crossing counts."""
        found = []
        for (r, c), letter in list(self.letters.items()):
            for i, ch in enumerate(entry.answer):
                if ch != letter:
                    continue
                for step in (ACROSS, DOWN):
                    p = Placement(entry, r - i * step[0], c - i * step[1], step)
                    shared = self.crossings(p)
                    if shared and self.fits(p):
                        found.append((shared, p))
        return found


def build(entries: list[Entry], rng: random.Random) -> Grid | None:
    """One greedy attempt: longest word first, then the rest in random order, each where it crosses most."""
    first, *rest = sorted(entries, key=lambda e: -len(e.answer))
    rng.shuffle(rest)
    grid = Grid()
    grid.place(Placement(first, 0, 0, rng.choice((ACROSS, DOWN))))
    waiting = rest
    for _ in range(3):  # words that found no crossing yet get two more chances
        still_waiting = []
        for entry in waiting:
            options = grid.candidates(entry)
            if not options:
                still_waiting.append(entry)
                continue
            best = max(shared for shared, _ in options)
            grid.place(rng.choice([p for shared, p in options if shared == best]))
        waiting = still_waiting
    return None if waiting else grid


def score(grid: Grid) -> float:
    """Reward crossings and filled cells, punish empty area and a lopsided shape."""
    r0, r1, c0, c1 = grid.bounds()
    height, width = r1 - r0 + 1, c1 - c0 + 1
    crossings = sum(1 for dirs in grid.through.values() if len(dirs) == 2)
    return 12 * crossings + 2 * len(grid.letters) - height * width - 4 * abs(height - width)


# ---------------------------------------------------------------- the shaded cells


def pick_solution_cells(grid: Grid) -> list[tuple[int, int]] | None:
    """One cell per letter of SOLUTION, each in a different answer and never on a crossing, spread over the grid."""
    letters = SOLUTION_LETTERS
    owner = {}
    for index, p in enumerate(grid.placements):
        for cell in p.cells():
            if len(grid.through[cell]) == 1:
                owner[cell] = index
    by_letter = {ch: [cell for cell in owner if grid.letters[cell] == ch] for ch in set(letters)}
    best: tuple[float, list] = (-1.0, [])

    def spread(cells):
        return min(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in combinations(cells, 2))

    def search(i, chosen, used_words):
        nonlocal best
        if i == len(letters):
            value = spread(chosen) + 0.01 * sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in combinations(chosen, 2))
            if value > best[0]:
                best = (value, list(chosen))
            return
        for cell in by_letter[letters[i]]:
            if owner[cell] not in used_words:
                chosen.append(cell)
                search(i + 1, chosen, used_words | {owner[cell]})
                chosen.pop()

    search(0, [], frozenset())
    return best[1] or None


# ---------------------------------------------------------------- numbering and LaTeX


def number_grid(grid: Grid) -> dict[tuple[int, int], int]:
    """Standard crossword numbering: every start cell, read row by row."""
    starts = sorted({(p.row, p.col) for p in grid.placements})
    return {cell: n for n, cell in enumerate(starts, 1)}


def roman(n: int) -> str:
    """Roman numeral for the shaded squares, so they never look like the Arabic clue numbers."""
    out = ""
    for value, numeral in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out, n = out + numeral, n - value
    return out


def latex_clue(text: str) -> str:
    text = re.sub(r'"([^"]*)"', r"``\1''", text)
    text = re.sub(r"_+", r"\\rule[-0.2ex]{2em}{0.4pt}", text)  # a run of underscores is a fill-in-the-blank
    text = text.replace("…", r"\ldots{}").replace("&", r"\&").replace("%", r"\%").replace("#", r"\#")
    return text


CELL_STYLE = r"""\tikzset{
  cw cell/.style={draw=thesischarcoal, line width=0.5pt, fill=white},
  cw shaded/.style={draw=thesischarcoal, line width=0.5pt, fill=thesisochre!20},
  cw number/.style={anchor=north west, inner sep=0.8pt, font=\fontsize{5.5}{6}\selectfont, text=thesischarcoal},
  cw key/.style={anchor=south east, inner sep=0.8pt, font=\fontsize{5.5}{6}\selectfont\bfseries, text=thesisochre},
  cw letter/.style={font=\large},
}"""


def tikz_grid(grid: Grid, numbers, shaded, filled: bool) -> str:
    r0, _, c0, _ = grid.bounds()
    key = {cell: i for i, cell in enumerate(shaded, 1)}
    lines = [r"\begin{tikzpicture}[x=8mm, y=8mm]"]
    for (r, c), letter in sorted(grid.letters.items()):
        x, y = c - c0, -(r - r0)
        style = "cw shaded" if (r, c) in key else "cw cell"
        lines.append(rf"  \draw[{style}] ({x},{y}) rectangle ({x + 1},{y - 1});")
        if (r, c) in numbers:
            lines.append(rf"  \node[cw number] at ({x},{y}) {{{numbers[(r, c)]}}};")
        if (r, c) in key:
            lines.append(rf"  \node[cw key] at ({x + 1},{y - 1}) {{{roman(key[(r, c)])}}};")
        if filled:
            lines.append(rf"  \node[cw letter] at ({x + 0.5},{y - 0.5}) {{{letter}}};")
    lines.append(r"\end{tikzpicture}")
    return "\n".join(lines)


def tikz_solution_row(filled: bool) -> str:
    lines = [r"\begin{tikzpicture}[x=8mm, y=8mm]"]
    x, n = 0.0, 0
    for ch in SOLUTION:
        if ch == " ":
            x += 0.5
            continue
        if ch == "'":
            lines.append(rf"  \node[cw letter] at ({x + 0.15},-0.2) {{'}};")
            x += 0.3
            continue
        n += 1
        lines.append(rf"  \draw[cw shaded] ({x},0) rectangle ({x + 1},-1);")
        lines.append(rf"  \node[cw key] at ({x + 1},-1) {{{roman(n)}}};")
        if filled:
            lines.append(rf"  \node[cw letter] at ({x + 0.5},-0.5) {{{ch}}};")
        x += 1
    lines.append(r"\end{tikzpicture}")
    return "\n".join(lines)


def clue_list(grid: Grid, numbers, step) -> str:
    items = sorted((numbers[(p.row, p.col)], p) for p in grid.placements if p.step == step)
    return "\n".join(rf"\cwclue{{{n}}}{{{latex_clue(p.entry.clue)} ({len(p.entry.answer)})}}" for n, p in items)


HEADER = "% !TeX root = ../../../thesis.tex\n% GENERATED by make_crossword.py from ../croswords.tsv. Edit the TSV and rerun the script; edits made here are overwritten.\n"


def write_puzzle(grid: Grid, numbers, shaded) -> str:
    return HEADER + rf"""{CELL_STYLE}
\newcommand{{\cwclue}}[2]{{\par\noindent\hangindent=1.6em\hangafter=1\makebox[1.6em][l]{{\textbf{{#1}}}}#2\par\vspace{{0.6ex}}}}
% Clues on a left-hand page and the grid on the facing right-hand page, so nobody has to turn the page while solving.
\clearpage
\ifodd\value{{page}}\thispagestyle{{empty}}\null\clearpage\fi
% No heading on purpose: the crossword stays out of the table of contents, the bookmarks and the running heads.
\thispagestyle{{empty}}
\vspace*{{\fill}}
\noindent For anyone who needs a break during the defence. I used to hate crosswords, because I had no idea how to spell the words. This one was a piece of cake, since, well, I wrote the answers myself. If we have ever talked about my thesis, you will know most of them; if not, now is a good moment to start reading.

\bigskip
% Across and Down side by side, so the clues fit on the one page that faces the grid.
{{\small\emergencystretch=1em
\noindent\begin{{minipage}}[t]{{0.48\textwidth}}
{{\sffamily\bfseries Across}}\par\medskip
{clue_list(grid, numbers, ACROSS)}
\end{{minipage}}\hfill
\begin{{minipage}}[t]{{0.48\textwidth}}
{{\sffamily\bfseries Down}}\par\medskip
{clue_list(grid, numbers, DOWN)}
\end{{minipage}}\par}}
\vspace*{{\fill}}

\clearpage
\thispagestyle{{empty}}
\vspace*{{\fill}}
\begin{{center}}
{tikz_grid(grid, numbers, shaded, filled=False)}

\vspace{{10mm}}
{tikz_solution_row(filled=False)}
\end{{center}}
\vspace*{{\fill}}
\clearpage
"""


def write_solution(grid: Grid, numbers, shaded) -> str:
    return HEADER + rf"""% Printed upside down after the List of publications, at {SOLUTION_SCALE:.0%} of the puzzle's size.
\clearpage
\thispagestyle{{empty}}
\vspace*{{\fill}}
\begin{{center}}
\rotatebox{{180}}{{\scalebox{{{SOLUTION_SCALE}}}{{\begin{{minipage}}{{\textwidth}}\centering
{{\large Crossword solution}}

\vspace{{6mm}}
{tikz_grid(grid, numbers, shaded, filled=True)}

\vspace{{8mm}}
{tikz_solution_row(filled=True)}
\end{{minipage}}}}}}
\end{{center}}
\vspace*{{\fill}}
\clearpage
"""


# ---------------------------------------------------------------- main


def main() -> int:
    entries = read_entries(TSV)
    missing = [ch for ch in set(SOLUTION_LETTERS) if SOLUTION_LETTERS.count(ch) > sum(e.answer.count(ch) for e in entries)]
    if missing:
        print(f"No answer supplies enough of: {', '.join(sorted(missing))}. Move a reserve with that letter above the blank line.", file=sys.stderr)
        return 1
    rng = random.Random(SEED)
    best, best_score, best_cells = None, float("-inf"), None
    for _ in range(TRIALS):
        grid = build(entries, rng)
        if grid is None or score(grid) <= best_score:
            continue
        cells = pick_solution_cells(grid)
        if cells:
            best, best_score, best_cells = grid, score(grid), cells
    if best is None:
        print("No grid found that spells the solution; raise TRIALS or MAX_SIDE.", file=sys.stderr)
        return 1
    numbers = number_grid(best)
    (HERE / "crossword.tex").write_text(write_puzzle(best, numbers, best_cells), encoding="utf-8")
    (HERE / "crossword_solution.tex").write_text(write_solution(best, numbers, best_cells), encoding="utf-8")
    r0, r1, c0, c1 = best.bounds()
    print(f"{len(entries)} answers, grid {r1 - r0 + 1} x {c1 - c0 + 1}, score {best_score:.0f}")
    for r in range(r0, r1 + 1):
        print(" ".join(best.letters.get((r, c), ".") if (r, c) not in best_cells else best.letters[(r, c)].lower() for c in range(c0, c1 + 1)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
