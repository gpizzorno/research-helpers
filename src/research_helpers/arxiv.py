"""Assemble an arXiv submission."""

from __future__ import annotations

import re
import shutil
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING

from research_helpers.archive import archive_directory
from research_helpers.project import PAPER_DOCUMENT, ArxivSettings, current_project, resolve
from research_helpers.prose import COMMENT

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from research_helpers.project import PaperSettings

__all__ = [
    'ABSTRACT_LIMIT',
    'ALLOWED',
    'Form',
    'UnsupportedTeXError',
    'bbl_format',
    'build',
    'check',
    'form',
    'manifest',
    'pack',
    'preview',
    'report',
    'unused',
    'warnings',
]

# arXiv's permitted filename characters
ALLOWED = re.compile(r'^[A-Za-z0-9_+,=.-]+$')

# the version comment written by biblatex into a .bbl
BBL_VERSION = re.compile(r'\$ biblatex bbl format version ([\d.]+) \$')

# engines with no font expansion, where microtype's expansion=true is a hard error
NO_FONT_EXPANSION = ('xelatex', 'xetex')

# the files of an upload searched for markers: those read by TeX as text, with '%' starting a comment
TEXT_SUFFIXES = ('.tex', '.bbl', '.sty', '.cls', '.clo', '.cfg', '.def', '.bst')

# the number of line numbers listed in one problem, the rest replaced by their total
LISTED_LINES = 10

# an '\includegraphics' option list, which may hold one level of braces
GRAPHICS_OPTIONS = r'(?:\[(?:[^\]{}]|\{[^{}]*\})*\]\s*)*'

# a package loaded by the manuscript
# uploaded if it sits beside the manuscript
PACKAGE_REFERENCE = re.compile(r'\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\]\s*)?\{([^}]*)\}')

DEFAULT_PATTERNS = ('*.tex', '*.png', '*.pdf')
DEFAULT_PASSES = 3

# an '\includegraphics' with its options, which may hold one level of braces and span lines
GRAPHICS_WITH_OPTIONS = re.compile(r'\\includegraphics\*?\s*\[((?:[^\]{}]|\{[^{}]*\})*)\]')

# the PDF properties taken by hyperref from '\hypersetup', missing from arXiv's PDF unless set there
PDF_PROPERTIES = ('pdftitle', 'pdfauthor')


def manifest(
    *,
    patterns: Iterable[str] = DEFAULT_PATTERNS,
    extra: Mapping[str, Path] | None = None,
    document: str = PAPER_DOCUMENT,
) -> dict[str, Path]:
    r"""Return the upload set, keyed by each file's path inside the submission.

    Names are taken relative to the directory holding the manuscript, so a table installed at
    'tex/tables/scores.tex' and read as '\\input{tables/scores}' is uploaded as
    'tables/scores.tex' and resolves the same way on arXiv. Only the tables and figures read
    by the manuscript are uploaded ('\\input' and '\\includegraphics' outside a comment).
    A name with no file behind it is listed verbatim, so that 'check' reports it missing.
    A package loaded by the manuscript from its own directory, such as the 'rhtextmath.sty'
    copied there by 'research-helpers sty', is uploaded beside the manuscript.

    Arguments:
        patterns: the glob patterns admitting a file from the tables and figures directories.
        extra: anything else needed by the build, e.g. a class file or a logo, keyed by its path
            inside the submission.
        document: 'paper', or a name under '[tool.research-helpers.documents]'.

    Returns:
        Submission path to source file, in a stable order.

    Raises:
        KeyError: if no document of that name is configured.

    """
    settings = current_project().document(document)
    patterns = tuple(patterns)
    text = _uncommented(settings.main)

    files = {settings.main.name: settings.main, settings.bbl.name: settings.bbl}
    for directory in _float_directories(settings):
        written_as = _written_as(directory, settings.main.parent)
        for name in sorted(_references(text, written_as)):
            for path in _resolve(directory / name, patterns) or [directory / name]:
                files[(written_as / path.relative_to(directory)).as_posix()] = path
    for names in PACKAGE_REFERENCE.findall(text):
        for name in filter(None, (part.strip() for part in names.split(','))):
            package = settings.main.parent / f'{name}.sty'
            if package.is_file():
                files[package.name] = package
    files.update({name: Path(path) for name, path in (extra or {}).items()})
    return files


