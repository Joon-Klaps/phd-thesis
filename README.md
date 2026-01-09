# PhD Thesis Template

This is a clean LaTeX template for a PhD thesis at KU Leuven (Arenberg Doctoral School).

## Directory Structure

* `thesis.tex`: Main LaTeX file.
* `Makefile`: Build script.
* `kulphd.cls`: The LaTeX class file for the thesis.
* `chapters/`: Directory containing the content of the thesis.
    * Each chapter has its own folder (e.g., `chapters/introduction/introduction.tex`).
* `allpapers.bib`: Bibliography file.

## Usage

### Building the Thesis

To build the full thesis (PDF), simply run:

```bash
make
```

This will generate `thesis.pdf`.

### Cleaning

To clean up auxiliary files generated during the build process:

```bash
make clean
```

## Customization

1.  **Metadata**: Edit `thesis.tex` to update your name, title, supervisor, jury members, etc.
2.  **Chapters**: Add your content to the files in the `chapters/` directory.
3.  **Bibliography**: Add your references to `allpapers.bib`.
4.  **Glossary**: Add abbreviations and symbols to the glossary section in `thesis.tex`.

## Requirements

*   LaTeX distribution (TeX Live, MacTeX, etc.)
*   `pdflatex`
*   `bibtex`
*   `makeindex`
*   `makeglossaries`

