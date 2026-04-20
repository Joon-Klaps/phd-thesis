MAIN=thesis
LATEX=pdflatex
BIBTEX=bibtex
MAKEINDEX=makeindex
GLOSSARIES=makeglossaries
LATEXMK=latexmk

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
	python3 scripts/combine-references.py

# Quick build targets for individual chapters
# These now use latexmk for even faster builds
.PHONY: 2 3 4 4.1 4.2 4.3 5 6 force watch draft fast

2:
	@echo "Building ONLY Introduction (chapter 02_introduction)..."
	@echo '\includeonly{chapters/02_introduction/02_introduction}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

3:
	@echo "Building ONLY Objectives (chapter 03_objectives)..."
	@echo '\includeonly{chapters/03_objectives/03_objectives}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.1:
	@echo "Building ONLY Chapter 1 (chapter 04_chapters/chapter1/chapter1)..."
	@echo '\includeonly{chapters/04_chapters/chapter1/chapter1}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.2:
	@echo "Building ONLY Chapter 2 (chapter 04_chapters/chapter2/chapter2)..."
	@echo '\includeonly{chapters/04_chapters/chapter2/chapter2}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.3:
	@echo "Building ONLY Chapter 3 (chapter 04_chapters/chapter3/chapter3)..."
	@echo '\includeonly{chapters/04_chapters/chapter3/chapter3}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

5:
	@echo "Building ONLY Discussion (chapter 05_discussion)..."
	@echo '\includeonly{chapters/05_discussion/05_discussion}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

6:
	@echo "Building ONLY Conclusion (chapter 06_conclusion)..."
	@echo '\includeonly{chapters/06_conclusion/06_conclusion}' > includeonly.tex
	$(LATEXMK) -pdf -pdflatex="$(LATEX) -interaction=nonstopmode" '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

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