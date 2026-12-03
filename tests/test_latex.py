"""LaTeX table assembly."""

from __future__ import annotations

from typing import Any

import pytest

from research_helpers.latex import (
    MINUS,
    bare,
    dash_range,
    grouped_rows,
    half_up,
    header,
    minus,
    packages,
    rule,
    spanning,
    table,
)
from research_helpers.project import _load


def minimal(**overrides: Any) -> str:
    """Return the smallest complete table, with 'overrides' passed to 'table'."""
    arguments: dict[str, Any] = {
        'spec': 'lr',
        'header_rows': [['Model', 'F1']],
        'body_rows': [['ITTB', '.82']],
        'caption': 'A caption.',
        'label': 'tab:example',
    }
    return table(**{**arguments, **overrides})


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Geometry is read from the enclosing project. Give the tests a known, empty one."""
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    workdir = tmp_path / 'nowhere'
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    yield
    _load.cache_clear()


@pytest.fixture
def configured(tmp_path, monkeypatch):
    """Return a project declaring a column width, having chdir'd into it."""
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text(
        '[tool.research-helpers.paper]\ncolumn-width-in = 2.5\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


# --- structure --------------------------------------------------------------------------------


def test_the_float_is_complete_and_in_order():
    latex = minimal()

    assert latex == (
        '\\begin{table}[H]\n'
        ' \\centering\n'
        ' \\sffamily\\footnotesize\n'
        ' \\begin{tabulary}{\\textwidth}{lr}\n'
        '  \\toprule\n'
        '  Model & F1 \\\\\n'
        '  \\midrule\n'
        '  ITTB & .82 \\\\\n'
        '  \\bottomrule\n'
        '  \\end{tabulary}\n'
        '  \\caption{A caption.}\n'
        '  \\label{tab:example}  % chktex 24\n'
        '\\end{table}\n'
    )


def test_a_wide_table_spans_both_columns_and_floats():
    latex = minimal(wide=True)

    assert '\\begin{table*}[t]' in latex
    assert '\\end{table*}' in latex


def test_the_prologue_follows_the_first_header_row_only():
    latex = table(
        spec='lrr',
        header_rows=[['', 'Group'], ['Model', 'A', 'B']],
        body_rows=[['x', '1', '2']],
        caption='c',
        label='tab:t',
        prologue=['\\cmidrule{2-3}'],
    )
    lines = [line.strip() for line in latex.splitlines()]

    assert lines.index('\\cmidrule{2-3}') == lines.index('& Group \\\\') + 1
    assert lines.index('Model & A & B \\\\') > lines.index('\\cmidrule{2-3}')


def test_a_bare_rule_row_gets_no_row_terminator():
    latex = table(
        spec='l',
        header_rows=[['h']],
        body_rows=[['a'], ['\\midrule'], ['b']],
        caption='c',
        label='tab:t',
    )

    assert '  \\midrule\n  b \\\\' in latex
    assert '\\midrule \\\\' not in latex


def test_any_rule_command_alone_in_a_row_is_a_bare_rule():
    latex = table(
        spec='ll',
        header_rows=[['h', 'i']],
        body_rows=[['a', '1'], ['\\cmidrule(lr){1-2}'], ['b', '2'], ['\\addlinespace[2pt]'], ['c', '3']],
        caption='c',
        label='tab:t',
    )

    assert '  \\cmidrule(lr){1-2}\n  b & 2 \\\\' in latex
    assert '  \\addlinespace[2pt]\n  c & 3 \\\\' in latex
    assert '{1-2} \\\\' not in latex


def test_setup_and_style_land_inside_the_float():
    latex = minimal(setup='\\setlength{\\tabcolsep}{3pt}', style='\\rmfamily\\small')

    assert ' \\rmfamily\\small\n' in latex
    assert ' \\setlength{\\tabcolsep}{3pt}\n' in latex
    assert latex.index('\\setlength') > latex.index('\\rmfamily')


def test_the_chktex_suppression_can_be_turned_off():
    assert '  \\label{tab:example}\n' in minimal(chktex=False)


def test_a_table_must_have_a_label():
    with pytest.raises(ValueError, match='needs a label'):
        minimal(label='')


# --- width and geometry -----------------------------------------------------------------------


def test_tabulary_always_takes_the_full_text_width():
    assert '\\begin{tabulary}{\\textwidth}' in minimal(environment='tabulary')


def test_a_narrow_tabularx_takes_the_document_column_width(configured):  # noqa: ARG001
    assert '\\begin{tabularx}{2.5in}' in minimal(environment='tabularx')


def test_a_wide_tabularx_takes_the_full_text_width(configured):  # noqa: ARG001
    assert '\\begin{tabularx}{\\textwidth}' in minimal(environment='tabularx', wide=True)


def test_the_column_width_can_be_overridden_per_call(configured):  # noqa: ARG001
    assert '\\begin{tabularx}{1.5in}' in minimal(environment='tabularx', column_width_in=1.5)


def test_an_explicit_width_wins():
    assert '\\begin{tabularx}{0.8\\linewidth}' in minimal(environment='tabularx', width='0.8\\linewidth')


def test_an_environment_without_a_width_argument_gets_none():
    latex = minimal(environment='tabular')

    assert '\\begin{tabular}{lr}' in latex


# --- formatting helpers -----------------------------------------------------------------------


def test_header_emphasises_and_sizes():
    assert header('Model') == '\\scriptsize\\textbf{Model}'


def test_a_short_header_is_padded_so_its_column_does_not_collapse():
    assert header('UAS', expand='~~') == '\\scriptsize\\textbf{~~UAS~~}'
    assert header('Sentences', expand='~~') == '\\scriptsize\\textbf{Sentences}'


def test_the_header_size_can_be_changed():
    assert header('Model', size='footnotesize') == '\\footnotesize\\textbf{Model}'


@pytest.mark.parametrize(
    ('value', 'expected'),
    [(0.125, '0.13'), (0.135, '0.14'), (2.5, '2.50'), (-0.125, '-0.13'), (0.824, '0.82')],
)
def test_half_up_rounds_away_from_zero(value, expected):
    assert half_up(value) == expected


def test_half_up_differs_from_python_rounding_where_it_matters():
    assert half_up(0.125) == '0.13'
    assert f'{0.125:.2f}' == '0.12', 'python rounds halves to even, which reads as an error'


@pytest.mark.parametrize(
    ('text', 'expected'),
    [('0.82', '.82'), ('0.82 & 0.91', '.82 & .91'), ('10.5', '10.5'), ('0.0', '.0')],
)
def test_bare_drops_the_leading_zero(text, expected):
    assert bare(text) == expected


def test_dash_range_typesets_a_span():
    assert dash_range('1337-1362') == '1337--1362'


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('-0.82', f'{MINUS}0.82'),
        ('-.82', f'{MINUS}.82'),
        ('1.2e-5', f'1.2e{MINUS}5'),
        ('(-3)', f'({MINUS}3)'),
        ('+0.4', '+0.4'),
        ('1337-1362', '1337-1362'),
        ('-3-5', f'{MINUS}3-5'),
        ('k-means', 'k-means'),
    ],
)
def test_minus_sets_a_sign_but_not_a_range_or_a_word(text, expected):
    assert minus(text) == expected


