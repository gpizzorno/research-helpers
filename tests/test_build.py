"""The artefact registry, the build/install pipeline, and the checks."""

from __future__ import annotations

import pytest

from research_helpers.build import FIGURES, TABLES, Document, Drift, Registry
from research_helpers.latex import FULL, RIGHT, TBP, WRAP, table
from research_helpers.project import PaperSettings, _load
from research_helpers.prose import ProseNumber, ProseRegistry

PAPER = r"""
\documentclass{article}
\begin{document}

Scores are in Table~\ref{tab:scores}.
\input{tables/scores}

\begin{figure}
  \includegraphics[width=\textwidth]{figures/curve}
  \caption{A curve.}
  \label{fig:curve}
\end{figure}

\end{document}
"""

SCORES = '\\begin{table}[H]\n \\centering\n Model & F1 \\\\\n \\label{tab:scores}\n\\end{table}\n'
CURVE = b'\x89PNG\r\n\x1a\n fake image bytes'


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
    """Return a registry with one table emitter."""
    registry = Registry(TABLES)

    @registry.register('tab:scores')
    def scores() -> str:
        """Model scores."""
        return SCORES

    return registry


@pytest.fixture
def figures():
    """Return a registry with one figure emitter."""
    registry = Registry(FIGURES)

    @registry.register('fig:curve')
    def curve() -> bytes:
        return CURVE

    return registry


@pytest.fixture
def paper(tmp_path):
    """Return a written-out paper, and the directory it reads artefacts from."""
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(PAPER, encoding='utf-8')
    return manuscript


# --- registration -----------------------------------------------------------------------------


def test_an_emitter_stays_callable_after_registration(tables):
    assert tables['tab:scores'].emitter() == SCORES


def test_the_description_falls_back_to_the_docstring(tables):
    assert tables['tab:scores'].description == 'Model scores.'


def test_metadata_is_kept_for_the_project_to_use():
    registry = Registry(TABLES)

    @registry.register('tab:x', description='A table', wide=True, source='corpus.json')
    def emit() -> str:
        return ''

    assert registry['tab:x'].metadata == {'wide': True, 'source': 'corpus.json'}
    assert registry['tab:x'].description == 'A table'


def test_a_label_must_carry_the_kinds_prefix():
    registry = Registry(TABLES)

    with pytest.raises(ValueError, match="must start with 'tab:'"):

        @registry.register('scores')
        def emit() -> str:
            return ''


def test_a_label_cannot_be_registered_twice(tables):
    with pytest.raises(ValueError, match='already registered'):

        @tables.register('tab:scores')
        def emit() -> str:
            return ''


def test_a_registry_reports_its_contents(tables):
    assert len(tables) == 1
    assert tables.labels == ['tab:scores']
    assert 'tab:scores' in tables
    assert [a.label for a in tables] == ['tab:scores']


# --- building and installing ------------------------------------------------------------------


def test_the_filename_is_the_label_without_its_prefix(tables, tmp_path):
    written = tables.write_all(tmp_path / 'build')

    assert [p.name for p in written] == ['scores.tex']
    assert written[0].read_text(encoding='utf-8') == SCORES


def test_a_binary_kind_is_written_as_bytes(figures, tmp_path):
    written = figures.write_all(tmp_path / 'build')

    assert written[0].name == 'curve.png'
    assert written[0].read_bytes() == CURVE


def test_install_copies_the_built_artefacts(tables, tmp_path):
    tables.write_all(tmp_path / 'build')

    copied = tables.install(tmp_path / 'tex' / 'tables', source=tmp_path / 'build')

    assert copied[0].read_text(encoding='utf-8') == SCORES


def test_installing_before_building_says_so(tables, tmp_path):
    with pytest.raises(FileNotFoundError, match='Build the tables'):
        tables.install(tmp_path / 'tex', source=tmp_path / 'build')


# --- drift: the three ways a paper and its emitters disagree ------------------------------------


def test_no_drift_when_the_paper_is_current(tables, paper, tmp_path):
    installed = tmp_path / 'tables'
    tables.write_all(tmp_path / 'build')
    tables.install(installed, source=tmp_path / 'build')

    found = tables.drift(paper, installed)

    assert found == Drift(stale=[], missing=[], ungenerated=[])
    assert not found
    assert 'OK' in tables.report(found)