def unused(
    files: Mapping[str, Path],
    *,
    patterns: Iterable[str] = DEFAULT_PATTERNS,
    document: str = PAPER_DOCUMENT,
) -> list[str]:
    """Return tables and figures omitted from the upload.

    Includes any file not read by the manuscript, or read in a way
    unrecognized by the manifest, such as through a macro.

    Arguments:
        files: the upload set, from 'manifest'.
        patterns: the glob patterns given to 'manifest'.
        document: the target document.

    Returns:
        Each omitted file.

    """
    settings = current_project().document(document)
    patterns = tuple(patterns)
    uploaded = {path.resolve() for path in files.values()}
    left = {}
    for directory in _float_directories(settings):
        written_as = _written_as(directory, settings.main.parent)
        for path in sorted(directory.rglob('*')) if directory.is_dir() else []:
            if path.is_file() and _admitted(path, patterns) and path.resolve() not in uploaded:
                left[(written_as / path.relative_to(directory)).as_posix()] = None
    return list(left)


def _float_directories(settings: PaperSettings) -> list[Path]:
    """Return a list of unique tables and figures directories."""
    return list(dict.fromkeys((settings.tables_dir, settings.figures_dir)))


def _written_as(directory: Path, base: Path) -> Path:
    """Return a directory as used in the manuscript."""
    return directory.relative_to(base) if directory.is_relative_to(base) else Path(directory.name)


def _references(text: str, directory: Path) -> set[str]:
    r"""Return the names read by the text from 'directory', by '\input' or '\includegraphics'."""
    name = r'\{\s*' + re.escape(directory.as_posix()) + r'/([^}]+?)\s*\}'
    inputs = re.findall(r'\\input\s*' + name, text)
    graphics = re.findall(r'\\includegraphics\*?\s*' + GRAPHICS_OPTIONS + name, text)
    return set(inputs) | set(graphics)


def _resolve(target: Path, patterns: tuple[str, ...]) -> list[Path]:
    """Resolve a file's name, including any admissible extensions according to the patterns."""
    if not target.parent.is_dir():
        return []
    return [
        path
        for path in sorted(target.parent.iterdir())
        if target.name in (path.name, path.stem) and path.is_file() and _admitted(path, patterns)
    ]


def _admitted(path: Path, patterns: tuple[str, ...]) -> bool:
    """Report whether a file matches any of the patterns."""
    return any(fnmatch(path.name, pattern) for pattern in patterns)


def _uncommented(path: Path) -> str:
    """Return a TeX file's text without its comments, or nothing if there is no such file."""
    return COMMENT.sub('', path.read_text(encoding='utf-8')) if path.is_file() else ''


def bbl_format(path: Path) -> str | None:
    """Return the format version declared in a biblatex .bbl."""
    if not path.exists():
        return None
    found = BBL_VERSION.search(path.read_text(encoding='utf-8'))
    return found.group(1) if found else None


def check(  # noqa: PLR0913 -- a keyword for each setting it can override, and the document
    files: Mapping[str, Path],
    *,
    engine: str | None = None,
    texlive: int | None = None,
    expected_bbl_format: str | None = None,
    markers: Iterable[str] | None = None,
    document: str = PAPER_DOCUMENT,
) -> list[str]:
    """Return every problem that would make arXiv reject the submission or build it wrongly.

    Arguments:
        files: the upload set, from 'manifest'.
        engine: the LaTeX engine selected on arXiv. Defaults to the project's setting.
        texlive: the TeX Live year selected on arXiv, used in messages.
        expected_bbl_format: the biblatex .bbl format read by that year's TeX Live. Defaults to the project's setting.
        markers: text that must not reach the submission, checked outside comments in every
            TeX file. Defaults to the project's setting (none).
        document: the target document: 'paper', or a name under '[tool.research-helpers.documents]'.

    Returns:
        One line per problem, empty when there is nothing wrong.

    Raises:
        KeyError: if no document of that name is configured.

    """
    paper = current_project().document(document)
    if not paper.manuscript:
        return [f'the {document} is configured without a manuscript: nothing to submit']
    settings: ArxivSettings = resolve(
        current_project().arxiv,
        engine=engine,
        texlive=texlive,
        bbl_format=expected_bbl_format,
        markers=None if markers is None else tuple(markers),
    )
    return [
        *_unfit_names(files),
        *_bbl_problems(paper.main, paper.bbl, settings),
        *_engine_problems(paper.main, settings),
        *_markers_left(files, settings.markers),
        *_alt_without_width(files),
    ]


