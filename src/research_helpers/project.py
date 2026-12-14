"""Project wiring module.

Wiring is read from '[tool.research-helpers]' in the project's 'pyproject.toml'.

Settings resolve in three layers, each overriding the one before it:

1. the dataclass defaults below, so everything works with no configuration at all
2. '[tool.research-helpers]' in 'pyproject.toml', which overrides defaults
3. explicit keyword arguments, which always take precedence over the other two layers

"""

from __future__ import annotations

import os
import tomllib
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, TypeVar, get_args, get_origin, get_type_hints

from research_helpers.markdown import is_markdown

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = [
    'ArxivSettings',
    'ConfigWarning',
    'FigureSettings',
    'FloatSettings',
    'LatexSettings',
    'LogSettings',
    'PaperSettings',
    'Project',
    'ProjectRootNotFoundError',
    'SweepSettings',
    'current_project',
    'find_project_root',
    'resolve',
]

# the nearest directory, from the start upward, holding any of these is the project root
ROOT_MARKERS = ('pyproject.toml', '.git')

# overrides the search entirely, for hosts with the checkout outside the ancestors of the working directory
ROOT_ENV_VAR = 'RESEARCH_HELPERS_ROOT'

TOOL_TABLE = 'research-helpers'

# the table holding further documents, beside the paper. 'paper' itself is configured by
# '[tool.research-helpers.paper]' and is always present
DOCUMENTS_TABLE = 'documents'
PAPER_DOCUMENT = 'paper'

PROFILES = ('screen', 'print')
COLOURS = ('auto', 'always', 'never')

# the settings of a document used only with a manuscript
MANUSCRIPT_FIELDS = ('main', 'bbl')

# document settings not used with a Markdown manuscript
MARKDOWN_UNUSED = ('tables_dir', 'bbl')

# settings restricted to a fixed set of values, in any section
CHOICES: Mapping[str, tuple[str, ...]] = MappingProxyType({'profile': PROFILES, 'colour': COLOURS})

# the decimal places shown by 'doctor' for a float
DISPLAY_PLACES = 4

# every length is stored internally in inches, because matplotlib's figsize takes inches. A length
# field is named '<name>_in', and its key may be written with any of these suffixes instead:
# 'text-width-mm' sets the same field as 'text-width-in'
#
# 'pt' is the TeX point, 1/72.27 in, printed by '\showthe\textwidth', not the PostScript
# big point of 1/72 in, used by '\includegraphics'
INCH_SUFFIX = '_in'
UNITS_IN_INCHES: Mapping[str, float] = MappingProxyType(
    {
        'in': 1.0,
        'mm': 1.0 / 25.4,
        'cm': 1.0 / 2.54,
        'pt': 1.0 / 72.27,
    },
)


class ConfigWarning(UserWarning):
    """A setting was not understood. The value is ignored and the default applies."""


class ProjectRootNotFoundError(RuntimeError):
    """No ancestor directory carried a project-root marker."""


@dataclass(frozen=True)
class PaperSettings:
    """The locations of the manuscript and its generated inputs, relative to the project root."""

    main: Path = Path('tex/paper.tex')
    tables_dir: Path = Path('tex/tables')
    figures_dir: Path = Path('tex/figures')
    bbl: Path = Path('tex/out_dir/paper.bbl')
    build_dir: Path = Path('build')
    text_width_in: float = 6.45  # the document's '\textwidth', in inches
    column_width_in: float = 3.04  # the document's '\columnwidth', in inches
    # false in a repository that publishes the document's floats but not its source. A check then
    # compares each artefact with its installed copy, and 'main' and 'bbl' are not used
    manuscript: bool = True


@dataclass(frozen=True)
class FigureSettings:
    """Figure styling."""

    profile: str = 'screen'
    palette: str = 'husl'
    font: str = 'DejaVu Sans'
    dpi: int = 150
    # the print profile takes its width from the document ('paper.text_width_in' or
    # 'column_width_in'), but nothing in the document dictates a height
    print_height_in: float = 3.2


