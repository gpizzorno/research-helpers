"""Module to generate a paper's tables and figures from the repository's own data and keep them current."""

from __future__ import annotations

import argparse
import functools
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

from research_helpers import markdown
from research_helpers.latex import check_placement, place
from research_helpers.project import DOCUMENTS_TABLE, PAPER_DOCUMENT, TOOL_TABLE, current_project
from research_helpers.prose import COMMENT

# the decorator hands the emitter back untouched, so it must hand back the *same* type
EmitterT = TypeVar('EmitterT', bound='Callable[[], str | bytes]')

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

    from research_helpers.project import PaperSettings
    from research_helpers.prose import ProseCheck, ProseRegistry

__all__ = [
    'FIGURES',
    'MARKDOWN_FIGURES',
    'MARKDOWN_TABLES',
    'TABLES',
    'Artefact',
    'Document',
    'Drift',
    'Kind',
    'Registry',
]

# the markups of a manuscript
LATEX = 'latex'
MARKDOWN = 'markdown'

LABEL = re.compile(r'\\label\{([^}]*)\}')


def _relative(path: Path, root: Path) -> Path:
    """Return 'path' relative to the project root."""
    return path.relative_to(root) if path.is_relative_to(root) else path


def _first_line(text: str | None) -> str:
    """Return the first line of a docstring."""
    lines = (text or '').strip().splitlines()
    return lines[0] if lines else ''


def _uncommented(text: str) -> str:
    """Return a manuscript's text without the comments."""
    return '\n'.join(COMMENT.sub('', line) for line in text.splitlines())


def _input_reference(directory: str) -> re.Pattern[str]:
    """Match 'input' basenames."""
    return re.compile(r'\\input\{' + re.escape(directory) + r'/([^}]+)\}')


def _graphics_reference(directory: str) -> re.Pattern[str]:
    """Match 'includegraphics' basenames."""
    return re.compile(r'\\includegraphics(?:\[[^\]]*\])?\{' + re.escape(directory) + r'/([^}]+)\}')


def _image_reference(directory: str) -> re.Pattern[str]:
    """Match the basenames of images shown by a Markdown document from a directory of that name, by link or by tag."""
    return re.compile(
        r'(?:!\[[^\]]*\]\(\s*<?|<img\b[^>]*?\bsrc\s*=\s*["\'])(?:[^)\s"\'<>]*/)?'
        + re.escape(directory)
        + r'/([^)\s"\'<>/]+)',
    )


def _float_block(environment: str) -> re.Pattern[str]:
    """Match a float of a given environment."""
    return re.compile(r'\n[ \t]*\\begin\{' + environment + r'\*?\}.*?\\end\{' + environment + r'\*?\}', re.DOTALL)


@dataclass(frozen=True)
class Kind:
    """A kind of generated artefact, and the paper's way of referring to it."""

    name: str  # plural, for messages, e.g. 'tables'
    suffix: str  # file extension including the dot, e.g. '.tex'
    # directory name in the paper's '\input' or '\includegraphics', e.g. 'tables' in '\input{tables/scores}', or
    # the last directory of a Markdown image's path, e.g. 'figures' in '![A curve](results/figures/curve.png)'
    directory: str
    label_prefix: str  # required start of every label of this kind, e.g. 'tab:'
    setting: str  # name of the '~research_helpers.project.PaperSettings' field holding the install directory
    reference: re.Pattern[str]  # matches how the paper pulls one in, capturing the basename (or the label, embedded)
    block: re.Pattern[str] | None  # matches a whole float written by hand, or None where a float has no label to find
    float_is_generated: bool  # whether the emitter produces the float itself, or only the contents of one
    binary: bool = False  # compare and write bytes rather than text
    markup: str = LATEX  # the manuscript's markup, LATEX or MARKDOWN, told by its suffix (markdown.SUFFIXES)
    # installed between two markers inside the manuscript ('research_helpers.markdown'), not as a file of its own
    embedded: bool = False

    def stem(self, label: str) -> str:
        """Return the name of the file written for 'label', without its extension."""
        return label.removeprefix(self.label_prefix)

    def filename(self, label: str) -> str:
        """Return the name of the file written for 'label'."""
        return f'{self.stem(label)}{self.suffix}'

    def referenced(self, paper: str) -> set[str]:
        """Return the stems of the files pulled in by the paper, with the kind's suffix removed."""
        return {name.removesuffix(self.suffix) for name in self.reference.findall(paper)}

    def hand_written(self, paper: str) -> dict[str, str]:
        """Return the floats carried by the paper with no emitter behind them, keyed by label.

        Where the emitter produces the float itself, any literal float is hand-written. Where it
        produces only the contents, a float counts as hand-written when nothing inside it is
        pulled in from this kind's directory.
        """
        found: dict[str, str] = {}
        if self.block is None:
            return found
        for match in self.block.finditer(paper):
            text = match.group(0)
            if not self.float_is_generated and self.reference.search(text):
                continue
            label = LABEL.search(text)
            if label:
                found[label.group(1)] = text
        return found

    def read(self, path: Path) -> str | bytes:
        """Read a built or installed artefact for comparison."""
        return path.read_bytes() if self.binary else path.read_text(encoding='utf-8')

    def write(self, path: Path, content: str | bytes) -> None:
        """Write one artefact, creating the parent directory."""
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding='utf-8')


