"""Markdown table assembly, and the blocks a table is kept in inside a Markdown document."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from research_helpers import latex, numbers
from research_helpers.markdown import (
    GFM,
    Flavour,
    MalformedBlockError,
    begin_marker,
    blocks,
    embed,
    end_marker,
    is_markdown,
    same,
    table,
    visible,
)

# --- the writer -------------------------------------------------------------------------------


def test_a_table_is_a_pipe_table_with_its_alignment_row():
    written = table(spec='lr', header=['Model', 'F1'], body_rows=[['Ours', '.82'], ['Theirs', '.79']])

    assert written == '| Model | F1 |\n|---|---:|\n| Ours | .82 |\n| Theirs | .79 |\n'


def test_the_spec_of_a_latex_table_gives_the_alignments():
    written = table(spec='lcrLCRJX', header=list('abcdefgh'), body_rows=[])

    assert written.splitlines()[1] == '|---|:---:|---:|---|:---:|---:|---|---|'


@pytest.mark.parametrize('spec', ['', 'l|r', 'lp{2cm}', 'S'])
def test_a_spec_holds_only_the_letters_of_an_alignment(spec):
    with pytest.raises(ValueError, match='spec takes one of'):
        table(spec=spec, header=['a'], body_rows=[])


def test_a_pipe_in_a_cell_is_escaped_once():
    written = table(spec='l', header=['a|b'], body_rows=[['c\\|d']])

    assert written.splitlines()[0] == '| a\\|b |'
    assert written.splitlines()[2] == '| c\\|d |', 'a pipe already escaped stays as it is'


def test_a_row_of_the_wrong_length_is_refused():
    with pytest.raises(ValueError, match='body row 1 has 1 cells, but the spec gives 2 columns'):
        table(spec='lr', header=['a', 'b'], body_rows=[['c']])
    with pytest.raises(ValueError, match='the header has 3 cells'):
        table(spec='lr', header=['a', 'b', 'c'], body_rows=[])


def test_a_latex_rule_between_rows_is_refused_with_what_to_do_instead():
    with pytest.raises(ValueError, match='LaTeX rule, which Markdown cannot draw'):
        table(spec='lr', header=['a', 'b'], body_rows=[['\\midrule']])


def test_a_line_break_in_a_cell_is_refused():
    with pytest.raises(ValueError, match="write '<br>'"):
        table(spec='l', header=['a'], body_rows=[['two\nlines']])


def test_a_caption_is_a_paragraph_above_the_table_in_gfm():
    written = table(spec='l', header=['a'], body_rows=[['b']], caption='Scores on the test set.')

    assert written.startswith('Scores on the test set.\n\n| a |\n')


def test_a_flavour_may_put_its_caption_elsewhere_and_use_the_label():
    @dataclass(frozen=True)
    class Below(Flavour):
        def caption(self, text: str, label: str | None) -> tuple[list[str], list[str]]:
            return [], ['', f': {text} {{#{label}}}']

    written = table(
        spec='l',
        header=['a'],
        body_rows=[['b']],
        caption='Scores.',
        label='tbl-scores',
        flavour=Below('q'),
    )

    assert written.endswith('| b |\n\n: Scores. {#tbl-scores}\n')
    assert GFM.name == 'gfm'


def test_the_number_helpers_are_shared_with_latex():
    for name in ('EM_DASH', 'MINUS', 'bare', 'dash_range', 'half_up', 'minus'):
        assert getattr(latex, name) is getattr(numbers, name), f'{name} is re-exported from latex unchanged'
    assert numbers.minus(numbers.half_up(-0.125, 2)) == '\N{MINUS SIGN}0.13'


# --- the blocks -------------------------------------------------------------------------------

README = """# A Project

Some prose, which mentions research-helpers: it is not a marker.

<!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->
| old |
<!-- research-helpers: end tab:scores -->

More prose.

