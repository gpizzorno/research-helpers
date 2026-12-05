"""Read the scheduler's accounting: core-hours by job name and state, coverage, and memory against the request.

'pull' runs 'sacct' on the cluster a day at a time and writes one table, since an accounting database can refuse a
wide date range. A job running across midnight appears in two days' output, and the table keeps the job's last row.

'usage' reads that table. It keeps the allocation rows, since a step such as '.batch' repeats its job's elapsed
time, and totals the cores times the elapsed time as core-hours. Failed, cancelled, and timed-out jobs count, since
they held their cores whether or not they returned a result. Coverage compares the table with the job logs: a total
is complete only when the table spans the logs' job ids and every logged job has a row. A task of an array is
written '<array>_<task>' in 'JobID', while a log named by '%j' carries the task's own id, so the table records that
id too, in 'JobIDRaw'. A table without 'JobIDRaw' is read as well, and such a log then has no row.
"""

from __future__ import annotations

import getpass
import math
import os
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

__all__ = [
    'COLUMNS',
    'DEFAULT_LOGS',
    'SIZING_FACTOR',
    'Job',
    'Usage',
    'elapsed_hours',
    'memory_bytes',
    'pull',
    'read_table',
    'suggested_request',
    'usage',
]

# the columns of the table, in order, requested from 'sacct -P -o' by 'pull'
COLUMNS = ('JobID', 'JobIDRaw', 'JobName', 'ReqMem', 'MaxRSS', 'NCPUS', 'Elapsed', 'State')
# the columns of a table pulled without the raw ids, also read
WITHOUT_RAW_IDS = tuple(column for column in COLUMNS if column != 'JobIDRaw')

# the log names set by the '--output' lines of the job, sweep, and queue templates
DEFAULT_LOGS = ('sweep_%A_%a.out', 'queue_%A_%a.out', 'job_%j.out')

# the request suggested for a job name is its worst job's peak times this
SIZING_FACTOR = 1.5

# the placeholders of an 'sbatch --output' name read by the coverage check
PLACEHOLDERS = {'%A': r'(?P<array>\d+)', '%a': r'(?P<task>\d+)', '%j': r'(?P<job>\d+)'}

# the binary multipliers of 'sacct' memory values
UNITS = {'K': 1024, 'M': 1024**2, 'G': 1024**3, 'T': 1024**4}
MEBIBYTE = 1024**2
# a suggested request is rounded up to this many mebibytes, and written in gibibytes from this many up
ROUNDING_MIB = 100
GIBIBYTE_FROM_MIB = 10 * 1024


def elapsed_hours(value: str) -> float:
    """Return an 'Elapsed' value, '[D-][HH:]MM:SS', in hours.

    Raises:
        ValueError: if the value cannot be read.

    """
    match = re.fullmatch(r'(?:(\d+)-)?(?:(\d+):)?(\d+):(\d\d(?:\.\d+)?)', value.strip())
    if match is None:
        msg = f'unreadable Elapsed value {value!r}'
        raise ValueError(msg)
    days, hours, minutes, seconds = match.groups()
    return int(days or 0) * 24 + int(hours or 0) + int(minutes) / 60 + float(seconds) / 3600


def memory_bytes(value: str) -> int | None:
    """Return a 'ReqMem' or 'MaxRSS' value in bytes, or None if it is empty.

    A trailing 'c' or 'n', which older versions of Slurm add to 'ReqMem' for per-CPU and per-node requests, is
    ignored.

    Raises:
        ValueError: if the value cannot be read.

    """
    text = value.strip().rstrip('cn')
    if not text:
        return None
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([KMGT]?)', text)
    if match is None:
        msg = f'unreadable memory value {value!r}'
        raise ValueError(msg)
    return round(float(match[1]) * UNITS.get(match[2], 1))


