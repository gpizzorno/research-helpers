# Changelog

All notable changes to this project are documented in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.7.0] — 2026-12-14

### Added

- **Markdown Tables.** `MARKDOWN_TABLES` keeps tables as an artefact inside a Markdown document, such as a README. Each table sits between two markers: `<!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->` and `<!-- research-helpers: end tab:scores -->`. Installing a table rewrites only the text between a table's markers and keeps the rest of the file byte for byte. The check reports a block behind its emitter as stale. It reports a registered table with no block as missing, with the markers to add, and a block with no emitter as not generated. Markers inside fenced code are ignored.
- **Figures in Markdown.** `MARKDOWN_FIGURES` checks the figures shown by a Markdown document through image links or `<img>` tags. It ignores links inside comments and fenced code and installs the figures like `FIGURES`.
- **Markdown documents.** A document under `[tool.research-helpers.documents.<name>]` whose `main` is Markdown (`.md`, `.markdown`, `.qmd`, or `.rmd`) takes registries of `MARKDOWN_TABLES` and `MARKDOWN_FIGURES`. `Document.main` builds, installs, and checks them like a paper's.
- **`research_helpers.markdown`.** `markdown.table` assembles a pipe table from a column specification read like LaTeX's (`l`, `c`, `r`, and `L`, `C`, `R`, `J`, `X`), and body rows. The dialect is a `Flavour`, GitHub's (`GFM`) by default. `blocks`, `embed`, `begin_marker`, and `end_marker` read and write the blocks.
- **`research_helpers.numbers`** holds the number formatting shared by LaTeX and Markdown tables: `half_up`, `bare`, `minus`, `dash_range`, `MINUS`, and `EM_DASH`. These functions moved from `research_helpers.latex`, which still exports them.

### Changed

- **`Kind`** has two new fields, `markup` (`'latex'` or `'markdown'`) and `embedded`, and its `block` may be `None` for a kind with no float.

### Fixed

- **`Job.first_id`.** The API reference showed the first half of its summary as the type, since the summary contained a colon. A test now ensures there are no colons in property summary lines.

## [1.6.1] — 2026-12-06

### Fixed

- **`collect` over several sweeps lists a sweep never run.** A sweep planned but never run has no parts directory, and `collect` given several sweeps stopped at it with `FileNotFoundError`. It now lists that sweep under "no results yet", beside those run without a result.
- **`collect` on one sweep never run says so without a traceback.** It prints the missing parts directory and exits with `1`, like a sweep run without a result.
- **A slice resumed into nothing says so.** A combination's id is hashed from its parameters alone, so after a change to the code or the environment, a resumed task finds every combination recorded and runs nothing. It exited exactly like a success. `run_slice` now prints a warning, even when quiet, giving `--no-resume` and `SWEEP_NO_RESUME=1`.
- **`Sweep.plan_config` is annotated as returning a `SweepManifest`.** It was annotated as returning `Manifest`, so a type checker refused an override returning a project's own manifest class.
- **The sweep command line's usage line names a package run with `-m`.** Before Python 3.14, argparse named the command by the file run, so a sweep run as `python -m project.cluster` showed `__main__.py`. It now shows `python -m project.cluster`, like Python 3.14.
- **Every command in `research-helpers --help` is described by a sentence.** `sacct` and `zenodo` were described in lower case without a full stop, unlike the other five.
- **The job templates in the printed `sbatch` lines.** `sweep-script` and `queue-script` under `[tool.research-helpers.sweep]` give a project's copies of `sweep.sbatch` and `queue.sbatch`, named in the `sbatch` lines printed by `plan`, `status`, and `queue` in place of `<your sweep script>` and `<your queue script>`. `doctor` reports a template set but missing.

## [1.6.0] — 2026-12-05

### Added

