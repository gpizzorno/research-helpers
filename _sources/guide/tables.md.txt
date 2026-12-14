# LaTeX Tables

The {py:mod}`research_helpers.latex` module assembles tables, while {py:mod}`research_helpers.display` reads them back. Neither needs anything outside the standard library.

## Assembling

{py:func}`~research_helpers.latex.table` is keyword-only:

```python
from research_helpers.latex import header, table
from research_helpers.numbers import bare, dash_range, half_up

table(
    spec='lrr',
    header_rows=[[header('System'), header('Accuracy'), header('F1')]],
    body_rows=[['Baseline', '71.23', '68.90'], ['Ours', '84.56', '82.01']],
    caption='Performance on the held-out set, in percent.',
    label='tab:scores',
)
```

`spec`
: The column specification, one character per column, in `tabular`'s form.

`wide=True`
: Emits `table*` instead of `table`, for a table spanning both columns of a two-column document.

`environment`
: `tabulary` by default, which sizes columns to their content within a given width. Anything in `SIZED_ENVIRONMENTS` takes a width argument, `tabular` does not, and the width is left off.

`prologue` / `setup`
: LaTeX inserted before the environment and inside it. For things like a `\sisetup`, or a `\renewcommand{\arraystretch}`.

## The Helpers

The number helpers are in `research_helpers.numbers`, shared with [Markdown tables](readme.md), and also exported by `research_helpers.latex`.

{py:func}`~research_helpers.numbers.half_up`
: Python's {py:func}`round` rounds half to *even*: `round(0.125, 2)` is `0.12`, and `round(0.375, 2)` is `0.38`. `half_up` rounds halves up, so `half_up(0.125, 2)` is `0.13`.

{py:func}`~research_helpers.latex.header`
: Sets a heading in the header's size and in bold, and pads a short heading on either side with `expand`.

{py:func}`~research_helpers.numbers.bare`
: Drops the leading zero from every number in a string: `bare('0.82')` gives `.82`.

{py:func}`~research_helpers.numbers.dash_range`
: Turns `1990-2000` into `1990--2000`, with an en dash.

`EM_DASH`
: For use on empty cells.

{py:func}`~research_helpers.numbers.minus`
: Sets a hyphen in a formatted number as a real minus sign, `MINUS` (U+2212): `minus('-0.82')` gives `−0.82`.

{py:func}`~research_helpers.latex.rule`, {py:func}`~research_helpers.latex.grouped_rows`, {py:func}`~research_helpers.latex.spanning`
: Groups of rows, and headings over groups of columns, described below.

## Groups of Rows and Spanning Headings

{py:func}`~research_helpers.latex.grouped_rows` puts a label in the first column of a block of rows, centred on the block by `\multirow` (so the manuscript needs the `multirow` package). {py:func}`~research_helpers.latex.rule` returns a thin rule across the table as a row of its own. {py:func}`~research_helpers.latex.spanning` takes each heading with the number of columns it spans, and returns both the first header row and the rules beneath its headings:

```python
from research_helpers.latex import grouped_rows, header, rule, spanning, table

row, rules = spanning([('', 2), (header('Accuracy'), 2)])
body = [
    *grouped_rows('Enron', [['OSLOM', '.61', '.58'], ['SLPA', '.48', '.44']]),
    rule(4),
    *grouped_rows('DBLP', [['OSLOM', '.70', '.66'], ['SLPA', '.52', '.49']]),
]
table(
    spec='llrr',
    header_rows=[row, [header('Corpus'), header('Method'), header('Mean'), header('Best')]],
    body_rows=body,
    prologue=rules,
    caption='Accuracy by corpus.',
    label='tab:accuracy',
)
```