@dataclass(frozen=True)
class Job:
    """One allocation row of the table, with the peak memory of its steps."""

    job_id: str  # 'JobID': '123', or '123_4' for a task of an array
    name: str
    cpus: int
    hours: float  # elapsed
    state: str  # the first word, so that 'CANCELLED by 1234' is 'CANCELLED'
    requested: int | None  # bytes, for the whole job, as is an older Slurm's per-CPU 'ReqMem' ('4000Mc')
    peak: int | None  # bytes, the largest 'MaxRSS' amongst its steps, None if no step recorded one
    raw_id: str | None = None  # 'JobIDRaw': a task's own id, the job's for any other, None if the table has none

    @property
    def core_hours(self) -> float:
        """Return the cores times the elapsed hours."""
        return self.cpus * self.hours

    @property
    def first_id(self) -> int:
        """Return the leading number of the id: the job's, or its array's.

        Raises:
            ValueError: if the id does not start with a number.

        """
        match = re.match(r'\d+', self.job_id)
        if match is None:
            msg = f"a job id that does not start with a number: {self.job_id!r}. Pull the table again with 'sacct pull'"
            raise ValueError(msg)
        return int(match[0])


def read_table(path: Path | str) -> list[Job]:
    """Read an accounting table written by 'pull', or by 'sacct -P' with a header and the columns of 'COLUMNS'.

    A table without 'JobIDRaw' is read too, and its jobs have no raw id.

    Arguments:
        path: the table.

    Returns:
        One job per allocation row, in the table's order.

    Raises:
        FileNotFoundError: if there is no table.
        ValueError: if the header is neither 'COLUMNS' nor those without 'JobIDRaw', if a row has another number of
            fields, or if two allocation rows share an id, as in a concatenation of daily pulls without its
            deduplication, or if a value cannot be read.

    """
    source = Path(path)
    if not source.is_file():
        msg = f'no accounting table at {source}. Pull it on the cluster with research-helpers sacct pull --start YYYY-MM-DD'
        raise FileNotFoundError(msg)
    lines = source.read_text(encoding='utf-8').splitlines()
    header = tuple(lines[0].split('|')) if lines else ()
    if header not in (COLUMNS, WITHOUT_RAW_IDS):
        msg = f'{source}: the header is {list(header)}, not {list(COLUMNS)}. Write the table with research-helpers sacct pull'
        raise ValueError(msg)

    allocations: dict[str, dict[str, str]] = {}
    peaks: dict[str, int] = {}
    for number, line in enumerate(lines[1:], start=2):
        fields = line.split('|')
        if len(fields) != len(header):
            msg = f"{source}:{number}: {len(fields)} fields, not {len(header)}. Pull the table again with 'sacct pull'"
            raise ValueError(msg)
        row = dict(zip(header, fields, strict=True))
        job_id = row['JobID']
        if '.' in job_id:  # a step: its elapsed time repeats its job's
            if (peak := memory_bytes(row['MaxRSS'])) is not None:
                owner = job_id.split('.')[0]
                peaks[owner] = max(peaks.get(owner, 0), peak)
            continue
        if job_id in allocations:
            msg = f'{source}:{number}: a second row for job {job_id}. Deduplicate the table, or pull it again'
            raise ValueError(msg)
        allocations[job_id] = row

    return [
        Job(
            job_id=job_id,
            name=row['JobName'],
            cpus=int(row['NCPUS']),
            hours=elapsed_hours(row['Elapsed']),
            state=row['State'].split()[0] if row['State'].split() else '',
            requested=memory_bytes(row['ReqMem']),
            peak=peaks.get(job_id),
            raw_id=row.get('JobIDRaw') or None,
        )
        for job_id, row in allocations.items()
    ]