TABLES = Kind(
    name='tables',
    suffix='.tex',
    directory='tables',
    label_prefix='tab:',
    setting='tables_dir',
    reference=_input_reference('tables'),
    block=_float_block('table'),
    float_is_generated=True,
)

FIGURES = Kind(
    name='figures',
    suffix='.png',
    directory='figures',
    label_prefix='fig:',
    setting='figures_dir',
    reference=_graphics_reference('figures'),
    block=_float_block('figure'),
    float_is_generated=False,
    binary=True,
)

MARKDOWN_TABLES = Kind(
    name='markdown tables',
    suffix='.md',
    directory='tables',
    label_prefix='tab:',
    setting='tables_dir',
    reference=markdown.BEGIN,
    block=None,
    float_is_generated=True,
    markup=MARKDOWN,
    embedded=True,
)

MARKDOWN_FIGURES = Kind(
    name='figures',
    suffix='.png',
    directory='figures',
    label_prefix='fig:',
    setting='figures_dir',
    reference=_image_reference('figures'),
    block=None,
    float_is_generated=False,
    binary=True,
    markup=MARKDOWN,
)


@dataclass(frozen=True)
class Artefact:
    """A registered artefact."""

    label: str
    emitter: Callable[[], str | bytes]
    description: str = ''
    metadata: dict[str, Any] = field(default_factory=dict)  # free-form, for a project's own tooling


class Drift(NamedTuple):
    """The three disagreements possible between a paper and its emitters.

    'missing' is None for a check without a manuscript, made in a repository publishing a document's
    floats but not its source.
    """

    stale: list[str]  # not installed, or installed but no longer matching the emitter's output
    # registered or declared by hand but absent from the paper, or None without a manuscript
    missing: list[str] | None
    # carried by the paper, or installed when there is no manuscript, with no emitter behind it and not
    # declared as made by hand
    ungenerated: list[str]

    def __bool__(self) -> bool:
        """Report whether the paper and the emitters disagree in any of the three defined ways."""
        return bool(self.stale or self.missing or self.ungenerated)