- **`figures.subplots`** returns a figure and its axes like `plt.subplots`, but on a figure not held by pyplot, so that no GUI backend can resize it.
- **`figures.reproducible_png`** re-encodes a PNG so that its bytes depend only on its pixels and its resolution.
- **Groups of rows and spanning headings in tables.** `latex.grouped_rows` puts a block's label in its first column, spanning the block with `\multirow`. `latex.rule` is a thin rule between two groups of rows. `latex.spanning` returns a header row whose headings span groups of columns, together with the `\cmidrule`s beneath them for `table`'s `prologue`.
- **`latex.minus`** sets a hyphen in a formatted number as a real minus sign, `latex.MINUS`, and leaves a range's hyphen alone.
- **`Registry.by_hand`** declares a float deliberately left without an emitter, such as a table of examples typed in the paper or a photograph, together with the reason. The check passes over it, `--list` shows it, and a declaration no longer carried by the paper is reported.
- **`research_helpers.results`** maps each result file read by an emitter to the command needed to produce it. `Results.read` parses JSON and gzipped JSON, `Results.path` returns any other file, and both raise `MissingResultError`, a `FileNotFoundError`, with the command to run when the file is missing. `Results.missing_scripts` lists each script in those commands not found in the repository, for a project's tests.
- **Single-column placement.** `Registry(TABLES, placement=...)` re-sets each table for a single-column layout through `latex.place`: a full-width `table` at `latex.TBP`, `TOP`, or `BOTTOM`, or a `wraptable` at its natural width on the `RIGHT` or the `LEFT`. The emitters are unchanged, and a table registered without a placement is refused.
- **`rhwrapfig.sty`** corrects `wrapfig` beside headings set by `titlesec`. A wrap pending at a heading is set as an ordinary float, the text beside a wrap interrupted by a heading returns to full width at the wrap's foot rather than two lines past it, and a wrap is set `\wrapdrop` below the first line of its paragraph rather than `\intextsep` below it.
- **`research-helpers floats`** builds a copy of a document with its citations recorded, and reports each float's page against the page of its first citation. It fails on a float out of reach of its citation, a float never cited or not printed, floats numbered out of order, an overfull box larger than `floats.overfull-pt` (zero unless set), and a `wrapfig` warning. `floats.audit` returns the same result to a script.
- **A project's own manifest in the sweep orchestration.** `Sweep(manifest_class=...)` and a `manifest_class` keyword on `run_slice`, `collect_results`, `run_status`, `missing_task_indices`, `leading_columns`, `select_run_dirs`, `build_units`, `quarantine`, and `aggregate_runs` read a project's manifests through its own class, which needs `combinations`, `n_tasks`, `n_combinations`, and `load` (`sweep.SweepManifest`). A project with manifests of another schema can then use the package's queue, runner, status, and collect without rewriting them, and overrides `Sweep.plan_config` to plan its own. `artefacts_dir` on `Sweep`, `run_slice`, `artefact_path`, and `read_artefact` puts the artefacts in another directory, `Sweep(leading=...)` sets the columns put first by `collect`, and `--where` also reads a manifest's own fields. A `Sweep` subclass adds options and commands of its own by overriding `add_arguments` and `add_commands`, and its context reads the parsed arguments from `Sweep.args`.
- **The arXiv form and two more checks.** `research-helpers arxiv --form` prints the title, the authors, the abstract converted from the manuscript with its length against arXiv's 1,920 characters, and the page, figure, and table counts from the `.aux`. TeX outside the subset converted is refused by name, and `--abstract FILE` takes the abstract from a file instead. The check now reports an `\includegraphics` with `alt=` but no `width=`, which can be dropped silently under `xkeyval`, and `arxiv.warnings` notes a `\hypersetup` without `pdftitle` or `pdfauthor`, listed in the report without stopping the upload.
- **`research-helpers zenodo`** fetches the files of a Zenodo record by its DOI, a concept DOI giving the latest version. `zenodo list` prints the files and sizes, and `zenodo fetch` downloads each into a staging folder, checks it against the record's MD5 and its `SHA256SUMS`, and moves it into place, skipping a file already present with the recorded bytes. `research_helpers.zenodo` does the same in Python, with only the standard library.
- **Assembling and unpacking a deposit.** `archive.dist` puts a deposit's files under their public names, hard-linked or copied, writes one `SHA256SUMS`, prints the MD5s shown by Zenodo, and verifies on request. `archive.unpack` places an archive's files only after checking every member: inside its folder, a regular file, and, with `checksums`, listed with a matching digest, staged so that a refused archive changes nothing. `archive.member_checksums`, `read_checksums`, and `verify_checksums` write, read, and check a checksum file, so a partial set of files can be completed. `write_archive(verify=True)` reads every member back before the archive replaces its target.
- **`research-helpers sacct`** reads the scheduler's accounting. `sacct pull`, run on the cluster, writes the table by running `sacct` once for each day of a range, keeping a job's last row. `sacct report` totals the core-hours by job name and final state, leaves out jobs by name, checks that the table spans the job logs and holds a row for every logged job, and sets each job name's peak memory beside its request, with the `--mem-per-cpu` suggested by the templates' rule. `sweep.accounting` returns the same to a script.
- **`collect_results(sort_by=...)`** sorts the rows by the columns given, in order, rather than by the leading columns, and an empty list keeps them in task order. **`sweep.write_parquet`**, formerly private, writes a results table to `results.parquet`.