def test_minus_composes_with_bare():
    assert minus(bare('-0.82')) == f'{MINUS}.82'


# --- groups of rows and spanning headings ------------------------------------------------------


def test_a_rule_spans_every_column():
    assert rule(4) == ['\\cmidrule(lr){1-4}']
    assert rule(2, trim='l') == ['\\cmidrule(l){1-2}']


def test_a_rule_between_groups_is_written_without_a_row_terminator():
    latex = minimal(spec='ll', body_rows=[['a', '1'], rule(2), ['b', '2']])

    assert '  \\cmidrule(lr){1-2}\n  b & 2 \\\\' in latex


def test_a_group_label_spans_its_rows():
    rows = grouped_rows('Enron', [['OSLOM', '.61'], ['SLPA', '.48'], ['Leiden', '.40']])

    assert rows == [
        ['\\multirow{3}{*}{Enron}', 'OSLOM', '.61'],
        ['', 'SLPA', '.48'],
        ['', 'Leiden', '.40'],
    ]


def test_a_group_of_one_row_takes_its_label_plainly():
    assert grouped_rows('DBLP', [['OSLOM', '.70']]) == [['DBLP', 'OSLOM', '.70']]


def test_a_group_must_have_rows():
    with pytest.raises(ValueError, match='no rows'):
        grouped_rows('Empty', [])


