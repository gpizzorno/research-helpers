"""Merge per-task part files back into one results table."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from research_helpers.sweep.grid import Manifest, slice_bounds
from research_helpers.sweep.runner import PARTS_DIR

if TYPE_CHECKING:
    from collections.abc import Iterable

    import pandas as pd

    from research_helpers.sweep.grid import SweepManifest

__all__ = ['array_spec', 'collect_results', 'missing_task_indices', 'read_parts', 'run_status', 'write_parquet']

RESULTS_STEM = 'results'

# engines pandas can use to write Parquet
PARQUET_ENGINES = ('pyarrow', 'fastparquet')


def read_parts(run_dir: Path | str) -> list[dict[str, Any]]:
    """Read every result recorded by this run's tasks.

    Arguments:
        run_dir: the run directory.

    Returns:
        One dict per recorded result, in task order. A partial final line, left by a task killed
        mid-write, is skipped.

    Raises:
        FileNotFoundError: if the array has not run yet.

    """
    parts = Path(run_dir) / PARTS_DIR
    if not parts.exists():
        msg = f'no parts directory at {parts}. Has the array run yet?'
        raise FileNotFoundError(msg)

    records, malformed = [], 0
    for path in sorted(parts.glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                malformed += 1

    if malformed:
        print(f'warning: skipped {malformed} malformed line(s), most likely tasks killed mid-write')
    return records


def leading_columns(run_dir: Path | str, *, manifest_class: type[SweepManifest] = Manifest) -> list[str]:
    """Return the configuration columns of a run, in the order they should be read.

    The id first, then the constants, then the swept parameters. Everything else is a measurement.

    Arguments:
        run_dir: the run directory.
        manifest_class: the class of the run's manifest, for a project with its own ('SweepManifest').

    Returns:
        The column names, or an empty list if the run has no manifest to describe it.

    """
    try:
        manifest = manifest_class.load(Path(run_dir))
    except (FileNotFoundError, TypeError, ValueError):
        return []
    constants, grid = getattr(manifest, 'constants', {}), getattr(manifest, 'grid', {})
    return ['combination_id', *sorted(constants), *sorted(grid)]


def collect_results(
    run_dir: Path | str,
    *,
    write: bool = True,
    leading: Iterable[str] | None = None,
    sort_by: Iterable[str] | None = None,
    manifest_class: type[SweepManifest] = Manifest,
) -> pd.DataFrame:
    """Merge the part files into a table de-duplicating by combination id.

    Duplicates are legitimate: a re-queued task can recompute a combination whose result was
    already flushed. The last record written wins.

    Arguments:
        run_dir: the run directory.
        write: also write 'results.csv', and 'results.parquet' where an engine is installed.
        leading: columns to move to the front, so the table reads configuration first and
            measurements second. Defaults to the run's own parameters, taken from the manifest.
            Pass an explicit sequence to override it, or an empty one to leave the order alone.
        sort_by: columns to sort the rows by, in order. Defaults to the leading columns other than
            'combination_id'. Pass an empty sequence to keep the rows in task order. A column missing
            from the table, or holding lists, is skipped, since pandas cannot sort lists.
        manifest_class: the class of the run's manifest, for a project with its own ('SweepManifest').

    Returns:
        One row per combination.

    """
    import pandas as pd  # noqa: PLC0415

    directory = Path(run_dir)
    records = read_parts(directory)
    if not records:
        return pd.DataFrame()
    if leading is None:
        leading = leading_columns(directory, manifest_class=manifest_class)

    frame = pd.DataFrame(records)
    if 'combination_id' in frame:
        frame = frame.drop_duplicates(subset='combination_id', keep='last')

    front = [column for column in leading if column in frame.columns]
    frame = frame[front + [column for column in frame.columns if column not in front]]

    if sort_by is None:
        sort_by = [column for column in front if column != 'combination_id']
    sortable = [
        column
        for column in sort_by
        if column in frame.columns and not frame[column].map(lambda value: isinstance(value, list)).any()
    ]
    if sortable:
        frame = frame.sort_values(sortable, kind='stable')
    frame = frame.reset_index(drop=True)

    if write:
        # the CSV is the deliverable and is written first
        frame.to_csv(directory / f'{RESULTS_STEM}.csv', index=False)
        write_parquet(frame, directory)

    return frame


def write_parquet(frame: pd.DataFrame, run_dir: Path | str) -> bool:
    """Write a results table to 'results.parquet' in a run directory, if a Parquet engine is installed.

    Parquet is a convenience beside the CSV, so a missing engine is not reported. A column of lists
    is written as text.

    Arguments:
        frame: the results table, such as the one returned by 'collect_results'.
        run_dir: the run directory.

    Returns:
        True if the file was written.

    """
    if not any(importlib.util.find_spec(engine) for engine in PARQUET_ENGINES):
        return False

    # a column of lists has no Parquet representation; record it as text rather than fail
    parquet = frame.copy()
    for column in parquet.columns:
        if parquet[column].map(lambda value: isinstance(value, list)).any():
            parquet[column] = parquet[column].astype(str)
    try:
        parquet.to_parquet(Path(run_dir) / f'{RESULTS_STEM}.parquet', index=False)
    except (ImportError, ValueError) as error:  # an engine is installed but cannot take this frame
        print(f'note: parquet skipped ({error}), the CSV was still written')
        return False
    return True


def missing_task_indices(run_dir: Path | str, *, manifest_class: type[SweepManifest] = Manifest) -> list[int]:
    """Return the 1-based array indices whose slices still hold unfinished combinations.

    Slices come from the manifest, not from the width of the array that was submitted, so an
    array narrower than the manifest plans leaves the tail simply unrun—nothing fails anywhere,
    the sweep stops short.

    Arguments:
        run_dir: the run directory.
        manifest_class: the class of the run's manifest, for a project with its own ('SweepManifest').

    Returns:
        Sorted task indices with at least one combination still to run.

    """
    directory = Path(run_dir)
    manifest = manifest_class.load(directory)
    records = read_parts(directory) if (directory / PARTS_DIR).exists() else []
    done = {record.get('combination_id') for record in records} - {None}

    missing = []
    for task_index in range(1, manifest.n_tasks + 1):
        start, end = slice_bounds(manifest.n_combinations, manifest.n_tasks, task_index)
        if any(combination['combination_id'] not in done for combination in manifest.combinations[start:end]):
            missing.append(task_index)
    return missing


def array_spec(indices: Iterable[int]) -> str:
    """Render task indices the way '--array' takes them, collapsing runs into ranges.

    Arguments:
        indices: task indices, ascending.

    Returns:
        For example '9-12,17'. Empty if there are no indices.

    """
    ordered = sorted(indices)
    if not ordered:
        return ''

    runs, start, previous = [], ordered[0], ordered[0]
    for index in ordered[1:]:
        if index == previous + 1:
            previous = index
            continue
        runs.append((start, previous))
        start = previous = index
    runs.append((start, previous))
    return ','.join(str(low) if low == high else f'{low}-{high}' for low, high in runs)


def run_status(run_dir: Path | str, *, manifest_class: type[SweepManifest] = Manifest) -> dict[str, float | int | str]:
    """Report how much of a planned sweep has finished.

    Arguments:
        run_dir: the run directory.
        manifest_class: the class of the run's manifest, for a project with its own ('SweepManifest').

    Returns:
        Counts, percentage complete, and the runtime seen so far. An unfinished run also carries
        the array width it was planned at and the indices to resubmit.

    """
    directory = Path(run_dir)
    manifest = manifest_class.load(directory)
    records = read_parts(directory) if (directory / PARTS_DIR).exists() else []

    done = len({record['combination_id'] for record in records if 'combination_id' in record})
    runtimes = [record['runtime_seconds'] for record in records if 'runtime_seconds' in record]
    planned = manifest.n_combinations

    status: dict[str, float | int | str] = {
        'planned': planned,
        'completed': done,
        'remaining': planned - done,
        'percent': round(100 * done / planned, 1) if planned else 0.0,
        'mean_runtime_seconds': round(sum(runtimes) / len(runtimes), 2) if runtimes else 0.0,
        'total_compute_seconds': round(sum(runtimes), 1),
    }
    if status['remaining']:
        status['manifest_n_tasks'] = manifest.n_tasks
        status['unfinished_tasks'] = array_spec(missing_task_indices(directory, manifest_class=manifest_class))
    return status