class Registry:
    """The emitters for one kind of artefact and the checks over them."""

    def __init__(self, kind: Kind, placement: Mapping[str, tuple[str, str]] | None = None) -> None:
        """Create an empty registry for artefacts of 'kind'.

        Arguments:
            kind: the kind of artefact, e.g. TABLES.
            placement: for a single-column document, each table's label mapped to its class and position, e.g.
                {'tab:scores': (FULL, TBP)}, from research_helpers.latex. Each emitted float is re-set by
                'latex.place', and the emitters themselves are unchanged. Every table registered needs an entry.

        Raises:
            ValueError: if a placement is given for figures or another kind with its floats written in the paper, if
                an entry is not a class and one of its positions, or if an entry's label lacks the kind's prefix.

        """
        self.kind = kind
        self._artefacts: dict[str, Artefact] = {}
        self._hand_made: dict[str, str] = {}
        self._placement: dict[str, tuple[str, str]] | None = None
        if placement is not None:
            if not kind.float_is_generated:
                msg = (
                    f'{kind.name} cannot be placed, since their floats are written in the paper and only the content '
                    'is generated. Create the registry without a placement'
                )
                raise ValueError(msg)
            for label, where in placement.items():
                check_placement(where)
                if not label.startswith(kind.label_prefix):
                    msg = f'{label!r} in the placement must start with {kind.label_prefix!r}'
                    raise ValueError(msg)
            self._placement = dict(placement)

    def register(
        self,
        label: str,
        *,
        description: str = '',
        **metadata: Any,
    ) -> Callable[[EmitterT], EmitterT]:
        r"""Register the decorated function as the emitter for 'label'.

        Arguments:
            label: the '\\label' cited by the paper for this artefact, e.g. 'tab:scores'. Must carry
                the kind's prefix, since the filename is the label without it.
            description: one line, shown by '--list'.
            **metadata: kept in 'Artefact.metadata', for a project's own use.

        Returns:
            The decorator, which returns the emitter unchanged so it stays directly callable.

        Raises:
            ValueError: if the label is already registered or lacks the kind's prefix, or if the registry places
                its tables and the label has no placement.

        """
        self._check_unclaimed(label)
        if self._placement is not None and label not in self._placement:
            msg = f'{label!r} has no placement, so add it to the mapping with a class and a position'
            raise ValueError(msg)

        def decorator(emitter: EmitterT) -> EmitterT:
            stored: Callable[[], str | bytes] = emitter
            if self._placement is not None:
                where = self._placement[label]

                @functools.wraps(emitter)
                def placed() -> str:
                    content = emitter()
                    if not isinstance(content, str):
                        msg = f'the emitter of {label!r} returned {type(content).__name__}, not a LaTeX float'
                        raise TypeError(msg)
                    return place(content, where)

                stored = placed
            self._artefacts[label] = Artefact(
                label=label,
                emitter=stored,
                description=description or _first_line(emitter.__doc__),
                metadata=metadata,
            )
            return emitter

        return decorator

    def by_hand(self, label: str, *, reason: str) -> None:
        r"""Declare a float carried by the paper on purpose, with no emitter behind it.

        'drift' then reports neither the float nor the file as ungenerated, but reports the declaration
        once the paper carries neither.

        Arguments:
            label: a float written into the paper, by its '\\label', or a file read by the paper,
                by the label that points to the file.
            reason: explanation for the lack of an emitter, e.g. 'drawn by hand', shown by '--list'.

        Raises:
            ValueError: if the label lacks the kind's prefix, or is already registered or declared.

        """
        self._check_unclaimed(label)
        self._hand_made[label] = reason

    @property
    def hand_made(self) -> dict[str, str]:
        """Return the floats declared as made by hand."""
        return dict(self._hand_made)

    def _check_unclaimed(self, label: str) -> None:
        """Refuse a label lacking the kind's prefix, or already registered or declared."""
        if not label.startswith(self.kind.label_prefix):
            msg = (
                f'{label!r} must start with {self.kind.label_prefix!r}, since its file is named after the label '
                'without the prefix'
            )
            raise ValueError(msg)
        if label in self._artefacts:
            existing = getattr(self._artefacts[label].emitter, '__qualname__', 'another emitter')
            msg = f'{label!r} is already registered by {existing}'
            raise ValueError(msg)
        if label in self._hand_made:
            msg = f'{label!r} is already declared as made by hand ({self._hand_made[label]})'
            raise ValueError(msg)

    def __len__(self) -> int:
        """Return the number of artefacts registered."""
        return len(self._artefacts)

    def __iter__(self) -> Iterator[Artefact]:
        """Iterate the artefacts in registration order."""
        return iter(self._artefacts.values())

    def __contains__(self, label: object) -> bool:
        """Report whether 'label' is registered."""
        return label in self._artefacts

    def __getitem__(self, label: str) -> Artefact:
        """Return one artefact by label."""
        return self._artefacts[label]

    @property
    def labels(self) -> list[str]:
        """Return every registered label, in registration order."""
        return list(self._artefacts)

    def build_dir(self, directory: Path | str | None = None) -> Path:
        """Return the build directory, defaulting to the project's."""
        if directory is not None:
            return Path(directory)
        return current_project().paper.build_dir / self.kind.directory

    def install_dir(self, destination: Path | str | None = None) -> Path:
        """Return the directory read by the paper for artefacts, defaulting to the project's setting."""
        if destination is not None:
            return Path(destination)
        return Path(getattr(current_project().paper, self.kind.setting))

    def write_all(self, directory: Path | str | None = None) -> list[Path]:
        """Build every artefact into 'directory', one file per label, and return the paths."""
        target = self.build_dir(directory)
        written = []
        for artefact in self:
            path = target / self.kind.filename(artefact.label)
            self.kind.write(path, artefact.emitter())
            written.append(path)
        return written

    def install(
        self,
        destination: Path | str | None = None,
        source: Path | str | None = None,
    ) -> list[Path]:
        """Copy built artefacts to the directory read by the paper.

        An embedded kind (MARKDOWN_TABLES) is installed into the blocks of its manuscript instead: only the text
        between each table's markers changes, and the manuscript is written once, through a temporary file, or not at
        all if its markers do not pair or it is already current.

        Arguments:
            destination: the directory read by the paper, or for an embedded kind the manuscript. Defaults to the
                project's setting, or the paper's manuscript.
            source: the build directory. Defaults to the project's.

        Returns:
            The paths written: for an embedded kind, the manuscript if it changed.

        Raises:
            FileNotFoundError: if an artefact has not been built, or an embedded kind's manuscript is not there.
            ValueError: if an embedded kind's manuscript is not Markdown, or its markers do not pair.

        """
        built = self.build_dir(source)
        if self.kind.embedded:
            return self._embed(self._host(destination), built)
        target = self.install_dir(destination)
        target.mkdir(parents=True, exist_ok=True)

        copied = []
        for artefact in self:
            origin = built / self.kind.filename(artefact.label)
            if not origin.exists():
                msg = f'{origin} does not exist. Build the {self.kind.name} before installing them'
                raise FileNotFoundError(msg)
            path = target / origin.name
            if path.resolve() == origin.resolve():
                continue  # already in the directory read by the paper
            shutil.copyfile(origin, path)
            copied.append(path)
        return copied

    def _host(self, given: Path | str | None) -> Path:
        """Return the manuscript holding an embedded kind's blocks: the one given, or else the paper's."""
        if given is not None:
            return Path(given)
        paper = current_project().paper
        if not paper.manuscript:
            msg = (
                f'the {self.kind.name} are installed into the blocks of a manuscript, and the paper has none: '
                f"install them through the Document that carries them, e.g. Document('readme', registry).main()"
            )
            raise FileNotFoundError(msg)
        return paper.main

    def _embed(self, host: Path, built: Path) -> list[Path]:
        """Write each built artefact into its block in the manuscript, and return the manuscript if it changed."""
        text = _manuscript_text(host, self.kind)
        contents = {}
        for artefact in self:
            origin = built / self.kind.filename(artefact.label)
            if not origin.exists():
                msg = f'{origin} does not exist. Build the {self.kind.name} before installing them'
                raise FileNotFoundError(msg)
            contents[artefact.label] = origin.read_text(encoding='utf-8')
        updated = markdown.embed(text, contents)
        if updated == text:
            return []
        _replace(host, updated)
        return [host]

    def drift(
        self,
        paper: Path | str | None = None,
        destination: Path | str | None = None,
        *,
        manuscript: bool | None = None,
    ) -> Drift:
        """Compare the artefacts carried by the paper with those produced by the emitters.

        Arguments:
            paper: the manuscript. Defaults to the project's 'paper.main'.
            destination: the directory read by the paper. Defaults to the project's setting.
            manuscript: whether there is a manuscript to read. Defaults to True if 'paper' is given,
                and otherwise to the project's 'paper.manuscript'.

        Returns:
            The three ways they disagree, falsy when they agree.

        Raises:
            FileNotFoundError: if a manuscript is expected and is not there.
            ValueError: if 'paper' is given while 'manuscript' is False, if the kind is embedded and there is no
                manuscript, if the manuscript's markup is not the kind's, or if an embedded kind's markers do not pair.

        """
        if manuscript is None:
            manuscript = paper is not None or current_project().paper.manuscript
        elif not manuscript and paper is not None:
            msg = f'{paper} was given as the manuscript, but manuscript=False says there is none'
            raise ValueError(msg)
        target = self.install_dir(destination)
        if not manuscript:
            if self.kind.embedded:
                msg = (
                    f'the {self.kind.name} live in the blocks of a manuscript, and there is none to check: '
                    "set the document's main to the Markdown file carrying them"
                )
                raise ValueError(msg)
            return self._against_installed(target)

        source = Path(paper) if paper is not None else current_project().paper.main
        if not source.exists():
            msg = (
                f'no manuscript at {source}, so there is nothing to check against. '
                f'Set paper.main under [tool.{TOOL_TABLE}.paper], or, if this repository publishes '
                f"the paper's floats without its source, manuscript = false in the same table."
            )
            raise FileNotFoundError(msg)
        raw = _manuscript_text(source, self.kind)
        if self.kind.embedded:
            return self._against_blocks(raw)
        text = _uncommented(raw) if self.kind.markup == LATEX else markdown.visible(raw)
        referenced = self.kind.referenced(text)
        written_in = set(self.kind.hand_written(text))

        stale, missing = [], []
        for artefact in self:
            stem = self.kind.stem(artefact.label)
            if stem not in referenced:
                missing.append(artefact.label)
                continue
            installed = target / self.kind.filename(artefact.label)
            if not installed.exists() or self.kind.read(installed) != artefact.emitter():
                stale.append(artefact.label)

        emitted = {self.kind.stem(label) for label in self._artefacts}
        read_unemitted = {self.kind.label_prefix + stem for stem in referenced if stem not in emitted}
        missing += [
            label for label in self._hand_made if label not in written_in and self.kind.stem(label) not in referenced
        ]
        ungenerated = sorted((written_in | read_unemitted) - set(self._hand_made))
        return Drift(stale=stale, missing=missing, ungenerated=ungenerated)

    def _against_blocks(self, text: str) -> Drift:
        """Compare every registered artefact with its block in the manuscript, for an embedded kind."""
        found = markdown.blocks(text)
        stale, missing = [], []
        for artefact in self:
            if artefact.label not in found:
                missing.append(artefact.label)
            elif not markdown.same(found[artefact.label].content, str(artefact.emitter())):
                stale.append(artefact.label)
        missing += [label for label in self._hand_made if label not in found]
        ungenerated = [label for label in found if label not in self and label not in self._hand_made]
        return Drift(stale=stale, missing=missing, ungenerated=ungenerated)

    def _against_installed(self, target: Path) -> Drift:
        """Compare every registered artefact with its installed copy, for a check without a manuscript."""
        stale = []
        for artefact in self:
            installed = target / self.kind.filename(artefact.label)
            if not installed.exists() or self.kind.read(installed) != artefact.emitter():
                stale.append(artefact.label)

        # 'write_all' never removes a file left without an emitter, and nothing re-renders one
        files = sorted(target.glob(f'*{self.kind.suffix}')) if target.is_dir() else []
        installed_labels = [
            self.kind.label_prefix + path.name.removesuffix(self.kind.suffix)
            for path in files
            if path.is_file() and not path.name.startswith('.')
        ]
        unemitted = [label for label in installed_labels if label not in self and label not in self._hand_made]
        return Drift(stale=stale, missing=None, ungenerated=unemitted)

    def report(
        self,
        found: Drift,
        document: str = PAPER_DOCUMENT,
        *,
        destination: Path | str | None = None,
    ) -> str:
        """Return a description of the drift found.

        Arguments:
            found: the result of 'drift'.
            document: the document's name, used in the message.
            destination: the directory of the installed copies, included in the message if there
                is no manuscript to check against.

        """
        lines = _findings(self, found, document, destination)
        if found.missing is None:
            lines.append(_unchecked(document))
        return '\n'.join(lines) + '\n'

    def main(self, argv: list[str] | None = None) -> int:
        """Run the build command line.

        Arguments:
            argv: command line arguments, or None to read 'sys.argv'.

        Returns:
            A process exit status: 0 on success, 1 if '--check' found drift or could not read the manuscript.

        """
        parser = argparse.ArgumentParser(description=f"Generate the paper's {self.kind.name}.")
        parser.add_argument(
            '--install',
            nargs='?',
            const='',
            metavar='DIR',
            help='after building, copy into DIR (default: the directory read by the paper)',
        )
        parser.add_argument(
            '--check',
            action='store_true',
            help='do not rebuild, report whether the paper is current',
        )
        parser.add_argument('--list', action='store_true', help='list the registered artefacts')
        args = parser.parse_args(argv)

        if args.list:
            self._list()
            return 0

        root = current_project().root
        if args.check:
            try:
                found = self.drift()
            except (FileNotFoundError, ValueError) as error:
                print(error, file=sys.stderr)
                return 1
            print(self.report(found, destination=_relative(self.install_dir(), root)), end='')
            return 1 if found else 0

        for path in self.write_all():
            print(f'wrote {_relative(path, root)}')

        if args.install is not None:
            try:
                installed = self.install(args.install or None)
            except (FileNotFoundError, ValueError) as error:
                print(error, file=sys.stderr)
                return 1
            for path in installed:
                print(f'installed {_relative(path, root)}')
            if len(self) and not installed:
                print(_nothing_installed(self.kind.name, embedded=self.kind.embedded))
        return 0

    def _list(self) -> None:
        """Print the registered artefacts, and those declared made by hand."""
        width = max((len(label) for label in [*self.labels, *self._hand_made]), default=0)
        for artefact in self:
            print(f'  {artefact.label:<{width}}  {artefact.description}')
        for label, reason in self._hand_made.items():
            print(f'  {label:<{width}}  made by hand: {reason}')