@dataclass(frozen=True)
class LogSettings:
    """The logs' destination and levels. Every value stays overridable per call."""

    directory: Path | None = None  # log directory, relative to the project root, None for console output only
    console_level: str = 'INFO'
    file_level: str = 'DEBUG'
    library_level: str = 'WARNING'  # every logger not obtained from get_logger, i.e. other libraries'
    colour: str = 'auto'  # 'auto', 'always', or 'never'


@dataclass(frozen=True)
class SweepSettings:
    """The directory for parameter sweeps, the assumptions about a shared node, and the job templates submitted."""

    runs_dir: Path = Path('runs')  # directory holding one subdirectory per planned sweep
    # deliberately unset by default: it depends on the partition, the array width, and the workload,
    # and should be measured once by timing the same combinations alone and inside an array
    contention_factor: float | None = None  # a combination's runtime in a full array over its runtime alone on a node
    # the largest number of elements in one array: caps a sweep's planned width and splits a queue across files
    max_array: int = 1000
    # the job templates named in the printed 'sbatch' lines, which name a placeholder in their place when unset
    sweep_script: Path | None = None  # the array template running a sweep's slices, such as a copy of sweep.sbatch
    queue_script: Path | None = None  # the array template running a queue's units, such as a copy of queue.sbatch


@dataclass(frozen=True)
class ArxivSettings:
    """Facts about the submission target. These track the submission cycle, not the package."""

    engine: str = 'xelatex'
    texlive: int = 2025
    bbl_format: str = '3.3'
    # text that must not reach a submission, e.g. a placeholder for something
    markers: tuple[str, ...] = ()


@dataclass(frozen=True)
class LatexSettings:
    """LaTeX-related settings for the project."""

    # set the inline maths of every generated table as text in the table's own typeface, with
    # 'research_helpers.textmath'
    # the manuscript then needs the 'rhtextmath' package ('research-helpers sty')
    text_math: bool = False


@dataclass(frozen=True)
class FloatSettings:
    """The float audit of 'research-helpers floats'."""

    # the largest overfull box tolerated by the audit, written in any unit ('overfull-pt = 3.6'). A larger box fails
    overfull_in: float = 0.0


Settings = PaperSettings | FigureSettings | LogSettings | SweepSettings | ArxivSettings | LatexSettings | FloatSettings
SettingsT = TypeVar('SettingsT', bound='DataclassInstance')

SECTIONS: Mapping[str, type[Settings]] = MappingProxyType(
    {
        'paper': PaperSettings,
        'figures': FigureSettings,
        'log': LogSettings,
        'sweep': SweepSettings,
        'arxiv': ArxivSettings,
        'latex': LatexSettings,
        'floats': FloatSettings,
    },
)