def warnings(files: Mapping[str, Path]) -> list[str]:
    r"""Return issues that are worth fixing before an upload but do not stop the submission.

    The check finds a 'pdftitle' or 'pdfauthor' missing from the uploaded TeX.

    Arguments:
        files: the upload set, from 'manifest'.

    Returns:
        One line per warning, empty when there is none.

    """
    text = '\n'.join(_uncommented(path) for name, path in files.items() if name.endswith('.tex'))
    missing = [key for key in PDF_PROPERTIES if not re.search(rf'\b{key}\s*=', text)]
    if not missing:
        return []
    pronoun = 'them' if len(missing) > 1 else 'it'
    return [
        (
            f'no {" or ".join(missing)} in the uploaded TeX: set {pronoun} with \\hypersetup, or the PDF built by '
            f'arXiv will lack {pronoun}'
        ),
    ]


def _alt_without_width(files: Mapping[str, Path]) -> list[str]:
    r"""Report an '\includegraphics' with 'alt=' but no 'width=' in its options, with its lines.

    Under xkeyval, loaded by libertinus, an 'alt' value holding a comma drops the graphic silently, and a 'width'
    key beside the 'alt' key prevents the drop.
    """
    problems = []
    for name, path in files.items():
        if not name.endswith('.tex') or not path.is_file():
            continue
        text = _uncommented(path)
        found = []
        for match in GRAPHICS_WITH_OPTIONS.finditer(text):
            options = re.sub(r'\{[^{}]*\}', '', match[1])  # a braced value, such as alt text, holds no key
            keys = {key.strip() for key, _, _ in (option.partition('=') for option in options.split(','))}
            if 'alt' in keys and 'width' not in keys:
                found.append(text.count('\n', 0, match.start()) + 1)
        if found:
            problems.append(
                f'alt= without width= in {name}: {_line_numbers(found)}. Add width=, or the figure may be dropped',
            )
    return problems


def _unfit_names(files: Mapping[str, Path]) -> list[str]:
    """Report missing files, or files with names refused by arXiv."""
    problems = [f'missing: {name}' for name, path in files.items() if not path.exists()]
    for name in files:
        parts = name.split('/')
        if not all(ALLOWED.match(part) for part in parts):
            problems.append(
                f"filename outside arXiv's permitted characters: {name}. Rename it within [A-Za-z0-9_+,=.-]",
            )
        if any(part.startswith('.') for part in parts):
            problems.append(f'hidden file, refused by arXiv: {name}. Rename it without the leading dot')
    return problems


def _bbl_problems(main: Path, bbl: Path, settings: ArxivSettings) -> list[str]:
    """Report a .bbl that is missing, in a format not read by the selected TeX Live year, or older than the manuscript."""
    problems = []
    version = bbl_format(bbl)
    if not bbl.exists():
        problems.append(f'no .bbl found at {bbl}. Run the bibliography build first')
    elif version is None:
        problems.append(
            f'{bbl.name} has no biblatex format line, so biber did not write it. Build the bibliography with '
            'biblatex and biber',
        )
    elif version != settings.bbl_format:
        problems.append(
            f'{bbl.name} is format {version}, TeX Live {settings.texlive} expects {settings.bbl_format}. Rebuild it '
            f'with the biblatex and biber of TeX Live {settings.texlive}, or select on arXiv a TeX Live year with a '
            f'biblatex reading format {version}',
        )

    # a .bbl older than the manuscript means citations may have changed since Biber last ran
    if main.exists() and bbl.exists() and main.stat().st_mtime > bbl.stat().st_mtime:
        problems.append(f'{bbl.name} is older than {main.name}. Rebuild so Biber picks up citation changes')
    return problems


