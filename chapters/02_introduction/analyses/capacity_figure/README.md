# capacity_figure: the drawing kit behind Figure 1.20

The thesis figure is built by the cell "Graphical summary of the research chapters (Figure 1.20)" in `../making-images.ipynb`, which writes `../../image/surveillance-capacity.{svg,pdf}`. That cell is the source of the figure; this folder holds the kit it imports.

- `figlib.py`: palette (map colours, teal accent, lilac family), Helvetica text measurement, icon import and recolouring, glyphs (tube, MinION, database, reads, genome, tree, pins, people, variants), arrows (`arrow_between` centres an arrow in a gap), the West Africa map, and `Figure.save`.
- `parts.py`: the pictogram of each chapter and the "What it makes askable" panel.
- `icons_palette.py`: colour mapping of the imported icons; `icons/` holds the downloads and `icons/CREDITS.md` their licences.
