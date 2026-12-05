"""The scheduler's accounting: reading a table, totalling it, checking coverage, sizing memory, and pulling it."""

from __future__ import annotations

import json
import os
import stat
from datetime import date

import pytest

from research_helpers.cli import main
from research_helpers.sweep.accounting import (
    COLUMNS,
    elapsed_hours,
    memory_bytes,
    pull,
    read_table,
    suggested_request,
    usage,
)

HEADER = '|'.join(COLUMNS)

# two tasks of a sweep array, a single job with a step, another project's job, and a pending range. The first task's
# own id, 112, lies beyond every 'JobID', like a task started after later jobs were submitted
ROWS = [
    '100_1|112|sweep|1G||1|01:00:00|COMPLETED',
    '100_1.batch|112.batch|batch||512000K|1|01:00:00|COMPLETED',
    '100_1.extern|112.extern|extern||1000K|1|01:00:00|COMPLETED',
    '100_2|100|sweep|1G||1|02:30:00|TIMEOUT',
    '100_2.batch|100.batch|batch||900M|1|02:30:00|CANCELLED',
    '105|105|job|8G||4|1-00:00:00|CANCELLED by 1234',
    '105.batch|105.batch|batch||6G|4|1-00:00:00|CANCELLED',
    '107|107|other-paper|1G||2|10:00:00|COMPLETED',
    '110_[3-9%2]|110|queue|1G||1|00:00:00|PENDING',
]


@pytest.fixture
def table(tmp_path):
    """Write an accounting table, and logs for every job the table records."""
    path = tmp_path / 'logs' / 'sacct_usage.tsv'
    path.parent.mkdir()
    path.write_text('\n'.join([HEADER, *ROWS]) + '\n', encoding='utf-8')
    for name in ('sweep_100_1.out', 'sweep_100_2.out', 'job_105.out', 'sweep_100_1.err', 'notes.txt'):
        (path.parent / name).write_text('', encoding='utf-8')
    return path


@pytest.mark.parametrize(
    ('value', 'hours'),
    [('01:30:00', 1.5), ('1-00:00:00', 24), ('2-01:00:00', 49), ('30:00', 0.5), ('00:00:36.5', 36.5 / 3600)],
)
def test_elapsed_values_are_read_as_hours(value, hours):
    assert elapsed_hours(value) == pytest.approx(hours)


def test_an_unreadable_elapsed_value_is_refused():
    with pytest.raises(ValueError, match='unreadable Elapsed'):
        elapsed_hours('soon')


@pytest.mark.parametrize(
    ('value', 'size'),
    [('2304K', 2304 * 1024), ('1G', 1024**3), ('500M', 500 * 1024**2), ('8Gc', 8 * 1024**3), ('', None), ('0', 0)],
)
def test_memory_values_are_read_in_bytes(value, size):
    assert memory_bytes(value) == size


@pytest.mark.parametrize(
    ('peak', 'suggested'),
    [(512000 * 1024, '800M'), (900 * 1024**2, '1400M'), (6 * 1024**3, '9300M'), (15.3 * 1024**3, '23G')],
)
def test_the_suggested_request_is_the_peak_times_one_and_a_half_rounded_up(peak, suggested):
    assert suggested_request(int(peak)) == suggested


# --- reading the table ---------------------------------------------------------------------------


def test_the_table_keeps_the_allocations_and_takes_each_job_s_peak_from_its_steps(table):
    jobs = {job.job_id: job for job in read_table(table)}

    assert list(jobs) == ['100_1', '100_2', '105', '107', '110_[3-9%2]']
    assert jobs['100_1'].peak == 512000 * 1024, 'the largest of its steps'
    assert jobs['105'].state == 'CANCELLED'
    assert jobs['105'].core_hours == 96
    assert jobs['107'].peak is None
    assert jobs['110_[3-9%2]'].first_id == 110
    assert jobs['100_1'].raw_id == '112'


def test_a_table_without_raw_ids_is_read(table):
    lines = [line.split('|') for line in table.read_text(encoding='utf-8').splitlines()]
    table.write_text('\n'.join('|'.join([fields[0], *fields[2:]]) for fields in lines) + '\n', encoding='utf-8')

    jobs = read_table(table)

    assert [job.raw_id for job in jobs] == [None] * 5
    assert jobs[0].peak == 512000 * 1024