def _engine_problems(main: Path, settings: ArxivSettings) -> list[str]:
    """Report manuscript requirements unsupported by the selected engine."""
    # xetex has no font expansion, and microtype raises a hard error on expansion=true rather than ignoring the option
    no_expansion = settings.engine.lower() in NO_FONT_EXPANSION and main.exists()
    if no_expansion and 'expansion=true' in _uncommented(main):
        return [f'{main.name} sets microtype expansion=true, a hard error under {settings.engine}. Use expansion=false']
    return []


def _markers_left(files: Mapping[str, Path], markers: tuple[str, ...]) -> list[str]:
    """Report markers left in the upload's TeX files, with their corresponding lines."""
    problems = []
    for name, path in files.items():
        if not markers or path.suffix not in TEXT_SUFFIXES or not path.is_file():
            continue
        lines = [COMMENT.sub('', line) for line in path.read_text(encoding='utf-8', errors='replace').splitlines()]
        for marker in markers:
            found = [number for number, line in enumerate(lines, start=1) if marker in line]
            if found:
                problems.append(f'marker {marker} left in {name}: {_line_numbers(found)}. Remove it before uploading')
    return problems


def _line_numbers(numbers: list[int]) -> str:
    """Return line numbers as text, the first ten listed and the rest given as a total."""
    shown = ', '.join(str(number) for number in numbers[:LISTED_LINES])
    if len(numbers) > LISTED_LINES:
        shown += f', ... ({len(numbers)} in all)'
    return ('line ' if len(numbers) == 1 else 'lines ') + shown


def build(files: Mapping[str, Path], destination: Path | str) -> list[str]:
    """Copy the upload set into a freshly emptied directory.

    Arguments:
        files: the upload set, from 'manifest'.
        destination: the submission directory, emptied first so nothing stale is uploaded.

    Returns:
        The submission paths written.

    """
    target = Path(destination)
    if target.exists():
        shutil.rmtree(target)

    written = []
    for name, source in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, path)
        written.append(name)
    return written


def pack(source: Path | str, archive: Path | str | None = None) -> Path:
    """Pack a built submission as a tarball accepted by arXiv.

    The archive is byte-reproducible, so re-packing an unchanged submission gives an identical
    file, and a changed checksum shows changed content.

    Arguments:
        source: the built submission directory.
        archive: the path of the tarball written. Defaults to the directory's path with '.tar.gz' in place of any suffix,
            e.g. 'arxiv.v2' gives 'arxiv.tar.gz'.

    Returns:
        The archive written.

    """
    directory = Path(source)
    return archive_directory(Path(archive) if archive else directory.with_suffix('.tar.gz'), directory)


def preview(
    source: Path | str,
    destination: Path | str,
    *,
    engine: str | None = None,
    passes: int = DEFAULT_PASSES,
    document: str = PAPER_DOCUMENT,
) -> Path:
    """Compile a built submission with the engine used by arXiv.

    Arguments:
        source: the built submission directory.
        destination: the folder compiled in, emptied first.
        engine: the LaTeX engine. Defaults to the project's setting.
        passes: the number of times to run it, for cross-references to settle.
        document: the target document.

    Returns:
        The PDF produced.

    Raises:
        RuntimeError: if the engine produced no PDF.

    """
    import subprocess  # noqa: PLC0415 -- only needed for the optional preview

    settings = resolve(current_project().arxiv, engine=engine)
    built, target = Path(source), Path(destination)
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(built, target)

    main = current_project().document(document).main.name
    for _ in range(passes):
        subprocess.run(
            [settings.engine, '-interaction=nonstopmode', main],
            cwd=target,
            capture_output=True,
            check=False,
        )

    pdf = target / Path(main).with_suffix('.pdf')
    if not pdf.exists():
        log = target / Path(main).with_suffix('.log')
        msg = f'{settings.engine} produced no PDF, see {log}'
        raise RuntimeError(msg)
    return pdf


