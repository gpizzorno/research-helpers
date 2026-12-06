"""A project's own manifest class, read by every part of the package's orchestration."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pytest

from research_helpers.project import _load
from research_helpers.sweep import (
    MANIFEST_NAME,
    Manifest,
    Sweep,
    Unit,
    aggregate_runs,
    build_units,
    expand_grid,
    leading_columns,
    missing_task_indices,
    read_artefact,
    run_slice,
    run_status,
    select_run_dirs,
)

GRID = {'alpha': [1, 2], 'beta': [3, 4, 5]}


@dataclass
class Typed:
    """A manifest with typed fields of its own and no metadata, like a project's older schema."""

    dataset: str
    grid: dict[str, list[Any]]
    combinations: list[dict[str, Any]]
    n_seeds: int
    n_tasks: int = 1
    method: str = 'slpa'
    keep_covers: bool = False

    @property
    def n_combinations(self) -> int:
        """Return the number of combinations."""
        return len(self.combinations)

    @property
    def artefact_key(self) -> str | None:
        """Return the key of the covers, kept only when the sweep asks for them."""
        return 'cover' if self.keep_covers else None

    def save(self, run_dir: Path) -> None:
        """Write the manifest."""
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / MANIFEST_NAME).write_text(json.dumps(asdict(self)), encoding='utf-8')

    @classmethod
    def load(cls, run_dir: Path) -> Typed:
        """Read the manifest."""
        return cls(**json.loads((Path(run_dir) / MANIFEST_NAME).read_text(encoding='utf-8')))


class TypedSweep(Sweep):
    """A sweep planned from a project's own config schema."""

    # annotated, so that ty checks the override against the base class
    def plan_config(self, config: Path | str, run_dir: Path | str, n_tasks: int | None = None) -> Typed:
        """Write a typed manifest from a JSON config."""
        settings = json.loads(Path(config).read_text(encoding='utf-8'))
        combinations = expand_grid(settings['grid'], {'dataset': settings['dataset']})
        manifest = Typed(
            dataset=settings['dataset'],
            grid=settings['grid'],
            combinations=combinations,
            n_seeds=settings['n_seeds'],
            n_tasks=n_tasks or settings['max_tasks'],
            method=settings['method'],
            keep_covers=settings['keep_covers'],
        )
        manifest.save(Path(run_dir))
        return manifest


def evaluate(params, manifest):
    """Score one combination, with a cover beside the score."""
    return {'score': params['alpha'] * params['beta'] * manifest.n_seeds, 'cover': [params['alpha']]}


def typed_context(manifest, _run_dir):
    """Hand the evaluation the typed manifest itself."""
    return manifest


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    for name in ('SLURM_ARRAY_TASK_ID', 'SGE_TASK_ID', 'PBS_ARRAYID', 'LSB_JOBINDEX'):
        monkeypatch.delenv(name, raising=False)
    _load.cache_clear()
    monkeypatch.chdir(tmp_path)
    yield
    _load.cache_clear()


@pytest.fixture
def sweep():
    """Return a sweep over typed manifests, keeping its covers in 'covers/'."""
    return TypedSweep(
        evaluate=evaluate,
        context=typed_context,
        manifest_class=Typed,
        artefacts_dir='covers',
        leading=['combination_id', 'dataset', 'beta', 'alpha'],
    )