def test_spanning_headings_and_their_rules():
    row, rules = spanning([('', 1), (header('Accuracy'), 3), (header('Stability'), 3)])

    assert row == [
        '',
        '\\multicolumn{3}{c}{' + header('Accuracy') + '}',
        '\\multicolumn{3}{c}{' + header('Stability') + '}',
    ]
    assert rules == ['\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}']


def test_an_unheaded_group_takes_one_empty_cell_per_column():
    row, rules = spanning([('', 2), ('Gain', 1), ('', 1)])

    assert row == ['', '', '\\multicolumn{1}{c}{Gain}', '']
    assert rules == ['\\cmidrule(lr){3-3}']


def test_no_heading_means_no_rules():
    assert spanning([('', 3)]) == (['', '', ''], [])


def test_the_alignment_and_the_trim_can_be_changed():
    row, rules = spanning([('A', 2)], align='l', trim='r')

    assert row == ['\\multicolumn{2}{l}{A}']
    assert rules == ['\\cmidrule(r){1-2}']


def test_a_group_spans_at_least_one_column():
    with pytest.raises(ValueError, match='at least one'):
        spanning([('A', 0)])


def test_spanning_headings_go_in_the_first_header_row_with_their_rules_beneath():
    row, rules = spanning([('', 1), ('Scores', 2)])
    latex = minimal(spec='lrr', header_rows=[row, ['Model', 'F1', 'Acc']], body_rows=[['A', '1', '2']], prologue=rules)

    assert ' & \\multicolumn{2}{c}{Scores} \\\\\n  \\cmidrule(lr){2-3}\n  Model & F1 & Acc \\\\' in latex


# --- maths set as text -----------------------------------------------------------------------------


def test_maths_is_left_as_maths_by_default():
    assert r'\caption{At \(\mu \le 0.5\).}' in minimal(caption=r'At \(\mu \le 0.5\).')


def test_text_math_converts_the_headers_the_cells_and_the_caption():
    latex = minimal(
        header_rows=[[r'\(Q_{ov}\)', 'F1']],
        body_rows=[['ITTB', r'\(-0.5\)']],
        caption=r'At \(\mu \le 0.5\).',
        text_math=True,
    )

    assert r'\textit{Q}\tmsubx{\textit{ov}} & F1 \\' in latex
    assert 'ITTB & \u22120.5 \\\\' in latex
    assert '\\caption{At \\textit{\u03bc}\\tmthick{}\u2264\\tmthick{}0.5.}' in latex
    assert r'\(' not in latex


def test_the_project_switches_text_math_on_for_every_table(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text('[tool.research-helpers.latex]\ntext-math = true\n', encoding='utf-8')
    monkeypatch.chdir(root)
    _load.cache_clear()

    assert r'\caption{\textit{k}}' in minimal(caption=r'\(k\)')
    assert r'\caption{\(k\)}' in minimal(caption=r'\(k\)', text_math=False)


def test_the_package_the_converted_maths_needs_is_shipped():
    assert '\\ProvidesPackage{rhtextmath}' in packages()['rhtextmath.sty']