def _log_pattern(pattern: str) -> re.Pattern[str]:
    """Return the expression matching the log names produced from an 'sbatch --output' name.

    Raises:
        ValueError: if the name has a placeholder other than '%A', '%a', and '%j', or neither '%j' nor '%A'.

    """
    parts = re.split(r'(%[A-Za-z])', pattern)
    unknown = sorted({part for part in parts[1::2] if part not in PLACEHOLDERS})
    if unknown:
        msg = f'{pattern!r}: only %A, %a, and %j are read, not {", ".join(unknown)}'
        raise ValueError(msg)
    if '%j' not in parts and '%A' not in parts:
        msg = f'{pattern!r} has neither %j nor %A, so no job id can be read from it. Give a log name with %j, or with %A and %a'
        raise ValueError(msg)
    return re.compile(''.join(PLACEHOLDERS.get(part, re.escape(part)) for part in parts))


def _logged(logs_dir: Path, patterns: tuple[str, ...]) -> dict[str, int]:
    """Return each logged job's id in the form of 'JobID', with the leading number of the log's id."""
    expressions = [_log_pattern(pattern) for pattern in patterns]
    logged = {}
    for path in sorted(logs_dir.iterdir()) if logs_dir.is_dir() else []:
        for expression in expressions:
            if (match := expression.fullmatch(path.name)) is None:
                continue
            found = match.groupdict()
            if found.get('job'):
                logged[found['job']] = int(found['job'])
            else:
                task = f'_{found["task"]}' if found.get('task') else ''
                logged[found['array'] + task] = int(found['array'])
            break
    return logged