MARKUP_NAMES = {LATEX: 'LaTeX', MARKDOWN: 'Markdown'}
FITTING_KINDS = {LATEX: 'TABLES or FIGURES', MARKDOWN: 'MARKDOWN_TABLES or MARKDOWN_FIGURES'}


def _manuscript_text(path: Path, kind: Kind) -> str:
    """Read a manuscript as written, its line endings kept, refusing one in another markup than the kind's."""
    markup = MARKDOWN if markdown.is_markdown(path) else LATEX
    if markup != kind.markup:
        msg = (
            f'{path} is {MARKUP_NAMES[markup]}, but its registry holds {kind.name} for {MARKUP_NAMES[kind.markup]}: '
            f'give the document a registry of {FITTING_KINDS[markup]}'
        )
        raise ValueError(msg)
    if not path.exists():
        msg = f"no manuscript at {path}, so there is nowhere to install the {kind.name}: set the document's main"
        raise FileNotFoundError(msg)
    with path.open(encoding='utf-8', newline='') as handle:
        return handle.read()


def _replace(path: Path, text: str) -> None:
    """Write a file in one step, through a temporary file beside it, keeping its permissions."""
    with tempfile.NamedTemporaryFile(
        'w',
        encoding='utf-8',
        newline='',
        dir=path.parent,
        prefix=f'.{path.name}.',
        delete=False,
    ) as handle:
        handle.write(text)
    temporary = Path(handle.name)
    try:
        shutil.copymode(path, temporary)
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _nothing_installed(name: str, *, embedded: bool) -> str:
    """Return the line printed when an install writes nothing."""
    if embedded:
        return f'nothing to install: every block of the {name} is current'
    return f'nothing to install: the {name} are read from where they are built'


