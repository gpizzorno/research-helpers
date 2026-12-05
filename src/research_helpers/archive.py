"""Byte-reproducible archives and checksums for data deposits and submissions, and the local side of a fetch.

'write_archive' writes a gzipped tar with bytes depending only on its members, and 'dist' assembles the files of a
deposit under their public names with one 'SHA256SUMS'. 'unpack' places an archive's members after checking each,
and 'verify_checksums' finds the files missing from a folder or differing from their recorded digests. Nothing here
reads the network: 'research_helpers.zenodo' downloads.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

__all__ = [
    'CHECKSUMS_NAME',
    'EPOCH',
    'Verification',
    'archive_directory',
    'digest',
    'dist',
    'member_checksums',
    'normalise',
    'read_checksums',
    'unpack',
    'verify_checksums',
    'write_archive',
    'write_checksums',
]

# the timestamp carried by every member and by the gzip header
# zero rather than 'now', so a rebuild of unchanged content produces an unchanged file
EPOCH = 0

DEFAULT_ALGORITHM = 'sha256'
DEFAULT_COMPRESS_LEVEL = 6

FILE_MODE = 0o644
DIRECTORY_MODE = 0o755

# 1 MB, so a large deposit is not read into memory to be hashed
BLOCK = 1 << 20

# the checksum file of a deposit, recording every file uploaded beside it
CHECKSUMS_NAME = 'SHA256SUMS'

# appended to an archive's name while it is written
PARTIAL_SUFFIX = '.partial'


def digest(path: Path | str, algorithm: str = DEFAULT_ALGORITHM) -> str:
    """Return the hex digest of a file, read in blocks.

    Arguments:
        path: the file to hash.
        algorithm: any name accepted by 'hashlib.new'.

    Returns:
        The digest, as hex.

    """
    hasher = hashlib.new(algorithm)
    with Path(path).open('rb') as handle:
        while block := handle.read(BLOCK):
            hasher.update(block)
    return hasher.hexdigest()


def normalise(info: tarfile.TarInfo, mtime: int = EPOCH) -> tarfile.TarInfo:
    """Strip host-specific metadata from an archive member.

    Arguments:
        info: the member to normalize, modified in place.
        mtime: the timestamp to record.

    Returns:
        The member.

    """
    info.mtime = mtime
    info.uid = info.gid = 0
    info.uname = info.gname = ''
    info.mode = DIRECTORY_MODE if info.isdir() else FILE_MODE
    return info


def write_archive(
    archive: Path | str,
    members: Mapping[str, Path | str],
    *,
    mtime: int = EPOCH,
    compress_level: int = DEFAULT_COMPRESS_LEVEL,
    verify: bool = False,
) -> Path:
    """Write a gzipped tar with bytes depending only on its contents and member names.

    The archive is written beside its target and renamed over it, so that a hard link to the old archive, such as one
    made by 'dist', keeps the old bytes rather than taking half-written ones.

    Arguments:
        archive: the path written to.
        members: each file's path inside the archive, to the file on disk.
        mtime: the timestamp recorded for every member and in the gzip header.
        compress_level: pinned, since it changes the bytes.
        verify: read every member back and compare it with its source before the rename.

    Returns:
        The archive written.

    Raises:
        ValueError: with 'verify', if a member differs from its source, or the archive holds a member other than the
            files given. The target is then left unchanged.

    """
    target = Path(archive)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + PARTIAL_SUFFIX)
    partial.unlink(missing_ok=True)  # a fresh file, never one linked elsewhere
    try:
        with (
            partial.open('wb') as raw,
            # filename='' keeps the source name out of the gzip header, mtime keeps the clock out
            gzip.GzipFile(filename='', mode='wb', compresslevel=compress_level, fileobj=raw, mtime=mtime) as compressed,
            # GNU_FORMAT rather than the default, which varies between Python versions
            tarfile.open(fileobj=compressed, mode='w', format=tarfile.GNU_FORMAT) as tar,
        ):
            for name in sorted(members):
                tar.add(Path(members[name]), arcname=name, filter=lambda info: normalise(info, mtime))
        if verify:
            _read_back(partial, _files(members), target.name)
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return target


def _files(members: Mapping[str, Path | str]) -> dict[str, Path]:
    """Return every file held by an archive of 'members', by its name inside the archive, a directory's included."""
    files = {}
    for name, source in members.items():
        path = Path(source)
        if path.is_dir():
            for inner in sorted(path.rglob('*')):
                if inner.is_file():
                    files[f'{name}/{inner.relative_to(path).as_posix()}'] = inner
        else:
            files[name] = path
    return files


