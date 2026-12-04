"""Result files, and the commands that produce them."""

from __future__ import annotations

import gzip
import json
import pickle

import pytest

from research_helpers.project import _load
from research_helpers.results import MissingResultError, Results

DAMPING = 'python scripts/eval_damping.py --out runs/damping.json'


@pytest.fixture(autouse=True)
def project(monkeypatch, tmp_path):
    """Work from inside a project whose root is a temporary directory, and return the root."""
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    root = tmp_path / 'project'
    (root / 'runs').mkdir(parents=True)
    (root / 'src').mkdir()
    (root / 'pyproject.toml').write_text('[tool.research-helpers.paper]\n', encoding='utf-8')
    monkeypatch.chdir(root / 'src')
    yield root
    _load.cache_clear()


def test_a_json_result_is_parsed(project):
    (project / 'runs' / 'damping.json').write_text('{"gain": 0.25}', encoding='utf-8')

    assert Results('runs', {'damping.json': DAMPING}).read('damping.json') == {'gain': 0.25}


def test_a_gzipped_json_result_is_parsed(project):
    with gzip.open(project / 'runs' / 'suite.json.gz', 'wt', encoding='utf-8') as handle:
        json.dump([1, 2, 3], handle)

    assert Results('runs').read('suite.json.gz') == [1, 2, 3]


def test_a_relative_directory_is_resolved_against_the_project_root_not_the_working_directory(project):
    assert Results('runs').directory == project / 'runs'


def test_an_absolute_directory_is_kept(tmp_path):
    assert Results(tmp_path / 'elsewhere').directory == tmp_path / 'elsewhere'


def test_path_returns_a_file_that_read_does_not_parse(project):
    (project / 'runs' / 'scores.parquet').write_bytes(b'PAR1')

    assert Results('runs').path('scores.parquet') == project / 'runs' / 'scores.parquet'


def test_read_refuses_a_suffix_it_does_not_parse_and_points_to_path(project):
    (project / 'runs' / 'scores.parquet').write_bytes(b'PAR1')

    with pytest.raises(ValueError, match=r'through path\(\)'):
        Results('runs').read('scores.parquet')


def test_a_missing_result_names_the_command_that_produces_it():
    results = Results('runs', {'damping.json': DAMPING})

    with pytest.raises(MissingResultError) as caught:
        results.read('damping.json')

    assert str(caught.value) == f'runs/damping.json not found. To produce it, run:\n    {DAMPING}'
    assert caught.value.command == DAMPING
    assert caught.value.path == results.directory / 'damping.json'


def test_a_missing_result_is_a_file_not_found_error():
    with pytest.raises(FileNotFoundError):
        Results('runs', {'damping.json': DAMPING}).path('damping.json')


def test_a_missing_result_with_no_command_says_how_to_register_one():
    with pytest.raises(MissingResultError, match=r'no command is registered.*Results\.register') as caught:
        Results('runs').read('unknown.json')

    assert caught.value.command is None


def test_a_missing_result_survives_pickling_with_its_command():
    """An emitter run in a worker process raises it across the process boundary."""
    error = MissingResultError('runs/damping.json not found', command=DAMPING)

    restored = pickle.loads(pickle.dumps(error))

    assert (str(restored), restored.command) == (str(error), DAMPING)


def test_a_present_result_is_read_whether_or_not_a_command_is_registered(project):
    """Whether every name an emitter reads is registered is left to the project's own tests."""
    (project / 'runs' / 'unknown.json').write_text('[]', encoding='utf-8')

    assert Results('runs').read('unknown.json') == []


def test_producers_given_to_the_constructor_are_registered():
    results = Results('runs', {'damping.json': DAMPING})
    results.register('timing.json', 'python scripts/eval_timing.py')

    assert results.producers == {'damping.json': DAMPING, 'timing.json': 'python scripts/eval_timing.py'}


def test_producers_returns_a_copy():
    results = Results('runs', {'damping.json': DAMPING})
    results.producers['timing.json'] = 'python scripts/eval_timing.py'

    assert list(results.producers) == ['damping.json']


def test_a_name_registered_twice_is_refused():
    results = Results('runs', {'damping.json': DAMPING})

    with pytest.raises(ValueError, match=r'already registered'):
        results.register('damping.json', 'python scripts/other.py')


@pytest.mark.parametrize('name', ['', '/tmp/damping.json', '../damping.json', 'sub/../../damping.json'])
def test_a_name_outside_the_directory_is_refused(name):
    with pytest.raises(ValueError, match=r'inside the results directory'):
        Results('runs').register(name, DAMPING)


@pytest.mark.parametrize('command', ['', '   ', '# only a comment', 'python "scripts/unclosed.py'])
def test_a_command_that_names_nothing_or_cannot_be_split_is_refused(command):
    with pytest.raises(ValueError, match=r'command'):
        Results('runs').register('damping.json', command)


def test_scripts_are_the_words_that_end_in_a_script_suffix():
    results = Results(
        'runs',
        {
            'timing.json': 'sbatch scripts/slurm/script.sbatch scripts/eval_timing.py --out runs/timing.json',
            'damping.json': f'{DAMPING}   # ~10 h, on scripts/ignored.py',
            'corpora.json': 'python -m project.build_corpora',
            'sizes.json': 'bash scripts/sizes.sh',
        },
    )

    assert results.scripts() == [
        'scripts/eval_damping.py',
        'scripts/eval_timing.py',
        'scripts/sizes.sh',
        'scripts/slurm/script.sbatch',
    ]


def test_missing_scripts_are_looked_for_under_the_project_root(project):
    (project / 'scripts').mkdir()
    (project / 'scripts' / 'eval_damping.py').write_text('', encoding='utf-8')
    results = Results('runs', {'damping.json': DAMPING, 'timing.json': 'python scripts/eval_timing.py'})

    assert results.missing_scripts() == ['scripts/eval_timing.py']


def test_missing_scripts_takes_another_root(tmp_path):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts' / 'eval_timing.py').write_text('', encoding='utf-8')
    results = Results('runs', {'damping.json': DAMPING, 'timing.json': 'python scripts/eval_timing.py'})

    assert results.missing_scripts(tmp_path) == ['scripts/eval_damping.py']