### Changed

- **PNGs are written reproducibly.** `render` and `save` re-encode every PNG with `reproducible_png`, as unfiltered eight-bit RGBA rows compressed by the standard library's zlib, with the resolution and no text chunk. Pillow's zlib differs between platforms, and matplotlib records its version in the file, so a figure check could fail on another machine with nothing visible changed. Every project's PNGs change once in bytes but not in pixels. `reproducible=False` returns matplotlib's own PNG.
- **Maths in a figure is set in the figure's font.** `apply_style` sets maths in `figures.font`, in place of the `bmh` style sheet's Computer Modern. A figure with maths in it re-renders, the tick labels of a logarithmic axis included. `apply_style(maths_font=False)` keeps the style sheet's maths font.
- **The check reports a float read by the paper but not written by an emitter.** An `\input{tables/x}` or an `\includegraphics{figures/x}` with no emitter behind it went unreported, so a file left behind by a deleted emitter went on printing what it last held. It is now reported beside the floats written in by hand, as `tab:x` or `fig:x`, on a line that reads "in the paper with no emitter behind it". A figure from another source needs a `by_hand` declaration.
- **`research-helpers sty` copies only the packages loaded by a manuscript**, and `rhtextmath.sty` wherever `latex.text-math` is set, so that a package lands only where it is used. A manuscript that loads none of them, with `latex.text-math` off, now gets nothing. `latex.packages(document)` returns the same selection.
- **The check ignores the manuscript's comments.** An `\input` inside a comment no longer counts as using its table, and a float inside a comment no longer counts as written by hand.
- **`job.sbatch` sets `--no-requeue`**, like the two array templates. A re-queue after a node stopped answering can start a second copy of a job while the first still runs, and both write the same files.
- **The prose audit reads a registry's `untraced`.** Each key is now a fragment of the printed text, and a number inside one is classed as "Declared Without a Source", with the reason, rather than as untraced. The audit's headings are in title case, and its two categories of tables read "In a Table Cited by the Paragraph" and "In a Table Not Cited by the Paragraph", in place of "In a float the paragraph cites" and "In a float the paragraph does not cite".
- **A column of lists is written to Parquet as lists.** `write_parquet` wrote every column of lists as text, and now does so only for a column refused by pyarrow (lists of mixed types, or lists beside other values), or for every one under fastparquet. A project reading such a column from `results.parquet` gets arrays where 1.5.1 gave strings.
- **The job templates ask for 1G per core.** `sweep.sbatch` and `job.sbatch` asked for 8G and `queue.sbatch` for 4G, so a job relying on the default could hold memory it never used. A job that needs more than 1G and relied on the default now fails with `OUT_OF_MEMORY`. Each template's header, and the cluster guide, size the request from the `sacct` MaxRSS of a worst-case run, times 1.5, passed on the `sbatch` line.