def _read_back(archive: Path, files: Mapping[str, Path], shown: str) -> None:
    """Compare every file of an archive with its source.

    Raises:
        ValueError: if a member is not a file or a directory, is not one of 'files', or differs from its source, or
            if a file is not in the archive.

    """
    seen = set()
    with tarfile.open(archive, 'r:gz') as tar:
        for info in tar:
            if info.isdir():
                continue
            source = files.get(info.name)
            if source is None or not info.isfile():
                msg = f'{shown}: unexpected member {info.name}'
                raise ValueError(msg)
            handle = tar.extractfile(info)
            if handle is None or _hash(handle) != digest(source):
                msg = f'{shown}: {info.name} differs from {source}'
                raise ValueError(msg)
            seen.add(info.name)
    if absent := sorted(set(files) - seen):
        msg = f'{shown}: {len(absent)} files not in the archive, first {absent[0]}'
        raise ValueError(msg)


def _hash(handle: IO[bytes], algorithm: str = DEFAULT_ALGORITHM) -> str:
    """Return the hex digest of an open binary stream, read in blocks."""
    hasher = hashlib.new(algorithm)
    while block := handle.read(BLOCK):
        hasher.update(block)
    return hasher.hexdigest()


def archive_directory(
    archive: Path | str,
    source: Path | str,
    *,
    mtime: int = EPOCH,
    compress_level: int = DEFAULT_COMPRESS_LEVEL,
    verify: bool = False,
) -> Path:
    """Write every file under 'source' to a reproducible archive, each file under its path relative to 'source'.

    Arguments:
        archive: the path written to.
        source: the directory to pack.
        mtime: the timestamp recorded for every member and in the gzip header.
        compress_level: pinned, since it changes the bytes.
        verify: read every member back and compare it with its source before the archive replaces its target.

    Returns:
        The archive written.

    """
    directory = Path(source)
    members = {str(path.relative_to(directory)): path for path in directory.rglob('*') if path.is_file()}
    return write_archive(archive, members, mtime=mtime, compress_level=compress_level, verify=verify)


def write_checksums(
    paths: Iterable[Path | str],
    destination: Path | str,
    algorithm: str = DEFAULT_ALGORITHM,
) -> Path:
    """Write a checksum file in the format read by 'shasum -c' and 'sha256sum -c'.

    Names are written relative to the checksum file's folder, the working directory of a verifier, and a file
    outside that folder by its bare name::

        cd dist && shasum -a 256 -c SHA256SUMS

    Arguments:
        paths: the files to record.
        destination: the checksum file to write, e.g. 'dist/SHA256SUMS'.
        algorithm: any name accepted by 'hashlib.new'.

    Returns:
        The checksum file written.

    """
    target = Path(destination)
    base = target.parent
    entries = {}
    for item in paths:
        path = Path(item)
        name = str(path.relative_to(base)) if path.is_relative_to(base) else path.name
        entries[name] = digest(path, algorithm)
    return _write_entries(target, entries)


def _write_entries(target: Path, entries: Mapping[str, str]) -> Path:
    """Write names and digests as a checksum file, sorted by name."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(''.join(f'{entries[name]}  {name}\n' for name in sorted(entries)), encoding='utf-8')
    return target


def read_checksums(path: Path | str) -> dict[str, str]:
    """Read a checksum file in the format written by 'write_checksums' and 'shasum'.

    Arguments:
        path: the checksum file.

    Returns:
        Each name with its digest, in the file's order.

    """
    entries = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        value, _, name = line.partition('  ')
        if value and name:
            entries[name.strip()] = value.strip()
    return entries


@dataclass(frozen=True)
class Verification:
    """The files of a checksum list missing from a folder, and those present with other bytes."""

    missing: list[str] = field(default_factory=list)
    differing: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Report whether every file is present with its recorded bytes."""
        return not self.missing and not self.differing