```latex
\begin{table}[H]
 \centering
 \sffamily\footnotesize
 \begin{tabulary}{\textwidth}{llrr}
  \toprule
   &  & \multicolumn{2}{c}{\scriptsize\textbf{Accuracy}} \\
  \cmidrule(lr){3-4}
  \scriptsize\textbf{Corpus} & \scriptsize\textbf{Method} & \scriptsize\textbf{Mean} & \scriptsize\textbf{Best} \\
  \midrule
  \multirow{2}{*}{Enron} & OSLOM & .61 & .58 \\
   & SLPA & .48 & .44 \\
  \cmidrule(lr){1-4}
  \multirow{2}{*}{DBLP} & OSLOM & .70 & .66 \\
   & SLPA & .52 & .49 \\
  \bottomrule
  \end{tabulary}
  \caption{Accuracy by corpus.}
  \label{tab:accuracy}  % chktex 24
\end{table}
```

## Maths in the Table's Typeface

A table set in a sans-serif face takes its maths from the document's math font, which is drawn to sit beside the serif text. Beside the table's own figures it looks too light and too small, and scaling it up makes it too large. {py:mod}`research_helpers.textmath` sets the maths as text in the table's own font instead.

The `latex.text-math` setting switches it on for every table:

```toml
[tool.research-helpers.latex]
text-math = true
```

`table(..., text_math=True)` switches it on for one table. The maths is written as usual, `\(Q_{ov}\)` or `$9.8\times 10^{-4}$`, in headers, cells, and captions, and `table` rewrites it:

| Maths | Set as |
| --- | --- |
| `Q_{ov}` | `\textit{Q}\tmsubx{\textit{ov}}` |
| `9.8\times 10^{-4}` | `9.8\tmmed{}×\tmmed{}10\tmsup{−4}` |
| `\mu \le 0.5` | `\textit{μ}\tmthick{}≤\tmthick{}0.5` |

The commands come from the `rhtextmath` package, copied beside the manuscript and loaded after the fonts:

```bash
$ research-helpers sty
written  tex/rhtextmath.sty
```

```latex
\usepackage{rhtextmath}
```

`research-helpers sty --check` reports a copy that no longer matches the installed research-helpers, and `research-helpers arxiv` uploads the copy with the manuscript.

The package sets maths like this:

- Variables are italic, and numbers, operator names, and upper-case Greek upright, following TeX.
- A relation takes TeX's thick space on either side, a binary operator its medium one, and a sign none.
- Digits and signs in a script come from the font's own superior and inferior glyphs (OpenType `sups` and `subs`), which are drawn at the right weight. A script holding anything else is scaled to `\tmscriptscale` of the surrounding size, 0.78 by default. `\tmsubdrop` and `\tmsuprise` place it. Any of the three can be changed with `\renewcommand` after the package is loaded.
- With a font that has no superior glyphs, every script is scaled.

The converter accepts the most common subset of maths used by tables: letters, numbers, Greek, the common relations and binary operators, operator names, `\text`, one level of scripts, `\bar`, bars, and brackets. Anything else, a fraction for instance, raises {py:class}`~research_helpers.textmath.UnsupportedMathError` instead of being set wrongly. For a caption written by hand, the text form is printed and pasted in:

```bash
$ research-helpers textmath '\mu = 0.5'
\textit{μ}\tmthick{}=\tmthick{}0.5
```

The package needs XeLaTeX or LuaLaTeX, since the output is Unicode and the designed glyphs come from OpenType features.

## Reading a Table Back

{py:func}`~research_helpers.display.show` parses the `.tex` file of a generated table and renders it as a table readable in a notebook:

```python
from pathlib import Path
from research_helpers.display import show

show(Path('tex/tables/scores.tex').read_text())
```

{py:func}`~research_helpers.display.parse` returns the {py:class}`~research_helpers.display.Table` without displaying it, with its cells, spans, alignment, rules, caption, and label as data, for use in a test.

```python
parsed = parse(latex)
assert parsed.columns() == 3
assert parsed.body[1].cells[0][0] == 'Ours'
```

`symbols` substitutes LaTeX commands for characters when rendering (`\textdagger` → `†`), and `strip` removes commands with output that does not matter for reading.
