# Build the paper. Requires a TeX distribution with pdflatex, bibtex, pgfplots and tikz.
PAPER := data-engineering-automation-for-databricks

$(PAPER).pdf: main.tex references.bib
	pdflatex -interaction=nonstopmode main.tex
	bibtex main
	pdflatex -interaction=nonstopmode main.tex
	pdflatex -interaction=nonstopmode main.tex
	cp main.pdf $(PAPER).pdf

clean:
	rm -f main.aux main.bbl main.blg main.log main.out main.pdf main.fls main.fdb_latexmk

.PHONY: clean
