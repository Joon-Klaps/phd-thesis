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
.PHONY: 2 3.1 3.2 3.3 4 5 6 appendix chapter-build force watch draft fast word comments acr \
        release diff track jury turnitin site site-publish major minor patch 1.0.0 0.1.0 0.0.1

# A version-style word passed on the command line (e.g. `make release 0.1.0`)
# arrives as an extra goal, not an argument. Grab it here and expose it to the
# release/diff scripts; the literal goals below are no-ops so make doesn't error.
BUMP_ARG := $(firstword $(filter major minor patch 1.0.0 0.1.0 0.0.1,$(MAKECMDGOALS)))
major minor patch 1.0.0 0.1.0 0.0.1:
	@:

# Explicit tags arrive the same way (`make diff v0.2.0 v0.1.0`). Collect them and
# neutralise them as goals. One tag diffs the working tree against that release,
# two diff the releases against each other.
TAG_ARGS := $(filter v%,$(MAKECMDGOALS))
ifneq ($(TAG_ARGS),)
$(TAG_ARGS):
	@:
endif

DIFF_ARGS := $(strip $(if $(TAG_ARGS),$(TAG_ARGS),$(if $(FROM),$(FROM) $(TO),$(BUMP_ARG))))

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

# Chapter 6 is every appendix (ch1-3, statements, AI declaration); `make appendix` is the alias
APPENDIX_INC=chapters/06_appendixes/appendix_ch1/appendix_ch1,chapters/06_appendixes/appendix_ch2/appendix_ch2,chapters/06_appendixes/appendix_ch3/appendix_ch3,chapters/06_appendixes/appendix_statements/appendix_statements,chapters/06_appendixes/appendix_ai/appendix_ai

6:
	@echo "Building ONLY Appendices (chapter 06_appendixes)..."
	@$(MAKE) --no-print-directory chapter-build INCLUDE=$(APPENDIX_INC) OPEN_PDF=$(OPEN_PDF)

appendix: 6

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
		6|appendix) inc='$(APPENDIX_INC)' ;; \
		*)   echo "Error: specify CH=2|3.1|3.2|3.3|4|5|6" >&2; exit 1 ;; \
	esac; \
	printf "\\\\PassOptionsToPackage{draft}{graphicx}\n\\\\includeonly{$$inc}\n\\\\input{$(MAIN)}\n" > _fast_build.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" -jobname=$(MAIN) _fast_build.tex
	@rm -f _fast_build.tex
	@echo "Done!"
	$(call open_or_refresh)

force: clean all

references: allpapers.bib

# Audit the List of Abbreviations: how often every \newacronym short form is
# really used in running prose, which ones only ever appear inside a figure or
# an analysis notebook, and which are never used at all.
#   make acr                       the report
#   make acr ARGS="--first-use"    + chapters that never spell the full form out
#   make acr ARGS="--undefined"    + capitals with no \newacronym entry
#   make acr ARGS="--all"          contexts for every abbreviation, not just flagged
#   make acr ARGS="--strict"       exit non-zero when something is flagged
acr:
	@.venv/bin/python scripts/check-acronyms.py $(ARGS)

# Cut a versioned release: bump vX.Y.Z, clean build, tag, push, publish on GitHub.
# Bump level from the argument (default patch): `make release`, `make release minor`,
# or `make release 0.1.0` (1.0.0=major, 0.1.0=minor, 0.0.1=patch). Override with
# BUMP=..., and use DRY_RUN=1 / ALLOW_DIRTY=1 as needed.
release:
	@bash scripts/release.sh "$(if $(BUMP),$(BUMP),$(BUMP_ARG))"

# Build a tracked-changes PDF (blue=added, red=removed). By default the working
# tree is compared against a release chosen by granularity: `make diff`,
# `make diff 0.1.0` (latest minor), `make diff 1.0.0` (latest major), or
# `make diff v0.2.0` for a named tag. Give two tags to compare releases with each
# other: `make diff v0.2.0 v0.1.0` (order irrelevant, the older one is the base).
# Also settable as FROM=vX.Y.Z TO=vX.Y.Z; FAST=1 drops figures.
diff:
	@bash scripts/make-diff.sh $(DIFF_ARGS)

track: diff

# Build the A4 "to the jury" version (kulphd's `tothejury` class option)
# in an isolated copy of the tree, so thesis.tex and thesis.pdf are never
# touched. Writes thesis-A4.pdf. FAST=1 drops figures, NOOPEN=1 skips
# opening the result.
jury:
	@bash scripts/make-tothejury.sh

# Build a Turnitin-safe copy: rasterises the dense vector figures that stall
# Turnitin's report generation and downsamples the oversized rasters. Writes
# thesis-turnitin-<tag>.pdf; thesis.tex, thesis.pdf and the figure sources are
# untouched. MAXOPS=/PXWIDTH=/DPI= tune it, NOGS=1 skips the Ghostscript pass,
# NOOPEN=1 skips opening the result, KEEP=1 keeps the work dir.
turnitin:
	@bash scripts/make-turnitin.sh

# Build the online reading site into site/_build/ (landing page, web-sized PDF, one PDF per chapter) from the latest release, or from a named one with `make site v2.1.3`. PDF=thesis.pdf previews the working-tree build instead, labelled draft (it cannot be published). NOOPEN=1 skips opening the page. Settings live in site/config.json.
site:
	@.venv/bin/python scripts/build-site.py $(TAG_ARGS) $(if $(PDF),--pdf $(PDF),)
	@if [ "$(NOOPEN)" != "1" ]; then open site/_build/index.html; fi

# Push site/_build/ (and nothing else) to the public repository named in site/config.json, served by GitHub Pages. DRY_RUN=1 lists what would be pushed.
site-publish:
	@bash scripts/publish-site.sh

word:
	@.venv/bin/python scripts/tex-to-docx.py $(PARTS) $(if $(SPLIT),--split,)

WHO ?= XX
VERSION ?= $(patsubst v%,%,$(shell git describe --tags --abbrev=0 2>/dev/null))
DOCX ?= reviews/word/thesis.docx
comments:
	@.venv/bin/python scripts/docx-comments.py "$(DOCX)" \
		--who "$(WHO)" --version "$(VERSION)" \
		-o "reviews/$(WHO)$(VERSION).md"

clean:
	$(LATEXMK) -C $(MAIN)
	rm -f *.aux *.log *.toc *.out *.bbl *.blg *.nlo *.nls *.gls *.glo *.glg *.ist *.acn *.acr *.alg *.dvi *.ps *.fls *.fdb_latexmk *.lof *.lot
	rm -f $(MAIN).pdf