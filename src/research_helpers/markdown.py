"""Assemble Markdown tables from data, and keep each in its place inside a Markdown document such as a README.

A Markdown file cannot include another, so a generated table lives inside the document, between two markers on lines
of their own:

    <!-- research-helpers: tab:scores (generated: edit its emitter, not this table) -->
    | Model | F1 |
    |---|---:|
    | Ours | .82 |
    <!-- research-helpers: end tab:scores -->

Installing rewrites the text between a table's markers. The check compares that text with the
table's emitter (research_helpers.build.MARKDOWN_TABLES). The parenthesis after the label is optional.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

__all__ = [
    'GFM',
    'SUFFIXES',
    'Block',
    'Flavour',
    'MalformedBlockError',
    'begin_marker',
    'blocks',
    'embed',
    'end_marker',
    'is_markdown',
    'table',
    'visible',
]

# suffixes of a Markdown manuscript
SUFFIXES = ('.md', '.markdown', '.qmd', '.rmd')

# column alignment in LaTeX and Markdown
ALIGNMENT = {'l': '---', 'L': '---', 'J': '---', 'X': '---', 'c': ':---:', 'C': ':---:', 'r': '---:', 'R': '---:'}

MARKER = 'research-helpers:'
NOTE = '(generated: edit its emitter, not this table)'
END = re.compile(r'<!--\s*research-helpers:\s*end\s+([^\s()]+)\s*-->')
BEGIN = re.compile(r'<!--\s*research-helpers:\s*([^\s()]+)(?:\s+\([^)]*\))?\s*-->')

# opening or closing line of a fenced code block
FENCE = re.compile(r' {0,3}(`{3,}|~{3,})')
COMMENT = re.compile(r'<!--.*?-->', re.DOTALL)

# a pipe not already escaped
PIPE = re.compile(r'(?<!\\)\|')


@dataclass(frozen=True)
class Flavour:
    """A dialect of Markdown.

    Every dialect writes the table itself as a pipe table, with one header row and an alignment row; the dialects
    differ in the caption. GitHub's has no caption, so it is written as a paragraph above the table. A dialect with a
    caption syntax of its own, such as Quarto's, is a subclass overriding 'caption', and may use the label.
    """

    name: str

    def caption(self, text: str, label: str | None) -> tuple[list[str], list[str]]:  # noqa: ARG002
        """Return the lines written above the table and the lines written below it, for a caption.

        Arguments:
            text: the caption, as Markdown.
            label: the table's label, e.g. 'tab:scores', unused by a dialect without cross-references.

        """
        return [text, ''], []


GFM = Flavour('gfm')


def table(  # noqa: PLR0913
    *,
    spec: str,
    header: Sequence[str],
    body_rows: Sequence[Sequence[str]],
    caption: str | None = None,
    label: str | None = None,
    flavour: Flavour = GFM,
) -> str:
    """Assemble a table as Markdown.

    Arguments:
        spec: the columns' alignments, one letter a column, read like a LaTeX column specification: 'l', 'L', 'J', or
            'X' left, 'c' or 'C' centred, 'r' or 'R' right. The specification of a table's LaTeX version can be
            given unchanged if it holds only those letters.
        header: the header row's cells, already formatted. Markdown has one header row.
        body_rows: the data rows, cells already formatted as Markdown. A pipe in a cell is escaped.
        caption: written where the flavour puts it; above the table, as a paragraph, in GitHub's.
        label: the table's label, e.g. 'tab:scores', for a flavour with cross-references.
        flavour: the dialect of Markdown written (GFM by default).

    Returns:
        The table, ending in a newline.

    Raises:
        ValueError: if the specification holds another character, if a row has more or fewer cells than the
            specification has columns, or if a cell holds a line break.

    """
    unknown = sorted(set(spec) - set(ALIGNMENT))
    if not spec or unknown:
        msg = (
            f"a Markdown table's spec takes one of {''.join(ALIGNMENT)} a column, not {spec!r}: give each column "
            'its letter, without rules, widths, or other column types'
        )
        raise ValueError(msg)
    for number, row in enumerate([header, *body_rows]):
        _check_row(row, number, len(spec))
    lines = [_row(header), '|' + '|'.join(ALIGNMENT[letter] for letter in spec) + '|', *map(_row, body_rows)]
    before, after = flavour.caption(caption, label) if caption else ([], [])
    return '\n'.join([*before, *lines, *after]) + '\n'


def _check_row(row: Sequence[str], number: int, columns: int) -> None:
    """Refuse a row of the wrong length, a rule between rows, or a cell holding a line break."""
    where = 'the header' if number == 0 else f'body row {number}'
    if len(row) != columns:
        rule = len(row) == 1 and row[0].lstrip().startswith('\\')
        msg = (
            f'{where} is a LaTeX rule, which Markdown cannot draw between rows: drop it, or open the group with a '
            'row of its own'
            if rule
            else f'{where} has {len(row)} cells, but the spec gives {columns} columns: give every row a cell a column'
        )
        raise ValueError(msg)
    if any('\n' in cell for cell in row):
        msg = f"{where} has a cell holding a line break, which ends a Markdown table's row: write '<br>' for one"
        raise ValueError(msg)


def _row(cells: Sequence[str]) -> str:
    """Return a row of a pipe table, each pipe inside a cell escaped."""
    return '| ' + ' | '.join(PIPE.sub(r'\\|', cell) for cell in cells) + ' |'


def begin_marker(label: str) -> str:
    """Return the line opening a generated block, e.g. for 'tab:scores'."""
    return f'<!-- {MARKER} {label} {NOTE} -->'


def end_marker(label: str) -> str:
    """Return the line closing a generated block."""
    return f'<!-- {MARKER} end {label} -->'


def is_markdown(path: Path) -> bool:
    """Report whether a manuscript is Markdown, by its suffix (SUFFIXES), rather than LaTeX."""
    return path.suffix.lower() in SUFFIXES


class MalformedBlockError(ValueError):
    """A document's markers do not pair into blocks, so nothing is read from them or written between them."""