def _findings(registry: Registry, found: Drift, document: str, destination: Path | str | None) -> list[str]:
    """Describe the drift found in a registry, a line for each type of drift and one for the remedies.

    For a check without a manuscript ('found.missing' is None), the lines refer to the installed copies,
    in 'destination' if it is given.
    """
    kind = registry.kind
    no_manuscript = found.missing is None
    if destination is not None:
        copies, behind, extra = f'their copies in {destination}', f'{destination} is', f'in {destination}'
        copy = f'its copy in {destination}'
    else:
        copies, behind, extra = 'their installed copies', 'the installed copies are', 'installed'
        copy = 'its installed copy'

    if not found:
        one = len(registry) == 1
        subject = f'the one {kind.name.removesuffix("s")}' if one else f'all {len(registry)} {kind.name}'
        if no_manuscript:
            return [f'OK: {subject} matches {copy}' if one else f'OK: {subject} match {copies}']
        return [f'OK: {subject} in the {document} {"is" if one else "are"} current']

    declared = [label for label in found.missing or [] if label in registry.hand_made]
    emitted = [label for label in found.missing or [] if label not in registry.hand_made]
    lines = []
    if found.stale:
        where = behind if no_manuscript else f'the {document} is'
        lines.append(f'stale, {where} behind the data: {", ".join(found.stale)}')
    if emitted:
        unused = (
            f'registered but with no block in the {document}'
            if kind.embedded
            else f'emitted but never used by the {document}'
        )
        lines.append(f'{unused}: {", ".join(emitted)}')
    if declared:
        lines.append(f'declared as made by hand, but not in the {document}: {", ".join(declared)}')
    if found.ungenerated:
        where = f'{extra} with no emitter' if no_manuscript else f'in the {document} with no emitter behind it'
        lines.append(f'{where}: {", ".join(found.ungenerated)}')
    lines.append('to fix: ' + ', then '.join(_remedies(kind, found, document, emitted=emitted, declared=declared)))
    return lines