<!-- research-helpers: tab:cost -->
<!-- research-helpers: end tab:cost -->
"""


def test_the_markers_name_the_label_and_say_the_block_is_generated():
    assert (
        begin_marker('tab:scores')
        == '<!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->'
    )
    assert end_marker('tab:scores') == '<!-- research-helpers: end tab:scores -->'


def test_blocks_are_read_by_label_with_the_text_between_their_markers():
    found = blocks(README)

    assert list(found) == ['tab:scores', 'tab:cost']
    assert found['tab:scores'].content == '| old |\n'
    assert (found['tab:scores'].opened, found['tab:scores'].closed) == (5, 7)
    assert found['tab:cost'].content == '', 'the parenthesis after the label is optional'


@pytest.mark.parametrize('fence', ['```', '~~~'])
def test_a_marker_in_fenced_code_is_an_example_not_a_block(fence):
    assert blocks(f'{fence}markdown\n{begin_marker("tab:example")}\n{fence}\n') == {}


def test_a_fence_closes_only_on_its_own_character_and_at_least_its_length():
    text = f'````\n```\n~~~~\n{begin_marker("tab:example")}\n````\n{begin_marker("tab:a")}\n{end_marker("tab:a")}\n'

    assert list(blocks(text)) == ['tab:a']


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        (f'{end_marker("tab:a")}\n', 'line 1 closes a block for tab:a that no line opens'),
        (f'{begin_marker("tab:a")}\n{end_marker("tab:b")}\n', 'line 2 closes a block for tab:b, but the block open'),
        (f'{begin_marker("tab:a")}\n{begin_marker("tab:b")}\n', 'line 2 opens a block for tab:b inside the block'),
        (f'{begin_marker("tab:a")}\n{end_marker("tab:a")}\n' * 2, 'line 3 opens a second block for tab:a'),
        (f'x\n{begin_marker("tab:a")}\n', 'line 2 opens a block for tab:a that no line closes'),
        ('<!-- research-helpers: tab:a, tab:b -->\n', 'line 1 holds a marker not understood'),
    ],
)
def test_markers_that_do_not_pair_are_refused_by_line(text, message):
    with pytest.raises(MalformedBlockError, match=message):
        blocks(text)


def test_embed_rewrites_only_the_text_between_markers():
    updated = embed(README, {'tab:scores': '| new |\n|---|\n', 'tab:unplaced': '| ignored |\n'})

    assert updated == README.replace('| old |\n', '\n| new |\n|---|\n\n')
    assert embed(updated, {'tab:scores': '| new |\n|---|\n'}) == updated, 'a second install changes nothing'
    assert embed(README, {}) == README


def test_embed_keeps_the_line_endings_outside_the_blocks():
    text = f'intro\r\n{begin_marker("tab:a")}\r\nold\r\n{end_marker("tab:a")}\r\noutro\r\n'

    updated = embed(text, {'tab:a': '| a |\n'})

    assert updated.startswith('intro\r\n')
    assert updated.endswith(f'{end_marker("tab:a")}\r\noutro\r\n')
    assert same(blocks(updated)['tab:a'].content, '| a |\n')


def test_same_ignores_the_blank_lines_and_line_endings_around_a_table():
    assert same('\n| a |\r\n\n', '| a |\n')
    assert not same('| a |\n', '| b |\n')


def test_visible_blanks_comments_and_fenced_code_but_keeps_every_line():
    text = 'a ![x](figures/x.png)\n<!-- ![y](figures/y.png)\n -->\n```\n![z](figures/z.png)\n```\nb\n'

    shown = visible(text)

    assert shown.count('\n') == text.count('\n')
    assert 'x.png' in shown
    assert 'y.png' not in shown
    assert 'z.png' not in shown
    assert shown.endswith('b\n')


@pytest.mark.parametrize(('name', 'expected'), [('README.md', True), ('doc.QMD', True), ('paper.tex', False)])
def test_a_manuscript_is_markdown_by_its_suffix(name, expected):
    assert is_markdown(Path(name)) is expected