@pytest.fixture
def campaign(sweep, tmp_path):
    """Plan two sweeps of six combinations over three slices each, one per method."""
    lines = []
    for method, keep in (('slpa', False), ('oslom', True)):
        config = tmp_path / f'{method}.json'
        settings = {'dataset': 'toy', 'grid': GRID, 'n_seeds': 2, 'max_tasks': 3, 'method': method, 'keep_covers': keep}
        config.write_text(json.dumps(settings), encoding='utf-8')
        lines.append(f'{method}.json\truns/{method}')
    (tmp_path / 'PLAN.tsv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    assert sweep.main(['plan-list', '--list', 'PLAN.tsv']) == 0
    return [Path('runs/slpa'), Path('runs/oslom')]


def test_the_package_s_own_manifest_cannot_read_a_typed_one(campaign):
    with pytest.raises(TypeError):
        Manifest.load(campaign[0])


def test_every_command_reads_a_project_s_own_manifest(sweep, campaign, capsys):
    slpa, oslom = campaign
    assert (
        sweep.main(['queue', '--run-dir', 'runs/*', '--out', 'queues/c', '--per-task', '3', '--where', 'method=oslom'])
        == 0
    )
    assert Path('queues/c.01.units').read_text(encoding='utf-8').split() == [
        'runs/oslom',
        '1',
        'runs/oslom',
        '2',
        'runs/oslom',
        '3',
    ]

    assert sweep.main(['run-units', '--units', 'queues/c.01.units', '--per-task', '3', '--element', '1']) == 0
    assert sweep.main(['run', '--run-dir', 'runs/slpa', '--task', '1']) == 0
    assert run_status(oslom, manifest_class=Typed)['remaining'] == 0
    assert run_status(slpa, manifest_class=Typed)['unfinished_tasks'] == '2-3'

    assert sweep.main(['collect', '--run-dir', 'runs/oslom']) == 0
    header = Path('runs/oslom/results.csv').read_text(encoding='utf-8').splitlines()[0]
    assert header.startswith('combination_id,dataset,beta,alpha,score'), 'the sweep sets the leading columns'
    assert 'cover' not in header, 'the covers went aside'

    first = Typed.load(oslom).combinations[0]['combination_id']
    assert read_artefact(oslom, first, artefacts_dir='covers') == [1]
    assert not Path('runs/slpa/covers').exists(), 'the slpa sweep keeps no covers'

    capsys.readouterr()
    assert (
        sweep.main(['quarantine', '--units', 'queues/c.01.units', '--per-task', '3', '--elements', '1', '--apply']) == 0
    )
    assert '3 units, 3 part files, 0 damaged part files, 6 artefacts' in capsys.readouterr().out
    assert missing_task_indices(oslom, manifest_class=Typed) == [1, 2, 3]


def test_the_functions_read_a_project_s_own_manifest(campaign):
    slpa, oslom = campaign
    for task in (1, 2, 3):
        run_slice(oslom, evaluate, task_index=task, context=Typed.load(oslom), quiet=True, manifest_class=Typed)

    assert select_run_dirs(campaign, where_not={'method': {'oslom'}}, manifest_class=Typed) == [slpa]
    assert len(build_units(campaign, pending=True, manifest_class=Typed)) == 3, 'only the slpa slices are pending'
    assert leading_columns(oslom, manifest_class=Typed) == ['combination_id', 'alpha', 'beta']

    frame = aggregate_runs([oslom], manifest_class=Typed)
    assert list(frame[['alpha', 'beta']].itertuples(index=False, name=None)) == [
        (1, 3),
        (1, 4),
        (1, 5),
        (2, 3),
        (2, 4),
        (2, 5),
    ]


# --- a project's own options and commands -----------------------------------------------------


class DataSweep(TypedSweep):
    """A sweep reading a data directory given on the command line, with a command of its own."""

    def add_arguments(self, commands):
        """Give the commands that build a context a data directory."""
        for name in ('run', 'run-units', 'estimate'):
            commands[name].add_argument('--data-dir', default='data')

    def add_commands(self, commands):
        """Add a command listing the datasets."""
        commands.add_parser('datasets', help='list the datasets')
        return {'datasets': self.datasets}

    @staticmethod
    def datasets(_args):
        """List the datasets."""
        print('toy')
        return 0

    def build_context(self, manifest, run_dir):  # noqa: ARG002 -- the override keeps the parameter's name
        """Read the data directory from the command line, or take the default outside it."""
        return {'n_seeds': manifest.n_seeds, 'data_dir': self.args.data_dir if self.args is not None else 'data'}


def data_evaluate(params, context):
    """Record the data directory the context was built from."""
    return {'score': params['alpha'] * context['n_seeds'], 'data_dir': context['data_dir']}


@pytest.fixture
def data_sweep():
    """Return a sweep with its own options, over the typed manifests."""
    return DataSweep(evaluate=data_evaluate, manifest_class=Typed)


def _recorded(run_dir, task):
    """Return the data directories recorded by one slice."""
    part = Path(run_dir) / 'parts' / f'task-{task:05d}.jsonl'
    return {json.loads(line)['data_dir'] for line in part.read_text(encoding='utf-8').splitlines()}


@pytest.mark.usefixtures('campaign')
def test_a_project_s_own_option_reaches_the_context(data_sweep):
    assert data_sweep.main(['run', '--run-dir', 'runs/slpa', '--task', '1', '--data-dir', 'elsewhere']) == 0
    assert data_sweep.args.data_dir == 'elsewhere'
    assert _recorded('runs/slpa', 1) == {'elsewhere'}

    Path('queues').mkdir()
    Path('queues/q.units').write_text('runs/slpa\t2\n', encoding='utf-8')
    assert data_sweep.main(['run-units', '--units', 'queues/q.units', '--per-task', '1', '--element', '1']) == 0
    assert _recorded('runs/slpa', 2) == {'data'}, 'the default of the added option'


def test_a_project_s_own_command_runs(data_sweep, capsys):
    assert data_sweep.main(['datasets']) == 0
    assert capsys.readouterr().out == 'toy\n'


def test_the_arguments_are_none_outside_the_command_line(data_sweep, campaign):
    assert data_sweep.args is None
    data_sweep.run_unit(Unit(str(campaign[0]), 3))
    assert _recorded(campaign[0], 3) == {'data'}


def test_an_option_added_to_some_commands_is_refused_by_the_others(data_sweep):
    with pytest.raises(SystemExit):
        data_sweep.main(['status', '--run-dir', 'runs/slpa', '--data-dir', 'elsewhere'])
