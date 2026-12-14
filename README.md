# Research Helpers

[![License](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Language-Python-blue.svg)](https://www.python.org)
[![Tests](https://github.com/gpizzorno/research-helpers/actions/workflows/tests.yml/badge.svg)](https://github.com/gpizzorno/research-helpers/actions/workflows/tests.yml)
[![Documentation](https://img.shields.io/badge/Docs-latest-blue.svg)](https://gpizzorno.github.io/research-helpers/)

**Research Helpers** is a set of utilities for managing code-intensive research projects and their accompanying papers. The package includes shared figure styling, LaTeX table generation and rendering, a build pipeline that keeps a paper's generated tables, figures, and stated numbers from drifting out of date, the placement of floats in a single-column layout, submission packaging for [arXiv](https://arxiv.org) and [Zenodo](https://zenodo.org), structured logging, a parameter-sweep engine for [scheduler](https://slurm.schedmd.com/overview.html) job arrays, and the accounting of their core-hours and memory.

[Read the documentation](https://gpizzorno.github.io/research-helpers/)

## Features

- **Generated Tables and Figures**: Build the paper's tables and figures from the repository's own data
- **Drift Detection**: Detect when the paper and the data differ, even in a repository that publishes the floats without the paper
- **Numbers in the Prose**: Trace every number stated in a sentence back to the data, and audit the prose for untraced values
- **Several Documents**: Give a technical note or a supplement its own generated tables, figures, and checks
- **Tables and Figures in Markdown documents**: Write generated tables into a Markdown file between markers, and check them and its figures like a paper's
- **Result Files**: Map each result file read by an emitter to the command needed to produce it, so that the error for a missing file includes that command
- **LaTeX Assembly**: Compose tables for LaTeX, and display them in Jupyter
- **Single-Column Placement**: Re-set each generated table as a full-width or a wrapped float, and audit each float's page against the page of its first citation
- **Maths in the Table's Typeface**: Set a sans-serif table's maths as text in its own font, with the font's designed superiors and TeX's spacing
- **Shared Figure Styling**: Give every figure one look in LaTeX and in Jupyter
- **Submission Packaging**: Assemble and check an arXiv submission and its form fields, and assemble, check, and fetch a Zenodo deposit
- **Parameter Sweeps**: Plan a grid, run it as a scheduler job array, resume if necessary, and collect the results
- **Campaigns**: Put hundreds of sweeps through a few arrays, resume them, and recover from elements that ran twice
- **Aggregation**: Combine repeated runs into confidence intervals, with no dependencies on the cluster side
- **Accounting**: Total a project's core-hours from the scheduler's accounting, and size memory requests from the jobs' peaks
- **Structured Logging**: Write console and file output at separate levels, with progress bars and colour

## Installation

The core package has no third-party dependencies. Specifically, **the code path that runs on a cluster depends only on the standard library**. Planning a sweep, running an array task, checking its status, sizing the array, and computing a confidence interval all work on a node with nothing but Python on it. Everything that needs a library is a capability, installed as an extra:

```sh
pip install research-helpers[figures]   # matplotlib, seaborn
pip install research-helpers[latex]     # LaTeX table assembly and rendering (stdlib only)
pip install research-helpers[log]       # structlog, colorama, tqdm
pip install research-helpers[sweep]     # pandas, pyarrow (planning, running, and intervals need neither)
```

Research Helpers requires Python 3.11 or newer.

## Quick Start

### Wiring a Project

A project's wiring, such as the paper's location and width and the directory for runs, goes in the `[tool.research-helpers]` section of the `pyproject.toml` file.

```toml
[tool.research-helpers.paper]
main = "tex/paper.tex"
tables-dir = "tex/tables"
figures-dir = "tex/figures"
text-width-pt = 468.0 # reported by \showthe\textwidth

[tool.research-helpers.figures]
profile = "print"
palette = "colorblind"
dpi = 300
```

`research-helpers doctor` shows every setting, the value in force, and where it came from.

Keys and values are described in the [configuration reference](https://gpizzorno.github.io/research-helpers/configuration.html).

### Generating a Table from Data

```python
import json
from pathlib import Path

from research_helpers.build import TABLES, Registry
from research_helpers.latex import half_up, header, table

SCORES_PATH = Path('data/scores.json')
tables = Registry(TABLES)


@tables.register('tab:scores')
def scores() -> str:
    """Accuracy on the held-out set."""
    data = json.loads(SCORES_PATH.read_text())
    return table(
        spec='lr',
        header_rows=[[header('System'), header('Accuracy')]],
        body_rows=[[name.title(), half_up(v['accuracy'] * 100)] for name, v in data.items()],
        caption='Accuracy on the held-out set.',
        label='tab:scores',
    )


if __name__ == '__main__':
    raise SystemExit(tables.main())
```

The label gives the file its name, so the table is written to `scores.tex`, and the paper reads it with `\input{tables/scores}`:

```bash
$ python -m demo.tables --install
wrote build/tables/scores.tex
installed tex/tables/scores.tex
```

### Checking for Drift

```bash
$ python -m demo.tables --check
OK: the one table in the paper is current
```

If the data is changed without rebuilding, the check fails:

```bash
$ python -m demo.tables --check
stale, the paper is behind the data: tab:scores
to fix: rebuild and install the tables
$ echo $?
1
```

For a full example, see [Adding a Generated Table](https://gpizzorno.github.io/research-helpers/guide/generated-table.html).

### Setting a Table's Maths in Its Own Typeface

A table set in a sans-serif face takes its maths from the document's math font, which is drawn for the serif text. To set the maths of every generated table as text in the table's own font instead:

```toml
[tool.research-helpers.latex]
text-math = true
```

```bash
$ research-helpers sty     # then \usepackage{rhtextmath} in the preamble
written  tex/rhtextmath.sty
```

A header written `\(Q_{ov}\)` is then set as `\textit{Q}\tmsubx{\textit{ov}}`, and the exponent of `9.8\times 10^{-4}` takes the font's own superior figures. `research-helpers textmath '\mu = 0.5'` prints the same for a caption written by hand. The package needs XeLaTeX or LuaLaTeX.

### Styling a Figure for the Page

```python
from research_helpers.figures import apply_style, save, subplots

apply_style(profile='print')  # \textwidth across, paper font sizes
fig, ax = subplots()  # the profile's size is already in rcParams
ax.plot(iterations, accuracy, marker='o')
save(fig, 'tex/figures/learning-curve.png')
```

See details in the [figures guide](https://gpizzorno.github.io/research-helpers/guide/figures.html).

### Running a Parameter Sweep

```python
from research_helpers.sweep import Sweep

sweep = Sweep()


@sweep.context
def prepare(manifest, run_dir):
    """Loaded once per array task."""
    return load_corpus(manifest.metadata['corpus'])


@sweep.evaluate
def evaluate(params, corpus):
    """One parameter combination."""
    return {'f1': score(corpus, **params)}


if __name__ == '__main__':
    raise SystemExit(sweep.main())
```

```bash
$ python sweep_demo.py plan --config sweep.toml --run-dir runs/demo --tasks 4
planned 12 combinations over 4 array tasks (~3 per task)
manifest: runs/demo/manifest.json

submit with:
  sbatch --array=1-4 <your sweep script> runs/demo
```

The manifest is written once and read by every task, so resubmitting two killed tasks reproduces their original slices exactly, instead of repartitioning the grid. Resumption is per combination, not per task, so a job that hits its wall-time keeps everything it finished. `status` and `run` use only the standard library, so a progress check on a login node needs no extra.

Full details are discussed in the [sweeps guide](https://gpizzorno.github.io/research-helpers/guide/sweeps.html).

### Packaging a Submission

```bash
$ research-helpers arxiv --dry-run
  paper.tex                       43.1 KB
  paper.bbl                       82.1 KB
  tables/scores.tex                0.3 KB
  figures/learning-curve.png      66.3 KB

  4 files, 0.19 MB
  bbl format 3.3 (TeX Live 2025)

ready to upload: select xelatex and TeX Live 2025

(dry run, nothing written)
```

The target files are keyed by the path they take *inside* the submission, so a path resolving locally also resolves at the destination. The checks cover filenames rejected by arXiv; a `.bbl` that is missing, stale, or in a format unreadable by the selected TeX Live; `microtype` font expansion under an engine that has none; configured markers left in the text; and an `alt=` without `width=`. A missing `pdftitle` or `pdfauthor` draws a warning, and `--form` prints the fields of arXiv's submission form. `--tar` packs the submission reproducibly, so re-packing an unchanged submission gives an identical file.

See the [submission guide](https://gpizzorno.github.io/research-helpers/guide/submission.html).

### Logging

```python
from research_helpers.log import get_logger, setup_logging

setup_logging()
log = get_logger(__name__)

log.info('scoring', corpus='perseus', sentences=18_000)
```

```bash
[INFO    ] 19:41:47 __main__ scoring (corpus=perseus, sentences=18000)
```

The console and the log file take separate levels, and other libraries' loggers are held at `WARNING` so their routine output stays out of both. Colour is applied only when the stream is a terminal, so no escape codes are included in a redirected log.

See the [logging guide](https://gpizzorno.github.io/research-helpers/guide/logging.html).

## Documentation

The full documentation includes:

- **[Configuration](https://gpizzorno.github.io/research-helpers/configuration.html)**: Every section, key, type, and default, plus units and settings resolution
- **[Guides](https://gpizzorno.github.io/research-helpers/guide/index.html)**: Task-focused walkthroughs
  - [Adding a Generated Table](https://gpizzorno.github.io/research-helpers/guide/generated-table.html): Full table pipeline
  - [Numbers in the Prose](https://gpizzorno.github.io/research-helpers/guide/prose.html): Registering, checking, and auditing the numbers stated in sentences
  - [Several Documents](https://gpizzorno.github.io/research-helpers/guide/documents.html): A second manuscript with its own artefacts and checks
  - [Tables and Figures in a README](https://gpizzorno.github.io/research-helpers/guide/readme.html): The README as a document, with tables between markers, figures via image links, installing, and checking
  - [Result Files](https://gpizzorno.github.io/research-helpers/guide/results.html): Each result file mapped to the command needed to produce it, and a check of the commands
  - [Figures](https://gpizzorno.github.io/research-helpers/guide/figures.html): Profiles, scoped styling, maths in the figure's font, figures outside pyplot, saving versus rendering, reproducible PNGs, and fitting the horizontal axis
  - [LaTeX Tables](https://gpizzorno.github.io/research-helpers/guide/tables.html): Assembling tables, groups of rows and spanning headings, maths in the table's typeface, and reading tables back
  - [Float Placement](https://gpizzorno.github.io/research-helpers/guide/placement.html): Tables in a single-column layout, wrapped floats beside headings, and the layout audit
  - [Parameter Sweeps](https://gpizzorno.github.io/research-helpers/guide/sweeps.html): Planning, running, resuming, collecting, aggregating several runs, sizing the array, and a project's own manifest and options
  - [Many Sweeps Through Few Arrays](https://gpizzorno.github.io/research-helpers/guide/queues.html): Plan lists, queues, resuming, and quarantine
  - [Cluster Jobs](https://gpizzorno.github.io/research-helpers/guide/cluster.html): The sbatch templates, memory requests, re-queuing, and the accounting of core-hours
  - [arXiv and Zenodo](https://gpizzorno.github.io/research-helpers/guide/submission.html): Submission checks, the arXiv form, reproducible archives, and assembling, checking, and fetching a deposit
  - [Logging](https://gpizzorno.github.io/research-helpers/guide/logging.html): Setup, levels, colour, and progress bars
- **[API Reference](https://gpizzorno.github.io/research-helpers/api/index.html)**: Complete API documentation

## License

The project is licensed under the [MIT License](LICENSE), which allows free use, modification, and distribution.
