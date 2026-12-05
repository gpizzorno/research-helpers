"""The float audit: each float's page against the page of its first citation."""

from __future__ import annotations

import shutil

import pytest

from research_helpers.cli import main
from research_helpers.floats import (
    Audit,
    Placed,
    _audited,
    _environments,
    _innermost_float,
    _natural,
    _out_of_order,
    audit,
)
from research_helpers.project import UNITS_IN_INCHES, _load

# a rule most of a page high, to push the text after it on to the next page
PAGE = '\\rule{1pt}{0.8\\textheight}\\par\n'

PAPER = rf"""\documentclass{{article}}
\begin{{document}}
Results are in Table~\ref{{tab:scores}}.
\input{{tables/scores}}
{PAGE}{PAGE}{PAGE}{PAGE}
Figure~\ref{{fig:curve}} draws them.
\begin{{figure}}[t]\centering\rule{{2cm}}{{1cm}}\caption{{A curve.}}\label{{fig:curve}}\end{{figure}}
\iffalse
\begin{{figure}}\caption{{Never set.}}\label{{fig:dropped}}\end{{figure}}
\fi
% \begin{{figure}}\label{{fig:commented}}\end{{figure}}
\end{{document}}
"""

TABLE = '\\begin{table}[tbp]\\centering\\begin{tabular}{lr}a & 1\\end{tabular}\\caption{Scores.}\\label{tab:scores}\\end{table}\n'


@pytest.fixture(autouse=True)
def project(monkeypatch, tmp_path):
    """Work from a project with a manuscript, a table it inputs, and a .bbl, and return its root."""
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    root = tmp_path / 'project'
    for directory in ('tex/tables', 'tex/out_dir'):
        (root / directory).mkdir(parents=True)
    (root / 'pyproject.toml').write_text('[tool.research-helpers.paper]\n', encoding='utf-8')
    (root / 'tex' / 'paper.tex').write_text(PAPER, encoding='utf-8')
    (root / 'tex' / 'tables' / 'scores.tex').write_text(TABLE, encoding='utf-8')
    (root / 'tex' / 'out_dir' / 'paper.bbl').write_text('', encoding='utf-8')
    (root / 'tex' / 'out_dir' / 'paper.aux').write_text('stale output\n', encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    _load.cache_clear()


# --- reading the source --------------------------------------------------------------------------------


def test_the_innermost_float_environment_holds_the_label():
    assert _innermost_float('\\begin{plate}\\begin{wraptable}{R}{0pt}\\begin{tabular}{l}') == 'wraptable'
    assert _innermost_float('\\begin{figure*}\\begin{center}') == 'figure*'
    assert _innermost_float('\\begin{table}\\end{table}\\begin{center}') == '?'


def test_labels_are_found_in_the_manuscript_and_the_files_it_inputs(project):
    found = _environments(project / 'tex' / 'paper.tex')

    assert found == {'fig:curve': 'figure', 'fig:dropped': 'figure', 'tab:scores': 'table'}


# --- judging a float's page -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('printed', 'cited', 'failing'),
    [
        ('5', '3', False),  # two pages after, the default reach
        ('6', '3', True),
        ('2', '3', False),  # one page before
        ('1', '3', True),
        ('iv', '3', False),  # a page that is not a number is not judged
    ],
)
def test_a_float_fails_when_it_lands_out_of_reach_of_its_first_citation(printed, cited, failing):
    placed = Placed('tab:x', 'table', '1', printed, cited)

    assert (placed.failure(reach=2) is not None) is failing


def test_a_float_fails_when_it_is_not_printed_or_never_cited():
    assert 'not printed' in str(Placed('tab:x', 'wraptable', None, None, '3').failure(2))
    assert 'never cited' in str(Placed('tab:x', 'table', '1', '3', None).failure(2))


def test_numbers_out_of_the_order_of_first_citation_fail():
    printed = {'tab:a': ('2', '1'), 'tab:b': ('1', '2'), 'fig:a': ('2', '1'), 'fig:b': ('10', '3')}
    cited = {'tab:a': '1', 'tab:b': '2', 'fig:a': '1', 'fig:b': '3'}

    assert _out_of_order(cited, printed) == ['table numbers out of the order of first citation: 2, 1']


def test_float_numbers_are_ordered_naturally_with_an_appendix_last():
    assert sorted(['A1', '10', '2', 'A10', 'A2'], key=_natural) == ['2', '10', 'A1', 'A2', 'A10']


def test_the_report_marks_each_failing_float_and_lists_the_failures(tmp_path):
    result = Audit(
        floats=[Placed('tab:scores', 'table', '1', '1', '1'), Placed('fig:far', 'figure', '1', '9', '2')],
        reach=2,
        directory=tmp_path / 'build' / 'floats',
        pages=9,
        problems=['Overfull \\hbox (2.0pt too wide) in paragraph at lines 3--4'],
    )

    assert result.report(tmp_path).splitlines() == [
        'float       environment   no.  cited  printed  distance',
        'tab:scores  table           1      1        1        +0',
        'fig:far     figure          1      2        9        +7  <--',
        '',
        '9 pages, built in build/floats',
        'FAIL fig:far: cited on p. 2, printed on p. 9',
        'FAIL Overfull \\hbox (2.0pt too wide) in paragraph at lines 3--4',
    ]


BOXES = (
    'Overfull \\hbox (1.37pt too wide) in paragraph at lines 5--6\n'
    'Overfull \\vbox (3.52pt too high) has occurred while \\output is active\n'
)


