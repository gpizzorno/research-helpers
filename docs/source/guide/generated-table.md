# Adding a Generated Table

This guide follows one small table from a JSON file in the repository to a continuous integration (CI) check that fails when the paper falls behind the data.

The project is laid out as follows:

```text
pyproject.toml
data/scores.json
src/paperdemo/tables.py
tex/paper.tex
tex/tables/
```

## 1. Wiring the Project

Since the paper's location is different from the default, it needs to be added to `pyproject.toml`. Every other setting keeps its default.

```toml
[tool.research-helpers.paper]
main = "tex/paper.tex"
```

## 2. Writing the Emitter

An emitter is a function that returns LaTeX. It takes no arguments and reads whatever it needs from the repository, keeping the results reproducible.

```python
"""LaTeX emitter for the paper's tables."""

from __future__ import annotations

import json
from pathlib import Path

from research_helpers.build import TABLES, Registry
from research_helpers.latex import header, table
from research_helpers.numbers import half_up

tables = Registry(TABLES)

DATA = Path(__file__).resolve().parents[2] / 'data' / 'scores.json'


@tables.register('tab:scores')
def scores() -> str:
    """Accuracy and F1 for each system in the data."""
    data = json.loads(DATA.read_text())
    rows = [
        [name.title(), half_up(values['accuracy'] * 100), half_up(values['f1'] * 100)]
        for name, values in data.items()
    ]
    return table(
        spec='lrr',
        header_rows=[[header('System'), header('Accuracy'), header('F1')]],
        body_rows=rows,
        caption='Performance on the held-out set, in percent.',
        label='tab:scores',
    )


if __name__ == '__main__':
    raise SystemExit(tables.main())
```

Three things to note:

`@tables.register('tab:scores')`
: The label is the identity of the table. The filename is the label with the `tab:` prefix removed, so this one is written to `scores.tex` and the paper reads it as `\input{tables/scores}`.

The docstring
: It becomes the description in `--list`. It is the only place for a table's description.

{py:func}`~research_helpers.numbers.half_up`
: This function rounds halves up, unlike Python's `round`, which rounds them to even: `round(0.125, 2)` is `0.12`, and `half_up(0.125, 2)` is `0.13`.

:::{warning}
The `if __name__ == '__main__'` block must be kept at the *bottom* of the module. Emitters below it are never registered when the module is run with `-m`, because `main()` executes before the interpreter reaches them.
:::

## 3. Referencing the Table from the Paper

```latex
Our system improves over the baseline (Table~\ref{tab:scores}).
\input{tables/scores}
```

## 4. Building the Table

```bash
$ python -m paperdemo.tables --list
  tab:scores  Accuracy and F1 for each system in the data.

$ python -m paperdemo.tables
wrote build/tables/scores.tex
```

The table is saved to the build directory first, so it can be checked before it goes anywhere near the paper:

```latex
\begin{table}[H]
 \centering
 \sffamily\footnotesize
 \begin{tabulary}{\textwidth}{lrr}
  \toprule
  \scriptsize\textbf{System} & \scriptsize\textbf{Accuracy} & \scriptsize\textbf{F1} \\
  \midrule
  Baseline & 71.23 & 68.90 \\
  Ours & 84.56 & 82.01 \\
  \bottomrule
  \end{tabulary}
  \caption{Performance on the held-out set, in percent.}
  \label{tab:scores}  % chktex 24
\end{table}
```

At this point the check would already fail, because the paper does not have this table yet:

```bash
$ python -m paperdemo.tables --check
stale, the paper is behind the data: tab:scores
to fix: rebuild and install the tables
$ echo $?
1
```

## 5. Installing the Table

```bash
$ python -m paperdemo.tables --install
wrote build/tables/scores.tex
installed tex/tables/scores.tex

$ python -m paperdemo.tables --check
OK: the one table in the paper is current
```

## 6. Scenarios Covered by the Check

**The data changes, but the paper is not rebuilt.** This is the main failure prevented by the pipeline: the PDF still compiles cleanly, but shows superseded numbers.

```bash
$ # data/scores.json is updated: ours.accuracy 0.8456 -> 0.8712
$ python -m paperdemo.tables --check
stale, the paper is behind the data: tab:scores
```

**A table is generated but never used.** For example, a `tab:ablation` emitter is registered but the `\input` is never added to the paper:

```bash
$ python -m paperdemo.tables --check
emitted but never used by the paper: tab:ablation
```