def report(
    files: Mapping[str, Path],
    problems: list[str],
    *,
    document: str = PAPER_DOCUMENT,
    unused_files: Iterable[str] = (),
    warnings: Iterable[str] = (),
) -> str:
    """Return the manifest and anything wrong with it.

    Arguments:
        files: the upload set, from 'manifest'.
        problems: the result of 'check'.
        document: the target document.
        unused_files: the result of 'unused'.
        warnings: the result of 'warnings', listed without stopping the upload.

    Returns:
        The report, ready to print.

    """
    settings = current_project().arxiv
    if not files:
        return 'nothing to upload: the manifest is empty\n'

    width = max(len(name) for name in files)
    lines, total = [], 0
    for name, path in files.items():
        size = path.stat().st_size if path.exists() else 0
        total += size
        lines.append(f'  {name:<{width}}  {size / 1024:>8.1f} KB' + ('' if path.exists() else '   MISSING'))
    lines.append(f'\n  {len(files)} files, {total / 1024 / 1024:.2f} MB')

    paper = current_project().document(document)
    version = bbl_format(paper.bbl)
    if version:
        lines.append(f'  bbl format {version} (TeX Live {settings.texlive})')
    left_out = list(unused_files)
    if left_out:
        lines.append(
            f'  not uploaded, since no \\input or \\includegraphics in {paper.main.name} reads them: '
            f'{", ".join(left_out)}',
        )

    if problems:
        lines.append(f'\n{len(problems)} problem(s):')
        lines += [f'  - {problem}' for problem in problems]
    else:
        lines.append(f'\nready to upload: select {settings.engine} and TeX Live {settings.texlive}')
    noted = list(warnings)
    if noted:
        lines.append(f'\n{len(noted)} warning(s):')
        lines += [f'  - {warning}' for warning in noted]
    return '\n'.join(lines) + '\n'


# --- the submission form ---------------------------------------------------------------------------------------------

# the most characters accepted by arXiv's form in the abstract
ABSTRACT_LIMIT = 1920

# accents written as a TeX symbol or letter before their base, and the combining mark each becomes
ACCENTS = {
    "'": '\u0301', '`': '\u0300', '^': '\u0302', '"': '\u0308', '~': '\u0303', '=': '\u0304', '.': '\u0307',
    'u': '\u0306', 'v': '\u030c', 'H': '\u030b', 'c': '\u0327', 'k': '\u0328', 'r': '\u030a', 'd': '\u0323',
    'b': '\u0331',
}  # fmt: skip
ACCENT = re.compile(
    r'\\([\'`^"~=.]|[uvHckrdb](?![A-Za-z]))\s*(?:\{\s*(\\[ij]|[A-Za-z])\s*\}|(\\[ij](?![A-Za-z])|[A-Za-z]))',
)
LETTERS = {
    'i': '\N{LATIN SMALL LETTER DOTLESS I}', 'j': '\N{LATIN SMALL LETTER DOTLESS J}', 'o': 'ø', 'O': 'Ø', 'ss': 'ß',
    'ae': 'æ', 'AE': 'Æ', 'oe': 'œ', 'OE': 'Œ', 'aa': 'å', 'AA': 'Å', 'l': 'ł', 'L': 'Ł',
}  # fmt: skip
LETTER = re.compile(r'\\(' + '|'.join(sorted(LETTERS, key=len, reverse=True)) + r')(?![A-Za-z])\s*(?:\{\})?')