### Fixed

- **`write_archive` no longer writes into its target.** It truncated the file in place, so a hard link to the archive elsewhere, such as in an upload folder, took the new bytes, or half of them if the write failed. It now writes beside the target and renames.
- **`save` writes the path it returns.** Given a path without an extension, it wrote the file under that name with `.png` appended.
- **A `.bbl` not written by biber is reported as such**, where it was reported as missing, and a `.bbl` in another format now says how to rebuild it.
- **`jsonable` renders a NumPy array as a list.** It called `.item()` on any value with a `dtype`, which raises for an array of more than one element.
- **`estimate` prints the median of its timings.** For an even count, it printed the upper of the two middle values.
- **The `microtype` check ignores the manuscript's comments**, like the other checks. A commented-out `expansion=true` was reported.
- **`display` skips a column specification's arguments.** Letters inside braces, such as those of `@{\hspace{4pt}}`, were read as columns, which misaligned the table.
- **A check with one entry reports it in the singular.** The checks printed "OK: all 1 tables in the paper are current" and "1 known discrepancies still open". They now print "OK: the one table in the paper is current" and "1 known discrepancy still open".

## [1.5.1] — 2026-10-27

### Fixed

- **A line on stderr no longer arrives before the output it follows.** Where both streams go to one pipe, as
  in a CI log or under `2>&1`, Python buffers stdout but writes stderr a line at a time.
  `research-helpers sty --check` therefore printed its `to fix:` hint above the copies it named, and
  `research-helpers textmath` printed a refusal above the maths it had already set. Both now flush each line
  of stdout as they print it, as the sweep runner already did.

## [1.5.0] — 2026-10-27

### Added

- **Maths set as text, in a float's own typeface.** `research_helpers.textmath` rewrites the subset of TeX 
  maths that tables and captions often use as text, which the new `rhtextmath` package sets in the surrounding 
  font: variables italic, numbers and operator names upright, TeX's spacing around relations and operators, 
  and digits and signs in a script from the font's own superior and inferior glyphs, drawn at the right weight. 
  Anything outside the subset raises `UnsupportedMathError` rather than being set wrongly. `to_text` converts one 
  expression, and `convert` every `\(...\)` and `$...$` in a piece of LaTeX.
- **`text-math` under `[tool.research-helpers.latex]`**, and `latex.table(text_math=...)` to override it for one
  table. When it is set, `table` converts the maths in every header, cell, and caption. New: `LatexSettings`.
- **`research-helpers sty`** copies the LaTeX packages that generated tables need beside the manuscript.
  `--check` reports a copy that is missing, or that no longer matches the installed research-helpers.
  `latex.packages()` returns their sources.
- **`research-helpers textmath EXPRESSION`** prints maths as text, for a caption written by hand.

### Changed

- **`arxiv.manifest` uploads a package that the manuscript loads from its own directory**, such as the
  `rhtextmath.sty` that `research-helpers sty` copies there.

## [1.4.1] — 2026-10-26

### Changed

- **Any rule alone in a body row is written as a rule.** `latex.table` wrote `['\\midrule']`,
  `['\\toprule']` and `['\\bottomrule']` without a row terminator and nothing else. A one-cell row
  holding `\\cmidrule(lr){1-3}`, `\\specialrule`, `\\addlinespace`, `\\morecmidrules` or `\\hline` is
  now written the same way, so a thin rule can separate groups of rows inside a table.

## [1.4.0] — 2026-10-23

### Added