**A table is typed by hand.** For example, a `table` float is added to the paper with its own `tabular` in it:

```bash
$ python -m paperdemo.tables --check
in the paper with no emitter behind it: tab:corpus
to fix: edit the paper, or give each of those floats an emitter or a by_hand declaration
```

A hand-typed table is treated as a set of numbers that lack a connection back to the data. It cannot go stale, because nothing checks it.

**A table is read from a file not written by an emitter.** For example, the emitter of `tab:pilot` is deleted, but the paper still inputs `tables/pilot`, so the file left in `tex/tables` would go on printing whatever it last held. The report gives the file's label:

```bash
$ python -m paperdemo.tables --check
in the paper with no emitter behind it: tab:pilot
to fix: edit the paper, or give each of those floats an emitter or a by_hand declaration
```

**A table is intentionally typed by hand.** A table holding numbers not originating in the data, such as a description of the corpus, can be declared as made by hand beside the registry, with the reason for it. The check then passes over it, and `--list` shows the reason:

```python
tables = Registry(TABLES)
tables.by_hand('tab:corpus', reason='a description of the corpus, typed in the paper')
```

```bash
$ python -m paperdemo.tables --list
  tab:scores  Accuracy and F1 for each system in the data.
  tab:corpus  made by hand: a description of the corpus, typed in the paper
$ python -m paperdemo.tables --check
OK: the one table in the paper is current
```

A file read by the paper, such as a figure drawn in another program, is declared by its label: `by_hand('fig:map', reason='drawn by hand')` for `\includegraphics{figures/map}`. A declaration no longer carried by the paper is reported.

## 7. The Check in Continuous Integration

```yaml
- name: The paper's tables are current
  run: python -m paperdemo.tables --check
```

`--check` exits with `1` if it detects any drift.

## 8. Publishing the Floats Without the Paper

A repository can publish the tables and figures without the paper's source by setting `manuscript` to `false` in `pyproject.toml`:

```toml
[tool.research-helpers.paper]
manuscript = false
```

The tables are then read from the build directory, so there is nothing to install:

```bash
$ python -m paperdemo.tables --install
wrote build/tables/scores.tex
nothing to install: the tables are read from where they are built
```

The check compares each table with its copy in `build/tables`, and states the items it could not check without the paper:

```bash
$ python -m paperdemo.tables --check
OK: the one table matches its copy in build/tables
not checked without the manuscript: whether the paper uses each one and whether it carries any written in by hand
```

A copy that no longer renders from the data is stale, as before:

```bash
$ # data/scores.json is updated: ours.accuracy 0.8456 -> 0.8712
$ python -m paperdemo.tables --check
stale, build/tables is behind the data: tab:scores
to fix: rebuild and install the tables
not checked without the manuscript: whether the paper uses each one and whether it carries any written in by hand
```

And a file without an emitter, such as one left behind when its emitter was removed, is still reported:

```bash
$ python -m paperdemo.tables --check
in build/tables with no emitter: tab:ablation
to fix: delete the files without an emitter, or declare them as made by hand
not checked without the manuscript: whether the paper uses each one and whether it carries any written in by hand
```

The setting must be given explicitly, for the reason given under [Without the Manuscript](../configuration.md#without-the-manuscript).

## Figures

A figure's registry is made with `FIGURES` instead of `TABLES`, its labels take the `fig:` prefix, and its emitters return bytes, from {py:func}`~research_helpers.figures.render`:

```python
from research_helpers.build import FIGURES, Registry
from research_helpers.figures import apply_style, render, subplots

figures = Registry(FIGURES)


@figures.register('fig:learning-curve')
def learning_curve() -> bytes:
    """Accuracy against training iteration."""
    apply_style(profile='print')
    fig, ax = subplots()
    ...
    return render(fig)
```

Byte-comparison drift detection works on the binary artefact because {py:func}`~research_helpers.figures.render` returns the bytes written by {py:func}`~research_helpers.figures.save`.

The one distinction from tables is that the `figure` float itself is always written in the paper, since only the image is generated. A `figure` float that includes an image from the figures directory is therefore never reported as written by hand, but the image needs an emitter behind it, like a table's file. A figure drawn in the float itself, for example with TikZ, is reported like a hand-typed table.

A paper often holds figures that were drawn, photographed, or taken from another source. Each is declared made by hand, by its own label if it is drawn in the float and otherwise by the label that points to its image, so that the check skips it without skipping the rest:

```python
figures.by_hand('fig:archive-photo', reason='a photograph, from the archive')
```