@dataclass(frozen=True)
class Project:
    """A project's wiring, with every path resolved to an absolute location.

    The defaults returned outside any project keep their relative paths.
    """

    root: Path
    paper: PaperSettings = PaperSettings()
    figures: FigureSettings = FigureSettings()
    log: LogSettings = LogSettings()
    sweep: SweepSettings = SweepSettings()
    arxiv: ArxivSettings = ArxivSettings()
    latex: LatexSettings = LatexSettings()
    floats: FloatSettings = FloatSettings()
    pyproject: Path | None = None  # the file supplying the settings, or None if they are pure defaults
    sources: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({}),
    )  # dotted setting name to 'pyproject', 'default', 'derived', 'inherited', or 'argument'
    documents: Mapping[str, PaperSettings] = field(
        default_factory=lambda: MappingProxyType({}),
    )  # further documents beside the paper, by name

    def document(self, name: str = PAPER_DOCUMENT) -> PaperSettings:
        """Return the settings of a document: the paper, or one under '[tool.research-helpers.documents]'.

        Arguments:
            name: the document's name. 'paper' is always present.

        Returns:
            Its settings, with every path absolute.

        Raises:
            KeyError: if no document of that name is configured.

        """
        if name == PAPER_DOCUMENT:
            return self.paper
        if name in self.documents:
            return self.documents[name]
        configured = ', '.join([PAPER_DOCUMENT, *self.documents])
        msg = (
            f'no document named {name!r} (configured: {configured}). '
            f'Add [tool.{TOOL_TABLE}.{DOCUMENTS_TABLE}.{name}] with at least "main"'
        )
        raise KeyError(msg)

    @classmethod
    def from_pyproject(cls, start: Path | str | None = None, **overrides: Any) -> Project:
        """Load wiring by walking up from 'start' for a project root.

        Arguments:
            start: directory to search upward from. Defaults to the current working directory.
            **overrides: settings objects ('paper', 'figures', 'arxiv', 'latex', ...) replacing the loaded settings.

        Returns:
            The project, with every path made absolute against the root.

        Raises:
            ProjectRootNotFoundError: if no ancestor carries a marker from 'ROOT_MARKERS'.
            TypeError: if an override is not a settings group in 'SECTIONS'.

        """
        root = find_project_root(start)
        loaded = _load(root)
        if not overrides:
            return loaded

        unknown = set(overrides) - set(SECTIONS)
        if unknown:
            msg = f'unknown settings group(s): {", ".join(sorted(unknown))}. Expected {", ".join(SECTIONS)}'
            raise TypeError(msg)
        sources = {**loaded.sources, **{f'{name}.*': 'argument' for name in overrides}}
        return replace(loaded, sources=MappingProxyType(sources), **overrides)

    def doctor(self) -> str:
        """Return every resolved setting with the layer it came from, as well as any missing paths."""
        lines = [f'root       {self.root}']
        origin = self.pyproject.relative_to(self.root) if self.pyproject else 'none found'
        lines.append(f'pyproject  {origin}')
        if not self.pyproject:
            lines.append('           (no [tool.research-helpers] settings. Defaults apply throughout.)')
        lines.append('')

        groups = [(section, getattr(self, section)) for section in SECTIONS]
        groups += [(f'{DOCUMENTS_TABLE}.{name}', settings) for name, settings in self.documents.items()]
        width = max(len(f'{section}.{f.name}') for section, settings in groups for f in fields(settings))
        for section, settings in groups:
            unused, reason = _unused(settings)
            for field_ in fields(settings):
                dotted = f'{section}.{field_.name}'
                if field_.name in unused:
                    lines.append(f'  {dotted:<{width}}  {"-":<28}  [{reason}]')
                    continue
                value = getattr(settings, field_.name)
                source = self.sources.get(dotted, self.sources.get(f'{section}.*', 'default'))
                note = ''
                if isinstance(value, Path):
                    value = value.relative_to(self.root) if value.is_relative_to(self.root) else value
                    note = '' if (self.root / value).exists() else '   MISSING'
                elif isinstance(value, float):
                    # a length converted from another unit is exact to more digits than anyone
                    # wants to read: 468pt is 6.475716064757161in
                    value = f'{value:g}' if value == round(value, DISPLAY_PLACES) else f'{value:.{DISPLAY_PLACES}f}'
                elif isinstance(value, tuple):
                    value = '[' + ', '.join(f'"{item}"' for item in value) + ']'  # in pyproject.toml's spelling
                lines.append(f'  {dotted:<{width}}  {value!s:<28}  [{source}]{note}')
            lines.append('')
        return '\n'.join(lines).rstrip() + '\n'


def _unused(settings: Settings) -> tuple[tuple[str, ...], str]:
    """Return the fields of a settings group left unused by its document, and the reason shown by 'doctor'."""
    if not isinstance(settings, PaperSettings):
        return (), ''
    if not settings.manuscript:
        return MANUSCRIPT_FIELDS, 'no manuscript'
    if is_markdown(settings.main):
        return MARKDOWN_UNUSED, 'Markdown manuscript'
    return (), ''