- **A check without the manuscript.** `manuscript = false`, under `[tool.research-helpers.paper]` or
  a document's own table, declares a repository that publishes a document's floats but not its
  source. `--check` then compares every registered float with its installed copy, and reports an 
  installed file without an emitter. New: `PaperSettings.manuscript`, and `Registry.drift(manuscript=...)` 
  for a check with no wiring.
- **A document without a manuscript needs no `main`.** Its tables and figures directories default
  to its build directory's. `doctor` shows `main` and `bbl` as `[no manuscript]`.
- **`Registry.report(destination=...)`**: the directory named in the output when there was no
  manuscript.
- **`research-helpers arxiv --document NAME`**, and a `document` argument to `manifest`, `check`,
  `report` and `preview`. A document under `[documents]` is submitted from its own manuscript,
  `.bbl` and float directories, and built in its own build directory, so the paper's submission is
  not overwritten. 1.3.0 could submit the paper only.
- **`markers` under `[tool.research-helpers.arxiv]`**: text that must not reach a submission, such as
  a placeholder. `check` reports each one it finds outside a comment in an uploaded TeX file, the `.bbl` 
  included, with the lines it is on; `check(markers=...)` overrides the setting. 
  None is configured by default.
- **`arxiv.unused`**: what the tables and figures directories hold that the upload leaves out.

### Changed

- **`Drift.missing` is `None` when there is no manuscript to read**, rather than an empty list, so
  that "not checked" can be told apart from "nothing missing". A check against a manuscript is
  unchanged.
- **The message for a missing manuscript names `manuscript = false`** as the alternative to
  setting `main`.
- **The prose check and audit refuse a document configured without a manuscript**.
- **`arxiv.check` reports that a document configured without a manuscript has nothing to submit.**
- **The arXiv upload carries only the floats the manuscript reads**: the files used by `\input` or
  `\includegraphics` outside a comment.
- **`research-helpers arxiv` lists the paths it writes relative to the project**, as the build
  commands do.

### Fixed

- **`--install` no longer copies a float onto itself.** When a document reads its floats from
  where they are built, `install` copied each file onto itself and `shutil` raised `SameFileError`.
  It now leaves them where they are, returns no paths, and the command line says there was nothing
  to install.

## [1.3.0] — 2026-10-18

### Added

- **`log`: `library-level`** (default `WARNING`), the level of every logger not obtained from
  `get_logger`, i.e. other libraries'. Also `setup_logging(library_level=...)`.

### Changed

- **`log`: other libraries' records below `WARNING` are no longer logged.** The root logger used to
  take the lower of the console and file levels, so a file at `DEBUG` would have collected every
  library's debug output once the fix below let it through. The root now carries the library level,
  and each logger from `get_logger` carries the console and file levels itself. A specific library is let through by giving its logger a level of its own. The same for all libraries can be set with `library-level`.
- **`log`: `get_logger()` without a name** takes the calling module's name when it is called,
  rather than at its first event, so that the logger can be given its level.
- **`reset_logging`** also clears the levels it gave loggers from `get_logger`.

### Fixed

- **`log`: records from other libraries are rendered.** A record logged through the standard
  library by anything but `get_logger`, e.g. matplotlib or an HTTP client, was lost, and a
  `--- Logging error ---` traceback printed in its place: structlog's level filter ran on it with no
  logger to ask. The filter now runs on structlog's own events only. The standard library has
  already filtered every other record by level before it gets there.

## [1.2.1] — 2026-10-17

### Fixed

- **`log`: `%`-style arguments are interpolated.** `logger.info('merged %d nodes', 12)` printed the
  template verbatim with `positional_args=(12,)` appended, because the processor chain lacked
  structlog's `PositionalArgumentsFormatter`. That is the standard library's idiom, and the one
  ruff's `G` rules ask for over an f-string.

## [1.2.0] — 2026-10-17

### Added

- **`research_helpers.prose`: numbers stated in prose.** `ProseRegistry` holds numbers in the prose
  as the fragment of the sentence that carries it, with `{}` where the number goes, and a function 
  computing it from the data. The check reads the document and reports every fragment that no longer 
  says what the data contains, with what the document prints in its place, plus sentences that have 
  vanished and entries whose data could not be computed.
