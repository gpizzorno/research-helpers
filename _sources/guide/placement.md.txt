# Float Placement

{py:func}`~research_helpers.latex.table` writes a float for a two-column document: a `table*` across both columns, or a `table` fixed in one with `[H]`. In a single-column document, each table takes one of two classes instead. A registry made with the document's placement re-sets every float written by its emitters. The `rhwrapfig` package corrects `wrapfig` beside headings set by `titlesec`, and `research-helpers floats` builds the document and reports each float's page against the page of its first citation.

## Placing a Document's Tables

The placement is one mapping per document, from each table's label to a class and a position:

```python
from research_helpers.build import TABLES, Registry
from research_helpers.latex import BOTTOM, FULL, RIGHT, TBP, WRAP

tables = Registry(TABLES, placement={
    'tab:scores': (FULL, TBP),
    'tab:corpus': (WRAP, RIGHT),
    'tab:ablation': (FULL, BOTTOM),
})
```

`FULL`
: A `table` exactly `\textwidth` wide, at `TBP` (the top or the bottom of a page, or a page of floats), `TOP`, or `BOTTOM`. A `tabular` is stretched to the width, with the space going between its columns. A `tabulary` with no wrapping column (`L`, `C`, `R`, or `J`) becomes a `tabular` and is stretched in the same way, which avoids `tabulary`'s "No suitable columns!" warning. A `tabularx`, a `tabular*`, or a `tabulary` with a wrapping column keeps its width.

`WRAP`
: A `wraptable` at its natural width, on the `RIGHT` or the `LEFT` of the text, which flows round it. The manuscript needs `wrapfig`, and its upper-case positions move the table on to a later paragraph when it does not fit beside the current one.

The emitters themselves are unchanged, since the decorator returns each one untouched. A table carried by two documents is registered in both documents' registries and can be placed differently in each. Every table registered needs an entry, and a table without one is refused when it registers. The installed file holds the placed float:

```latex
\begin{wraptable}{R}{0pt}
 \sffamily\footnotesize%
 \begin{tabular}{lr}
  \toprule
  ...
```

A wrap is best input directly before the paragraph that first cites it, while a full-width table belongs after that paragraph. {py:func}`~research_helpers.latex.place` re-sets one float, for a table assembled outside a registry.

## Wrapped Floats Beside Headings

Beside headings set by `titlesec`, `wrapfig` loses a wrap still pending when a heading starts, keeps the text narrow two lines past a wrap interrupted by a heading, and sets a wrap `\intextsep` below the first line of its paragraph. The `rhwrapfig` package sets a pending wrap as an ordinary float at `[tbp]`, returns the text to full width at the foot of a wrap interrupted by a heading, and sets a wrap `\wrapdrop` below the first line of its paragraph. The package is loaded after `titlesec` and `wrapfig`:

```latex
\usepackage{titlesec}
\usepackage{wrapfig}
\usepackage{rhwrapfig}
\setlength{\wrapdrop}{5pt}   % the default
```

`research-helpers sty` copies `rhwrapfig.sty` beside a manuscript that loads the package:

```bash
$ research-helpers sty
written  tex/rhwrapfig.sty
```

`sty` copies only the packages loaded by the manuscript, with `rhtextmath.sty` as well wherever `latex.text-math` is set. With `--check`, it reports a copy that no longer matches the installed research-helpers.

## Auditing the Layout

`research-helpers floats` builds a copy of the manuscript's directory in `build/floats`, with the `.bbl` beside it, and reports each float's page against the page of its first citation in the running text:

```bash
$ research-helpers floats
float         environment   no.  cited  printed  distance
tab:corpus    wraptable       1      1        1        +0
tab:scores    table           2      1        1        +0
tab:ablation  table           3      2        2        +0

3 pages, built in build/floats
```

The manuscript itself is left untouched. In the copy, `\ref` is patched to record the page of each citation outside a float. The command exits with `1` on any of the following:

- a float printed more than `--reach` pages after its first citation, two by default, or more than one page before it;
- a float never cited in the running text;
- a float labelled in the source but not printed, for instance because `wrapfig` dropped a wrap that collided with another;
- floats numbered out of the order of their first citations;
- an overfull box larger than the configured tolerance, a float too large for its page, a `wrapfig` warning, or an error.

Overfull boxes are tolerated up to a size set in the configuration, zero by default. A project that accepts some boxes sets `overfull-pt` to the largest of them, in any unit listed under [Units](../configuration.md#units):

```toml
[tool.research-helpers.floats]
overfull-pt = 3.6
```

Each box within that size is listed on a line beginning `tolerated`, and any larger box still fails. `--overfull PT` sets the size for one run.

The engine is set by `arxiv.engine`, XeLaTeX by default, and is run three times. A manuscript with a bibliography needs its `.bbl` built first. Citations are recorded through `\ref`, so a float cited only through another command, such as `\cref`, is reported as never cited. `--document NAME` audits another document. {py:func}`~research_helpers.floats.audit` returns the same result to a script.