def current_project() -> Project:
    """Return the enclosing project, or one carrying pure defaults if there is no root above."""
    try:
        return Project.from_pyproject()
    except ProjectRootNotFoundError:
        return Project(root=Path.cwd())


def resolve(settings: SettingsT, **overrides: Any) -> SettingsT:
    """Return 'settings' with each override applied, ignoring any that is None.

    None means 'not specified at this layer', so a caller may forward its own optional arguments
    straight through without first filtering them.

    Arguments:
        settings: the settings object to start from.
        **overrides: any field of that object.

    Returns:
        The settings, with the overrides applied.

    Raises:
        TypeError: if an override does not name a field of 'settings'.

    """
    known = {f.name for f in fields(settings)}
    unknown = set(overrides) - known
    if unknown:
        msg = f'unknown setting(s): {", ".join(sorted(unknown))}. Expected {", ".join(sorted(known))}'
        raise TypeError(msg)

    given = {name: value for name, value in overrides.items() if value is not None}
    return replace(settings, **given) if given else settings


def find_project_root(start: Path | str | None = None) -> Path:
    """Return the first ancestor of 'start' carrying a project-root marker.

    If RESEARCH_HELPERS_ROOT is set, return that directory without searching.

    Arguments:
        start: directory to search upward from (defaults to the current working directory).

    Returns:
        The project root, absolute.

    Raises:
        ProjectRootNotFoundError: if no ancestor carries a marker.

    """
    override = os.getenv(ROOT_ENV_VAR)
    if override:
        return Path(override).expanduser().resolve()

    origin = Path(start).expanduser().resolve() if start else Path.cwd()
    for directory in (origin, *origin.parents):
        if any((directory / marker).exists() for marker in ROOT_MARKERS):
            return directory

    msg = (
        f'No project root above {origin}. Expected an ancestor directory containing one of '
        f'{", ".join(ROOT_MARKERS)}. Set {ROOT_ENV_VAR} to override.'
    )
    raise ProjectRootNotFoundError(msg)


@cache
def _load(root: Path) -> Project:
    """Read and resolve '[tool.research-helpers]' for one root."""
    path = root / 'pyproject.toml'
    table: dict[str, Any] = {}
    if path.exists():
        table = tomllib.loads(path.read_text(encoding='utf-8')).get('tool', {}).get(TOOL_TABLE, {})

    unknown = set(table) - set(SECTIONS) - {DOCUMENTS_TABLE}
    for name in sorted(unknown):
        _warn(f'unknown section [tool.{TOOL_TABLE}.{name}], ignored', path)

    sources: dict[str, str] = {}

    def read(section: str, settings_cls: type[Settings]) -> dict[str, Any]:
        raw = table.get(section) or {}
        if not isinstance(raw, dict):
            _warn(f'[tool.{TOOL_TABLE}.{section}] is not a table, ignored', path)
            raw = {}
        values, provenance = _section(settings_cls, raw, section, path)
        sources.update(provenance)
        return values

    # built one by one rather than in a loop so each keeps its own type rather than their union
    paper_values = read('paper', PaperSettings)
    _read_where_built(paper_values, PaperSettings.build_dir, 'paper', sources)
    paper = PaperSettings(**paper_values)
    figures = FigureSettings(**read('figures', FigureSettings))
    log = LogSettings(**read('log', LogSettings))
    sweep = SweepSettings(**read('sweep', SweepSettings))
    arxiv = ArxivSettings(**read('arxiv', ArxivSettings))
    latex = LatexSettings(**read('latex', LatexSettings))
    floats = FloatSettings(**read('floats', FloatSettings))
    documents = _documents(table.get(DOCUMENTS_TABLE), paper, path, sources)

    return Project(
        root=root,
        paper=_resolve(paper, root),
        figures=_resolve(figures, root),
        log=_resolve(log, root),
        sweep=_resolve(sweep, root),
        arxiv=_resolve(arxiv, root),
        latex=_resolve(latex, root),
        floats=_resolve(floats, root),
        pyproject=path if table else None,
        sources=MappingProxyType(sources),
        documents=MappingProxyType({name: _resolve(settings, root) for name, settings in documents.items()}),
    )