def _remedies(kind: Kind, found: Drift, document: str, *, emitted: list[str], declared: list[str]) -> list[str]:
    """Suggest a remedy for each type of drift found, and none for a type not found."""
    remedies = []
    if found.stale:
        remedies.append(f'rebuild and install the {kind.name}')
    if found.missing is None and found.ungenerated:
        remedies.append('delete the files without an emitter, or declare them made by hand')
    elif found.ungenerated:
        remedies.append(f'edit the {document}, or give each of those floats an emitter or a by_hand declaration')
    elif emitted and not kind.embedded:
        remedies.append(f'edit the {document}')
    if emitted and kind.embedded:
        first = emitted[0]
        remedies.append(
            f"add each one's markers to the {document}, e.g. {markdown.begin_marker(first)} and "
            f'{markdown.end_marker(first)}',
        )
    if declared:
        remedies.append(f'drop the declarations no longer needed by the {document}')
    return remedies


def _unchecked(document: str, *, prose: bool = False) -> str:
    """Return the line listing the checks skipped without a manuscript."""
    unanswered = [f'whether the {document} uses each artefact', 'whether it carries any float written in by hand']
    if prose:
        unanswered.append('the numbers stated in its prose')
    return 'not checked without the manuscript: ' + _series(unanswered)


def _series(items: list[str]) -> str:
    """Join items as a series, with the serial comma."""
    *head, last = items
    if len(head) > 1:
        return ', '.join(head) + ', and ' + last
    return ' and '.join([*head, last])


