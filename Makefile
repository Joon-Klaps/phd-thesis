MAIN=thesis
LATEX=pdflatex
BIBTEX=bibtex
MAKEINDEX=makeindex
GLOSSARIES=makeglossaries

# Automatically find all .bib files used in the project
BIB_FILES := $(wildcard allpapers.bib chapters/**/*.bib)
# Automatically find all .tex files in chapters
TEX_FILES := $(wildcard chapters/**/*.tex chapters/**/**/*.tex)

all: references $(MAIN).pdf

thesis: all

$(MAIN).pdf: $(MAIN).tex $(BIB_FILES) $(TEX_FILES)
	$(LATEX) $(MAIN)
	-$(BIBTEX) $(MAIN)
	-$(MAKEINDEX) $(MAIN).nlo -s nomencl.ist -o $(MAIN).nls
	-$(GLOSSARIES) $(MAIN)
	$(LATEX) $(MAIN)
	$(LATEX) $(MAIN)

# Quick build targets for individual chapters ONLY
# Usage: make 2, make 3, make 4.1, make 4.2, make 4.3, make 5, make 6

.PHONY: 2 3 4 4.1 4.2 4.3 5 6 force

force: clean all

2:
	@echo "Building ONLY Introduction (chapter 02_introduction)..."
	@echo '\includeonly{chapters/02_introduction/02_introduction}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

3:
	@echo "Building ONLY Objectives (chapter 03_objectives)..."
	@echo '\includeonly{chapters/03_objectives/03_objectives}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4:
	@echo "Building ONLY Chapters (chapter 04_chapters/)..."
	@echo '\includeonly{chapters/04_chapters/}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.1:
	@echo "Building ONLY Chapter 1 (chapter 04_chapters/chapter1/chapter1)..."
	@echo '\includeonly{chapters/04_chapters/chapter1/chapter1}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.2:
	@echo "Building ONLY Chapter 2 (chapter 04_chapters/chapter2/chapter2)..."
	@echo '\includeonly{chapters/04_chapters/chapter2/chapter2}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

4.3:
	@echo "Building ONLY Chapter 3 (chapter 04_chapters/chapter3/chapter3)..."
	@echo '\includeonly{chapters/04_chapters/chapter3/chapter3}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

5:
	@echo "Building ONLY Discussion (chapter 05_discussion)..."
	@echo '\includeonly{chapters/05_discussion/05_discussion}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

6:
	@echo "Building ONLY Conclusion (chapter 06_conclusion)..."
	@echo '\includeonly{chapters/06_conclusion/06_conclusion}' > includeonly.tex
	$(LATEX) -interaction=nonstopmode '\input{includeonly}\input{$(MAIN)}'
	@rm -f includeonly.tex
	@echo "Done! Opening thesis.pdf"
	open $(MAIN).pdf

.PHONY: references
references:
	@echo "Combining reference files into allpapers.bib..."
	python3 scripts/combine-references.py

clean:
	rm -f *.aux *.log *.toc *.out *.bbl *.blg *.nlo *.nls *.gls *.glo *.glg *.ist *.acn *.acr *.alg *.dvi *.ps *.fls *.fdb_latexmk *.lof *.lot
	rm -f $(MAIN).pdf
