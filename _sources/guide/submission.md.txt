# arXiv and Zenodo

The {py:mod}`~research_helpers.arxiv` and {py:mod}`~research_helpers.archive` modules automate the steps of a submission and make its packages reproducible: a submission that compiles locally also compiles on arXiv, and archives of identical content have identical checksums.

## arXiv

`--dry-run` runs the inventory and the checks and writes nothing, so it is safe in CI, and it exits with `1` if anything is wrong.

```bash
$ research-helpers arxiv --dry-run
  paper.tex                                         125.3 KB
  paper.bbl                                         341.2 KB
  tables/annotation-effort-efficiency.tex             1.2 KB
  tables/consistency.tex                              1.1 KB
  ...
  figures/pos-distribution.png                       83.3 KB

  18 files, 1.21 MB
  bbl format 3.3 (TeX Live 2025)

ready to upload: select xelatex and TeX Live 2025

(dry run, nothing written)
```

Without `--dry-run`, the command writes to the submission directory. `--tar` also packs it, and `--preview` compiles it with the engine used by arXiv, so the output can be verified.

{py:func}`~research_helpers.arxiv.manifest` keys every file by the path it takes *inside* the submission, relative to the manuscript's directory. So a table installed at `tex/tables/scores.tex` and read as `\input{tables/scores}` is uploaded as `tables/scores.tex` and resolves identically on arXiv.

From the tables and figures directories, only the files read by the manuscript are uploaded, *i.e.*, those used by `\input` or `\includegraphics`, outside a comment. Files not read by the manuscript, such as a table left behind when its `\input` was removed, are listed in the report:

```bash
$ research-helpers arxiv --dry-run
  paper.tex                        0.3 KB
  paper.bbl                        0.1 KB
  tables/scores.tex                0.0 KB
  figures/learning-curve.png      16.3 KB

  4 files, 0.02 MB
  bbl format 3.3 (TeX Live 2025)
  not uploaded, since no \input or \includegraphics in paper.tex reads them: tables/ablation.tex

ready to upload: select xelatex and TeX Live 2025

(dry run, nothing written)
```

A float read in some other way, *e.g.,* through a macro, is also omitted, and `--preview` shows that the submission cannot compile without it. Such a file is included by writing the reference out, or by passing the file to {py:func}`~research_helpers.arxiv.manifest` in `extra`. A package loaded by the manuscript from its own directory, such as the `rhtextmath.sty` copied there by `research-helpers sty`, is uploaded with it.

### A Second Document

A [second document](documents.md) is submitted with `--document` and its name. Its submission is built in its own build directory, so the paper's is left as is:

```bash
$ research-helpers arxiv --document note --tar
  note.tex               0.1 KB
  note.bbl               0.1 KB
  tables/rates.tex       0.0 KB

  3 files, 0.00 MB
  bbl format 3.3 (TeX Live 2025)

ready to upload: select xelatex and TeX Live 2025

wrote build/note/arxiv/
packed build/note/arxiv.tar.gz (0.00 MB)
```

### The Checks

{py:func}`~research_helpers.arxiv.check` returns every reason why the submission would be rejected or would fail to build:

**A filename refused by arXiv.** Only the characters `[A-Za-z0-9_+,=.-]` are permitted.

**A missing or stale `.bbl`.** arXiv does not run `biber`, so an uploaded `.bbl` *is* the bibliography.

**`microtype` font expansion under XeTeX.** `expansion=true` is a hard error under `xelatex` and `xetex`, which have no font expansion.

**A marker left in the text.** A project can list text that must not reach a submission, such as the placeholders it writes for a page number or a citation still to be found:

```toml
[tool.research-helpers.arxiv]
markers = ["[PAGE]", "[CITATION NEEDED]"]
```

Each is looked for in every TeX file uploaded, the `.bbl` included, outside comments:

```bash
$ research-helpers arxiv --dry-run
  paper.tex                        0.3 KB
  paper.bbl                        0.1 KB
  tables/scores.tex                0.0 KB
  figures/learning-curve.png      16.3 KB

  4 files, 0.02 MB
  bbl format 3.3 (TeX Live 2025)
  not uploaded, since no \input or \includegraphics in paper.tex reads them: tables/ablation.tex

1 problem(s):
  - marker [PAGE] left in paper.tex: line 4. Remove it before uploading
```

No marker is looked for unless one is configured.

**Alt text without a width.** An `\includegraphics` with `alt=` but no `width=` in its options is reported with its lines. Under `xkeyval`, loaded by `libertinus`, an `alt` value holding a comma drops the graphic with no error, and a `width` beside it keeps the graphic.

{py:func}`~research_helpers.arxiv.warnings` lists issues that are worth fixing before an upload but do not stop the submission. It reports one: a PDF property missing from every `\hypersetup` uploaded. Without `pdftitle` and `pdfauthor`, the PDF built by arXiv has no title or author in its properties, and a PDF viewer shows the file name in their place. The report lists the warnings after the problems.

### The Form

`research-helpers arxiv --form` prints the fields of arXiv's submission form, in place of the upload:

