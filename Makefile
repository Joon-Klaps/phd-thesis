MAIN=thesis
LATEX=pdflatex
BIBTEX=bibtex
MAKEINDEX=makeindex
GLOSSARIES=makeglossaries

all: $(MAIN).pdf

$(MAIN).pdf: $(MAIN).tex chapters/**/*.tex allpapers.bib
	$(LATEX) $(MAIN)
	-$(BIBTEX) $(MAIN)
	-$(MAKEINDEX) $(MAIN).nlo -s nomencl.ist -o $(MAIN).nls
	-$(GLOSSARIES) $(MAIN)
	$(LATEX) $(MAIN)
	$(LATEX) $(MAIN)

clean:
	rm -f *.aux *.log *.toc *.out *.bbl *.blg *.nlo *.nls *.gls *.glo *.glg *.ist *.acn *.acr *.alg *.dvi *.ps *.fls *.fdb_latexmk *.lof *.lot
	rm -f $(MAIN).pdf
