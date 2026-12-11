# Bilingual course report

The 25-page course report documents the frozen AAAI/IJCAI 2021–2025 base graph. Read the [English PDF](../report-en.pdf) or the [Vietnamese PDF](../report-vi.pdf). The [evaluation guide](../../docs/evaluation.md) covers the subsequent enriched application and Phase 5 benchmarks.

## Build

    cd report/latex
    make en       # build/report-en.pdf
    make vi       # build/report-vi.pdf
    make all      # both editions

Requires TeX Live with latexmk, pdfLaTeX, BibTeX, VnTeX, TeX Gyre Termes, and the packages listed in preamble.tex.

## Source layout

- main-en.tex, main-vi.tex: language-specific entry points.
- report-info.tex: editable course, team, instructor, and submission details.
- en/, vi/: localized chapter sources.
- chapters/, tables/, figures/: report content and visualizations.
- data/: frozen facts and provenance used by the report.
- references.bib: bibliography.

The sources include the figure PDFs and frozen tables used in both editions. Rebuilding those figures from their inputs is a separate task and requires the exact local graph and analysis files in the [figure provenance](figures/SOURCES.md). Build outputs under `build/` remain local.