@dataclass
class Usage:
    """The jobs of an accounting table, the jobs left out, and the coverage of the logs."""

    jobs: list[Job]  # counted
    excluded: list[Job] = field(default_factory=list)  # left out by name
    table_range: tuple[int, int] | None = None  # every allocation row's leading id and raw id, excluded rows included
    logs_range: tuple[int, int] | None = None
    logged: int = 0  # the number of logged jobs
    missing: list[str] = field(default_factory=list)  # logged jobs without a row

    @property
    def core_hours(self) -> float:
        """Return the core-hours of the jobs counted."""
        return sum(job.core_hours for job in self.jobs)

    @property
    def by_name(self) -> dict[str, float]:
        """Return the core-hours by job name, largest first."""
        return _largest_first(self.jobs, lambda job: job.name)

    @property
    def by_state(self) -> dict[str, float]:
        """Return the core-hours by final state, largest first."""
        return _largest_first(self.jobs, lambda job: job.state)

    @property
    def coverage_complete(self) -> bool:
        """Report whether the table spans the logs' job ids and holds a row for every logged job."""
        if self.logs_range is None or self.table_range is None:
            return False
        spans = self.table_range[0] <= self.logs_range[0] and self.table_range[1] >= self.logs_range[1]
        return spans and not self.missing

    def memory(self) -> list[dict[str, Any]]:
        """Return, for each job name with a recorded peak, its largest request per CPU and the peak per CPU of its worst job.

        Returns:
            One entry per job name, by name: the number of jobs with a peak, the largest request per CPU, the
            largest peak per CPU and its job, and the suggested '--mem-per-cpu', the request and the peak in bytes.

        """
        worst: dict[str, tuple[int, Job]] = {}
        counts: dict[str, int] = defaultdict(int)
        requests: dict[str, int] = {}
        for job in self.jobs:
            cpus = max(job.cpus, 1)
            if job.requested is not None:
                requests[job.name] = max(requests.get(job.name, 0), job.requested // cpus)
            if job.peak is None:
                continue
            counts[job.name] += 1
            per_cpu = job.peak // cpus
            if job.name not in worst or per_cpu > worst[job.name][0]:
                worst[job.name] = (per_cpu, job)
        rows = []
        for name in sorted(worst):
            peak, job = worst[name]
            rows.append(
                {
                    'name': name,
                    'jobs': counts[name],
                    'requested_per_cpu': requests.get(name),
                    'peak_per_cpu': peak,
                    'worst_job': job.job_id,
                    'suggested': suggested_request(peak),
                },
            )
        return rows

    def as_dict(self) -> dict[str, Any]:
        """Return the totals, the coverage, the memory, and the jobs left out, for writing as JSON."""
        return {
            'jobs': len(self.jobs),
            'core_hours_total': self.core_hours,
            'core_hours_by_name': self.by_name,
            'core_hours_by_state': self.by_state,
            'table_job_id_range': self.table_range,
            'logs_job_id_range': self.logs_range,
            'logged_jobs': self.logged,
            'logged_jobs_missing': self.missing,
            'coverage_complete': self.coverage_complete,
            'memory_per_cpu': self.memory(),
            'excluded': {
                'jobs': len(self.excluded),
                'core_hours_total': sum(job.core_hours for job in self.excluded),
                'core_hours_by_name': _largest_first(self.excluded, lambda job: job.name),
            },
        }

    def report(self) -> str:
        """Return the command's output: the totals, the coverage, the jobs left out, and the memory."""
        states = ', '.join(f'{state} {hours:,.1f}' for state, hours in self.by_state.items())
        lines = [f'{_count(len(self.jobs), "job")}, {self.core_hours:,.1f} core-hours ({states})']
        width = max([len(name) for name in self.by_name] + [len('job name')])
        lines += [f'  {name:<{width}}  {hours:>12,.1f}' for name, hours in self.by_name.items()]
        if self.excluded:
            names = len({job.name for job in self.excluded})
            hours = sum(job.core_hours for job in self.excluded)
            lines.append(
                f'left out by name: {_count(len(self.excluded), "job")}, {hours:,.1f} core-hours, '
                f'{_count(names, "job name")}',
            )

        table = f'{self.table_range[0]}-{self.table_range[1]}' if self.table_range else 'none'
        logs = f'{self.logs_range[0]}-{self.logs_range[1]}' if self.logs_range else 'none'
        lines.append(
            f'\ntable ids {table}, logs {logs}, {_count(self.logged, "logged job")}, {len(self.missing):,} without a row',
        )
        if self.missing:
            lines.append(f'  first without a row: {", ".join(self.missing[:5])}')
        if not self.coverage_complete:
            fix = (
                'pull the table again over the dates of the logs before quoting the total'
                if self.logs_range
                else 'no job logs read. Pass the directory of the job logs with --logs-dir'
            )
            lines.append(f'coverage incomplete: {fix}')

        memory = self.memory()
        if memory:
            width = max([len(row['name']) for row in memory] + [len('job name')])
            lines.append(f"\nmemory per CPU, by job name (suggested: the worst job's peak times {SIZING_FACTOR}):")
            lines.append(f'  {"job name":<{width}}  {"jobs":>7}  {"requested":>9}  {"peak":>8}  suggested')
            for row in memory:
                requested = _readable(row['requested_per_cpu'])
                lines.append(
                    f'  {row["name"]:<{width}}  {row["jobs"]:>7,}  {requested:>9}  {_readable(row["peak_per_cpu"]):>8}  '
                    f'--mem-per-cpu={row["suggested"]}',
                )
        return '\n'.join(lines) + '\n'


def _count(number: int, noun: str) -> str:
    """Return a number with its noun, in the plural unless the number is one."""
    return f'{number:,} {noun}' if number == 1 else f'{number:,} {noun}s'


def _largest_first(jobs: list[Job], key: Any) -> dict[str, float]:
    """Return the core-hours of the jobs by a key, largest first."""
    totals: dict[str, float] = defaultdict(float)
    for job in jobs:
        totals[key(job)] += job.core_hours
    return dict(sorted(totals.items(), key=lambda item: -item[1]))


def suggested_request(peak: int) -> str:
    """Return the '--mem-per-cpu' suggested for a peak: times 'SIZING_FACTOR', rounded up to 100M.

    From 10G up, the request is rounded up to whole gibibytes.
    """
    mebibytes = peak * SIZING_FACTOR / MEBIBYTE
    if mebibytes >= GIBIBYTE_FROM_MIB:
        return f'{math.ceil(mebibytes / 1024)}G'
    return f'{math.ceil(mebibytes / ROUNDING_MIB) * ROUNDING_MIB}M'


def _readable(size: int | None) -> str:
    """Return a size in bytes as mebibytes, or gibibytes from 1G up, or '-' if there is none."""
    if size is None:
        return '-'
    if size >= UNITS['G']:
        return f'{size / UNITS["G"]:.1f}G'
    return f'{size / MEBIBYTE:.0f}M'


def usage(
    table: Path | str,
    *,
    logs_dir: Path | str | None = None,
    logs: tuple[str, ...] = DEFAULT_LOGS,
    exclude: tuple[str, ...] = (),
) -> Usage:
    """Total an accounting table, leave out jobs by name, and check it against the job logs.

    Arguments:
        table: the table written by 'pull'.
        logs_dir: the directory of the job logs. Without one, the coverage is not checked and is incomplete.
        logs: the log names, written like the '--output' line of a template, with '%A', '%a', and '%j'.
        exclude: expressions matching the whole name of a job to leave out, such as another project's under the
            same account.

    Returns:
        The jobs counted, those left out, and the coverage.

    Raises:
        FileNotFoundError: if there is no table.
        ValueError: if the table cannot be read (see 'read_table'), or a log name has a placeholder other than
            '%A', '%a', and '%j', or neither '%j' nor '%A'.

    """
    jobs = read_table(table)
    expressions = [re.compile(pattern) for pattern in exclude]
    counted, excluded = [], []
    for job in jobs:
        (excluded if any(expression.fullmatch(job.name) for expression in expressions) else counted).append(job)
    # a task's raw id can lie beyond every array id in the table
    ids = [job.first_id for job in jobs] + [int(job.raw_id) for job in jobs if job.raw_id and job.raw_id.isdigit()]

    logged = _logged(Path(logs_dir), logs) if logs_dir is not None else {}
    rows = {job.job_id for job in jobs} | {job.raw_id for job in jobs if job.raw_id}
    return Usage(
        jobs=counted,
        excluded=excluded,
        table_range=(min(ids), max(ids)) if ids else None,
        logs_range=(min(logged.values()), max(logged.values())) if logged else None,
        logged=len(logged),
        missing=sorted(job_id for job_id in logged if job_id not in rows),
    )


def pull(
    start: date,
    end: date | None = None,
    *,
    out: Path | str,
    user: str | None = None,
) -> Path:
    """Write an accounting table, running 'sacct' once for each day from 'start' to 'end'.

    Run on the cluster. The rows of every day are joined, and a job appearing on several days keeps its last row.

    Arguments:
        start: the first day.
        end: the last day, included. Defaults to today.
        out: the table to write.
        user: the owner of the jobs pulled. Defaults to the current user.

    Returns:
        The table written.

    Raises:
        RuntimeError: if 'sacct' cannot be run or fails.
        ValueError: if 'end' is before 'start'.

    """
    last = end or date.today()  # noqa: DTZ011 -- the scheduler's dates are local
    if last < start:
        msg = f'the end, {last}, is before the start, {start}. Give an end on or after the start'
        raise ValueError(msg)
    who = user or os.environ.get('USER') or getpass.getuser()

    rows: dict[str, str] = {}
    day = start
    while day <= last:
        following = day + timedelta(days=1)
        command = [
            'sacct',
            '-u',
            who,
            '-S',
            day.isoformat(),
            '-E',
            following.isoformat(),
            '-P',
            '-n',
            '-o',
            ','.join(COLUMNS),
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, check=False)
        except FileNotFoundError as error:
            msg = 'sacct cannot be run on this machine. Pull the table on the cluster, and copy it back'
            raise RuntimeError(msg) from error
        if result.returncode != 0:
            msg = f'sacct failed for {day}: {result.stderr.strip()}'
            raise RuntimeError(msg)
        for line in result.stdout.splitlines():
            if line.strip():
                job_id = line.split('|', 1)[0]
                rows.pop(job_id, None)  # the last row wins, and takes the last place
                rows[job_id] = line
        day = following

    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('\n'.join(['|'.join(COLUMNS), *rows.values()]) + '\n', encoding='utf-8')
    return target
