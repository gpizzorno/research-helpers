# Parameter Sweeps

{py:mod}`research_helpers.sweep` runs a parameter grid as a scheduler job array. The grid is planned once, the array is submitted, each task works on its own slice, and the results are then collected together.

It fits one shape, *one parameter grid, one expensive function, independent tasks*, and does not suit tasks that depend on each other, or a grid generated during the run.

Planning, running, and checking status need only the standard library. The `sweep` extra (which depends on `pandas` and `pyarrow`) is needed for `collect`, so a status check from a login node needs no extra.

## Defining the Sweep

```python
"""A sweep over a toy objective."""

from research_helpers.sweep import Sweep

sweep = Sweep()


@sweep.context
def prepare(manifest, run_dir):
    """Load anything every combination in this task needs, once per task."""
    return {'dataset': manifest.metadata.get('dataset', 'demo')}


@sweep.evaluate
def evaluate(params, context):
    """Score one parameter combination."""
    objective = params['alpha'] * params['beta'] + len(context['dataset'])
    return {'objective': round(objective, 4), 'seeds': 5}


if __name__ == '__main__':
    raise SystemExit(sweep.main())
```

`@sweep.evaluate` is the expensive function: one combination in, a `dict` of measurements out. `@sweep.context` is optional and runs once per *task* (not once per combination).

## Configuring the Grid

```toml
notes = "toy objective, alpha x beta"

[metadata]
dataset = "demo"

[grid]
alpha = [0.1, 0.5, 1.0]
beta = [1, 2, 4, 8]

[constants]
tolerance = 1e-6
```

`grid` is swept over, while `constants` are passed to every combination unchanged. TOML, JSON, and YAML are all accepted.

:::{note}
`constants` are part of a combination's identity. Two sweeps over the same grid with different constants produce different `combination_id`s and cannot collide in a shared results table.
:::

Two further keys change how a run is recorded rather than what it sweeps:

```toml
tuple_params = ["window"]
artefact_key = "cover"
```

`tuple_params` lists the parameters taking tuples as values, rather than lists. JSON has no tuple, so without this an evaluation receives a `list` in place of the `tuple` passed by the planning process. Declaring a parameter does not change any `combination_id`, so it can be added to a sweep that is already part-way through.

