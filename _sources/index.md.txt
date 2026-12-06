# Research Helpers Documentation

[![License](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Language-Python-blue.svg)](https://www.python.org)
[![Tests](https://github.com/gpizzorno/research-helpers/actions/workflows/tests.yml/badge.svg)](https://github.com/gpizzorno/research-helpers/actions/workflows/tests.yml)

Research Helpers is a set of utilities for managing code-intensive research projects and their accompanying papers. The package includes shared figure styling, LaTeX table generation and rendering, a build pipeline that keeps a paper's generated tables, figures, and stated numbers from drifting out of date, the placement of floats in a single-column layout, submission packaging for [arXiv](https://arxiv.org) and [Zenodo](https://zenodo.org), structured logging, a parameter-sweep engine for [scheduler](https://slurm.schedmd.com/overview.html) job arrays, and the accounting of their core-hours and memory.

## Installation

The core package has no third-party dependencies. Specifically, **the code path that runs on a cluster depends only on the standard library**. Planning a sweep, running an array task, checking its status, sizing the array, and computing a confidence interval all work on a node with nothing but Python on it. Everything that needs a library is a capability, installed as an extra:

```sh
pip install research-helpers[figures]   # matplotlib, seaborn
pip install research-helpers[latex]     # LaTeX table assembly and rendering (stdlib only)
pip install research-helpers[log]       # structlog, colorama, tqdm
pip install research-helpers[sweep]     # pandas, pyarrow (planning, running, and intervals need neither)
```

Research Helpers requires Python 3.11 or newer ({py:mod}`tomllib` is needed to read the project's wiring).

## Starting Points

- **Wiring a Project:** [Configuration](configuration.md) includes the full reference for `[tool.research-helpers]`.
- **A Worked Example:** [Adding a Generated Table](guide/generated-table.md) takes one table from a JSON file to a drift check in CI.

```{toctree}
:maxdepth: 2
:caption: Documentation

configuration
guide/index
api/index
```