```text
$ research-helpers arxiv --form
Title:     Dignissimos Veritatis in Quod Non Aspernatur
Authors:   John P. Sm\'{\i}th
Abstract:  (158 of 1,920 characters)
Voluptatem autem quisquam qui qui. Culpa enim porro magnam iure incidunt. Hic fugiat iusto aperiam labore repellat nesciunt quia. Numquam incidunt rerum quia.
Comments:  12 pages, 1 figure, 2 tables
```

The title and the authors lose their line breaks, spacing commands, and notes such as `\thanks` and `\textsuperscript`, and keep their accents and maths as TeX, accepted by the form. The abstract is written as the text it prints, in one paragraph: dashes and accents as Unicode characters, quotes as ASCII ones, `\emph` and its kin as their text, and inline maths in a small subset of Unicode. Anything outside that subset, such as a citation, is refused by name, and `--abstract FILE` then takes the abstract as plain text from a file. The command fails when the abstract is longer than arXiv's 1,920 characters. The counts come from the `.aux`: the last page, and the entries of the lists of figures and tables.

## Reproducible Archives

{py:mod}`research_helpers.archive` writes tarballs that are byte-identical across runs and machines. A tarball by default records `mtimes`, `uids`, `gids`, and the compressing machine's filename in the *gzip* header, and uses the order returned by the file system. Two archives of identical content thus get different checksums.

{py:func}`~research_helpers.archive.write_archive` pins each of those: `mtime` to a fixed epoch, `uid` and `gid` to zero. It also normalizes modes, sorts members, sets `GNU_FORMAT`, and empties the gzip header's filename field.

```python
from research_helpers.archive import archive_directory, digest, write_checksums

archive = archive_directory('build/deposit.tar.gz', 'build/deposit')
write_checksums([archive], 'build/SHA256SUMS')
```

{py:func}`~research_helpers.archive.digest` always gives the same answer for the same content.

An archive is written beside its target and renamed over it, so a hard link to the old archive, such as one in the upload folder, keeps the old bytes rather than taking half-written ones. `verify=True` reads every member back and compares it with its source before the rename.

### Assembling the Upload

{py:func}`~research_helpers.archive.dist` puts a deposit's files in one folder under their public names, hard-linked or, across file systems, copied, and writes one `SHA256SUMS` over them all. It prints each file's MD5, which Zenodo shows beside each file of a record, and with `verify=True` reads every file back against `SHA256SUMS`:

```python
from research_helpers.archive import archive_directory, dist

models = archive_directory('build/models-2026-12-05.tar.gz', 'build/models', verify=True)
suites = archive_directory('build/suites-2026-12-05.tar.gz', 'build/suites', verify=True)
dist('dist', {'models.tar.gz': models, 'suites.tar.gz': suites, 'README.md': 'README.md'}, verify=True)
```

```text
dist: 3 files and SHA256SUMS. MD5, to compare with the record on Zenodo:
  README.md      b971f9a36990967bdeb3cd509cfd96a6
  models.tar.gz  320afaedbb8747e9ea76b2452d652791
  suites.tar.gz  76a3d5971e59b2b6c4f3317d223f81fa
dist: every file verified against SHA256SUMS
```

A file rebuilt since the last `dist` is linked again. A file in the folder that is not in the deposit is refused, since it would be uploaded with it, and so is a public name with a folder in it.

### Checking and Unpacking a Deposit

{py:func}`~research_helpers.archive.member_checksums` writes a checksum file of an archive's members, named as inside the archive. Published beside the archive, it lets a reader check the files already present with {py:func}`~research_helpers.archive.verify_checksums`, which reports those missing and those with other bytes, and complete a partial set without downloading the archive again.

{py:func}`~research_helpers.archive.unpack` places an archive's files. Every member must lie inside the destination, and inside `root` if one is given, and be a regular file or a directory. With `checksums`, every file must be listed and match its digest. The files are written to a staging folder and moved into place only once the whole archive has been read, so a refused archive leaves the destination unchanged:

```python
from research_helpers.archive import read_checksums, unpack, verify_checksums

checksums = read_checksums('suites.sha256')
found = verify_checksums(checksums, 'data')
unpack('suites.tar.gz', 'data', checksums=checksums, wanted=found.missing + found.differing)
```

### Fetching a Deposit

`research-helpers zenodo` reads a record by its DOI, its URL, or its id. A concept DOI, shared by every version of a deposit, gives the latest version. `list` prints the record's files and sizes:

```text
$ research-helpers zenodo list 10.5281/zenodo.24541807
record 24541808 (version 1.0.0)
  LICENCE                          1,314 bytes
  README.md                        4,988 bytes
  SHA256SUMS                       6,669 bytes
  ...
  sbm-benchmarks.tar.gz       15,977,739 bytes
```

`fetch` downloads them, or those given with `--file`, into the folder given with `--into`:

```text
$ research-helpers zenodo fetch 10.5281/zenodo.24541807 --into downloads --file sbm-benchmarks.tar.gz
fetched downloads/sbm-benchmarks.tar.gz
```

Each file is downloaded into a staging folder, checked against the MD5 recorded by Zenodo and against the record's `SHA256SUMS` when it has one, and moved into place only once it passes. A file already present with the recorded bytes is not downloaded again, and `--force` downloads it anyway. {py:func}`~research_helpers.zenodo.fetch` does the same in Python, and an archive fetched is unpacked with {py:func}`~research_helpers.archive.unpack`.
