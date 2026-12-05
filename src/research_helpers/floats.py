r"""An audit of each float's page against the page of its first citation, on a build of a copy of the manuscript.

'audit' copies the manuscript's directory, with its '.bbl', and leaves the manuscript itself untouched. In the copy,
'\ref' is patched so that each citation in the running text, outside any float, writes its page to the '.aux', which
already holds the page of each float through its '\label'. The engine set by 'arxiv.engine' then compiles the copy.

The audit fails a float printed more than 'reach' pages after its first citation or more than one page before it,
a float never cited in the running text, and a float labelled in the source but not printed, for instance because
wrapfig dropped a wrap that collided with another. It also fails on floats numbered out of the order of their first
citations, an overfull box larger than the tolerance set by the project's 'floats.overfull-pt', a float too large for
its page, a wrapfig warning, and an error. An overfull box within the tolerance is listed as tolerated.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from research_helpers.project import PAPER_DOCUMENT, UNITS_IN_INCHES, current_project, resolve
from research_helpers.prose import COMMENT

__all__ = ['DEFAULT_REACH', 'INSTRUMENT', 'INSTRUMENT_FILE', 'Audit', 'Placed', 'audit']

# the number of pages that a float may be printed after its first citation
DEFAULT_REACH = 2

# the number of times the engine runs to settle the pages of floats and citations
DEFAULT_PASSES = 3

# a '\ref' outside a float writes '\rhcitedat{label}{page}' to the .aux at shipout, when the page is known
# written to its own file in the copy, and input on the line of '\begin{document}', so that the log's line numbers
# are the manuscript's
# '\NewCommandCopy' copies a robust command whole, where '\let' would leave the copy calling the new definition
INSTRUMENT = r"""
\makeatletter
\providecommand{\rhcitedat}[2]{}
\newcommand{\rhaudit@cite}[1]{\rhaudit@ref{#1}%
  \ifx\@captype\@undefined\protected@write\@auxout{}{\string\rhcitedat{#1}{\thepage}}\fi}
\AtBeginDocument{\NewCommandCopy\rhaudit@ref\ref\DeclareRobustCommand{\ref}{\@ifstar{\rhaudit@ref*}{\rhaudit@cite}}}
\makeatother
"""
INSTRUMENT_FILE = 'rhfloataudit.tex'

FLOAT_LABEL = r'(?:tab|fig):[^{}]+'
PRINTED = re.compile(r'\\newlabel\{(' + FLOAT_LABEL + r')\}\{\{([^{}]*)\}\{([^{}]*)\}')
CITED = re.compile(r'\\rhcitedat\{(' + FLOAT_LABEL + r')\}\{([^{}]*)\}')
LABEL = re.compile(r'\\label\{(' + FLOAT_LABEL + r')\}')
ENVIRONMENT = re.compile(r'\\(begin|end)\{([^{}]+)\}')
INPUT = re.compile(r'\\(?:input|include)\s*\{([^{}]+)\}')
PROBLEMS = re.compile(
    r'^(Overfull \\[hv]box.*|LaTeX Warning: Float too large.*|Package wrapfig Warning.*|! .*)$',
    re.MULTILINE,
)
# the size of an overfull box, in TeX points
OVERFULL = re.compile(r'Overfull \\[hv]box \((\d+(?:\.\d+)?)pt too')
PAGES = re.compile(r'Output written on .*?\((\d+) pages?')
# a manuscript with one of these needs its .bbl
BIBLIOGRAPHY = re.compile(r'\\(?:addbibresource|bibliography|printbibliography)\b')


@dataclass(frozen=True)
class Placed:
    """One float: the environment holding its label, its page, and the page of its first citation."""

    label: str
    environment: str  # the float environment holding the label in the source, '?' if not found
    number: str | None  # in its printed form, None if the float was not printed
    printed: str | None  # the float's page, None if it was not printed
    cited: str | None  # the page of its first citation in the running text, None if it is never cited

    @property
    def distance(self) -> int | None:
        """Return the float's page minus the page of its first citation, if both are numbers."""
        if self.printed is None or self.cited is None or not (self.printed.isdigit() and self.cited.isdigit()):
            return None
        return int(self.printed) - int(self.cited)

    def failure(self, reach: int) -> str | None:
        """Return the problem with the float's position, if there is one.

        Arguments:
            reach: the number of pages that the float may be printed after its first citation.

        """
        if self.printed is None:
            return f'{self.label}: not printed, perhaps a wrap dropped by wrapfig in a collision'
        if self.cited is None:
            return f'{self.label}: printed on p. {self.printed}, never cited in the running text'
        if self.distance is not None and not -1 <= self.distance <= reach:
            return f'{self.label}: cited on p. {self.cited}, printed on p. {self.printed}'
        return None


@dataclass(frozen=True)
class Audit:
    """The floats of one build, and the failures."""

    floats: list[Placed]
    reach: int
    directory: Path  # the directory of the built copy
    pages: int | None
    problems: list[str] = field(default_factory=list)  # from the log, and anything missing from the build
    out_of_order: list[str] = field(default_factory=list)
    tolerated: list[str] = field(default_factory=list)  # overfull boxes within the project's tolerance

    @property
    def failures(self) -> list[str]:
        """Return every failure, with those of the floats first."""
        placed = [failure for item in self.floats if (failure := item.failure(self.reach))]
        return [*placed, *self.out_of_order, *self.problems]

    def report(self, root: Path | None = None) -> str:
        """Return the command's output: a table of the floats, the page count, and each failure.

        Arguments:
            root: a directory, such as the project root, for showing the build directory as a relative path.

        """
        width = max([len(item.label) for item in self.floats] + [len('float')])
        lines = [f'{"float":<{width}}  {"environment":<11}  {"no.":>4}  {"cited":>5}  {"printed":>7}  {"distance":>8}']
        for item in self.floats:
            distance = '-' if item.distance is None else f'{item.distance:+d}'
            marker = '  <--' if item.failure(self.reach) else ''
            lines.append(
                f'{item.label:<{width}}  {item.environment:<11}  {item.number or "-":>4}  {item.cited or "-":>5}  '
                f'{item.printed or "-":>7}  {distance:>8}{marker}',
            )
        shown = self.directory.relative_to(root) if root and self.directory.is_relative_to(root) else self.directory
        lines += ['', f'{self.pages if self.pages is not None else "?"} pages, built in {shown}']
        lines += [f'tolerated {box}' for box in self.tolerated]
        lines += [f'FAIL {failure}' for failure in self.failures]
        return '\n'.join(lines) + '\n'


def audit(  # noqa: PLR0913
    document: str = PAPER_DOCUMENT,
    *,
    reach: int = DEFAULT_REACH,
    overfull_in: float | None = None,
    destination: Path | str | None = None,
    engine: str | None = None,
    passes: int = DEFAULT_PASSES,
) -> Audit:
    r"""Build a copy of a document with its citations recorded, and report each float's page against its first citation.

    Arguments:
        document: 'paper', or a name under '[tool.research-helpers.documents]'.
        reach: the number of pages that a float may be printed after its first citation.
        overfull_in: the largest overfull box tolerated, in inches. Defaults to the project's 'floats.overfull-pt'.
        destination: the directory for the copy, emptied first. Defaults to 'floats' in the document's build directory.
        engine: the LaTeX engine. Defaults to the project's 'arxiv.engine'.
        passes: the number of times the engine runs.

    Returns:
        The floats and the failures.

    Raises:
        KeyError: if no document of that name is configured.
        ValueError: if the document has no manuscript, if the manuscript sits at the project root, since the
            whole tree would then be copied, if the manuscript has no '\\begin{document}', or if the tolerance is negative.
        RuntimeError: if the engine cannot be run or writes no '.aux'.

    """
    project = current_project()
    settings = project.document(document)
    if not settings.manuscript:
        msg = f'the {document} is configured without a manuscript, so there is nothing to build'
        raise ValueError(msg)
    source = settings.main.parent
    if source == project.root:
        msg = (
            f'{settings.main.name} sits at the project root, so the whole tree would be copied. '
            'Move the manuscript into a subdirectory'
        )
        raise ValueError(msg)
    target = Path(destination) if destination is not None else settings.build_dir / 'floats'
    engine = resolve(project.arxiv, engine=engine).engine
    tolerance = resolve(project.floats, overfull_in=overfull_in).overfull_in
    if tolerance < 0:
        msg = f'the tolerance for overfull boxes cannot be negative: {tolerance / UNITS_IN_INCHES["pt"]:g}pt'
        raise ValueError(msg)

    _copy(source, target, settings.bbl)
    main = target / settings.main.name
    problems = []
    text = main.read_text(encoding='utf-8')
    if settings.bbl.is_file():
        shutil.copy2(settings.bbl, main.with_suffix('.bbl'))
    elif BIBLIOGRAPHY.search(COMMENT.sub('', text)):
        shown = settings.bbl.relative_to(project.root) if settings.bbl.is_relative_to(project.root) else settings.bbl
        problems.append(
            f'no .bbl at {shown}: run the bibliography build first, or the pages may differ from those of the full build',
        )
    if '\\begin{document}' not in text:
        msg = f'{settings.main} has no \\begin{{document}}'
        raise ValueError(msg)
    (target / INSTRUMENT_FILE).write_text(INSTRUMENT, encoding='utf-8')
    instrumented = text.replace('\\begin{document}', f'\\input{{{INSTRUMENT_FILE}}}\\begin{{document}}', 1)
    main.write_text(instrumented, encoding='utf-8')

    for _ in range(passes):
        try:
            subprocess.run(
                [engine, '-interaction=nonstopmode', main.name],
                cwd=target,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as error:
            msg = f'cannot run {engine}: {error}'
            raise RuntimeError(msg) from error
    aux, log = main.with_suffix('.aux'), main.with_suffix('.log')
    if not aux.is_file():
        msg = f'{engine} wrote no .aux, see {log}'
        raise RuntimeError(msg)
    return _audited(main, reach, problems, tolerance)


def _copy(source: Path, target: Path, bbl: Path) -> None:
    """Copy the manuscript's directory, leaving out the engine's output directory and the target itself."""
    if target.exists():
        shutil.rmtree(target)
    output = bbl.parent if bbl.parent != source and bbl.parent.is_relative_to(source) else None
    left_out = {path.resolve() for path in (output, target) if path is not None}

    def ignore(directory: str, names: list[str]) -> list[str]:
        return [name for name in names if (Path(directory) / name).resolve() in left_out]

    shutil.copytree(source, target, ignore=ignore)


def _audited(main: Path, reach: int, problems: list[str], tolerance: float) -> Audit:
    """Read the floats and the failures from a finished build of 'main', with overfull boxes up to 'tolerance' inches."""
    aux = main.with_suffix('.aux').read_text(encoding='utf-8', errors='replace')
    log_path = main.with_suffix('.log')
    printed = {match[1]: (match[2], match[3]) for match in PRINTED.finditer(aux)}
    cited: dict[str, str] = {}
    for match in CITED.finditer(aux):
        cited.setdefault(match[1], match[2])
    environments = _environments(main)
    labels = [*environments, *(label for label in printed if label not in environments)]
    floats = sorted(
        (
            Placed(
                label=label,
                environment=environments.get(label, '?'),
                number=printed[label][0] if label in printed else None,
                printed=printed[label][1] if label in printed else None,
                cited=cited.get(label),
            )
            for label in labels
        ),
        key=lambda item: (item.label[:4], item.number is None, _natural(item.number or '')),
    )
    log = log_path.read_text(encoding='utf-8', errors='replace') if log_path.is_file() else ''
    pages = PAGES.search(log.replace('\n', ''))
    tolerated, failed = [], [*problems]
    for problem in PROBLEMS.findall(log):
        box = OVERFULL.match(problem)
        # the setting was converted with the same factor, so a box exactly at the tolerance compares equal
        if box and float(box[1]) * UNITS_IN_INCHES['pt'] <= tolerance:
            tolerated.append(problem)
        else:
            failed.append(problem)
    return Audit(
        floats=floats,
        reach=reach,
        directory=main.parent,
        pages=int(pages[1]) if pages else None,
        problems=failed,
        out_of_order=_out_of_order(cited, printed),
        tolerated=tolerated,
    )


def _environments(main: Path) -> dict[str, str]:
    """Return each float label in the source, in order, with the innermost float environment that holds it.

    The source is the manuscript and every file it inputs, outside comments.
    """
    found: dict[str, str] = {}
    pending, seen = [main], set()
    while pending:
        path = pending.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = COMMENT.sub('', path.read_text(encoding='utf-8', errors='replace'))
        for label in LABEL.finditer(text):
            found.setdefault(label[1], _innermost_float(text[: label.start()]))
        for name in INPUT.findall(text):
            target = main.parent / name.strip()
            pending.append(target if target.suffix else target.with_suffix('.tex'))
    return found


def _innermost_float(before: str) -> str:
    """Return the innermost open environment with a name ending in 'table' or 'figure', or '?'."""
    open_environments: list[str] = []
    for kind, name in ENVIRONMENT.findall(before):
        if kind == 'begin':
            open_environments.append(name)
        elif name in open_environments:
            del open_environments[len(open_environments) - 1 - open_environments[::-1].index(name)]
    floats = [name for name in open_environments if name.rstrip('*').endswith(('table', 'figure'))]
    return floats[-1] if floats else '?'


def _out_of_order(cited: dict[str, str], printed: dict[str, tuple[str, str]]) -> list[str]:
    """Return a failure for each kind of float with numbers not rising in the order of first citation."""
    failures = []
    for prefix, kind in (('tab:', 'table'), ('fig:', 'figure')):
        numbers = [printed[label][0] for label in cited if label.startswith(prefix) and label in printed]
        if numbers != sorted(numbers, key=_natural):
            failures.append(f'{kind} numbers out of the order of first citation: {", ".join(numbers)}')
    return failures


def _natural(number: str) -> tuple[tuple[int, int | str], ...]:
    """Return a key that orders '2' before '10', and a number before an appendix's 'A1'."""
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in re.split(r'(\d+)', number) if part)
