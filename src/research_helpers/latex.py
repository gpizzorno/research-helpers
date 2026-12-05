"""Assemble LaTeX tables from data, so a paper's numbers are generated rather than typed."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from importlib.resources import files
from typing import TYPE_CHECKING

from research_helpers import textmath
from research_helpers.arxiv import PACKAGE_REFERENCE
from research_helpers.project import current_project, resolve
from research_helpers.prose import COMMENT

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    'BOTTOM',
    'EM_DASH',
    'FULL',
    'LEFT',
    'MINUS',
    'POSITIONS',
    'RIGHT',
    'TBP',
    'TOP',
    'WRAP',
    'bare',
    'check_placement',
    'dash_range',
    'grouped_rows',
    'half_up',
    'header',
    'minus',
    'packages',
    'place',
    'rule',
    'spanning',
    'table',
]

EM_DASH = '—'  # for empty cells
MINUS = '\N{MINUS SIGN}'  # minus sign

# a hyphen used as a sign
SIGN_HYPHEN = re.compile(r'(?<!\d)-(?=[\d.])')

# default trim for a rule beneath a spanning heading, or between groups of rows
DEFAULT_TRIM = 'lr'

# environments taking a width argument before the column specification
SIZED_ENVIRONMENTS = ('tabulary', 'tabularx', 'tabular*')

DEFAULT_ENVIRONMENT = 'tabulary'
DEFAULT_STYLE = '\\sffamily\\footnotesize'
DEFAULT_HEADER_SIZE = 'scriptsize'
FULL_WIDTH = '\\textwidth'

# a float that must not move unless it spans both columns
NARROW_POSITION = 'H'
WIDE_POSITION = 't'

# chktex warning 24 fires on the indentation before \label, ignored by LaTeX at the start of a line
CHKTEX_SUPPRESSION = '% chktex 24'

# a header cell shorter than this collapses to its content width
SHORT_HEADER = 5

# the package needed by 'table' when it sets maths as text
TEXT_MATH_PACKAGE = 'rhtextmath.sty'

# a body row of one cell holding only one of these is a rule between rows, not a row
RULE_ROW = re.compile(r'\\(?:toprule|midrule|bottomrule|cmidrule|specialrule|addlinespace|morecmidrules|hline)\b')

BARE_ZERO = re.compile(r'(?<![\d.])0\.')

# the two classes of table in a single-column layout, set by 'place'
FULL, WRAP = 'full', 'wrap'

# the positions of a full-width table, as its float's placement specifier
TBP, TOP, BOTTOM = 'tbp', 't', 'b!'

# the side of the text for a wrapped table
# wrapfig's upper-case placements, which move the table on to a later paragraph where it does not fit, rather than
# break the page early
RIGHT, LEFT = 'R', 'L'

# the positions taken by each class
POSITIONS = {FULL: (TBP, TOP, BOTTOM), WRAP: (RIGHT, LEFT)}

# the first line of a float's tabular, and its environment
TABULAR_LINE = re.compile(r'\s*\\begin\{(tabular\*?|tabulary|tabularx)\}')

# a sized environment with its column specification, which nests braces up to two deep, like '@{\hspace{10pt}}'
SIZED_SPEC = re.compile(r'\\begin\{(tabulary|tabularx)\}\{[^{}]*\}\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}')

# the column types that wrap or stretch, and the plain type each becomes at natural width
NATURAL_COLUMN = {'L': 'l', 'J': 'l', 'X': 'l', 'C': 'c', 'R': 'r'}
WRAPPING_COLUMN = re.compile(r'[LCRJ]')


def table(  # noqa: PLR0913
    *,
    spec: str,
    header_rows: list[list[str]],
    body_rows: list[list[str]],
    caption: str,
    label: str,
    wide: bool = False,
    prologue: list[str] | None = None,
    environment: str = DEFAULT_ENVIRONMENT,
    width: str | None = None,
    column_width_in: float | None = None,
    setup: str | None = None,
    style: str = DEFAULT_STYLE,
    chktex: bool = True,
    text_math: bool | None = None,
) -> str:
    r"""Assemble one table as a LaTeX float.

    Arguments:
        spec: column specification, e.g. 'LRRCC' for tabulary or 'Xllrr' for tabularx.
        header_rows: one list of already-formatted cells per header line.
        body_rows: the data rows, cells already formatted as strings. A row of one cell holding only a rule,
            e.g. ['\\midrule'] or ['\\cmidrule(lr){1-3}'], is written as that rule between the rows around it.
        caption: caption text, as LaTeX.
        label: the '\\label' value, e.g. 'tab:scores'. Also the table's identity.
        wide: use 'table*', spanning both columns.
        prologue: raw lines inserted after the first header row, e.g. a '\\cmidrule'.
        environment: the tabular environment, e.g. 'tabulary', 'tabularx', or 'tabular'.
        width: explicit width for the environments that take one. Defaults to the project's column width for a
            narrow 'tabularx' or 'tabular*', and to '\\textwidth' otherwise.
        column_width_in: overrides the project's '\\columnwidth' for this call.
        setup: raw commands emitted inside the float, before the tabular begins.
        style: font commands applied inside the float.
        chktex: emit the chktex suppression comment after the label.
        text_math: set the inline maths of the cells and the caption as text in the table's own typeface
            (:mod:`research_helpers.textmath`), which needs the 'rhtextmath' package. Defaults to the
            project's 'latex.text-math'.

    Returns:
        The complete float, ending in a newline.

    Raises:
        ValueError: if the label is empty.
        UnsupportedMathError: if maths to be set as text uses anything unsupported by the converter.

    """
    if not label:
        msg = 'a table needs a label: it gives the name of the file written by the build and input by the paper'
        raise ValueError(msg)

    if resolve(current_project().latex, text_math=text_math).text_math:
        header_rows = [[textmath.convert(cell) for cell in row] for row in header_rows]
        body_rows = [[textmath.convert(cell) for cell in row] for row in body_rows]
        caption = textmath.convert(caption)

    float_environment = 'table*' if wide else 'table'
    position = WIDE_POSITION if wide else NARROW_POSITION

    if width is None:
        geometry = resolve(current_project().paper, column_width_in=column_width_in)
        narrow = not wide and environment != DEFAULT_ENVIRONMENT
        width = f'{geometry.column_width_in}in' if narrow else FULL_WIDTH
    sizing = f'{{{width}}}' if environment in SIZED_ENVIRONMENTS else ''

    lines = [
        f'\\begin{{{float_environment}}}[{position}]',
        ' \\centering',
        f' {style}',
        *([f' {setup}'] if setup else []),
        f' \\begin{{{environment}}}{sizing}{{{spec}}}',
        '  \\toprule',
    ]
    for index, row in enumerate(header_rows):
        lines.append('  ' + ' & '.join(row) + ' \\\\')
        if prologue and index == 0:
            lines += ['  ' + line for line in prologue]
    lines.append('  \\midrule')
    for row in body_rows:
        bare_rule = len(row) == 1 and RULE_ROW.match(row[0].strip()) is not None
        lines.append('  ' + ' & '.join(row) + ('' if bare_rule else ' \\\\'))
    lines += [
        '  \\bottomrule',
        f'  \\end{{{environment}}}',
        f'  \\caption{{{caption}}}',
        f'  \\label{{{label}}}' + (f'  {CHKTEX_SUPPRESSION}' if chktex else ''),
        f'\\end{{{float_environment}}}',
    ]
    return '\n'.join(lines) + '\n'


def header(text: str, expand: str | None = None, size: str = DEFAULT_HEADER_SIZE) -> str:
    """Format a header cell.

    Arguments:
        text: the heading.
        expand: padding placed either side of a heading shorter than 'SHORT_HEADER' characters, e.g. '~' or '~~~~'.
        size: the size command applied, without its backslash.

    Returns:
        The cell, as LaTeX.

    """
    padded = f'{expand}{text}{expand}' if expand and len(text) < SHORT_HEADER else text
    return f'\\{size}\\textbf{{{padded}}}'


def half_up(value: float, places: int = 2) -> str:
    """Round half away from zero, the rounding expected by a reader, unlike 'format'.

    Arguments:
        value: the number to round.
        places: decimal places to keep.

    Returns:
        The rounded number, as a string with exactly 'places' decimals.

    """
    quantum = Decimal(1).scaleb(-places)
    return str(Decimal(repr(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def bare(text: str) -> str:
    """Drop the leading zero from every number in 'text'.

    Arguments:
        text: formatted text, e.g. '0.82'.

    Returns:
        The text with leading zeroes removed, e.g. '.82'.

    """
    return BARE_ZERO.sub('.', text)


def dash_range(text: str, dash: str = '--') -> str:
    """Typeset a range with an en-dash.

    Arguments:
        text: a range written with a hyphen, e.g. '1337-1362'.
        dash: the replacement for the hyphen, e.g. '--' (an en-dash in LaTeX).

    Returns:
        The range, typeset.

    """
    return text.replace('-', dash)


def minus(text: str) -> str:
    """Set hyphens in a formatted number as real minus signs.

    Arguments:
        text: formatted text, e.g. '-0.82' or '1.2e-5'.

    Returns:
        The text with each hyphen that is a sign replaced by 'MINUS'.

    """
    return SIGN_HYPHEN.sub(MINUS, text)


def rule(columns: int, trim: str = DEFAULT_TRIM) -> list[str]:
    """Return a thin rule across a table as a body row.

    Arguments:
        columns: number of columns in the table.
        trim: ends of the rule to trim.

    Returns:
        A one-cell row holding the rule, written by 'table' without a row terminator.

    """
    return [f'\\cmidrule({trim}){{1-{columns}}}']


def grouped_rows(label: str, rows: list[list[str]]) -> list[list[str]]:
    r"""Put a label in the first column of a block of rows, spanning the block and centred on it.

    The span is a '\\multirow', so the manuscript needs the 'multirow' package.

    Arguments:
        label: the block's label, as LaTeX.
        rows: the block's rows, without their first column.

    Returns:
        The rows, each with its first column: the label in the first row, empty in the rest.

    Raises:
        ValueError: if 'rows' is empty.

    """
    if not rows:
        msg = f'the block labelled {label!r} has no rows'
        raise ValueError(msg)
    first, *rest = rows
    span = f'\\multirow{{{len(rows)}}}{{*}}{{{label}}}' if rest else label
    return [[span, *first], *[['', *row] for row in rest]]


def spanning(
    groups: Iterable[tuple[str, int]],
    *,
    align: str = 'c',
    trim: str = DEFAULT_TRIM,
) -> tuple[list[str], list[str]]:
    """Return a header row with headings that span groups of columns.

    Arguments:
        groups: each heading, already formatted (e.g. by 'header'), with the number of columns it spans,
            from left to right across the table.
        align: the alignment of a heading over its columns.
        trim: the ends of each rule to trim.

    Returns:
        The row, for the first of 'table''s 'header_rows', and the rules, for its 'prologue',
        written by 'table' after the first header row.

    Raises:
        ValueError: if a group spans fewer than one column.

    """
    row: list[str] = []
    rules: list[str] = []
    column = 1
    for heading, width in groups:
        if width < 1:
            msg = f'the heading {heading!r} spans {width} columns, but a group spans at least one'
            raise ValueError(msg)
        if heading:
            row.append(f'\\multicolumn{{{width}}}{{{align}}}{{{heading}}}')
            rules.append(f'\\cmidrule({trim}){{{column}-{column + width - 1}}}')
        else:
            row += [''] * width
        column += width
    return row, ([''.join(rules)] if rules else [])


def place(float_text: str, placement: tuple[str, str]) -> str:
    r"""Re-set a table float for its class and position in a single-column layout.

    'table' writes a float for a two-column document: 'table*' across both columns, or 'table' at '[H]' in one.
    In a single-column document each table takes one of two classes instead.

    - FULL: a 'table' at the position (TBP, TOP, or BOTTOM), '\\textwidth' wide unless already set to a width. A
      'tabular' is stretched to the width as a 'tabular*', with the space going between the columns. A 'tabulary'
      with no column that wraps ('L', 'C', 'R', or 'J') is set at its natural width first, since it would
      otherwise stretch with a "No suitable columns!" warning. A 'tabularx', a 'tabular*', or a 'tabulary' with
      a wrapping column is already set to a width, and is kept.
    - WRAP: a 'wraptable' at its natural width on the position's side (RIGHT or LEFT), with the text flowing round
      it. The manuscript needs the 'wrapfig' package.

    Arguments:
        float_text: a 'table' or 'table*' float written by 'table'.
        placement: a class and one of its positions (POSITIONS), e.g. (FULL, TBP) or (WRAP, RIGHT).

    Returns:
        The same table and caption, re-set.

    Raises:
        ValueError: if the placement is unknown, if the text is not a table float, or if a 'tabular' to be
            stretched holds another.

    """
    kind, position = check_placement(placement)
    opening, *body, closing = float_text.rstrip('\n').split('\n')
    if not (opening.startswith('\\begin{table') and closing.startswith('\\end{table')):
        msg = f'not a table float: {opening!r}'
        raise ValueError(msg)
    body = [line for line in body if line.strip() != '\\centering']
    found = next(((index, match) for index, line in enumerate(body) if (match := TABULAR_LINE.match(line))), None)
    if found is None:
        msg = f'no tabular in the float {opening!r}'
        raise ValueError(msg)
    start, environment = found[0], found[1][1]
    # a wrap is first set in an \hbox, where the newline after a command such as '\setlength{\tabcolsep}{3pt}' is
    # a space: 2.7 pt beside the table, and an overfull line at full width
    text = '\n'.join([*(line + '%' for line in body[:start]), *body[start:]])
    if kind == WRAP:
        return f'\\begin{{wraptable}}{{{position}}}{{0pt}}\n{_natural_width(text)}\n\\end{{wraptable}}\n'

    sized = SIZED_SPEC.search(text)
    if environment == 'tabulary' and sized and not WRAPPING_COLUMN.search(_outside_braces(sized[2])):
        text, environment = _natural_width(text), 'tabular'
    if environment == 'tabular':
        if text.count('\\begin{tabular}{') > 1:
            msg = (
                'the table holds two tabulars, and the one to stretch cannot be told apart. Write the outer one as a '
                'tabularx or tabular*, which is kept at its own width'
            )
            raise ValueError(msg)
        text = text.replace('\\begin{tabular}{', '\\begin{tabular*}{\\textwidth}{@{\\extracolsep{\\fill}}')
        text = text.replace('\\end{tabular}', '\\end{tabular*}')
    return f'\\begin{{table}}[{position}]\n{text}\n\\end{{table}}\n'


def check_placement(placement: tuple[str, str]) -> tuple[str, str]:
    """Return a placement after checking that it is a class and one of the class's positions.

    Raises:
        ValueError: if it is not.

    """
    try:
        kind, position = placement
    except (TypeError, ValueError):
        kind = position = ''
    if position not in POSITIONS.get(kind, ()):
        choices = ', '.join(f'({name!r}, {where!r})' for name, positions in POSITIONS.items() for where in positions)
        msg = f'unknown placement {placement!r}. A placement is a class and one of its positions: {choices}'
        raise ValueError(msg)
    return kind, position


def _natural_width(text: str) -> str:
    """Set a 'tabulary' or 'tabularx' at its natural width, as a 'tabular' with its wrapping columns made plain.

    A 'tabulary' with only plain columns does not shrink to its content: it spreads to the width it is given.
    """

    def plain(match: re.Match[str]) -> str:
        spec, depth = [], 0
        for char in match[2]:
            depth += (char == '{') - (char == '}')
            spec.append(NATURAL_COLUMN.get(char, char) if depth == 0 else char)
        return '\\begin{tabular}{' + ''.join(spec) + '}'

    text = SIZED_SPEC.sub(plain, text)
    return re.sub(r'\\end\{(tabulary|tabularx)\}', r'\\end{tabular}', text)


def _outside_braces(spec: str) -> str:
    """Return a column specification without its brace groups, at any depth: the column types alone."""
    while (stripped := re.sub(r'\{[^{}]*\}', '', spec)) != spec:
        spec = stripped
    return spec


def packages(document: str | None = None) -> dict[str, str]:
    r"""Return the LaTeX packages shipped with research-helpers, for copying beside a manuscript.

    'research-helpers sty' installs those needed by a document, replacing a copy that differs from the shipped one,
    and with '--check' reports such a copy instead.

    Arguments:
        document: a document, with its manuscript selecting the packages: those it loads with '\\usepackage' outside a
            comment, and 'rhtextmath.sty' as well when 'latex.text-math' is set. Every package when None.

    Returns:
        Each package's file name, e.g. 'rhtextmath.sty', mapped to its source.

    Raises:
        KeyError: if no document of that name is configured.

    """
    folder = files('research_helpers') / 'tex'
    shipped = sorted((entry for entry in folder.iterdir() if entry.name.endswith('.sty')), key=lambda entry: entry.name)
    sources = {entry.name: entry.read_text(encoding='utf-8') for entry in shipped}
    if document is None:
        return sources
    project = current_project()
    main = project.document(document).main
    text = COMMENT.sub('', main.read_text(encoding='utf-8')) if main.is_file() else ''
    wanted = {f'{name.strip()}.sty' for names in PACKAGE_REFERENCE.findall(text) for name in names.split(',')}
    if project.latex.text_math:
        wanted.add(TEXT_MATH_PACKAGE)
    return {name: source for name, source in sources.items() if name in wanted}