def _documents(
    raw: Any,
    paper: PaperSettings,
    path: Path,
    sources: dict[str, str],
) -> dict[str, PaperSettings]:
    """Read '[tool.research-helpers.documents.<name>]' into one 'PaperSettings' per document.

    Only 'main' is required. The rest follows the manuscript unless given: 'tables' and 'figures'
    directories beside it, 'out_dir/<stem>.bbl' beside it, and a build directory named after the
    document inside the paper's. A Markdown manuscript derives only the figures directory, since its
    tables are embedded in it and it has no '.bbl' (MARKDOWN_UNUSED). The widths are the paper's,
    since a second document set in the same class has the same geometry. A document configured
    without a manuscript needs no 'main', and reads its artefacts from its build directory unless
    told otherwise.

    Arguments:
        raw: the 'documents' table, or None if absent.
        paper: the paper's settings, not yet resolved against the root.
        path: the pyproject, for warnings.
        sources: provenance, updated in place.

    Returns:
        Each document's settings, not yet resolved against the root.

    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        _warn(f'[tool.{TOOL_TABLE}.{DOCUMENTS_TABLE}] is not a table, ignored', path)
        return {}

    documents = {}
    for name, entry in raw.items():
        section = f'{DOCUMENTS_TABLE}.{name}'
        if name == PAPER_DOCUMENT:
            _warn(
                f'[tool.{TOOL_TABLE}.{section}] ignored: the paper is configured under [tool.{TOOL_TABLE}.paper]',
                path,
            )
            continue
        if not isinstance(entry, dict):
            _warn(f'[tool.{TOOL_TABLE}.{section}] is not a table, ignored', path)
            continue
        values, provenance = _section(PaperSettings, entry, section, path)
        if values.get('manuscript', True) and 'main' not in values:
            _warn(
                f'[tool.{TOOL_TABLE}.{section}] has no "main" and is ignored. Set "main" to the manuscript, '
                f'or manuscript = false for a document with its source outside this repository',
                path,
            )
            continue

        inherited = {'text_width_in': paper.text_width_in, 'column_width_in': paper.column_width_in}
        for origin, defaults in (('derived', _derived(values, paper, name)), ('inherited', inherited)):
            for key, value in defaults.items():
                if key not in values:
                    values[key] = value
                    provenance[f'{section}.{key}'] = origin
        _read_where_built(values, values['build_dir'], section, provenance)

        documents[name] = PaperSettings(**values)
        sources.update(provenance)
    return documents


def _derived(values: dict[str, Any], paper: PaperSettings, name: str) -> dict[str, Path]:
    """Return the settings derived for a document."""
    derived = {'build_dir': paper.build_dir / name}
    if values.get('manuscript', True):
        main = values['main']
        derived['figures_dir'] = main.parent / 'figures'
        if not is_markdown(main):
            derived |= {'tables_dir': main.parent / 'tables', 'bbl': main.parent / 'out_dir' / f'{main.stem}.bbl'}
    return derived


def _read_where_built(values: dict[str, Any], build_dir: Path, section: str, sources: dict[str, str]) -> None:
    """Point the tables and figures directories of a document without a manuscript at its build directory, unless given.

    Arguments:
        values: the document's constructor arguments, updated in place.
        build_dir: its build directory, if 'values' does not give one.
        section: the dotted name of its settings' section.
        sources: provenance, updated in place.

    """
    if values.get('manuscript', True):
        return
    build = values.get('build_dir', build_dir)
    for key, directory in (('tables_dir', 'tables'), ('figures_dir', 'figures')):
        if key not in values:
            values[key] = build / directory
            sources[f'{section}.{key}'] = 'derived'


def _length(name: str, known: set[str]) -> tuple[str, float]:
    """Resolve a possibly unit-suffixed key to its field name and the factor that makes it inches.

    'text_width_mm' resolves to ('text_width_in', 1/25.4). A name that is already a field, or is
    not a length at all, comes back unchanged with a factor of one.
    """
    if name in known:
        return name, 1.0
    stem, _, suffix = name.rpartition('_')
    scale = UNITS_IN_INCHES.get(suffix)
    if scale is not None and (canonical := stem + INCH_SUFFIX) in known:
        return canonical, scale
    return name, 1.0


def _section(
    settings_cls: type[Settings],
    raw: dict[str, Any],
    section: str,
    path: Path,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Convert one TOML table into constructor arguments."""
    hints = get_type_hints(settings_cls)
    known = {f.name for f in fields(settings_cls)}

    values: dict[str, Any] = {}
    sources = {f'{section}.{name}': 'default' for name in known}

    written_as: dict[str, str] = {}  # field -> the key that set it, for the duplicate check
    for key, value in raw.items():
        name, scale = _length(key.replace('-', '_'), known)
        if name not in known:
            _warn(f'unknown key "{key}" in [tool.{TOOL_TABLE}.{section}], ignored', path)
            continue
        if name in written_as:
            # the same length written twice in different units
            _warn(
                f'{section}.{name} is set twice, by "{written_as[name]}" and "{key}". Using "{written_as[name]}"',
                path,
            )
            continue
        converted = _coerce(value, hints[name], f'{section}.{key}', path)
        if converted is None:
            continue
        values[name] = converted * scale if scale != 1.0 else converted
        sources[f'{section}.{name}'] = 'pyproject'
        written_as[name] = key

    for name, allowed in CHOICES.items():
        if name in values and values[name] not in allowed:
            _warn(f'{section}.{name} must be one of {", ".join(allowed)}, not "{values.pop(name)}"', path)
            sources[f'{section}.{name}'] = 'default'

    return values, sources


