# Tables and Figures in a README

A table generated for a README lives inside the document itself, between two markers that are invisible to a reader of the rendered page. A figure is shown via an image link pointing to the file installed by the figure registry. The README is configured as a document, so that the same commands used for a LaTeX paper can build, install, and check its artefacts.

The project is laid out as follows:

```text
pyproject.toml
README.md
data/scores.json
src/demo/readme.py
results/figures/
```

## 1. Wiring the README

The README is a document beside the paper, configured by its `main`. A project without a paper sets `manuscript = false` for the paper, as under [Publishing the Floats Without the Paper](generated-table.md#8-publishing-the-floats-without-the-paper). The figures directory defaults to `figures/` beside the README, but can be set manually to any other directory:

```toml
[tool.research-helpers.paper]
manuscript = false

[tool.research-helpers.documents.readme]
main = "README.md"
figures-dir = "results/figures"
```

A manuscript is read as Markdown if its suffix is in `research_helpers.markdown.SUFFIXES` (`.md`, `.markdown`, `.qmd`, `.rmd`). Otherwise, it is assumed to be LaTeX. A registry is compatible only with a manuscript of its own markup: a Markdown document takes registries of `MARKDOWN_TABLES` and `MARKDOWN_FIGURES`, while a LaTeX document takes registries of `TABLES` and `FIGURES`. Any other pairing is refused with a message stating the registry to use.

A Markdown document does not use a directory for tables, since they are written directly within it, and needs no `.bbl`. Therefore, neither is derived for it, and `research-helpers doctor` shows both as unused:

```text
  documents.readme.main             README.md                     [pyproject]
  documents.readme.tables_dir       -                             [Markdown manuscript]
  documents.readme.figures_dir      results/figures               [pyproject]
  documents.readme.bbl              -                             [Markdown manuscript]
  documents.readme.build_dir        build/readme                  [derived]
```

## 2. Writing the Emitters

The emitter for a Markdown table returns the table as Markdown, assembled by {py:func}`~research_helpers.markdown.table`. The emitter for a figure is identical to that used for a paper, returning the bytes from {py:func}`~research_helpers.figures.render`:

```python
"""The README's tables and figures."""

from __future__ import annotations

import json
from pathlib import Path

from research_helpers.build import MARKDOWN_FIGURES, MARKDOWN_TABLES, Document, Registry
from research_helpers.figures import apply_style, render, subplots
from research_helpers.markdown import table
from research_helpers.numbers import half_up

tables = Registry(MARKDOWN_TABLES)
figures = Registry(MARKDOWN_FIGURES)


@tables.register('tab:scores')
def scores() -> str:
    """Accuracy of each model."""
    data = json.loads(Path('data/scores.json').read_text())
    rows = [[name.capitalize(), half_up(values['accuracy'], 3)] for name, values in data.items()]
    return table(spec='lr', header=['Model', 'Accuracy'], body_rows=rows)


@figures.register('fig:scores')
def scores_figure() -> bytes:
    """Accuracy of each model, as bars."""
    data = json.loads(Path('data/scores.json').read_text())
    apply_style(profile='screen')
    fig, ax = subplots()
    ax.bar(list(data), [values['accuracy'] for values in data.values()])
    return render(fig)


readme = Document('readme', tables, figures)

if __name__ == '__main__':
    raise SystemExit(readme.main())
```

`spec` takes the letters of a LaTeX column specification, `l`, `c`, and `r` (or `L`, `C`, `R`, `J`, and `X`), one per column, this way the specification of a table's LaTeX version can be given unchanged. Markdown has one header row, no rule between rows, and no spanning cell: a second header row, a rule, a row of the wrong length, or a cell holding a line break is refused with a message explaining what to do instead. A pipe inside a cell is escaped. The number helpers ({py:func}`~research_helpers.numbers.half_up`, {py:func}`~research_helpers.numbers.bare`, {py:func}`~research_helpers.numbers.minus`, and the others) are shared with LaTeX tables.

Tables are rendered using a {py:class}`~research_helpers.markdown.Flavour`, and [GitHub Flavored Markdown](https://github.github.com/gfm/) (`GFM`) is the default. If using the default setting, a `caption` is written as a paragraph above the table because GFM has no caption syntax. A Markdown dialect with its own caption syntax would subclass `Flavour` and override its `caption` method to produce the relevant markup.

## 3. Placing the Table in the README

Each table's place in the README is marked by its two markers, each on a line of its own, with nothing between them at first:

```markdown
The models' accuracy on the test set:

<!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->
<!-- research-helpers: end tab:scores -->

![Accuracy of each model](results/figures/scores.png)
```

The parenthesis after the label is optional. A figure is shown via an image link, or by an `<img>` tag if it needs a width, pointing to the file in a directory named `figures`, the last directory of its path. Markers and links inside fenced code blocks, like the one above, or inside HTML comments are ignored.

## 4. Installing

```bash
$ python -m demo.readme --install
wrote build/readme/tables/scores.md
wrote build/readme/figures/scores.png
installed README.md
installed results/figures/scores.png
```

The table is then written between the markers, with a blank line on either side:

```markdown
<!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->

| Model | Accuracy |
|---|---:|
| Ours | 0.846 |
| Baseline | 0.791 |

<!-- research-helpers: end tab:scores -->
```

Only the text between a table's markers changes, and the rest of the README is kept byte for byte, including the line endings. The document is written in one step, through a temporary file beside it. Markers that do not pair (such as an opening marker never closed, a closing one never opened, a block inside another, or a label with two blocks) stop the installation before anything is written, and return the line to fix:

```text
line 12 opens a block for tab:scores that no line closes: add <!-- research-helpers: end tab:scores --> below it
```

## 5. Checking

The check evaluates the same three categories of disagreement it reports for a paper:

```bash
$ python -m demo.readme --check
OK: the one markdown table in the readme is current
OK: the one figure in the readme is current
```

A table block that differs from its emitter's output, or an installed figure that differs from the generated file, is stale:

```bash
$ # data/scores.json is updated: ours.accuracy 0.8456 -> 0.8712
$ python -m demo.readme --check
stale, the readme is behind the data: tab:scores
to fix: rebuild and install the markdown tables
stale, the readme is behind the data: fig:scores
to fix: rebuild and install the figures
```

If a registered table has no corresponding block in the README, the check reports the markers to add. It also reports blocks that have no registered emitter:

```text
$ python -m demo.readme --check
registered but with no block in the readme: tab:cost
in the readme with no emitter behind it: tab:ablation
to fix: edit the readme, or give each of those floats an emitter or a by_hand declaration, then add each one's markers to the readme, e.g. <!-- research-helpers: tab:cost (generated: edit its emitter, not this table) --> and <!-- research-helpers: end tab:cost -->
OK: the one figure in the readme is current
```

A block that is deliberately filled by hand, can be declared with {py:meth}`~research_helpers.build.Registry.by_hand`. Markdown tables outside marker blocks are left alone because they have no label by which they can be reported.

The check fits directly into continuous integration, as described in [The Check in Continuous Integration](generated-table.md#7-the-check-in-continuous-integration).
