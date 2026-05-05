MAIN=thesis
LATEX=pdflatex
BIBTEX=bibtex
MAKEINDEX=makeindex
GLOSSARIES=makeglossaries
LATEXMK=latexmk
OPEN_PDF ?= 1

# Automatically find all chapter-level .bib files used to generate allpapers.bib
CHAPTER_BIB_FILES := $(wildcard chapters/**/*.bib)
# Automatically find all .tex files in chapters
TEX_FILES := $(wildcard chapters/**/*.tex chapters/**/**/*.tex)

all: $(MAIN).pdf

thesis: all

# Use latexmk for smart compilation - only runs passes when needed
$(MAIN).pdf: $(MAIN).tex allpapers.bib $(TEX_FILES)
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" $(MAIN)

# Fast incremental builds with latexmk preview mode
watch:
	$(LATEXMK) -pdf -pvc -pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" $(MAIN)

allpapers.bib: scripts/combine-references.py $(CHAPTER_BIB_FILES)
	@echo "Combining reference files into allpapers.bib..."
	.venv/bin/python scripts/combine-references.py

# Quick build targets for individual chapters
# These now use a temporary wrapper file so latexmk receives a real TeX input.
.PHONY: 2 3 4 4.1 4.2 4.3 5 6 chapter-build force watch draft fast

chapter-build:
	@if [ -z "$(INCLUDE)" ]; then echo "Error: INCLUDE is required" >&2; exit 1; fi
	@printf '\\includeonly{%s}\n\\input{$(MAIN)}\n' "$(INCLUDE)" > _chapter_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" -jobname=$(MAIN) _chapter_build.tex
	@rm -f _chapter_build.tex
	@echo "Done!"
	@if [ "$(OPEN_PDF)" = "1" ]; then open $(MAIN).pdf; fi

2:
	@echo "Building ONLY Introduction (chapter 02_introduction)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/02_introduction/02_introduction OPEN_PDF=$(OPEN_PDF)

3:
	@echo "Building ONLY Objectives (chapter 03_objectives)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/03_objectives/03_objectives OPEN_PDF=$(OPEN_PDF)

4.1:
	@echo "Building ONLY Chapter 1 (chapter 04_chapters/chapter1/chapter1)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/04_chapters/chapter1/chapter1 OPEN_PDF=$(OPEN_PDF)

4.2:
	@echo "Building ONLY Chapter 2 (chapter 04_chapters/chapter2/chapter2)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/04_chapters/chapter2/chapter2 OPEN_PDF=$(OPEN_PDF)

4.3:
	@echo "Building ONLY Chapter 3 (chapter 04_chapters/chapter3/chapter3)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/04_chapters/chapter3/chapter3 OPEN_PDF=$(OPEN_PDF)

5:
	@echo "Building ONLY Discussion (chapter 05_discussion)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/05_discussion/05_discussion OPEN_PDF=$(OPEN_PDF)

6:
	@echo "Building ONLY Conclusion (chapter 06_conclusion)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/06_conclusion/06_conclusion OPEN_PDF=$(OPEN_PDF)

# Draft mode - no figures, but full document with bibliography
draft:
	@echo "Building draft (no figures, full bib)..."
	@printf '\\PassOptionsToPackage{draft}{graphicx}\n\\input{$(MAIN)}\n' > _draft_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" -jobname=$(MAIN) _draft_build.tex
	@rm -f _draft_build.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

# Fast writing mode for a single chapter (no figures)
# Usage: make fast CH=2 (for introduction), make fast CH=4.3 (for chapter 3), etc.
fast:
	@echo "Fast build: chapter $(CH), no figures..."
	@case "$(CH)" in \
		2)   inc='chapters/02_introduction/02_introduction' ;; \
		3)   inc='chapters/03_objectives/03_objectives' ;; \
		4.1) inc='chapters/04_chapters/chapter1/chapter1' ;; \
		4.2) inc='chapters/04_chapters/chapter2/chapter2' ;; \
		4.3) inc='chapters/04_chapters/chapter3/chapter3' ;; \
		5)   inc='chapters/05_discussion/05_discussion' ;; \
		6)   inc='chapters/06_conclusion/06_conclusion' ;; \
		*)   echo "Error: specify CH=2|3|4.1|4.2|4.3|5|6" >&2; exit 1 ;; \
	esac; \
	printf "\\\\PassOptionsToPackage{draft}{graphicx}\n\\\\includeonly{$$inc}\n\\\\input{$(MAIN)}\n" > _fast_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" -jobname=$(MAIN) _fast_build.tex
	@rm -f _fast_build.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

force: clean all

references: allpapers.bib

clean:
	$(LATEXMK) -C $(MAIN)
	rm -f *.aux *.log *.toc *.out *.bbl *.blg *.nlo *.nls *.gls *.glo *.glg *.ist *.acn *.acr *.alg *.dvi *.ps *.fls *.fdb_latexmk *.lof *.lot
	rm -f $(MAIN).pdf