def _setting(name: str, key: str) -> str:
    """Return a setting of a document and the table it is set in, for messages."""
    if name == PAPER_DOCUMENT:
        return f'paper.{key} under [tool.{TOOL_TABLE}.paper]'
    return f'{DOCUMENTS_TABLE}.{name}.{key} under [tool.{TOOL_TABLE}.{DOCUMENTS_TABLE}.{name}]'


class Document:
    """One document, the registries of its artefacts, and the checks over them.

    A project with one paper can use its registries directly. A project with a second document (a
    technical note, a supplement, or the second half of a split paper) gives each document its own
    registries and a 'Document' instance, so that each is built into its own directories and
    checked against its own manuscript:

        paper = Document('paper', tables, figures, prose=prose)
        note = Document('note', note_tables, note_figures, prose=prose)

    A float carried by both documents is registered in the registries of each. The decorator returns
    the emitter unchanged, so the decorators stack. A prose registry may be shared, since each document checks
    only the entries it prints.
    """

    def __init__(
        self,
        name: str,
        *registries: Registry,
        prose: ProseRegistry | None = None,
        settings: PaperSettings | None = None,
    ) -> None:
        """Group elements carried by a document.

        Arguments:
            name: the document's name: 'paper', or a name under '[tool.research-helpers.documents]'.
            *registries: its artefact registries, at most one of each kind.
            prose: the registry of numbers stated in prose, if any.
            settings: the document's paths and geometry, overriding the project's wiring.

        Raises:
            ValueError: if two registries are of the same kind.

        """
        kinds = [registry.kind.name for registry in registries]
        repeated = sorted({kind for kind in kinds if kinds.count(kind) > 1})
        if repeated:
            msg = (
                f'the {name} has more than one registry of {", ".join(repeated)}. Pass one registry of each kind, '
                'since each kind has one directory'
            )
            raise ValueError(msg)
        self.name = name
        self.registries = tuple(registries)
        self.prose = prose
        self._settings = settings

    @property
    def settings(self) -> PaperSettings:
        """Return the document's paths and geometry."""
        return self._settings if self._settings is not None else current_project().document(self.name)

    def build_dir(self, registry: Registry) -> Path:
        """Return the build directory of a registry's artefacts."""
        return self.settings.build_dir / registry.kind.directory

    def install_dir(self, registry: Registry) -> Path:
        """Return the directory read by the document for a registry's artefacts."""
        return Path(getattr(self.settings, registry.kind.setting))

    def write_all(self) -> list[Path]:
        """Build every artefact of every registry, and return the paths."""
        return [path for registry in self.registries for path in registry.write_all(self.build_dir(registry))]

    def install(self) -> list[Path]:
        """Copy every built artefact to the directory read by the document, or into its block, and return the paths."""
        return [
            path
            for registry in self.registries
            for path in registry.install(
                self.manuscript() if registry.kind.embedded else self.install_dir(registry),
                self.build_dir(registry),
            )
        ]

    def manuscript(self) -> Path:
        """Return the manuscript.

        Raises:
            FileNotFoundError: if it does not exist, or the document is configured without one.

        """
        settings = self.settings
        if not settings.manuscript:
            msg = (
                f'the {self.name} is configured without a manuscript '
                f'({_setting(self.name, "manuscript")} is false), so there is none to read. If the source is in this '
                f'repository, set {_setting(self.name, "manuscript")} to true and {_setting(self.name, "main")} to its path'
            )
            raise FileNotFoundError(msg)
        main = settings.main
        if not main.exists():
            msg = (
                f'no manuscript at {main}, so there is nothing to check the {self.name} against. '
                f'Set {_setting(self.name, "main")}, or, if this repository publishes the '
                f"{self.name}'s floats without its source, manuscript = false in the same table."
            )
            raise FileNotFoundError(msg)
        return main

    def drift(self) -> dict[str, Drift]:
        """Compare the manuscript against every registry by kind.

        A document configured without a manuscript has each artefact compared with its installed
        copy instead (see 'Drift').
        """
        if not self.settings.manuscript:
            return {
                registry.kind.name: registry.drift(destination=self.install_dir(registry), manuscript=False)
                for registry in self.registries
            }
        main = self.manuscript()
        return {registry.kind.name: registry.drift(main, self.install_dir(registry)) for registry in self.registries}

    def check_prose(self) -> ProseCheck | None:
        """Check the numbers stated in this document's prose.

        Returns:
            The check's findings, or None if the document has no prose registry or no manuscript.

        """
        if self.prose is None or not self.settings.manuscript:
            return None
        return self.prose.check({self.name: self.manuscript()}, document=self.name)

    def report(self, drift: dict[str, Drift], prose: ProseCheck | None = None) -> str:
        """Return a description of everything that drifted, and of anything left unchecked."""
        root = current_project().root
        lines = [
            line
            for registry in self.registries
            if registry.kind.name in drift
            for line in _findings(
                registry,
                drift[registry.kind.name],
                self.name,
                _relative(self.install_dir(registry), root),
            )
        ]
        if not self.settings.manuscript:
            lines.append(_unchecked(self.name, prose=self.prose is not None))
        text = ''.join(f'{line}\n' for line in lines)
        if prose is not None and self.prose is not None:
            text += self.prose.report(prose)
        return text

    def main(self, argv: list[str] | None = None) -> int:
        """Run the document's command line.

        Arguments:
            argv: command line arguments, or None to read 'sys.argv'.

        Returns:
            A process exit status: 0 on success, 1 if '--check' found anything or could not read the manuscript.

        """
        parser = argparse.ArgumentParser(description=f'Generate and check the artefacts carried by the {self.name}.')
        parser.add_argument(
            '--install',
            action='store_true',
            help=f'after building, copy to the directory read by the {self.name}',
        )
        parser.add_argument(
            '--check',
            action='store_true',
            help=f'do not rebuild, report whether the {self.name} is current',
        )
        parser.add_argument('--list', action='store_true', help='list the registered artefacts')
        args = parser.parse_args(argv)

        if args.list:
            self._list()
            return 0

        if args.check:
            try:
                drift = self.drift()
                prose = self.check_prose()
            except (FileNotFoundError, KeyError, ValueError) as error:
                print(error.args[0] if error.args else error, file=sys.stderr)
                return 1
            print(self.report(drift, prose), end='')
            return 1 if any(drift.values()) or prose else 0

        root = current_project().root
        for path in self.write_all():
            print(f'wrote {_relative(path, root)}')
        if args.install:
            try:
                installed = self.install()
            except (FileNotFoundError, KeyError, ValueError) as error:
                print(error.args[0] if error.args else error, file=sys.stderr)
                return 1
            for path in installed:
                print(f'installed {_relative(path, root)}')
            if not installed and any(len(registry) for registry in self.registries):
                embedded = any(registry.kind.embedded for registry in self.registries)
                reads = f'nothing to install: the {self.name} reads its artefacts from where they are built'
                print(f'nothing to install: the {self.name} is current' if embedded else reads)
        return 0

    def _list(self) -> None:
        """Print the registered artefacts, by kind."""
        entries = [entry for entry in self.prose or () if entry.document == self.name]
        labels = [artefact.label for registry in self.registries for artefact in registry]
        width = max((len(label) for label in labels + [entry.key for entry in entries]), default=0)
        for registry in self.registries:
            print(f'{registry.kind.name}:')
            for artefact in registry:
                print(f'  {artefact.label:<{width}}  {artefact.description}')
        if entries:
            print('prose:')
            for entry in entries:
                print(f'  {entry.key:<{width}}  {entry.section}')