def verify_checksums(
    checksums: Path | str | Mapping[str, str],
    folder: Path | str | None = None,
    algorithm: str = DEFAULT_ALGORITHM,
) -> Verification:
    """Check the files of a checksum list against their recorded digests.

    Arguments:
        checksums: a checksum file, or each name with its digest.
        folder: the base folder of the relative names. Defaults to the checksum file's.
        algorithm: the algorithm of the recorded digests.

    Returns:
        The names missing from the folder, and those present with other bytes, each sorted.

    Raises:
        ValueError: if the checksums are given as a mapping without a folder.

    """
    if isinstance(checksums, str | Path):
        entries, base = read_checksums(checksums), Path(folder) if folder is not None else Path(checksums).parent
    elif folder is None:
        msg = 'checksums given as a mapping need the base folder of their names'
        raise ValueError(msg)
    else:
        entries, base = dict(checksums), Path(folder)
    missing, differing = [], []
    for name, value in sorted(entries.items()):
        path = base / name
        if not path.is_file():
            missing.append(name)
        elif digest(path, algorithm) != value:
            differing.append(name)
    return Verification(missing=missing, differing=differing)


def member_checksums(archive: Path | str, destination: Path | str, algorithm: str = DEFAULT_ALGORITHM) -> Path:
    """Write a checksum file of an archive's members, named as inside the archive.

    Published beside the archive, it lets a reader check, or complete, a partial set of its files without downloading
    the archive again ('verify_checksums', 'unpack').

    Arguments:
        archive: a gzipped tar.
        destination: the checksum file to write.
        algorithm: any name accepted by 'hashlib.new'.

    Returns:
        The checksum file written.

    """
    entries = {}
    with tarfile.open(archive, 'r:gz') as tar:
        for info in tar:
            handle = tar.extractfile(info) if info.isfile() else None
            if handle is not None:
                entries[info.name] = _hash(handle, algorithm)
    return _write_entries(Path(destination), entries)


def _member_name(info: tarfile.TarInfo, root: str | None, shown: str) -> str | None:
    """Return a member's name if it is a file, None for a directory, and refuse anything else.

    Raises:
        ValueError: if the member lies outside the destination or outside 'root', or is neither a regular file nor a
            directory.

    """
    name = PurePosixPath(info.name)
    if name.is_absolute() or '..' in name.parts or not name.parts:
        msg = f'{shown} holds a member that would land outside the destination: {info.name}'
        raise ValueError(msg)
    if root is not None and name.parts[0] != root:
        msg = f'{shown} holds a member outside {root}/: {info.name}'
        raise ValueError(msg)
    if info.isdir():
        return None
    if not info.isfile():
        msg = f'{shown} holds a member that is not a regular file: {info.name}'
        raise ValueError(msg)
    return str(name)


def unpack(
    archive: Path | str,
    destination: Path | str,
    *,
    root: str | None = None,
    checksums: Mapping[str, str] | None = None,
    wanted: Collection[str] | None = None,
) -> list[str]:
    """Place an archive's files in a folder, guarded, checked, and staged.

    Every member must lie inside the destination, and inside 'root' if one is given, and be a regular file or a
    directory. The files are written to a staging folder inside the destination, and moved into place only once the
    whole archive has been read and checked, so that a failed archive leaves the destination unchanged.

    Arguments:
        archive: a gzipped tar.
        destination: the base folder of the archive's names, created if missing.
        root: the one top-level folder required to hold every member, e.g. 'models'.
        checksums: each file required in the archive, by its name inside the archive, with its SHA-256. Every file of
            the archive must be listed, every listed file must be in the archive, and each file placed must match.
        wanted: the files to place, by their names inside the archive. Defaults to every file. A partial set is
            completed by passing the names found missing or differing by 'verify_checksums'.

    Returns:
        The names placed, sorted.

    Raises:
        ValueError: if a member is refused, a file is not listed in 'checksums' or differs from its digest, or if a
            listed or wanted file is not in the archive.

    """
    source, target = Path(archive), Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    chosen = set(wanted) if wanted is not None else None
    placed, seen = [], set()
    with tempfile.TemporaryDirectory(dir=target, prefix='.unpack-') as staging, tarfile.open(source, 'r:gz') as tar:
        for info in tar:
            name = _member_name(info, root, source.name)
            if name is None:
                continue
            seen.add(name)
            if checksums is not None and name not in checksums:
                msg = f'{source.name} holds {name}, not listed in its checksums'
                raise ValueError(msg)
            if chosen is not None and name not in chosen:
                continue
            handle = tar.extractfile(info)
            if handle is None:
                msg = f'{source.name}: {name} could not be read'
                raise ValueError(msg)
            staged = Path(staging) / name
            staged.parent.mkdir(parents=True, exist_ok=True)
            hasher = hashlib.sha256()
            with handle, staged.open('wb') as out:
                while block := handle.read(BLOCK):
                    hasher.update(block)
                    out.write(block)
            if checksums is not None and hasher.hexdigest() != checksums[name]:
                msg = f'{source.name}: {name} has other bytes than its checksum records'
                raise ValueError(msg)
            placed.append(name)
        expected = set(checksums or ()) | (chosen or set())
        if absent := sorted(expected - seen):
            msg = f'{source.name} lacks {len(absent):,} of the files expected, first {absent[0]}'
            raise ValueError(msg)
        for name in sorted(placed):
            final = target / name
            final.parent.mkdir(parents=True, exist_ok=True)
            (Path(staging) / name).replace(final)
    return sorted(placed)


