"""Result files read by emitters, each mapped to the command producing it.

When a result file is missing, an emitter trying to read it fails with an error stating the command needed to
produce it, rather than with a bare FileNotFoundError. The mapping also records the command behind each result file, and so
the provenance of the numbers drawn from it.
"""

from __future__ import annotations

import gzip
import json
import shlex
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any

from research_helpers.project import current_project

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ['GZIPPED_JSON', 'JSON', 'SCRIPT_SUFFIXES', 'MissingResultError', 'Results']

# suffixes parsed by 'read', longer first
GZIPPED_JSON = '.json.gz'
JSON = '.json'

# suffixes indicating a script
SCRIPT_SUFFIXES = ('.py', '.sh', '.sbatch')


class MissingResultError(FileNotFoundError):
    """A result file is missing.

    The message states the command needed to produce it or, when none is registered, how to register one.
    """

    def __init__(self, message: str, *, path: Path | None = None, command: str | None = None) -> None:
        """Record the details of a missing result file.

        Arguments:
            message: the error message describing the missing result file.
            path: the missing file.
            command: the command registered for it, or None if none is registered.

        """
        super().__init__(message)
        self.path = path
        self.command = command


class Results:
    """A directory of result files, with the command needed to produce each one."""

    def __init__(self, directory: Path | str, producers: Mapping[str, str] | None = None) -> None:
        """Create a registry of result files.

        Arguments:
            directory: location of the result files, relative to the project root unless absolute.
            producers: file names mapped to their commands, registered through 'register'.

        Raises:
            ValueError: like 'register', for any of the producers.

        """
        self._directory = Path(directory)
        self._producers: dict[str, str] = {}
        for name, command in (producers or {}).items():
            self.register(name, command)

    @property
    def directory(self) -> Path:
        """Return the directory, made absolute against the project root if it was given relative."""
        if self._directory.is_absolute():
            return self._directory
        return current_project().root / self._directory

    @property
    def producers(self) -> dict[str, str]:
        """Return each registered file name alongside the command needed to produce it."""
        return dict(self._producers)

    def register(self, name: str, command: str) -> None:
        """Record the command needed to produce a result file.

        Arguments:
            name: the file's path inside the directory, e.g. 'damping.json'.
            command: the command that needs to be typed from the project root, e.g.
                'python scripts/eval_damping.py --out runs/damping.json'. A trailing '# comment' is allowed.

        Raises:
            ValueError: if the name is absolute or leaves the directory, if it is already registered, or if the
                command is empty or cannot be split into words.

        """
        pure = PurePath(name)
        if not name or pure.is_absolute() or '..' in pure.parts:
            msg = f'{name!r} must be a path inside the results directory, such as "damping.json"'
            raise ValueError(msg)
        if name in self._producers:
            msg = f'{name!r} is already registered, produced by {self._producers[name]!r}'
            raise ValueError(msg)
        _words(command)
        self._producers[name] = command

    def path(self, name: str) -> Path:
        """Return a result file's path, after checking that it exists.

        For files not parsed by 'read', such as a Parquet table.

        Arguments:
            name: the file's path inside the directory.

        Returns:
            The absolute path.

        Raises:
            MissingResultError: if the file is missing, stating the command needed to produce it.

        """
        path = self.directory / name
        if not path.exists():
            raise self._missing(path, self._producers.get(name))
        return path

    def read(self, name: str) -> Any:
        """Read a JSON or gzipped JSON result file, parsed according to its suffix.

        Arguments:
            name: the file's path inside the directory, ending in '.json' or '.json.gz'.

        Returns:
            The parsed JSON.

        Raises:
            ValueError: if the name has another suffix. Such a file is opened through 'path'.
            MissingResultError: if the file is missing, stating the command needed to produce it.

        """
        if name.endswith(GZIPPED_JSON):
            with gzip.open(self.path(name), 'rt', encoding='utf-8') as handle:
                return json.load(handle)
        if name.endswith(JSON):
            return json.loads(self.path(name).read_text(encoding='utf-8'))
        msg = f'read() parses {JSON} and {GZIPPED_JSON} files only, so open {name!r} through path()'
        raise ValueError(msg)

    def scripts(self) -> list[str]:
        """Return every script in the registered commands, sorted.

        A word in a command counts as a script if the word ends in one of 'SCRIPT_SUFFIXES'. A module run with
        'python -m' is not counted.
        """
        words = (word for command in self._producers.values() for word in _words(command))
        return sorted({word for word in words if word.endswith(SCRIPT_SUFFIXES)})

    def missing_scripts(self, root: Path | str | None = None) -> list[str]:
        """Return the scripts in the registered commands that are missing from the repository, sorted.

        Arguments:
            root: the working directory of the commands, the project root by default.

        Returns:
            The scripts, spelled as in the commands.

        """
        base = Path(root) if root is not None else current_project().root
        return [script for script in self.scripts() if not (base / script).exists()]

    def _missing(self, path: Path, command: str | None) -> MissingResultError:
        """Build the error for a missing file, including the command needed to produce it."""
        root = current_project().root
        shown = path.relative_to(root) if path.is_relative_to(root) else path
        if command is None:
            msg = (
                f'{shown} not found, and no command is registered for it. '
                'Register the command needed to produce it with Results.register.'
            )
        else:
            msg = f'{shown} not found. To produce it, run:\n    {command}'
        return MissingResultError(msg, path=path, command=command)


def _words(command: str) -> list[str]:
    """Split a command into shell words, dropping a trailing comment."""
    try:
        words = shlex.split(command, comments=True)
    except ValueError as error:
        msg = (
            f'cannot split the command {command!r} into shell words ({error}), so close every quotation and drop '
            'or escape a trailing backslash'
        )
        raise ValueError(msg) from error
    if not words:
        msg = f'the command {command!r} holds nothing to run, so give the command producing the file'
        raise ValueError(msg)
    return words