class Block(NamedTuple):
    """A generated block in a document."""

    label: str
    opened: int  # line of the opening marker, counted from 1
    closed: int  # line of the closing marker
    content: str


def blocks(text: str) -> dict[str, Block]:
    """Return a document's generated blocks by label, in the order of the document.

    Markers inside a fenced code block are examples, not blocks, and are passed over.

    Raises:
        MalformedBlockError: if a marker is not understood, if a block opens inside another, if a block is closed
            under another label or never closed, if a closing marker has no opening one, or if a label has two blocks.

    """
    lines = text.splitlines(keepends=True)
    found: dict[str, Block] = {}
    opened: tuple[str, int] | None = None
    fence: str | None = None
    for number, line in enumerate(lines, start=1):
        fence, fenced = _fenced(line, fence)
        stripped = line.strip()
        if fenced or not stripped.startswith('<!--') or MARKER not in stripped:
            continue
        if (match := END.fullmatch(stripped)) is not None:
            label = match.group(1)
            if opened is None:
                msg = f'line {number} closes a block for {label} that no line opens: add {begin_marker(label)} above it'
                raise MalformedBlockError(msg)
            if label != opened[0]:
                msg = (
                    f'line {number} closes a block for {label}, but the block open is for {opened[0]} (line '
                    f'{opened[1]}): close {opened[0]} first, with {end_marker(opened[0])}'
                )
                raise MalformedBlockError(msg)
            found[label] = Block(label, opened[1], number, ''.join(lines[opened[1] : number - 1]))
            opened = None
        elif (match := BEGIN.fullmatch(stripped)) is not None:
            opened = _opening(match.group(1), number, opened, found)
        else:
            msg = f'line {number} holds a marker not understood: write {begin_marker("tab:...")} or {end_marker("tab:...")}'
            raise MalformedBlockError(msg)
    if opened is not None:
        msg = (
            f'line {opened[1]} opens a block for {opened[0]} that no line closes: add {end_marker(opened[0])} below it'
        )
        raise MalformedBlockError(msg)
    return found


def _fenced(line: str, fence: str | None) -> tuple[str | None, bool]:
    """Return the fence open after a line, and whether the line is inside a fenced code block or is one of its fences."""
    match = FENCE.match(line)
    if match is None:
        return fence, fence is not None
    if fence is None:
        return match.group(1), True
    closing = match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not line[match.end() :].strip()
    return (None if closing else fence), True


def _opening(label: str, number: int, opened: tuple[str, int] | None, found: Mapping[str, Block]) -> tuple[str, int]:
    """Return the block opened on a line, refusing one inside another or a label's second block."""
    if opened is not None:
        msg = (
            f'line {number} opens a block for {label} inside the block for {opened[0]} opened on line {opened[1]}: '
            f'close {opened[0]} first, with {end_marker(opened[0])}'
        )
        raise MalformedBlockError(msg)
    if label in found:
        msg = f'line {number} opens a second block for {label} (the first on line {found[label].opened}): keep one'
        raise MalformedBlockError(msg)
    return label, number


def embed(text: str, contents: Mapping[str, str]) -> str:
    """Return a document with the text between each block's markers replaced by the content given for its label.

    A block with no content given, and everything outside the blocks, is left as it was. The content is written
    with a blank line on either side.

    Raises:
        MalformedBlockError: as 'blocks' does.

    """
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    copied = 0
    for block in blocks(text).values():
        if block.label not in contents:
            continue
        out += lines[copied : block.opened]
        out.append(filled(contents[block.label]))
        copied = block.closed - 1
    return ''.join(out + lines[copied:])


def filled(content: str) -> str:
    """Return a block's text for some content: the content, with a blank line on either side."""
    return '\n' + content.strip('\n') + '\n\n'


def same(block: str, content: str) -> bool:
    """Report whether a block's text holds the content, its blank lines and line endings aside."""
    return block.replace('\r\n', '\n').strip('\n') == content.replace('\r\n', '\n').strip('\n')


def visible(text: str) -> str:
    """Return a Markdown document's text with its comments and fenced code blanked, as a reader sees its prose.

    Each line is kept, so that a position still points to the same line.
    """
    text = COMMENT.sub(lambda match: re.sub(r'[^\n]', ' ', match.group(0)), text)
    out = []
    fence: str | None = None
    for line in text.splitlines(keepends=True):
        fence, fenced = _fenced(line, fence)
        out.append(line[len(line.rstrip('\r\n')) :] if fenced else line)
    return ''.join(out)
