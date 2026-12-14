"""Tables kept in blocks of a Markdown document, figures shown by one, and a README as a document."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from research_helpers.build import FIGURES, MARKDOWN_FIGURES, MARKDOWN_TABLES, TABLES, Document, Registry
from research_helpers.markdown import MalformedBlockError, begin_marker, end_marker, table
from research_helpers.project import _load

SCORES = table(spec='lr', header=['Model', 'F1'], body_rows=[['Ours', '.82']])
CURVE = b'\x89PNG\r\n\x1a\n fake image bytes'

README = f"""# A Project

The results:

{begin_marker('tab:scores')}
{end_marker('tab:scores')}

![A curve](results/figures/curve.png)
"""


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    workdir = tmp_path / 'nowhere'
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    yield
    _load.cache_clear()


@pytest.fixture
def tables():
    """Return a registry with one Markdown table."""
    registry = Registry(MARKDOWN_TABLES)

    @registry.register('tab:scores')
    def scores() -> str:
        """Model scores."""
        return SCORES

    return registry


@pytest.fixture
def figures():
    """Return a registry with one figure shown by a Markdown document."""
    registry = Registry(MARKDOWN_FIGURES)

    @registry.register('fig:curve')
    def curve() -> bytes:
        return CURVE

    return registry


@pytest.fixture
def readme(tmp_path):
    """Return a README with an empty block for one table, and a link to one figure."""
    path = tmp_path / 'README.md'
    path.write_text(README, encoding='utf-8')
    return path


# --- tables in blocks -------------------------------------------------------------------------


def test_install_writes_each_table_into_its_block_and_nothing_else(tables, readme, tmp_path):
    tables.write_all(tmp_path / 'build')

    assert tables.install(readme, tmp_path / 'build') == [readme]
    assert readme.read_text(encoding='utf-8') == README.replace(
        f'{begin_marker("tab:scores")}\n',
        f'{begin_marker("tab:scores")}\n\n{SCORES}\n',
    )
    assert tables.install(readme, tmp_path / 'build') == [], 'a current README is not written again'
    assert sorted(path.name for path in tmp_path.iterdir()) == ['README.md', 'build', 'nowhere'], 'no temporary file'


def test_install_keeps_the_manuscripts_permissions(tables, readme, tmp_path):
    readme.chmod(0o640)
    tables.write_all(tmp_path / 'build')

    tables.install(readme, tmp_path / 'build')

    assert stat.S_IMODE(readme.stat().st_mode) == 0o640


def test_a_failed_write_leaves_the_manuscript_and_no_temporary_file(tables, readme, tmp_path, monkeypatch):
    tables.write_all(tmp_path / 'build')

    def refuse(self, target):  # noqa: ARG001 -- the signature of Path.replace, which it stands in for
        msg = 'disk full'
        raise OSError(msg)

    monkeypatch.setattr(Path, 'replace', refuse)
    with pytest.raises(OSError, match='disk full'):
        tables.install(readme, tmp_path / 'build')
    assert readme.read_text(encoding='utf-8') == README
    assert not list(tmp_path.glob('.README.md.*'))


def test_installing_before_building_says_so(tables, readme, tmp_path):
    with pytest.raises(FileNotFoundError, match='Build the markdown tables before installing them'):
        tables.install(readme, tmp_path / 'build')


def test_a_current_block_has_no_drift_and_a_changed_one_is_stale(tables, readme, tmp_path):
    tables.write_all(tmp_path / 'build')
    tables.install(readme, tmp_path / 'build')

    assert not tables.drift(readme)
    readme.write_text(readme.read_text(encoding='utf-8').replace('.82', '.81'), encoding='utf-8')
    assert tables.drift(readme).stale == ['tab:scores']


def test_a_table_without_a_block_is_missing_and_a_block_without_an_emitter_is_ungenerated(tables, tmp_path):
    readme = tmp_path / 'README.md'
    readme.write_text(f'{begin_marker("tab:old")}\n| x |\n{end_marker("tab:old")}\n', encoding='utf-8')

    found = tables.drift(readme)

    assert (found.stale, found.missing, found.ungenerated) == ([], ['tab:scores'], ['tab:old'])
    report = tables.report(found, 'readme')
    assert 'registered but with no block in the readme: tab:scores' in report
    assert f"add each one's markers to the readme, e.g. {begin_marker('tab:scores')}" in report


def test_a_block_declared_made_by_hand_is_not_reported(tables, tmp_path):
    readme = tmp_path / 'README.md'
    readme.write_text(f'{begin_marker("tab:typed")}\n| x |\n{end_marker("tab:typed")}\n', encoding='utf-8')
    tables.by_hand('tab:typed', reason='typed by hand')

    assert tables.drift(readme).ungenerated == []
    readme.write_text('nothing\n', encoding='utf-8')
    assert 'tab:typed' in tables.drift(readme).missing


def test_markers_that_do_not_pair_stop_both_the_check_and_the_install(tables, tmp_path):
    readme = tmp_path / 'README.md'
    text = f'{begin_marker("tab:scores")}\nunclosed\n'
    readme.write_text(text, encoding='utf-8')
    tables.write_all(tmp_path / 'build')

    with pytest.raises(MalformedBlockError, match='line 1 opens a block for tab:scores that no line closes'):
        tables.drift(readme)
    with pytest.raises(MalformedBlockError):
        tables.install(readme, tmp_path / 'build')
    assert readme.read_text(encoding='utf-8') == text, 'nothing is written'


def test_a_registry_meets_only_a_manuscript_of_its_own_markup(tables, tmp_path):
    paper = tmp_path / 'paper.tex'
    paper.write_text('\\input{tables/scores}\n', encoding='utf-8')
    readme = tmp_path / 'README.md'
    readme.write_text('nothing\n', encoding='utf-8')

    with pytest.raises(ValueError, match='is LaTeX, but its registry holds markdown tables for Markdown'):
        tables.drift(paper)
    with pytest.raises(ValueError, match='give the document a registry of MARKDOWN_TABLES or MARKDOWN_FIGURES'):
        Registry(TABLES).drift(readme)


def test_without_a_manuscript_blocks_cannot_be_checked_or_installed(tables, tmp_path, monkeypatch):
    (tmp_path / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmanuscript = false\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    _load.cache_clear()
    tables.write_all()

    with pytest.raises(ValueError, match="set the document's main to the Markdown file"):
        tables.drift()
    with pytest.raises(FileNotFoundError, match='through the Document that carries them'):
        tables.install()
    assert tables.main(['--install']) == 1
    assert tables.main(['--check']) == 1


def test_a_missing_manuscript_says_where_to_set_it(tables, tmp_path):
    tables.write_all(tmp_path / 'build')

    with pytest.raises(FileNotFoundError, match=r"no manuscript at .*README\.md.*set the document's main"):
        tables.install(tmp_path / 'README.md', tmp_path / 'build')


# --- figures shown by a Markdown document -----------------------------------------------------


def test_a_figure_linked_by_the_readme_is_checked_like_a_papers(figures, readme, tmp_path):
    figures.write_all(tmp_path / 'build')
    figures.install(tmp_path / 'results' / 'figures', tmp_path / 'build')

    assert not figures.drift(readme, tmp_path / 'results' / 'figures')
    (tmp_path / 'results' / 'figures' / 'curve.png').write_bytes(b'other bytes')
    assert figures.drift(readme, tmp_path / 'results' / 'figures').stale == ['fig:curve']


@pytest.mark.parametrize(
    ('shown', 'missing', 'ungenerated'),
    [
        ('<img src="results/figures/curve.png" width="400">', [], []),
        ('<!-- ![A curve](results/figures/curve.png) -->', ['fig:curve'], []),
        ('```\n![A curve](results/figures/curve.png)\n```', ['fig:curve'], []),
        ('![A curve](results/figures/curve.png)\n![Bars](results/figures/bars.png)', [], ['fig:bars']),
    ],
)
def test_what_a_readme_shows_is_what_it_links_outside_comments_and_code(figures, tmp_path, shown, missing, ungenerated):
    readme = tmp_path / 'README.md'
    readme.write_text(shown + '\n', encoding='utf-8')

    found = figures.drift(readme, tmp_path / 'results' / 'figures')

    assert (found.missing, found.ungenerated) == (missing, ungenerated)


def test_a_latex_figure_registry_is_refused_by_a_readme(readme):
    with pytest.raises(ValueError, match='is Markdown'):
        Registry(FIGURES).drift(readme)


# --- a README as a document -------------------------------------------------------------------


def _readme_project(tmp_path, monkeypatch):
    """Make a project with no paper and a README configured as a document, and work from it."""
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'README.md').write_text(README, encoding='utf-8')
    (root / 'pyproject.toml').write_text(
        '[tool.research-helpers.paper]\nmanuscript = false\n'
        '[tool.research-helpers.documents.readme]\nmain = "README.md"\nfigures-dir = "results/figures"\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


def test_a_readme_document_installs_its_tables_and_figures_and_checks_them(
    tables,
    figures,
    tmp_path,
    monkeypatch,
    capsys,
):
    root = _readme_project(tmp_path, monkeypatch)
    readme = Document('readme', tables, figures)

    assert readme.main(['--check']) == 1
    assert 'stale, the readme is behind the data: tab:scores' in capsys.readouterr().out

    assert readme.main(['--install']) == 0
    printed = capsys.readouterr().out
    assert 'installed README.md' in printed
    assert 'installed results/figures/curve.png' in printed
    assert SCORES in (root / 'README.md').read_text(encoding='utf-8')

    assert readme.main(['--check']) == 0
    assert capsys.readouterr().out.startswith('OK: the one markdown table in the readme is current')


def test_a_current_readme_has_nothing_to_install(tables, tmp_path, monkeypatch, capsys):
    _readme_project(tmp_path, monkeypatch)
    readme = Document('readme', tables)
    readme.main(['--install'])
    capsys.readouterr()

    assert readme.main(['--install']) == 0
    assert 'nothing to install: the readme is current' in capsys.readouterr().out


def test_a_readme_with_markers_that_do_not_pair_fails_without_a_traceback(tables, tmp_path, monkeypatch, capsys):
    root = _readme_project(tmp_path, monkeypatch)
    (root / 'README.md').write_text(f'{end_marker("tab:scores")}\n', encoding='utf-8')
    readme = Document('readme', tables)

    assert readme.main(['--install']) == 1
    assert 'line 1 closes a block for tab:scores that no line opens' in capsys.readouterr().err
    assert readme.main(['--check']) == 1
    assert 'no line opens' in capsys.readouterr().err


def test_a_registry_installs_into_the_papers_blocks_when_the_paper_is_markdown(tables, tmp_path, monkeypatch, capsys):
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'paper.md').write_text(README, encoding='utf-8')
    (root / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmain = "paper.md"\n', encoding='utf-8')
    monkeypatch.chdir(root)
    _load.cache_clear()

    assert tables.main(['--install']) == 0
    assert 'installed paper.md' in capsys.readouterr().out
    assert tables.main(['--install']) == 0
    assert 'nothing to install: every block of the markdown tables is current' in capsys.readouterr().out