- **Several documents.** `[tool.research-helpers.documents.<name>]` configures a manuscript beside
  the paper. Only `main` is required: the tables and figures directories, the `.bbl` and the build
  directory follow from it, and the widths are inherited from `[paper]`. `doctor` lists every
  document, marking values `[derived]` or `[inherited]`. New: `Project.documents`,
  `Project.document(name)`.
- **`build.Document`**: one manuscript's registries, and optionally its prose registry, built,
  installed, and checked together into and against that document's own directories and source.
  `Document.main()` gives `--install`, `--check` and `--list`.
- **`research_helpers.sweep.queue`: many sweeps through few arrays.** The unit of work is one slice
  of one sweep, a queue is a text file of units, and each element of one array runs a block of them.
  `plan-list`, `queue`, `run-units` and `quarantine` are new subcommands of every `Sweep`. Queues
  can be filtered by what the manifests record (`--where`, `--where-not`), shuffled by seed,
  resumed with `--pending` (re-running slices, never re-partitioning them), and refuse to overwrite
  a queue an array may still be reading.
- **`queue.sbatch`** template, its environment setup identical to `sweep.sbatch`'s (a test holds
  the two together).
- **`sweep.max-array`** setting (default 1,000): the most elements one array should carry. It
  splits queues across files and caps a sweep's planned width.
- **`collect` and `status` take several run directories or quoted globs.** `status` then prints one
  line per sweep.
- **`SWEEP_NO_RESUME=1`** on the `sbatch` line of either array template recomputes combinations
  already recorded.

### Changed

- **`sweep.sbatch` sets `--no-requeue`.** A re-queue after a node stopped answering can start a
  second copy of a task while the first still runs and corrupt the output, this prevents that 
  behaviour. A failed task is resubmitted instead, and resumes.
- **`Sweep.plan`'s `max_tasks` defaults to the project's `max-array`** rather than a fixed 1,000.
  Unchanged unless the setting is configured.
- **`Registry.report` takes the document's name**, so a second document's messages name it rather
  than "the paper". The default wording is unchanged.

## [1.1.0] — 2026-09-15

### Added

- **`sweep`: resubmission guidance.** `status` on an unfinished run now names the array indices that
  still hold work, collapsed into the syntax `--array` takes, alongside the width the run was planned
  at. New: `missing_task_indices` and `array_spec`.
- **`sweep`: artefacts.** An evaluation can return output too large for a results row under a key named 
  by `artefact_key`, and it is written to `artefacts/<combination_id>.json` instead of into the row. 
  The key is declared on the sweep so the manifest records that the run kept them. New: `read_artefact` 
  and `artefact_path`.
- **`sweep`: tuple parameters.** `tuple_params` declares parameters whose values are tuples rather
  than lists, so the type survives the round trip through the manifest's JSON. New: `restore_tuples`.
- **`sweep`: YAML configs.** `read_config` reads `.yaml` and `.yml` through `pyyaml` where it is
  installed.
- **`sweep`: default column order.** `collect_results` without `leading` now leads with the run's own
  configuration, read from the manifest. Manifests record `constants` for this. Previously the caller 
  had to name the columns or read an unordered table.
- **`sweep`: confidence intervals.** `aggregate_runs` combines several runs of one grid into a table
  carrying, per metric, a mean, a Student's *t* interval and a standard error.
- **`sweep.stats`**: `confidence_interval` and `student_t_quantile`, with **no dependencies**. The
  quantile is computed in the package—regularized incomplete beta by continued fraction, inverted by
  bisection. Tested against `scipy.stats.t.ppf`: worst relative error 2e-11 across the confidence 
  levels an interval reaches. `scipy` is in the `dev` extra as a test oracle and is not a runtime 
  dependency.