# commands that set the layout, dropped with their one argument, if they take one
LAYOUT = re.compile(
    r'\\(?:vspace|hspace)\*?\s*\{[^{}]*\}'
    r'|\\(?:itshape|bfseries|upshape|scshape|normalfont|noindent|centering|par|newline|linebreak|small|footnotesize'
    r'|normalsize|large|Large)(?![A-Za-z])',
)
# commands taking a note beside the text as their argument, dropped whole
NOTES = re.compile(
    r'\\(?:textsuperscript|thanks|footnote|footnotemark|label|orcidlink|inst)\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}',
)
# commands taking the text as their argument: the argument is kept, and the command dropped
WRAPPERS = re.compile(
    r'\\(?:emph|textit|textbf|textsc|textsf|texttt|textrm|textup|textnormal|mbox|url|mathrm|text)\s*\{([^{}]*)\}',
)
ESCAPED = {'\\%': '%', '\\&': '&', '\\$': '$', '\\#': '#', '\\_': '_', '\\{': '{', '\\}': '}'}
# in the abstract, dashes become the characters they print, and quotes the ASCII ones
PRINTED = (
    ('---', '\N{EM DASH}'), ('--', '\N{EN DASH}'), ('``', '"'), ("''", '"'), ('`', "'"), ('~', ' '), ('\\,', ' '),
)  # fmt: skip

# maths in the abstract: the commands written as a Unicode character, and the scripts of digits
GREEK = (
    'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta', 'eta', 'theta', 'kappa', 'lambda', 'mu', 'nu', 'xi', 'pi',
    'rho', 'sigma', 'tau', 'phi', 'chi', 'psi', 'omega',
)  # fmt: skip
CAPITAL_GREEK = ('gamma', 'delta', 'theta', 'lambda', 'pi', 'sigma', 'phi', 'psi', 'omega')


def _greek(name: str, case: str) -> str:
    """Return a Greek letter by its TeX name, with 'lambda' looked up under Unicode's spelling 'LAMDA'."""
    return unicodedata.lookup(f'GREEK {case} LETTER {name.upper().replace("LAMBDA", "LAMDA")}')


