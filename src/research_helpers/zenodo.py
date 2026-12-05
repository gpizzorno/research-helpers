"""Fetch the files of a Zenodo record, each checked before it is placed.

A record is identified by its DOI, its URL, or its id. A concept DOI, the one shared by every version of a deposit, resolves
to the latest version. Each file is downloaded into a staging folder beside its destination, checked against the MD5
recorded by Zenodo and against the 'SHA256SUMS' included in a deposit assembled with 'archive.dist', and moved into place
only once it passes. A file already present with the recorded bytes is not downloaded again.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

from research_helpers import __version__
from research_helpers.archive import CHECKSUMS_NAME, digest, read_checksums

if TYPE_CHECKING:
    from collections.abc import Collection

__all__ = ['API', 'RecordFile', 'describe', 'download', 'fetch', 'fetch_record', 'record_files', 'record_id']

API = 'https://zenodo.org/api/records'

# a generic client name
USER_AGENT = f'research-helpers/{__version__}'
TIMEOUT = 60
BLOCK = 1 << 20

# progress is reported for files larger than this
PROGRESS_FROM = 8 << 20


@dataclass(frozen=True)
class RecordFile:
    """One file of a record."""

    name: str
    url: str
    size: int  # bytes, 0 if the record does not say
    md5: str | None  # as recorded by Zenodo, None if the record does not say


def record_id(doi: str) -> str:
    """Return the record id at the end of a DOI, a record URL, or a bare id.

    Raises:
        ValueError: if 'doi' does not end in a number.

    """
    match = re.search(r'(\d+)/?\s*$', doi)
    if match is None:
        msg = f'no Zenodo record id at the end of {doi!r}. Give a DOI such as 10.5281/zenodo.1234567, or a record id'
        raise ValueError(msg)
    return match[1]


def _open(url: str) -> IO[bytes]:
    """Open a URL as a generic client.

    Raises:
        RuntimeError: if the server refuses or cannot be reached.

    """
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        msg = f'{url} returned {error.code}. Check the DOI, and that the record is public'
        raise RuntimeError(msg) from error
    except urllib.error.URLError as error:
        msg = f'{url} could not be reached: {error.reason}'
        raise RuntimeError(msg) from error


def fetch_record(doi: str, *, api: str | None = None) -> dict[str, Any]:
    """Return a record's metadata, the latest version's for a concept DOI.

    Arguments:
        doi: a DOI, a record URL, or a record id.
        api: the records endpoint. Defaults to Zenodo's ('API').

    Returns:
        The record's JSON.

    Raises:
        RuntimeError: if the record cannot be read.
        ValueError: if the DOI holds no record id, or the record lists no files.

    """
    url = f'{(api or API).rstrip("/")}/{record_id(doi)}'
    with _open(url) as response:
        record = json.load(response)
    if not record.get('files'):
        msg = f'the record at {url} lists no files'
        raise ValueError(msg)
    return record


def record_files(record: dict[str, Any]) -> dict[str, RecordFile]:
    """Return a record's files, by name."""
    files = {}
    for entry in record['files']:
        algorithm, _, value = str(entry.get('checksum', '')).partition(':')
        files[entry['key']] = RecordFile(
            name=entry['key'],
            url=entry['links'].get('self') or entry['links']['download'],
            size=int(entry.get('size', 0)),
            md5=value if algorithm == 'md5' and value else None,
        )
    return files


def describe(record: dict[str, Any]) -> str:
    """Return a record's id and version, for a message."""
    return f'record {record.get("id")} (version {record.get("metadata", {}).get("version", "unknown")})'


def download(url: str, destination: Path | str, *, size: int = 0) -> Path:
    """Stream a file to disk, writing beside the destination and renaming once the size, if given, is confirmed.

    Arguments:
        url: the file's download link.
        destination: the path written to.
        size: its size in bytes, checked if given.

    Returns:
        The file written.

    Raises:
        RuntimeError: if the server refuses, or fewer or more bytes arrive than 'size'. The destination is then left
            unchanged.

    """
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + '.partial')
    written = 0
    progress = size > PROGRESS_FROM and sys.stdout.isatty()
    try:
        with _open(url) as response, partial.open('wb') as handle:
            while block := response.read(BLOCK):
                handle.write(block)
                written += len(block)
                if progress:
                    print(f'\r  {target.name:<24} {written / 1e6:7.1f} of {size / 1e6:.1f} MB', end='', flush=True)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    if progress:
        print()
    if size and written != size:
        partial.unlink()
        msg = f'{target.name}: {written:,} bytes arrived of the {size:,} listed by the record. Run again'
        raise RuntimeError(msg)
    partial.replace(target)
    return target


def _md5(path: Path) -> str:
    """Return a file's MD5, read in blocks."""
    hasher = hashlib.md5(usedforsecurity=False)
    with path.open('rb') as handle:
        while block := handle.read(BLOCK):
            hasher.update(block)
    return hasher.hexdigest()


def _matches(path: Path, entry: RecordFile, sums: dict[str, str]) -> bool:
    """Report whether a file has the bytes recorded for it: its 'SHA256SUMS' entry, and Zenodo's MD5."""
    if entry.name in sums and digest(path) != sums[entry.name]:
        return False
    return entry.md5 is None or _md5(path) == entry.md5


def fetch(
    doi: str,
    destination: Path | str,
    *,
    names: Collection[str] | None = None,
    force: bool = False,
    api: str | None = None,
) -> list[Path]:
    """Download a record's files into a folder, each checked before it is placed.

    Arguments:
        doi: a DOI, a record URL, or a record id. A concept DOI gives the latest version.
        destination: the folder, created if missing.
        names: the files to fetch, by name in the record. Defaults to every file.
        force: download a file again even if it is present with the recorded bytes.
        api: the records endpoint. Defaults to Zenodo's ('API').

    Returns:
        The files downloaded, sorted, leaving out those already present.

    Raises:
        RuntimeError: if the record or a file cannot be read, or a file fails its checks. A file placed before the
            failure stays, checked, and the rest are left unchanged.
        ValueError: if the DOI holds no record id, the record lists no files, or a name is not in the record.

    """
    record = fetch_record(doi, api=api)
    files = record_files(record)
    wanted = sorted(names) if names is not None else sorted(files)
    if absent := [name for name in wanted if name not in files]:
        msg = f'{describe(record)} has no {", ".join(absent)}. It holds {", ".join(sorted(files))}'
        raise ValueError(msg)

    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    fetched = []
    with tempfile.TemporaryDirectory(dir=target, prefix='.fetch-') as staging:
        sums: dict[str, str] = {}
        if CHECKSUMS_NAME in files:
            listing = files[CHECKSUMS_NAME]
            checksums = download(listing.url, Path(staging) / CHECKSUMS_NAME, size=listing.size)
            if not _matches(checksums, listing, {}):
                msg = f'{CHECKSUMS_NAME} does not match its MD5 in {describe(record)}. Run again'
                raise RuntimeError(msg)
            sums = read_checksums(checksums)
        for name in wanted:
            entry, placed = files[name], target / name
            if not force and placed.is_file() and _matches(placed, entry, sums):
                continue
            staged = Path(staging) / name
            if name != CHECKSUMS_NAME:  # downloaded and checked above
                download(entry.url, staged, size=entry.size)
            if not _matches(staged, entry, sums):
                msg = f"{name} failed its checks against {describe(record)}: the record's MD5 or its {CHECKSUMS_NAME}. Run again"
                raise RuntimeError(msg)
            staged.replace(placed)
            fetched.append(placed)
    return fetched