- **`job.sbatch`** template for single jobs (i.e. not grids).
- **`diagnose-env.sbatch`** template: captures the batch environment before and after activation, to
  tell an inherited `CONDA_PREFIX` apart from an environment that is genuinely incomplete.

### Changed

- **`sweep`: a missing Parquet engine is no longer a warning.** `collect_results` checks for one
  rather than catching the failure.
- **`sweep.sbatch`** now names both causes of a missing interpreter in its failure message, points at
  `diagnose-env.sbatch`, mentions `status` for the resubmission range, and honours `SWEEP_TASKS` for
  a deliberate re-partition.

## [1.0.0] — 2026-09-11

First public release.

The package was generalized out of three research projects that had each grown their own copy of
the same utilities.

### The idea

`research-helpers` reads a project's **wiring**—*i.e., where the paper lives, how wide it is, where
sweep runs are written—and nothing else. Research parameters stay in the project that owns
them. This wiring lives in one `[tool.research-helpers]` section of a project's `pyproject.toml`, 
which is also the project-root marker, so finding the configuration and finding the root are one
operation. Every setting has a working default, and every entry point is callable with plain
arguments and no project file at all.

### Added

- **`build`** — a registry of generated artefacts with three-way drift detection: a table the
  paper is behind on, one that is generated but never pulled in, and one typed by hand with no
  emitter behind it. `--check` exits non-zero, so "every number in the paper is generated from
  data in the repository, and is current" becomes a build status.
- **`latex`** — table assembly with the conventions a paper needs: half-up rounding, escaping 
  for text arriving from data, en-dashes for ranges, em-dashes for empty cells.
- **`display`** — parse a generated `.tex` table back into rows, spans and alignment, for reading
  in a notebook or asserting on in a test.
- **`figures`** — one matplotlib look across a project, and a `print` profile that sizes a figure
  to the document it is going into, so it renders in the paper at 1:1 with body-text-sized labels.
- **`arxiv`** — inventory a submission keyed by the paths it takes *inside* the upload, and check
  it against the engine and TeX Live year it will build under: filenames arXiv rejects, a `.bbl`
  that is missing, stale or in the wrong `biblatex` format, and `microtype` font expansion under an
  engine that has none.
- **`archive`** — byte-reproducible tarballs. Pinned `mtimes`, `uid`, and `gid`, normalised modes,
  sorted members, and an emptied gzip filename field, so a published checksum means something.
- **`sweep`** — plan a parameter grid once, run it as a scheduler job array, resume what was
  killed, collect the parts into one table. Resumption is per combination rather than per task,
  the manifest is written once so a sparse resubmission reproduces its original slices, and
  planning, running and status need only the standard library.
- **`log`** — *structlog* over the standard library, with separate console and file levels, colour
  only when the stream is a terminal, and progress bars that do not fight the log.
- **`research-helpers` CLI** — `doctor` prints every setting, the value in force and where it came
  from; `arxiv` assembles, checks, packs and previews a submission.
- Lengths may be written in inches, millimetres, centimetres, or TeX points by changing a key's
  suffix: `text-width-pt = 468.0` is what `\showthe\textwidth` prints, copied across with no
  arithmetic in between.
- Full documentation at <https://gpizzorno.github.io/research-helpers/>.

### Notes for packagers

- Requires Python 3.11 or newer.
- **The core package has no third-party dependencies.** Capabilities are opt-in extras:
  `figures` (matplotlib, seaborn), `log` (structlog, colorama, tqdm), `sweep` (pandas, pyarrow),
  and `latex`, which is standard library only and exists, so the capability is discoverable.
  Importing `research_helpers` pulls in none of them.
- The package ships a `py.typed` marker, so annotations are visible to type checkers.

### Verified

- 276 tests, 97% coverage, run against Python 3.11, 3.12, and 3.13 in CI.
- The documentation builds with warnings as errors.

[1.0.0]: https://github.com/gpizzorno/research-helpers/releases/tag/v1.0.0