MATHS = {
    **{name: _greek(name, 'SMALL') for name in GREEK},
    **{name.capitalize(): _greek(name, 'CAPITAL') for name in CAPITAL_GREEK},
    'varepsilon': _greek('epsilon', 'SMALL'), 'varphi': _greek('phi', 'SMALL'),
    'le': '\N{LESS-THAN OR EQUAL TO}', 'leq': '\N{LESS-THAN OR EQUAL TO}', 'ge': '\N{GREATER-THAN OR EQUAL TO}',
    'geq': '\N{GREATER-THAN OR EQUAL TO}', 'ne': '\N{NOT EQUAL TO}', 'neq': '\N{NOT EQUAL TO}',
    'pm': '\N{PLUS-MINUS SIGN}', 'times': '\N{MULTIPLICATION SIGN}', 'cdot': '\N{MIDDLE DOT}',
    'approx': '\N{ALMOST EQUAL TO}', 'sim': '\N{TILDE OPERATOR}', 'infty': '\N{INFINITY}',
    'to': '\N{RIGHTWARDS ARROW}', 'rightarrow': '\N{RIGHTWARDS ARROW}', 'in': '\N{ELEMENT OF}',
    'ldots': '\N{HORIZONTAL ELLIPSIS}', 'dots': '\N{HORIZONTAL ELLIPSIS}',
}  # fmt: skip
SUPERSCRIPTS = str.maketrans('0123456789+-', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻')
SUBSCRIPTS = str.maketrans('0123456789+-', '₀₁₂₃₄₅₆₇₈₉₊₋')
INLINE_MATHS = re.compile(r'(?<!\\)\$([^$]*)\$')


class UnsupportedTeXError(ValueError):
    """The title, the authors, or the abstract holds TeX outside the subset converted for the form."""


def _argument(text: str, command: str) -> str | None:
    """Return the first argument of a command, braces balanced, an optional argument before it skipped."""
    match = re.search(r'\\' + command + r'(?![A-Za-z])\s*(?:\[[^\]]*\])?\s*\{', text)
    if match is None:
        return None
    depth, end = 1, match.end()
    while depth and end < len(text):
        depth += {'{': 1, '}': -1}.get(text[end], 0) if text[end - 1] != '\\' else 0
        end += 1
    return text[match.end() : end - 1]


def _accented(match: re.Match[str]) -> str:
    """Return a TeX accent on its base letter as one Unicode character, or the letter and its combining mark."""
    base = match[2] or match[3]
    letter = {'\\i': 'i', '\\j': 'j'}.get(base, base)
    return unicodedata.normalize('NFC', letter + ACCENTS[match[1]])


def _maths(match: re.Match[str]) -> str:
    """Return inline maths as Unicode, in the subset 'MATHS' and the scripts of digits.

    Raises:
        UnsupportedTeXError: if the maths holds a command or a script outside the subset.

    """
    source = match[1]
    text = WRAPPERS.sub(lambda inner: inner[1], source)
    text = re.sub(r'\\([A-Za-z]+)', lambda command: MATHS.get(command[1], command[0]), text)
    text = re.sub(r'\^\{([0-9+-]+)\}|\^([0-9])', lambda script: (script[1] or script[2]).translate(SUPERSCRIPTS), text)
    text = re.sub(r'_\{([0-9+-]+)\}|_([0-9])', lambda script: (script[1] or script[2]).translate(SUBSCRIPTS), text)
    if left := re.findall(r'\\[A-Za-z]+|[\^_{}]', text):
        msg = f'${source}$ holds {", ".join(sorted(set(left)))}, outside the maths converted for the form'
        raise UnsupportedTeXError(msg)
    return text


def _plain(text: str, *, printed: bool) -> str:
    r"""Return TeX as the text it prints, in one paragraph.

    Arguments:
        text: TeX without its comments.
        printed: write accents, dashes, and maths as the Unicode characters they print, and quotes as ASCII ones, for
            the abstract.
            Without it, they stay as TeX, which is ASCII, for the title and the authors.

    Raises:
        UnsupportedTeXError: if a command is left unconverted, with the command stated in the message.

    """
    text = LAYOUT.sub(' ', text)
    text = NOTES.sub('', text)
    text = re.sub(r'\\\\\*?(?:\[[^\]]*\])?|\\and(?![A-Za-z])', ' ', text)
    while (unwrapped := WRAPPERS.sub(lambda match: match[1], text)) != text:
        text = unwrapped
    if printed:
        text = INLINE_MATHS.sub(_maths, text)
        text = ACCENT.sub(_accented, text)
        text = LETTER.sub(lambda match: LETTERS[match[1]], text)
        for tex, character in PRINTED:
            text = text.replace(tex, character)
    else:
        text = text.replace('~', ' ').replace('\\,', ' ')
    for tex, character in ESCAPED.items():
        text = text.replace(tex, character)
    allowed = () if printed else (ACCENT, LETTER, INLINE_MATHS)
    kept = ''.join(match[0] for pattern in allowed for match in pattern.finditer(text))
    left = [command for command in re.findall(r'\\(?:[A-Za-z]+|.)', text) if command not in kept]
    if left:
        msg = f'{", ".join(sorted(set(left)))}, outside the TeX converted for the form'
        raise UnsupportedTeXError(msg)
    # TeX's braces stay where the accents and the maths keep their TeX, and go where the text is printed
    return ' '.join((text.replace('{', '').replace('}', '') if printed else text).split())


@dataclass(frozen=True)
class Form:
    """The fields of arXiv's submission form, taken from the manuscript and its '.aux'."""

    title: str  # the title's text, with accents and maths left as TeX
    authors: str  # the names, separated by commas, without affiliations
    abstract: str  # one paragraph, without TeX
    pages: int | None  # None without an '.aux'
    figures: int
    tables: int

    @property
    def comments(self) -> str:
        """Return the counts that open the Comments field."""
        counts = [(self.pages, 'page'), (self.figures, 'figure'), (self.tables, 'table')]
        return ', '.join(
            f'{number} {noun}{"" if number == 1 else "s"}' for number, noun in counts if number is not None
        )

    @property
    def over_limit(self) -> int:
        """Return the number of characters the abstract has beyond arXiv's limit, zero if it fits."""
        return max(0, len(self.abstract) - ABSTRACT_LIMIT)

    def report(self) -> str:
        """Return the fields, each ready to paste, with the abstract's length against the limit."""
        lines = [f'Title:     {self.title}', f'Authors:   {self.authors}']
        length = f'{len(self.abstract):,} of {ABSTRACT_LIMIT:,} characters'
        if self.over_limit:
            length += f', {self.over_limit:,} too many'
        lines += [f'Abstract:  ({length})', self.abstract]
        lines.append(
            f'Comments:  {self.comments}'
            if self.pages is not None
            else 'Comments:  no page count in the .aux, or no .aux found',
        )
        return '\n'.join(lines) + '\n'


def _names(authors: str) -> str:
    r"""Return the names in an '\author' argument, each without its affiliation, separated by commas."""
    names = []
    for block in re.split(r'\\and(?![A-Za-z])', authors):
        first = re.split(r'\\\\', block, maxsplit=1)[0]
        name = _plain(first, printed=False)
        if name:
            names.append(name)
    return ', '.join(names)


def _or_series(items: list[str]) -> str:
    """Join items as a series ending in 'or', with the serial comma."""
    *head, last = items
    if not head:
        return last
    return f'{", ".join(head)}{"," if len(head) > 1 else ""} or {last}'


def form(document: str = PAPER_DOCUMENT, *, abstract: Path | str | None = None) -> Form:
    r"""Return the fields of arXiv's form for a document: its title, authors, abstract, and counts.

    The title and the authors keep their accents and maths as TeX, accepted by arXiv's form, and lose their line
    breaks, spacing, and notes ('\\thanks', '\\textsuperscript'). The abstract is written as the text it prints, in
    one paragraph. The counts come from the '.aux' beside the '.bbl', or beside the manuscript: '\\@abspage@last'
    and the entries of the lists of figures and tables.

    Arguments:
        document: 'paper', or a name under '[tool.research-helpers.documents]'.
        abstract: a file holding the abstract as plain text, used in place of the manuscript's, for an abstract refused
            by the conversion.

    Returns:
        The fields.

    Raises:
        KeyError: if no document of that name is configured.
        UnsupportedTeXError: if a field holds TeX outside the subset converted, with the command stated in the message.
        ValueError: if the manuscript has no '\\title' or '\\author', or has no abstract and no 'abstract' file
            is given.

    """
    paper = current_project().document(document)
    text = _uncommented(paper.main)
    title, authors = _argument(text, 'title'), _argument(text, 'author')
    body = re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', text, re.DOTALL)
    if title is None or authors is None or (body is None and abstract is None):
        given = (('\\title', title), ('\\author', authors), ('abstract', body if abstract is None else ''))
        absent = [name for name, value in given if value is None]
        msg = f'{paper.main.name} has no {_or_series(absent)}'
        raise ValueError(msg)
    if abstract is not None:
        plain = ' '.join(Path(abstract).read_text(encoding='utf-8').split())
    elif body is not None:
        try:
            plain = _plain(body[1], printed=True)
        except UnsupportedTeXError as error:
            msg = f'the abstract holds {error}. Write the abstract as plain text in a file, and pass the file with --abstract'
            raise UnsupportedTeXError(msg) from error

    aux = next(
        (path for path in (paper.bbl.with_suffix('.aux'), paper.main.with_suffix('.aux')) if path.is_file()),
        None,
    )
    record = aux.read_text(encoding='utf-8', errors='replace') if aux is not None else ''
    pages = re.search(r'\\gdef\s*\\@abspage@last\{(\d+)\}', record)
    return Form(
        title=_plain(title, printed=False),
        authors=_names(authors),
        abstract=plain,
        pages=int(pages[1]) if pages else None,
        figures=len(re.findall(r'\\@writefile\{lof\}\{\\contentsline \{figure\}', record)),
        tables=len(re.findall(r'\\@writefile\{lot\}\{\\contentsline \{table\}', record)),
    )