def test_stale_when_the_installed_copy_is_behind_the_emitter(tables, paper, tmp_path):
    installed = tmp_path / 'tables'
    installed.mkdir()
    (installed / 'scores.tex').write_text('an older table\n', encoding='utf-8')

    found = tables.drift(paper, installed)

    assert found.stale == ['tab:scores']
    assert found.missing == []
    assert bool(found)
    assert 'the paper is behind the data' in tables.report(found)


def test_stale_when_nothing_is_installed_at_all(tables, paper, tmp_path):
    found = tables.drift(paper, tmp_path / 'nothing')

    assert found.stale == ['tab:scores']


def test_missing_when_the_paper_never_pulls_the_artefact_in(paper, tmp_path):
    registry = Registry(TABLES)

    @registry.register('tab:unused')
    def unused() -> str:
        return 'x'

    found = registry.drift(paper, tmp_path / 'tables')

    assert found.missing == ['tab:unused']
    assert found.stale == []
    assert 'never used by the paper' in registry.report(found)


def test_ungenerated_when_a_table_is_written_into_the_paper_by_hand(tables, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER + '\n\\begin{table}\n  Hand typed & 0.42 \\\\\n  \\label{tab:by-hand}\n\\end{table}\n',
        encoding='utf-8',
    )
    installed = tmp_path / 'tables'
    tables.write_all(tmp_path / 'build')
    tables.install(installed, source=tmp_path / 'build')

    found = tables.drift(manuscript, installed)

    assert found.ungenerated == ['tab:by-hand']
    assert found.stale == []
    assert 'with no emitter' in tables.report(found)


def test_all_three_kinds_of_drift_are_reported_together(tmp_path):
    registry = Registry(TABLES)

    @registry.register('tab:scores')
    def scores() -> str:
        return 'changed\n'

    @registry.register('tab:unused')
    def unused() -> str:
        return 'x'

    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER + '\n\\begin{table}\n  \\label{tab:by-hand}\n\\end{table}\n',
        encoding='utf-8',
    )
    installed = tmp_path / 'tables'
    installed.mkdir()
    (installed / 'scores.tex').write_text('older\n', encoding='utf-8')

    found = registry.drift(manuscript, installed)

    assert found == Drift(stale=['tab:scores'], missing=['tab:unused'], ungenerated=['tab:by-hand'])


def test_an_empty_registry_finds_every_table_the_paper_carries(paper, tmp_path):
    """The paper inputs tables/scores, and nothing writes it."""
    registry = Registry(TABLES)

    found = registry.drift(paper, tmp_path / 'tables')

    assert found == Drift(stale=[], missing=[], ungenerated=['tab:scores'])
    assert 'in the paper with no emitter behind it: tab:scores' in registry.report(found)


# --- a float the paper carries with no emitter behind it ---------------------------------------


