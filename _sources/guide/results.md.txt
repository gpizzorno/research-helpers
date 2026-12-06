# Result Files

An emitter may take its numbers from a result file written by an experiment script. When that file is missing, for instance because a cluster job has not been submitted yet, the emitter fails with a bare `FileNotFoundError`, which gives the path and nothing else. {py:class}`~research_helpers.results.Results` maps each result file to the command needed to produce it, so that the error for a missing file includes that command. The mapping also records the provenance of each result file.

## Registering the Commands

The registry is created once, in a module imported by the emitters, with the directory holding the result files and the command for each file:

```python
from research_helpers.results import Results

results = Results('runs', {
    'damping.json': 'python scripts/eval_damping.py --out runs/damping.json',
    'timing.json': 'sbatch scripts/slurm/script.sbatch scripts/eval_timing.py --out runs/timing.json',
})
results.register('suite.json.gz', 'python scripts/build_suite.py   # about two hours')
```

Relative paths start at the project root, not at the working directory, both in the directory given to `Results`, such as `'runs'`, and in each command. A command may also end in a comment, such as an estimate of its running time.

## Reading a Result

{py:meth}`~research_helpers.results.Results.read` parses a `.json` or a `.json.gz` file by its suffix. The path of any other file, such as a Parquet table, comes from {py:meth}`~research_helpers.results.Results.path`, which first checks that the file exists:

```python
@tables.register('tab:damping')
def damping() -> str:
    """Pairing gain at each damping factor."""
    data = results.read('damping.json')
    ...


scores = pd.read_parquet(results.path('scores.parquet'))
```

When the file is missing, both raise {py:class}`~research_helpers.results.MissingResultError`, a `FileNotFoundError` with a message giving the command:

```text
research_helpers.results.MissingResultError: runs/damping.json not found. To produce it, run:
    python scripts/eval_damping.py --out runs/damping.json
```

A file with no registered command is still read when present. When it is missing, the error says that no command is registered:

```text
research_helpers.results.MissingResultError: runs/pilot.json not found, and no command is registered for it. Register the command needed to produce it with Results.register.
```

## Checking the Commands

A command pointing to a script missing from the repository still looks runnable, which is worse than having no command at all. {py:meth}`~research_helpers.results.Results.missing_scripts` looks for each script under the project root and lists the missing ones, for use in a test:

```python
from paperdemo.sources import results


def test_every_command_points_to_a_script_that_exists():
    assert results.scripts(), 'no command points to a script'
    assert not results.missing_scripts()
```

With the registry above and only `scripts/eval_damping.py` present, the second assertion fails, since `missing_scripts` returns `['scripts/eval_timing.py', 'scripts/slurm/script.sbatch']`. A word in a command counts as a script if it ends in `.py`, `.sh`, or `.sbatch`. Modules run with `python -m` are not checked. The first assertion keeps the test from passing when no command points to a script at all.

`Results` does not check that every file read by an emitter has a registered command. Where each file is read through one accessor, the names passed to it can be collected and compared with the keys of {py:attr}`~research_helpers.results.Results.producers`.