@pytest.mark.parametrize(
    ('tolerance_pt', 'tolerated'),
    [
        (0, []),
        (2, ['Overfull \\hbox (1.37pt too wide) in paragraph at lines 5--6']),
        (3.52, BOXES.splitlines()),  # a box exactly at the tolerance passes
    ],
)
def test_an_overfull_box_within_the_tolerance_is_listed_and_does_not_fail(tmp_path, tolerance_pt, tolerated):
    main = tmp_path / 'paper.tex'
    main.write_text('\\begin{document}\n\\end{document}\n', encoding='utf-8')
    main.with_suffix('.aux').write_text('', encoding='utf-8')
    main.with_suffix('.log').write_text(BOXES + '! Undefined control sequence.\n', encoding='utf-8')

    result = _audited(main, 2, ['no .bbl'], tolerance_pt * UNITS_IN_INCHES['pt'])

    assert result.tolerated == tolerated
    assert result.failures == [
        'no .bbl',
        *(box for box in BOXES.splitlines() if box not in tolerated),
        '! Undefined control sequence.',
    ]


def test_the_report_lists_the_tolerated_boxes_before_the_failures(tmp_path):
    result = Audit(
        floats=[Placed('tab:scores', 'table', '1', '1', '1')],
        reach=2,
        directory=tmp_path,
        pages=1,
        problems=['! Undefined control sequence.'],
        tolerated=['Overfull \\hbox (1.37pt too wide) in paragraph at lines 5--6'],
    )

    assert result.report().splitlines()[-2:] == [
        'tolerated Overfull \\hbox (1.37pt too wide) in paragraph at lines 5--6',
        'FAIL ! Undefined control sequence.',
    ]


# --- refusals --------------------------------------------------------------------------------------------


def test_a_document_without_a_manuscript_is_refused(project):
    (project / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmanuscript = false\n', encoding='utf-8')
    _load.cache_clear()

    with pytest.raises(ValueError, match='without a manuscript'):
        audit()


def test_a_manuscript_at_the_project_root_is_refused(project):
    (project / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmain = "paper.tex"\n', encoding='utf-8')
    _load.cache_clear()

    with pytest.raises(ValueError, match='project root'):
        audit()


def test_a_negative_tolerance_is_refused(capsys):
    with pytest.raises(ValueError, match='cannot be negative'):
        audit(overfull_in=-0.01)

    assert main(['floats', '--overfull', '-1']) == 1
    assert 'cannot be negative: -1pt' in capsys.readouterr().err


def test_an_engine_that_cannot_be_run_is_reported():
    with pytest.raises(RuntimeError, match='cannot run'):
        audit(engine='no-such-tex-engine')


# --- a real build ----------------------------------------------------------------------------------------

needs_xelatex = pytest.mark.skipif(not shutil.which('xelatex'), reason='needs xelatex')


@needs_xelatex
def test_a_build_reports_where_each_float_lands(project):
    result = audit(passes=2)

    assert [(item.label, item.number, item.cited, item.printed) for item in result.floats] == [
        ('fig:curve', '1', '4', '4'),
        ('fig:dropped', None, None, None),
        ('tab:scores', '1', '1', '1'),
    ]
    assert result.failures == ['fig:dropped: not printed, perhaps a wrap dropped by wrapfig in a collision']
    assert result.directory == project / 'build' / 'floats'
    assert not (result.directory / 'out_dir').exists(), "the engine's output directory is left behind"
    assert (project / 'tex' / 'paper.tex').read_text(encoding='utf-8') == PAPER, 'the manuscript is not touched'


@needs_xelatex
def test_a_box_is_reported_at_its_line_in_the_manuscript(project):
    paper = project / 'tex' / 'paper.tex'
    paper.write_text(
        '\\documentclass{article}\n\\begin{document}\nText.\\par\\noindent\\hbox to 3cm{\\hskip 3.1cm}\\par\n\\end{document}\n',
        encoding='utf-8',
    )

    result = audit(passes=1)

    assert result.problems == ['Overfull \\hbox (2.84544pt too wide) detected at line 3']
    assert audit(passes=1, overfull_in=3 * UNITS_IN_INCHES['pt']).tolerated == result.problems


@needs_xelatex
def test_a_citation_in_a_float_is_not_counted(project):
    paper = project / 'tex' / 'paper.tex'
    paper.write_text(PAPER.replace('Results are in Table~\\ref{tab:scores}.', ''), encoding='utf-8')
    tables = project / 'tex' / 'tables' / 'scores.tex'
    tables.write_text(TABLE.replace('Scores.', 'Scores, as in Table~\\ref{tab:scores}.'), encoding='utf-8')

    result = audit(passes=2)

    assert 'tab:scores: printed on p. 1, never cited in the running text' in result.failures


@needs_xelatex
def test_the_command_prints_the_report_and_fails_on_a_failure(capsys):
    assert main(['floats', '--reach', '3']) == 1

    output = capsys.readouterr().out
    assert 'fig:dropped' in output
    assert 'FAIL fig:dropped: not printed' in output


@needs_xelatex
def test_a_missing_bbl_fails_only_a_manuscript_with_a_bibliography(project):
    (project / 'tex' / 'out_dir' / 'paper.bbl').unlink()
    assert not [failure for failure in audit(passes=1).failures if '.bbl' in failure]

    paper = project / 'tex' / 'paper.tex'
    paper.write_text(PAPER.replace('\\end{document}', '\\bibliography{refs}\n\\end{document}'), encoding='utf-8')
    assert 'no .bbl at tex/out_dir/paper.bbl: run the bibliography build first' in ' '.join(audit(passes=1).failures)


def test_the_command_names_a_document_that_is_not_configured(capsys):
    assert main(['floats', '--document', 'note']) == 1
    assert "no document named 'note'" in capsys.readouterr().err