def test_a_table_the_paper_inputs_that_no_emitter_writes_is_reported(tables, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(PAPER + '\n\\input{tables/old}\n', encoding='utf-8')
    installed = tmp_path / 'tables'
    tables.write_all(tmp_path / 'build')
    tables.install(installed, source=tmp_path / 'build')
    (installed / 'old.tex').write_text('a table left behind\n', encoding='utf-8')

    found = tables.drift(manuscript, installed)

    assert found == Drift(stale=[], missing=[], ungenerated=['tab:old'])
    report = tables.report(found)
    assert 'in the paper with no emitter behind it: tab:old' in report
    assert 'to fix: edit the paper, or give each of those floats an emitter or a by_hand declaration' in report


def test_a_figure_the_paper_includes_that_no_emitter_writes_is_reported(figures, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER + '\n\\begin{figure}\n  \\includegraphics{figures/map.png}\n  \\label{fig:the-map}\n\\end{figure}\n',
        encoding='utf-8',
    )

    found = figures.drift(manuscript, tmp_path / 'figures')

    assert found.ungenerated == ['fig:map'], 'named by the file it reads, not by its float'


def test_what_a_comment_reads_is_not_read(tables, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER.replace('\\input{tables/scores}', '% \\input{tables/scores}')
        + '\n% \\input{tables/old}\n% \\begin{table}\\label{tab:by-hand}\\end{table}\n',
        encoding='utf-8',
    )

    found = tables.drift(manuscript, tmp_path / 'tables')

    assert found == Drift(stale=[], missing=['tab:scores'], ungenerated=[])


def test_a_table_declared_made_by_hand_is_not_reported(tables, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER + '\n\\input{tables/examples}\n\\begin{table}\n  \\label{tab:by-hand}\n\\end{table}\n',
        encoding='utf-8',
    )
    installed = tmp_path / 'tables'
    tables.write_all(tmp_path / 'build')
    tables.install(installed, source=tmp_path / 'build')
    tables.by_hand('tab:by-hand', reason='qualitative examples, typed in the paper')
    tables.by_hand('tab:examples', reason='kept as a file written by hand')

    found = tables.drift(manuscript, installed)

    assert found == Drift(stale=[], missing=[], ungenerated=[])
    assert tables.hand_made == {
        'tab:by-hand': 'qualitative examples, typed in the paper',
        'tab:examples': 'kept as a file written by hand',
    }


def test_a_declaration_the_paper_no_longer_needs_is_reported(tables, paper, tmp_path):
    installed = tmp_path / 'tables'
    tables.write_all(tmp_path / 'build')
    tables.install(installed, source=tmp_path / 'build')
    tables.by_hand('tab:retired', reason='drawn by hand')

    found = tables.drift(paper, installed)

    assert found == Drift(stale=[], missing=['tab:retired'], ungenerated=[])
    report = tables.report(found)
    assert 'declared as made by hand, but not in the paper: tab:retired' in report
    assert 'emitted but never used' not in report
    assert 'to fix: drop the declarations no longer needed by the paper' in report


def test_without_a_manuscript_a_file_declared_made_by_hand_is_not_reported(tables, tmp_path):
    installed = tmp_path / 'released'
    tables.write_all(installed)
    (installed / 'drawn.tex').write_text('a table written by hand\n', encoding='utf-8')
    tables.by_hand('tab:drawn', reason='written by hand')

    assert tables.drift(destination=installed, manuscript=False).ungenerated == []


@pytest.mark.parametrize('label', ['scores', 'tab:scores'])
def test_a_declaration_needs_the_prefix_and_a_label_of_its_own(tables, label):
    with pytest.raises(ValueError, match=r'must start with|already registered'):
        tables.by_hand(label, reason='by hand')


def test_a_label_is_declared_once_and_then_cannot_be_registered(tables):
    tables.by_hand('tab:drawn', reason='by hand')

    with pytest.raises(ValueError, match='already declared as made by hand'):
        tables.by_hand('tab:drawn', reason='again')
    with pytest.raises(ValueError, match='already declared as made by hand'):
        tables.register('tab:drawn')


def test_the_list_shows_what_is_declared_made_by_hand(tables, capsys):
    tables.by_hand('tab:drawn', reason='typed in the paper')

    tables.main(['--list'])

    assert 'tab:drawn   made by hand: typed in the paper' in capsys.readouterr().out


def test_a_paper_that_pulls_nothing_in_makes_everything_missing(tables, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text('\\documentclass{article}\n\\begin{document}\nProse.\n\\end{document}\n', encoding='utf-8')

    found = tables.drift(manuscript, tmp_path / 'tables')

    assert found.missing == ['tab:scores']
    assert found.ungenerated == []


# --- figures differ from tables in more than extension ------------------------------------------


def test_a_correctly_included_figure_is_not_reported_as_hand_written(figures, paper, tmp_path):
    """The float around a figure is always written by the author; only the image is generated."""
    installed = tmp_path / 'figures'
    figures.write_all(tmp_path / 'build')
    figures.install(installed, source=tmp_path / 'build')

    found = figures.drift(paper, installed)

    assert found.ungenerated == [], 'the figure float wraps a generated image, so it is not hand-made'
    assert not found


def test_a_figure_drawn_inline_has_no_emitter_behind_it(figures, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text(
        PAPER + '\n\\begin{figure}\n  \\begin{tikzpicture}\\end{tikzpicture}\n  \\label{fig:drawn}\n\\end{figure}\n',
        encoding='utf-8',
    )
    installed = tmp_path / 'figures'
    figures.write_all(tmp_path / 'build')
    figures.install(installed, source=tmp_path / 'build')

    found = figures.drift(manuscript, installed)

    assert found.ungenerated == ['fig:drawn']


def test_a_figure_is_compared_by_bytes(figures, paper, tmp_path):
    installed = tmp_path / 'figures'
    installed.mkdir()
    (installed / 'curve.png').write_bytes(CURVE[:-1])

    assert figures.drift(paper, installed).stale == ['fig:curve']


def test_the_reference_may_carry_the_extension(figures, tmp_path):
    manuscript = tmp_path / 'paper.tex'
    manuscript.write_text('\\includegraphics{figures/curve.png}\n', encoding='utf-8')
    installed = tmp_path / 'figures'
    figures.write_all(tmp_path / 'build')
    figures.install(installed, source=tmp_path / 'build')

    assert figures.drift(manuscript, installed).missing == []


# --- the command line -------------------------------------------------------------------------


def test_check_exits_nonzero_when_the_paper_has_drifted(tables, paper, tmp_path, monkeypatch, capsys):
    _configure(tmp_path, paper, monkeypatch)

    assert tables.main(['--check']) == 1
    assert 'stale' in capsys.readouterr().out


def test_check_exits_zero_when_the_paper_is_current(tables, paper, tmp_path, monkeypatch, capsys):
    root = _configure(tmp_path, paper, monkeypatch)
    tables.main([])
    tables.main(['--install'])
    _load.cache_clear()

    assert tables.main(['--check']) == 0
    assert 'OK' in capsys.readouterr().out
    assert (root / 'tex' / 'tables' / 'scores.tex').exists()


def test_list_shows_what_is_registered(tables, capsys):
    assert tables.main(['--list']) == 0
    assert 'tab:scores' in capsys.readouterr().out


def _configure(tmp_path, paper, monkeypatch):
    """Make a project whose settings point at the fixtures, and work from it."""
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text(
        f'[tool.research-helpers.paper]\nmain = "{paper}"\ntables-dir = "tex/tables"\nbuild-dir = "build"\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


def test_the_remedy_names_only_what_actually_drifted(tables):
    assert 'rebuild' in tables.report(Drift(stale=['tab:a'], missing=[], ungenerated=[]))
    assert 'edit the paper' not in tables.report(Drift(stale=['tab:a'], missing=[], ungenerated=[]))

    hand_written = Drift(stale=[], missing=[], ungenerated=['tab:b'])
    assert 'edit the paper' in tables.report(hand_written)
    assert 'rebuild' not in tables.report(hand_written)


def test_output_paths_are_relative_to_the_project(tables, paper, tmp_path, monkeypatch, capsys):
    _configure(tmp_path, paper, monkeypatch)

    tables.main([])

    assert 'wrote build/tables/scores.tex' in capsys.readouterr().out


def test_check_without_a_manuscript_explains_rather_than_tracing_back(tmp_path, monkeypatch):
    """A public companion repository generates artefacts but carries no paper."""
    (tmp_path / 'pyproject.toml').write_text('[tool.research-helpers.paper]\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    _load.cache_clear()
    registry = Registry(TABLES)

    with pytest.raises(FileNotFoundError, match='nothing to check against'):
        registry.drift()


def test_the_command_line_reports_a_missing_manuscript_without_a_traceback(tmp_path, monkeypatch, capsys):
    (tmp_path / 'pyproject.toml').write_text('[tool.research-helpers.paper]\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    _load.cache_clear()
    registry = Registry(TABLES)

    status = registry.main(['--check'])

    printed = capsys.readouterr()
    assert status == 1
    assert printed.out == ''
    assert 'no manuscript at' in printed.err
    assert 'paper.main' in printed.err, 'the message should name the setting to fix'


# --- without a manuscript: a repository that publishes the floats but not their source ----------


def _without_manuscript(tmp_path, monkeypatch):
    """Make a project whose paper is configured without a manuscript, and work from it."""
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmanuscript = false\n', encoding='utf-8')
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


def test_without_a_manuscript_each_artefact_is_compared_with_its_installed_copy(tables, tmp_path):
    installed = tmp_path / 'released'
    tables.write_all(installed)

    found = tables.drift(destination=installed, manuscript=False)

    assert not found
    assert found.missing is None, 'only a manuscript says what it pulls in'


def test_without_a_manuscript_a_changed_copy_is_stale(tables, tmp_path):
    installed = tmp_path / 'released'
    installed.mkdir()
    (installed / 'scores.tex').write_text('an older table\n', encoding='utf-8')

    assert tables.drift(destination=installed, manuscript=False).stale == ['tab:scores']


def test_without_a_manuscript_an_absent_copy_is_stale(figures, tmp_path):
    assert figures.drift(destination=tmp_path / 'released', manuscript=False).stale == ['fig:curve']


def test_without_a_manuscript_a_file_no_emitter_writes_is_reported(tables, tmp_path):
    installed = tmp_path / 'released'
    tables.write_all(installed)
    (installed / 'retired.tex').write_text('a table whose emitter has gone\n', encoding='utf-8')
    (installed / '.retired.tex').write_text('hidden\n', encoding='utf-8')
    (installed / 'notes.txt').write_text('not a table\n', encoding='utf-8')

    found = tables.drift(destination=installed, manuscript=False)

    assert found.ungenerated == ['tab:retired']
    assert not found.stale
    assert 'installed with no emitter: tab:retired' in tables.report(found)
    assert 'to fix: delete the files without an emitter' in tables.report(found)


def test_a_manuscript_given_while_none_is_declared_is_refused(tables, paper, tmp_path):
    with pytest.raises(ValueError, match='manuscript=False'):
        tables.drift(paper, tmp_path, manuscript=False)


def test_the_mode_is_declared_in_the_wiring_not_inferred(tables, tmp_path, monkeypatch):
    """A manuscript gone missing must still fail the check, rather than quietly narrow it."""
    root = _without_manuscript(tmp_path, monkeypatch)
    tables.write_all()

    assert not tables.drift(), 'declared, so compared where they are built'

    (root / 'pyproject.toml').write_text('[tool.research-helpers.paper]\n', encoding='utf-8')
    _load.cache_clear()
    with pytest.raises(FileNotFoundError, match='manuscript = false in the same table'):
        tables.drift()


def test_without_a_manuscript_the_check_says_what_it_could_not_check(tables, tmp_path, monkeypatch, capsys):
    _without_manuscript(tmp_path, monkeypatch)
    tables.main([])
    capsys.readouterr()

    assert tables.main(['--check']) == 0
    assert capsys.readouterr().out.splitlines() == [
        'OK: the one table matches its copy in build/tables',
        (
            'not checked without the manuscript: whether the paper uses each artefact and whether it carries '
            'any float written in by hand'
        ),
    ]


def test_without_a_manuscript_a_stale_copy_fails_the_check(tables, tmp_path, monkeypatch, capsys):
    root = _without_manuscript(tmp_path, monkeypatch)
    tables.main([])
    (root / 'build' / 'tables' / 'scores.tex').write_text('an older table\n', encoding='utf-8')
    capsys.readouterr()

    assert tables.main(['--check']) == 1
    printed = capsys.readouterr().out
    assert 'stale, build/tables is behind the data: tab:scores' in printed
    assert 'to fix: rebuild and install the tables' in printed


def test_installing_where_the_paper_already_reads_copies_nothing(tables, tmp_path, monkeypatch, capsys):
    root = _without_manuscript(tmp_path, monkeypatch)

    assert tables.main(['--install']) == 0
    printed = capsys.readouterr().out
    assert 'wrote build/tables/scores.tex' in printed
    assert 'installed' not in printed
    assert 'nothing to install: the tables are read from where they are built' in printed
    assert (root / 'build' / 'tables' / 'scores.tex').read_text(encoding='utf-8') == SCORES


# --- documents: one manuscript and everything it carries ----------------------------------------

NOTE = r"""
\documentclass{article}
\begin{document}
The note's scores are in Table~\ref{tab:scores}.
\input{tables/scores}
It finds 143 communities.
\end{document}
"""


def _two_documents(tmp_path, monkeypatch):
    """Make a project with a paper and a note, each its own manuscript, and work from it."""
    root = tmp_path / 'project'
    (root / 'tex' / 'note').mkdir(parents=True)
    (root / 'tex' / 'paper.tex').write_text(PAPER, encoding='utf-8')
    (root / 'tex' / 'note' / 'note.tex').write_text(NOTE, encoding='utf-8')
    (root / 'pyproject.toml').write_text(
        '[tool.research-helpers.paper]\n[tool.research-helpers.documents.note]\nmain = "tex/note/note.tex"\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


def test_a_document_builds_and_installs_into_its_own_directories(tables, tmp_path, monkeypatch):
    root = _two_documents(tmp_path, monkeypatch)
    note = Document('note', tables)

    built = note.write_all()
    installed = note.install()

    assert built == [root / 'build' / 'note' / 'tables' / 'scores.tex']
    assert installed == [root / 'tex' / 'note' / 'tables' / 'scores.tex']
    assert not (root / 'tex' / 'tables').exists(), "nothing lands in the paper's directory"


def test_the_paper_document_uses_the_same_directories_as_a_bare_registry(tables, tmp_path, monkeypatch):
    root = _two_documents(tmp_path, monkeypatch)

    assert Document('paper', tables).build_dir(tables) == tables.build_dir() == root / 'build' / 'tables'
    assert Document('paper', tables).install_dir(tables) == tables.install_dir() == root / 'tex' / 'tables'


def test_a_document_reports_drift_in_its_own_name(tables, tmp_path, monkeypatch, capsys):
    _two_documents(tmp_path, monkeypatch)
    note = Document('note', tables)

    assert note.main(['--check']) == 1
    assert 'stale, the note is behind the data: tab:scores' in capsys.readouterr().out

    note.main(['--install'])
    assert note.main(['--check']) == 0
    assert 'OK: the one table in the note is current' in capsys.readouterr().out


def test_a_document_checks_its_prose_with_its_floats(tables, tmp_path, monkeypatch, capsys):
    _two_documents(tmp_path, monkeypatch)
    prose = ProseRegistry()
    prose.add(
        ProseNumber('k', 'It finds {} communities', lambda: ('148',), document='note'),
        ProseNumber('p', 'not in the note {}', lambda: ('1',)),
    )
    note = Document('note', tables, prose=prose)
    note.main(['--install'])
    capsys.readouterr()

    assert note.main(['--check']) == 1
    printed = capsys.readouterr().out
    assert 'OK: the one table in the note is current' in printed
    assert 'prints     It finds 143 communities' in printed
    assert '1 checked' in printed, "the paper's entry is not the note's to check"


def test_a_document_lists_every_kind_and_its_prose(tables, figures, capsys):
    prose = ProseRegistry()
    prose.add(ProseNumber('k', 'finds {}', lambda: ('1',), section='§2'))

    assert Document('paper', tables, figures, prose=prose).main(['--list']) == 0

    printed = capsys.readouterr().out
    assert printed.index('tables:') < printed.index('tab:scores') < printed.index('figures:')
    assert 'fig:curve' in printed
    assert 'prose:' in printed
    assert '§2' in printed


def test_two_registries_of_one_kind_would_share_a_directory():
    with pytest.raises(ValueError, match='more than one registry of tables'):
        Document('paper', Registry(TABLES), Registry(TABLES))


def test_a_document_with_no_manuscript_names_the_setting_that_locates_it(tables, tmp_path, monkeypatch, capsys):
    (tmp_path / 'pyproject.toml').write_text(
        '[tool.research-helpers.documents.note]\nmain = "tex/note/missing.tex"\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(tmp_path)
    _load.cache_clear()

    assert Document('note', tables).main(['--check']) == 1
    assert 'documents.note.main' in capsys.readouterr().err


def test_an_unconfigured_document_says_how_to_configure_it(tables, capsys):
    assert Document('supplement', tables).main(['--check']) == 1
    assert '[tool.research-helpers.documents.supplement]' in capsys.readouterr().err


def test_explicit_settings_need_no_wiring(tables, paper, tmp_path):
    settings = PaperSettings(main=paper, tables_dir=tmp_path / 'tables', build_dir=tmp_path / 'build')
    document = Document('paper', tables, settings=settings)
    document.write_all()
    document.install()

    assert not document.drift()['tables']


def test_a_document_without_a_manuscript_checks_its_floats_and_names_what_it_cannot(
    tables,
    tmp_path,
    monkeypatch,
    capsys,
):
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text(
        '[tool.research-helpers.documents.note]\nmanuscript = false\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(root)
    _load.cache_clear()
    computed = []
    prose = ProseRegistry()
    prose.add(ProseNumber('k', 'It finds {} communities', lambda: computed.append('k') or ('148',), document='note'))
    note = Document('note', tables, prose=prose)
    note.main(['--install'])
    capsys.readouterr()

    assert note.main(['--check']) == 0
    assert capsys.readouterr().out.splitlines() == [
        'OK: the one table matches its copy in build/note/tables',
        (
            'not checked without the manuscript: whether the note uses each artefact, whether it carries any '
            'float written in by hand, and the numbers stated in its prose'
        ),
    ]
    assert computed == [], 'with no sentence to compare it with, a prose number is not computed'


def test_a_document_without_a_manuscript_has_none_to_read(tables):
    document = Document('note', tables, settings=PaperSettings(manuscript=False))

    with pytest.raises(FileNotFoundError, match='configured without a manuscript'):
        document.manuscript()


def test_explicit_settings_without_a_manuscript_need_no_wiring(tables, tmp_path):
    settings = PaperSettings(manuscript=False, tables_dir=tmp_path / 'tables', build_dir=tmp_path)
    document = Document('paper', tables, settings=settings)
    document.write_all()

    assert document.install() == [], 'already where the paper reads them'
    assert document.drift() == {'tables': Drift(stale=[], missing=None, ungenerated=[])}


# --- placement ---------------------------------------------------------------------------------------


def _float(label: str) -> str:
    """Return a two-column table float, like one written by 'table'."""
    return table(spec='lr', header_rows=[['A', 'B']], body_rows=[['x', '1']], caption='C.', label=label)


def test_a_placed_registry_re_sets_each_float_and_returns_the_emitter_unchanged():
    tables = Registry(TABLES, placement={'tab:side': (WRAP, RIGHT)})

    @tables.register('tab:side')
    def side() -> str:
        return _float('tab:side')

    [artefact] = tables
    placed = artefact.emitter()
    assert isinstance(placed, str)
    assert placed.startswith('\\begin{wraptable}{R}{0pt}\n')
    assert side().startswith('\\begin{table}[H]\n')
    assert getattr(artefact.emitter, '__name__', None) == 'side'


def test_a_table_without_a_placement_is_refused_when_it_registers():
    tables = Registry(TABLES, placement={'tab:side': (WRAP, RIGHT)})

    with pytest.raises(ValueError, match='no placement'):
        tables.register('tab:other')


def test_figures_cannot_be_placed():
    with pytest.raises(ValueError, match='cannot be placed'):
        Registry(FIGURES, placement={'fig:curve': (FULL, TBP)})


@pytest.mark.parametrize(
    ('placement', 'message'),
    [({'tab:side': (WRAP, TBP)}, 'unknown placement'), ({'side': (FULL, TBP)}, "must start with 'tab:'")],
)
def test_a_bad_placement_is_refused_when_the_registry_is_made(placement, message):
    with pytest.raises(ValueError, match=message):
        Registry(TABLES, placement=placement)


def test_a_subclass_may_keep_its_own_placement_attribute():
    """A project's own placing registry, written before 1.6.0, stores its mapping as 'placement'."""

    class Placed(Registry):
        def __init__(self, kind, placement):
            super().__init__(kind)
            self.placement = placement

    assert Placed(TABLES, {'tab:side': (WRAP, RIGHT)}).placement == {'tab:side': (WRAP, RIGHT)}


def test_a_placed_emitter_must_return_text():
    tables = Registry(TABLES, placement={'tab:side': (WRAP, RIGHT)})
    tables.register('tab:side')(lambda: b'bytes')

    [artefact] = tables
    with pytest.raises(TypeError, match='not a LaTeX float'):
        artefact.emitter()
