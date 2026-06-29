MAIN=thesis
LATEX=pdflatex
BIBTEX=bibtex
MAKEINDEX=makeindex
GLOSSARIES=makeglossaries
LATEXMK=latexmk
OPEN_PDF ?= 1
PDF_VIEWER := $(shell if [ -d "/Applications/Skim.app" ]; then echo "skim"; else echo "preview"; fi)

define open_or_refresh
	@if [ "$(OPEN_PDF)" = "1" ]; then \
		if [ "$(PDF_VIEWER)" = "skim" ]; then \
			/Applications/Skim.app/Contents/SharedSupport/displayline 0 $(MAIN).pdf 2>/dev/null || open -a Skim $(MAIN).pdf; \
		else \
			open $(MAIN).pdf; \
		fi \
	fi
endef

# Automatically find all chapter-level .bib files used to generate allpapers.bib
CHAPTER_BIB_FILES := $(wildcard chapters/**/*.bib)
# Automatically find all .tex files in chapters
TEX_FILES := $(wildcard chapters/**/*.tex chapters/**/**/*.tex)

all: $(MAIN).pdf

thesis: all

# Use latexmk for smart compilation - only runs passes when needed
$(MAIN).pdf: $(MAIN).tex allpapers.bib $(TEX_FILES)
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" $(MAIN)

# Fast incremental builds with latexmk preview mode with skim
watch:
	$(LATEXMK) -pdf -pvc \
		-pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" \
		$(MAIN)

allpapers.bib: scripts/combine-references.py $(CHAPTER_BIB_FILES)
	@echo "Combining reference files into allpapers.bib..."
	.venv/bin/python scripts/combine-references.py

# Quick build targets for individual chapters
# These now use a temporary wrapper file so latexmk receives a real TeX input.
.PHONY: 2 3.1 3.2 3.3 4 5 chapter-build force watch draft fast

chapter-build:
	@if [ -z "$(INCLUDE)" ]; then echo "Error: INCLUDE is required" >&2; exit 1; fi
	@printf '\\includeonly{%s}\n\\input{$(MAIN)}\n' "$(INCLUDE)" > _chapter_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode -file-line-error" -jobname=$(MAIN) _chapter_build.tex
	@rm -f _chapter_build.tex
	@echo "Done!"
	$(call open_or_refresh)

2:
	@echo "Building ONLY Introduction (chapter 02_introduction)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/02_introduction/02_introduction OPEN_PDF=$(OPEN_PDF)

3.1:
	@echo "Building ONLY Chapter 1 (chapter 03_chapters/chapter1/chapter1)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/03_chapters/chapter1/chapter1 OPEN_PDF=$(OPEN_PDF)

3.2:
	@echo "Building ONLY Chapter 2 (chapter 03_chapters/chapter2/chapter2)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/03_chapters/chapter2/chapter2 OPEN_PDF=$(OPEN_PDF)

3.3:
	@echo "Building ONLY Chapter 3 (chapter 03_chapters/chapter3/chapter3)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/03_chapters/chapter3/chapter3 OPEN_PDF=$(OPEN_PDF)

4:
	@echo "Building ONLY Discussion (chapter 04_discussion)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/04_discussion/04_discussion OPEN_PDF=$(OPEN_PDF)

5:
	@echo "Building ONLY Conclusion (chapter 05_conclusion)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=chapters/05_conclusion/05_conclusion OPEN_PDF=$(OPEN_PDF)

# Draft mode - no figures, but full document with bibliography
draft:
	@echo "Building draft (no figures, full bib)..."
	@printf '\\PassOptionsToPackage{draft}{graphicx}\n\\input{$(MAIN)}\n' > _draft_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" -jobname=$(MAIN) _draft_build.tex
	@rm -f _draft_build.tex
	@echo "Done!"
	$(call open_or_refresh)

# Fast writing mode for a single chapter (no figures)
# Usage: make fast CH=2 (for introduction), make fast CH=3.3 (for chapter 3), etc.
fast:
	@echo "Fast build: chapter $(CH), no figures..."
	@case "$(CH)" in \
		2)   inc='chapters/02_introduction/02_introduction' ;; \
		3.1) inc='chapters/03_chapters/chapter1/chapter1' ;; \
		3.2) inc='chapters/03_chapters/chapter2/chapter2' ;; \
		3.3) inc='chapters/03_chapters/chapter3/chapter3' ;; \
		4)   inc='chapters/04_discussion/04_discussion' ;; \
		5)   inc='chapters/05_conclusion/05_conclusion' ;; \
		*)   echo "Error: specify CH=2|3.1|3.2|3.3|4|5" >&2; exit 1 ;; \
	esac; \
	printf "\\\\PassOptionsToPackage{draft}{graphicx}\n\\\\includeonly{$$inc}\n\\\\input{$(MAIN)}\n" > _fast_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" -jobname=$(MAIN) _fast_build.tex
	@rm -f _fast_build.tex
	@echo "Done!"
	$(call open_or_refresh)

force: clean all

references: allpapers.bib

clean:
	$(LATEXMK) -C $(MAIN)
	rm -f *.aux *.log *.toc *.out *.bbl *.blg *.nlo *.nls *.gls *.glo *.glg *.ist *.acn *.acr *.alg *.dvi *.ps *.fls *.fdb_latexmk *.lof *.lot
	rm -f $(MAIN).pdf