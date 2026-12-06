# Cluster Jobs

Four `sbatch` templates ship with the package. One is copied out with:

```sh
cp "$(python -c 'from importlib.resources import files; print(files("research_helpers")/"templates"/"sweep.sbatch")')" .
```

| Template | Description |
| --- | --- |
| `sweep.sbatch` | Runs one array task per slice of a planned grid, described in [Parameter Sweeps](sweeps.md). |
| `queue.sbatch` | Runs one block of a queue file per array element, for many sweeps at once, described in [Many Sweeps Through Few Arrays](queues.md). |
| `job.sbatch` | Runs one script as a single job. |
| `diagnose-env.sbatch` | Diagnostics for when a job cannot find the interpreter. |

Each has an `EDIT THIS BLOCK` fence around the parts that require configuration—account, partition, module loads, environment name.

## Safeguards in the Templates

**Thread oversubscription.** Every template sets `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, and `NUMEXPR_NUM_THREADS` to the cores the scheduler granted. Without this, a task granted one core still sees the whole node through BLAS and spawns a thread per core.

**The interpreter.** They call `$CONDA_PREFIX/bin/python` by absolute path rather than trusting `PATH`. This guards against an activation that appears to succeed but leaves `PATH` wrong, so that `python` falls through to the base install and the job fails at its first third-party import. `sweep.sbatch` and `queue.sbatch` share this setup line for line, and a test keeps the two identical.

**Re-queuing.** Every template but `diagnose-env.sbatch` sets `--no-requeue`. When a node stops answering, a re-queue can start a second copy of a task or a job while the first is still running, and both write the same files from two nodes. An array's part file is then corrupted beyond repair ([Elements That Ran Twice](queues.md#elements-that-ran-twice)). A failed task or job is resubmitted instead, and a task resumes from its last recorded combination.

**Memory.** The same three templates ask for 1G per core, a low default rather than a sizing. A job that needs more fails with `OUT_OF_MEMORY`, where a high default would hold memory left unused. Each submission is sized from the peak memory of a worst-case task or job, the `MaxRSS` reported by `sacct`, divided by its CPUs, times 1.5, and passed as `--mem-per-cpu` on the `sbatch` line:

```sh
sacct -j 1234567 --format=JobID,State,Elapsed,MaxRSS
sbatch --array=1-500 --mem-per-cpu=3G sweep.sbatch runs/my-sweep
```

**Forcing a re-run.** `SWEEP_NO_RESUME=1` on the `sbatch` line recomputes combinations already recorded. A combination's id is hashed from its parameters alone, so after a change to the code or the environment, a resumed task finds every combination recorded and exits cleanly, exactly like a success. Its log then reads "nothing to do", followed by an explanation on how to force a re-run.

## Single Jobs

`job.sbatch` runs work that is not a grid: a diagnostic battery over a whole dataset, a one-off scaling measurement, a build step too large for a login node. Each job has its own arguments and writes its own single output file, so there is nothing for a manifest to describe.

```sh
sbatch job.sbatch scripts/evaluate.py --preset full --out runs/full.json
sbatch -t 0-12:00 --mem-per-cpu=32G job.sbatch scripts/evaluate.py --out runs/big.json
```

Resources are overridden at submit time, so one template covers jobs of any size.

:::{note}
The template also has a commented block for checking the environment *before* the work starts.
:::

## Resubmitting

`sweep.sbatch` takes a sparse array, and slices come from the manifest rather than from the width of the array submitted, so resubmitting two killed tasks reproduces exactly the slices they had:

```sh
sbatch --array=17,42 sweep.sbatch runs/my-sweep
```

`status` prints that range already collapsed ([Status](sweeps.md#status)).

## Accounting

`research-helpers sacct` reads the scheduler's accounting, for the compute a project has used and the memory its jobs need. On the cluster, `pull` writes the table, running `sacct` once for each day of the range, since an accounting database can refuse a wide range of dates. A job running across midnight is kept once, with its last row:

```sh
research-helpers sacct pull --start 2026-08-01
```

The table is written to `logs/sacct_usage.tsv`, beside the job logs. Copied back, `report` reads it:

```text
$ research-helpers sacct report --exclude 'other-.*'
4 jobs, 14.0 core-hours (OUT_OF_MEMORY 8.7, TIMEOUT 4.0, COMPLETED 1.4)
  job                8.7
  sweep              5.4
left out by name: 1 job, 6.0 core-hours, 1 job name

table ids 61200345-61200402, logs 61200345-61200391, 4 logged jobs, 0 without a row

memory per CPU, by job name (suggested: the worst job's peak times 1.5):
  job name     jobs  requested      peak  suggested
  job             1       256M      282M  --mem-per-cpu=500M
  sweep           3       1.0G      701M  --mem-per-cpu=1100M
```

Core-hours are the cores times the elapsed time, by job name and by final state. A failed, cancelled, or timed-out job counts, since it held its cores. `--exclude` leaves out the jobs with a whole name matching its expression, such as another project's under the same account, and repeats.

The coverage compares the table with the job logs. It is complete only when the table spans the logs' job ids and every logged job has a row, and until then `report` exits with `1`, since a total from a partial table is not to be quoted. The logs are found by the names written by the templates, `sweep_%A_%a.out`, `queue_%A_%a.out`, and `job_%j.out`, and `--log` gives other names, once each. A task of an array logged by `%j` carries its own job id, while `sacct` writes `<array>_<task>`, so `pull` records that id as well, as `JobIDRaw`, and the task's log matches it.

The memory table sets each job name's largest request beside the peak of its worst job, the largest `MaxRSS` amongst its steps, both per CPU. The suggested request follows the rule in [Memory](#safeguards-in-the-templates): the peak times 1.5, rounded up. `--json PATH` also writes the report as JSON, and {py:func}`~research_helpers.sweep.accounting.usage` returns the same result to a script.