def _place(source: Path, placed: Path) -> None:
    """Hard-link a file under another name, or copy it where a link is impossible, replacing an older version."""
    if placed.exists() and not placed.samefile(source):
        placed.unlink()
    if not placed.exists():
        try:
            os.link(source, placed)
        except OSError:
            shutil.copyfile(source, placed)


def _sha256_and_md5(path: Path) -> tuple[str, str]:
    """Return a file's SHA-256 and MD5, read once."""
    sha256, md5 = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with path.open('rb') as handle:
        while block := handle.read(BLOCK):
            sha256.update(block)
            md5.update(block)
    return sha256.hexdigest(), md5.hexdigest()


def dist(folder: Path | str, files: Mapping[str, Path | str], *, verify: bool = False) -> Path:
    """Assemble a deposit's upload: each file under its public name, and one 'SHA256SUMS' over them all.

    Each file is hard-linked, so that the folder takes no space of its own, or copied where a link is impossible,
    as across file systems. A link to an earlier version of a file is replaced. The MD5 of each file is printed, to
    compare with the MD5 shown for each file of the record on Zenodo's page.

    Arguments:
        folder: the upload folder, created if missing.
        files: each file's public name, to the file on disk.
        verify: read every file back against 'SHA256SUMS' once it is written.

    Returns:
        The 'SHA256SUMS' written.

    Raises:
        ValueError: if a public name has a folder in it or is 'SHA256SUMS', if the folder holds a file not given, or,
            with 'verify', if a file does not match its digest.

    """
    target = Path(folder)
    if bad := sorted(name for name in files if '/' in name or name == CHECKSUMS_NAME):
        msg = f'a public name may not hold "/" or be {CHECKSUMS_NAME}: {", ".join(bad)}. Rename these files'
        raise ValueError(msg)
    target.mkdir(parents=True, exist_ok=True)
    if strays := sorted(path.name for path in target.iterdir() if path.name not in {*files, CHECKSUMS_NAME}):
        msg = (
            f'{target} holds files not in the deposit, which would be uploaded with it: {", ".join(strays)}. '
            "Remove them from the folder, or add them to the deposit's files"
        )
        raise ValueError(msg)

    sha256, md5 = {}, {}
    for name in sorted(files):
        placed = target / name
        _place(Path(files[name]), placed)
        sha256[name], md5[name] = _sha256_and_md5(placed)
    checksums = _write_entries(target / CHECKSUMS_NAME, sha256)

    print(f'{target}: {len(files)} files and {CHECKSUMS_NAME}. MD5, to compare with the record on Zenodo:')
    width = max([len(name) for name in md5] + [0])
    for name in sorted(md5):
        print(f'  {name:<{width}}  {md5[name]}')
    if verify:
        result = verify_checksums(checksums)
        if not result.ok:
            msg = f'{target}: {", ".join(result.missing + result.differing)} do not match {CHECKSUMS_NAME}'
            raise ValueError(msg)
        print(f'{target}: every file verified against {CHECKSUMS_NAME}')
    return checksums