`artefact_key` is described under [Artefacts](#artefacts).

## Planning

```bash
$ python sweep_demo.py plan --config config.toml --run-dir runs/demo --tasks 4
planned 12 combinations over 4 array tasks (~3 per task)
manifest: runs/demo/manifest.json

submit with:
  sbatch --array=1-4 <your sweep script> runs/demo
```

The `sbatch` line names the job template set as `sweep-script` under [`[tool.research-helpers.sweep]`](../configuration.md#sweep), such as a copy of `sweep.sbatch` ([Cluster Jobs](cluster.md)), and a placeholder when none is set.

The manifest is the run's record. It holds the grid, every expanded combination with its `id`, the array width, the metadata, and the notes. It is written once and read by every task, and nothing recomputes the partition.

That means that if tasks 17 and 42 are killed, and then resubmitted with `--array=17,42`, they reproduce exactly the slices they had originally, because the width comes from the manifest rather than from the size of the array.

## Running

Each task writes its own part file, so no two tasks write to the same file, and no locking is needed:

```bash
$ python sweep_demo.py run --run-dir runs/demo --task 1
[task 1/4] combinations 0..2 (3 assigned, 0 already done, 3 to run)
[task 1] 1/3 7789d6bcd687 in 0.0s
[task 1] 2/3 3e8101ffc006 in 0.0s
[task 1] 3/3 fcbd23e1d4ff in 0.0s
wrote runs/demo/parts/task-00001.jsonl
```

`--task` is for running manually. Under a scheduler it is read from the environment—`SLURM_ARRAY_TASK_ID`, and the SGE, PBS, and LSF equivalents.

If a task that has already finished is resubmitted, it does nothing:

```bash
$ python sweep_demo.py run --run-dir runs/demo --task 1
[task 1/4] combinations 0..2 (3 assigned, 3 already done, 0 to run)
```

The ability to resume is per *combination*, not per task, so a task killed by the wall-time keeps everything it had finished. Part files are [JSON Lines](https://jsonlines.org) written one at a time and flushed. A truncated final line from a task killed mid-write is skipped on reading, so it cannot corrupt the output.

Results are converted to JSON-compatible formats before they are written. NumPy scalars are unwrapped, and tuples and sets are recorded as lists, through nested containers:

```python
@sweep.evaluate
def evaluate(params, data):
    return {'f1': np.float64(0.83), 'window': (4, 12)}   # recorded as 0.83 and [4, 12]
```

The conversion function is available as `jsonable` for writing files alongside the parts:

```python
from research_helpers.sweep import jsonable
```

## Status

```console
$ python sweep_demo.py status --run-dir runs/demo
  planned                12
  completed              3
  remaining              9
  percent                25.0
  mean_runtime_seconds   0.01
  total_compute_seconds  0.0
  manifest_n_tasks       4
  unfinished_tasks       2-4

Resubmit the unfinished slices. Resuming skips the combinations already recorded:
  sbatch --array=2-4 <your sweep script> runs/demo

The range comes from the MANIFEST (n_tasks=4), not from the
config. If the config's task cap changed after this run was planned the two disagree,
and the plan must be re-run to adopt the new value.
```

An unfinished run lists the array indices still holding work, collapsed into `--array`'s syntax. A task counts as unfinished if *any* combination in its slice is missing, so a task killed by the wall-time part-way through comes back and resumes where it stopped.

The width matters as much as the range. Slices come from the manifest, not from the width of the array submitted, so an array narrower than the manifest's width leaves the tail unrun: nothing fails anywhere, and the sweep stops short. The tail is left unrun in this way when a config's `max_tasks` changes *after* a run directory was planned, which is why `status` prints the run's own width.

## Collecting

```bash
$ python sweep_demo.py collect --run-dir runs/demo --leading combination_id alpha beta objective
collected 12 combinations -> runs/demo/results.csv
combination_id  alpha  beta  objective  tolerance  seeds  task_index  runtime_seconds
  7789d6bcd687    0.1     1        4.1   0.000001      5           1            0.011
  3e8101ffc006    0.1     2        4.2   0.000001      5           1            0.013
  fcbd23e1d4ff    0.1     4        4.4   0.000001      5           1            0.011
  c15e73c315a4    0.1     8        4.8   0.000001      5           2            0.011
```

Duplicate `id`s—e.g., from a task that ran twice—are deduplicated. `--leading` lists the columns to put first, and a name that is not a column is ignored. Without it the table leads with the run's own configuration, taken from the manifest: the `id`, then the constants, then the swept parameters, followed by the measurements.

The rows are sorted by the leading columns other than the `id`, except any column of lists. {py:func}`~research_helpers.sweep.collect_results` takes `sort_by` for other columns, in order, or an empty list to keep the rows in task order. {py:func}`~research_helpers.sweep.write_parquet` writes a table assembled elsewhere to `results.parquet` in a run directory, with a column of lists as Parquet lists, or as text where pyarrow refuses it (lists of mixed types, or lists beside other values).

:::{note}
The parameters are recorded by the engine. The table above holds `alpha`, `beta`, and `tolerance`, even though `evaluate` returns only `objective` and `seeds`. The runner merges the combination's parameters into the record, so a table of results can be read on its own without joining it back to the manifest by `id`.
:::

## Artefacts

Some evaluations produce objects too large for a results row—*e.g.*, a community cover, a fitted model, or a per-item prediction dump. Returning such an object from `evaluate` puts it in the row, where it makes the table unreadable and the CSV huge.

Given the key holding the object, the engine moves it out of the row:

```toml
artefact_key = "cover"
```

```python
@sweep.evaluate
def evaluate(params, graph):
    cover = detect(graph, **params)
    return {'n_communities': len(cover), 'modularity': score(graph, cover), 'cover': cover}
```

The row keeps `n_communities` and `modularity`, the cover is written to `runs/demo/artefacts/<combination_id>.json` and read back with `read_artefact`:

```python
from research_helpers.sweep import read_artefact

cover = read_artefact('runs/demo', '7789d6bcd687')
```

The key is declared on the sweep config rather than passed at run time, so the manifest records that the run kept artefacts (otherwise a run with no artefacts is indistinguishable from one with artefacts never written). `--artefact-key` overrides it for a single task.

## Aggregating Several Runs

A benchmark is usually one draw from a family—a subsample of a graph, a synthetic instance, a split—and the draws differ from each other more than the parameters do. To run the same grid over several independent draws, and aggregate the results:

```python
from research_helpers.sweep import aggregate_runs

frame = aggregate_runs(['runs/sub01', 'runs/sub02', 'runs/sub03', 'runs/sub04', 'runs/sub05'])
```

```text
   alpha  beta  n_runs  objective_mean  objective_ci  objective_sem
     0.1     1       5           4.118         0.214          0.077
     0.1     2       5           4.232         0.187          0.067
```

Each metric gets a mean, the half-width of a 95% interval, and the standard error. The interval uses Student's *t* rather than the normal approximation (aggregation is over a handful of runs and at that size the normal understates it). A single run reports `NaN`.

Metrics default to every numeric column that is not a grouping column or engine book-keeping. A metric missing from one run of several—a measurement added part-way through a series—aggregates over the runs that have it rather than voiding the row.

Unlike `aggregate_runs`, which needs the `sweep` extra for pandas, the statistic behind it does not:

```python
from research_helpers.sweep import confidence_interval

mean, half_width, error = confidence_interval([0.82, 0.79, 0.88, 0.81, 0.85])
```

`confidence_interval` requires only the standard library, so it works wherever `plan`, `run`, and `status` work. The Student's *t* quantile is computed by the package itself ({mod}`research_helpers.sweep.stats` gives its accuracy and limits).

## Sizing the Array

```bash
$ python sweep_demo.py estimate --run-dir runs/demo --samples 4
mean 12.4s/combination over 4 random samples (min 9.8, median 12.1, max 15.6)
  95% confidence interval on the mean: 8.7s to 16.1s
estimated serial total: 0.0 compute-hours, measured alone on a node

No contention factor is set, so these numbers are optimistic: a real array puts
many tasks on one node, competing for memory bandwidth, and each combination takes
longer than it does alone. Measure yours by timing the same combinations both ways,
then set contention-factor under [tool.research-helpers.sweep].

per-task wall-time:
   100 tasks -> ~1 combinations/task -> 0.00 h
   500 tasks -> ~1 combinations/task -> 0.00 h
  1000 tasks -> ~1 combinations/task -> 0.00 h
```

Samples are drawn at random, not strided. A strided sample through a grid with the expensive parameter as its first axis gives a mean that is systematically wrong, and the error does not shrink with more samples.

The interval gives the precision of this sample's mean, and narrows as `--samples` rises. The spread gives the grid's variation around that mean. A wide spread means that no single number describes the grid, regardless of the number of samples.

With `contention-factor` set, the projection is included:

```text
projected in-array: ~0.0s/combination at 1.8x contention, ~0.0 compute-hours total
```

## A Project's Own Manifest

A project with manifests carrying fields beyond the `metadata` and `constants` of {py:class}`~research_helpers.sweep.Manifest` gives its manifest class to the sweep. The class needs `combinations`, `n_tasks`, `n_combinations`, and a `load(run_dir)` class method ({py:class}`~research_helpers.sweep.SweepManifest`), and its `grid`, `constants`, `metadata`, and `artefact_key` are read where present. Planning stays with the project, which overrides `plan_config` to write its own manifest:

```python
from research_helpers.sweep import Sweep, expand_grid, read_config

from my_project.grid import ProjectManifest


class ProjectSweep(Sweep):
    def plan_config(self, config, run_dir, n_tasks=None):
        settings = read_config(config)
        manifest = ProjectManifest(
            dataset=settings['dataset'],
            method=settings['method'],
            grid=settings['grid'],
            combinations=expand_grid(settings['grid'], {'dataset': settings['dataset']}),
            n_tasks=n_tasks or settings['max_tasks'],
        )
        manifest.save(run_dir)
        return manifest


sweep = ProjectSweep(manifest_class=ProjectManifest, artefacts_dir='covers', leading=['combination_id', 'dataset'])
```

Every other command then reads the manifest through that class, and the context receives it with its own fields. `artefacts_dir` keeps the artefacts in the directory used by the project's earlier runs, and `leading` sets the columns put first by `collect`. `--where` and `--where-not` look a key up in the manifest's `metadata`, its `constants`, and then its own fields, so `--where method=fast` selects by a field of the project's manifest. The functions take the class as `manifest_class`, as in `run_status(run_dir, manifest_class=ProjectManifest)`.

## A Project's Own Options

A subclass adds options to the commands by overriding `add_arguments`, and commands of its own by overriding `add_commands`. The parsed arguments are kept on `args`, read by the context, and `args` is `None` outside the command line:

```python
class ProjectSweep(Sweep):
    def add_arguments(self, commands):
        for name in ('run', 'run-units', 'estimate'):
            commands[name].add_argument('--data-dir', default='data')

    def add_commands(self, commands):
        commands.add_parser('datasets', help='list the registered datasets')
        return {'datasets': self.datasets}

    def datasets(self, args):
        print('\n'.join(registered_datasets()))
        return 0

    def build_context(self, manifest, run_dir):
        data_dir = self.args.data_dir if self.args is not None else 'data'
        return load_graph(manifest.dataset, data_dir)
```

`add_arguments` receives each command's parser by name, those added by `add_commands` included. A handler returned by `add_commands` takes the parsed arguments and returns an exit status. An option added to some commands is refused by the others.

## Submitting

Templates for `sbatch` ship with the package, along with the environment diagnostic for when a job fails before it reaches the code, described in [Cluster Jobs](cluster.md).

A campaign of many sweeps is better submitted through a few queues than as one array per sweep ([Many Sweeps Through Few Arrays](queues.md)).