def _coerce(value: Any, target: type, dotted: str, path: Path) -> Any:
    """Return 'value' as 'target', or None if it cannot be."""
    target = _required(target)
    if get_origin(target) is tuple:
        return _strings(value, dotted, path)
    # bool is a subclass of int, so it would otherwise pass an int field silently, and a bool
    # field takes nothing but a bool
    if isinstance(value, bool) != (target is bool) or (target is Path and not isinstance(value, str)):
        _warn(f'{dotted} must be a {target.__name__}, not {type(value).__name__}', path)
        return None
    if target is Path:
        return Path(value)
    if target is float and isinstance(value, int | float):
        return float(value)
    if isinstance(value, target):
        return value
    _warn(f'{dotted} must be a {target.__name__}, not {type(value).__name__}', path)
    return None


def _strings(value: Any, dotted: str, path: Path) -> tuple[str, ...] | None:
    """Return a TOML array of strings as a tuple, or None."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    _warn(f'{dotted} must be a list of strings, not {type(value).__name__}', path)
    return None


def _required(target: Any) -> Any:
    """Return the type inside an 'X | None' annotation, or 'target' unchanged.

    TOML has no null, so a key that is present always carries a value of the wrapped type. None
    means that the key was absent and the default applies.
    """
    arguments = [argument for argument in get_args(target) if argument is not type(None)]
    return arguments[0] if len(arguments) == 1 else target


def _resolve(settings: SettingsT, root: Path) -> SettingsT:
    """Return a copy of a settings object with every path made absolute against 'root'."""
    paths = {
        f.name: root / getattr(settings, f.name)
        for f in fields(settings)
        if isinstance(getattr(settings, f.name), Path)
    }
    return replace(settings, **paths) if paths else settings


def _warn(message: str, path: Path) -> None:
    warnings.warn(f'{path}: {message}', ConfigWarning, stacklevel=3)