def test_a_second_row_for_a_job_is_refused(table):
    table.write_text(table.read_text(encoding='utf-8') + '100_2|100|sweep|1G||1|02:30:00|COMPLETED\n', encoding='utf-8')

    with pytest.raises(ValueError, match='a second row for job 100_2'):
        read_table(table)


def test_another_header_is_refused(table):
    table.write_text('JobID|Elapsed\n1|00:01:00\n', encoding='utf-8')

    with pytest.raises(ValueError, match='the header is'):
        read_table(table)


def test_a_missing_table_says_how_to_pull_it(tmp_path):
    with pytest.raises(FileNotFoundError, match='sacct pull --start'):
        read_table(tmp_path / 'none.tsv')


# --- totals and coverage ---------------------------------------------------------------------------


def test_the_totals_count_every_job_and_leave_out_the_names_given(table):
    result = usage(table, logs_dir=table.parent, exclude=('other-.*',))

    assert result.core_hours == pytest.approx(1 + 2.5 + 96)
    assert result.by_name == pytest.approx({'job': 96, 'sweep': 3.5, 'queue': 0})
    assert result.by_state == pytest.approx({'CANCELLED': 96, 'TIMEOUT': 2.5, 'COMPLETED': 1, 'PENDING': 0})
    assert [job.job_id for job in result.excluded] == ['107']
    assert result.table_range == (100, 112), 'the raw ids and the excluded rows count towards the range'


def test_coverage_is_complete_when_the_table_spans_the_logs_and_holds_every_logged_job(table):
    result = usage(table, logs_dir=table.parent)

    assert (result.logged, result.missing, result.logs_range) == (3, [], (100, 105))
    assert result.coverage_complete


def test_a_logged_job_without_a_row_leaves_the_coverage_incomplete(table):
    (table.parent / 'queue_108_2.out').write_text('', encoding='utf-8')

    result = usage(table, logs_dir=table.parent)

    assert result.missing == ['108_2']
    assert not result.coverage_complete


def test_a_task_logged_under_its_own_id_has_a_row_by_its_raw_id(table):
    (table.parent / 'job_112.out').write_text('', encoding='utf-8')

    result = usage(table, logs_dir=table.parent)

    assert (result.missing, result.logs_range) == ([], (100, 112))
    assert result.coverage_complete


def test_without_raw_ids_a_task_logged_under_its_own_id_has_no_row(table):
    lines = [line.split('|') for line in table.read_text(encoding='utf-8').splitlines()]
    table.write_text('\n'.join('|'.join([fields[0], *fields[2:]]) for fields in lines) + '\n', encoding='utf-8')
    (table.parent / 'job_112.out').write_text('', encoding='utf-8')

    result = usage(table, logs_dir=table.parent)

    assert result.missing == ['112']
    assert not result.coverage_complete


def test_logs_outside_the_table_s_range_leave_the_coverage_incomplete(table):
    (table.parent / 'job_99.out').write_text('', encoding='utf-8')

    assert not usage(table, logs_dir=table.parent).coverage_complete


def test_without_logs_the_coverage_is_incomplete(table, tmp_path):
    assert not usage(table).coverage_complete
    assert not usage(table, logs_dir=tmp_path / 'nowhere').coverage_complete


def test_a_project_s_own_log_names_are_read(table):
    (table.parent / 'script_105.out').write_text('', encoding='utf-8')

    result = usage(table, logs_dir=table.parent, logs=('script_%j.out',))

    assert (result.logged, result.coverage_complete) == (1, True)


def test_a_log_name_with_another_placeholder_is_refused(table):
    with pytest.raises(ValueError, match='only %A, %a, and %j'):
        usage(table, logs_dir=table.parent, logs=('run_%x_%j.out',))


def test_the_memory_of_each_job_name_is_set_beside_its_request(table):
    memory = {row['name']: row for row in usage(table).memory()}

    assert memory['sweep']['worst_job'] == '100_2'
    assert memory['sweep']['peak_per_cpu'] == 900 * 1024**2
    assert memory['sweep']['requested_per_cpu'] == 1024**3
    assert memory['sweep']['suggested'] == '1400M'
    assert memory['job']['peak_per_cpu'] == 6 * 1024**3 // 4, 'per CPU'
    assert 'other-paper' not in memory, 'no step recorded a peak'


# --- pulling the table ---------------------------------------------------------------------------


@pytest.fixture
def fake_sacct(tmp_path, monkeypatch):
    """Put an 'sacct' on the PATH that records its arguments and prints the rows of the day it is asked for."""
    days = tmp_path / 'days'
    days.mkdir()
    calls = tmp_path / 'calls.txt'
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    script = bin_dir / 'sacct'
    script.write_text(
        '#!/bin/sh\n'
        f'echo "$@" >> "{calls}"\n'
        'while [ $# -gt 0 ]; do [ "$1" = "-S" ] && day="$2"; shift; done\n'
        f'cat "{days}/$day" 2>/dev/null\n'
        'exit 0\n',
        encoding='utf-8',
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv('PATH', f'{bin_dir}{os.pathsep}{os.environ["PATH"]}')
    return days, calls


def test_the_table_is_pulled_a_day_at_a_time_and_keeps_a_job_s_last_row(fake_sacct, tmp_path):
    days, calls = fake_sacct
    (days / '2026-12-01').write_text('1|1|a|1G||1|00:10:00|RUNNING\n2|2|b|1G||1|00:05:00|COMPLETED\n', encoding='utf-8')
    (days / '2026-12-02').write_text('1|1|a|1G||1|01:00:00|COMPLETED\n3|3|c|1G||1|00:01:00|FAILED\n', encoding='utf-8')

    path = pull(date(2026, 12, 1), date(2026, 12, 3), out=tmp_path / 'logs' / 'usage.tsv', user='someone')

    assert path.read_text(encoding='utf-8').splitlines() == [
        HEADER,
        '2|2|b|1G||1|00:05:00|COMPLETED',
        '1|1|a|1G||1|01:00:00|COMPLETED',
        '3|3|c|1G||1|00:01:00|FAILED',
    ]
    lines = calls.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 3
    assert lines[0] == f'-u someone -S 2026-12-01 -E 2026-12-02 -P -n -o {",".join(COLUMNS)}'
    assert len(read_table(path)) == 3, 'the table reads back'


def test_a_pull_ending_before_it_starts_is_refused(tmp_path):
    with pytest.raises(ValueError, match='before the start'):
        pull(date(2026, 12, 2), date(2026, 12, 1), out=tmp_path / 'usage.tsv')


def test_a_pull_without_sacct_says_where_to_run_it(tmp_path, monkeypatch):
    monkeypatch.setenv('PATH', str(tmp_path))

    with pytest.raises(RuntimeError, match='on the cluster'):
        pull(date(2026, 12, 1), date(2026, 12, 1), out=tmp_path / 'usage.tsv')


# --- the command ---------------------------------------------------------------------------------


def test_the_report_exits_cleanly_only_when_the_coverage_is_complete(table, monkeypatch, capsys):
    monkeypatch.chdir(table.parent.parent)

    assert main(['sacct', 'report', '--exclude', 'other-.*', '--json', 'runs/usage.json']) == 0
    output = capsys.readouterr().out
    assert '4 jobs, 99.5 core-hours (CANCELLED 96.0, TIMEOUT 2.5, COMPLETED 1.0, PENDING 0.0)' in output
    assert 'left out by name: 1 job, 20.0 core-hours, 1 job name' in output
    assert '--mem-per-cpu=1400M' in output
    assert json.loads((table.parent.parent / 'runs' / 'usage.json').read_text(encoding='utf-8'))['coverage_complete']

    (table.parent / 'queue_108_2.out').write_text('', encoding='utf-8')
    assert main(['sacct', 'report']) == 1
    assert 'coverage incomplete' in capsys.readouterr().out


def test_the_pull_command_writes_the_table(fake_sacct, tmp_path, monkeypatch, capsys):
    days, _calls = fake_sacct
    (days / '2026-12-01').write_text('1|1|a|1G||1|00:10:00|COMPLETED\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)

    assert main(['sacct', 'pull', '--start', '2026-12-01', '--end', '2026-12-01']) == 0
    assert capsys.readouterr().out == 'wrote logs/sacct_usage.tsv\n'
    assert (tmp_path / 'logs' / 'sacct_usage.tsv').read_text(encoding='utf-8').splitlines()[
        1
    ] == '1|1|a|1G||1|00:10:00|COMPLETED'
