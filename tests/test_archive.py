"""Reproducible archives."""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import tarfile
import time

import pytest

from research_helpers import archive as archive_module
from research_helpers.archive import (
    CHECKSUMS_NAME,
    EPOCH,
    archive_directory,
    digest,
    dist,
    member_checksums,
    normalise,
    read_checksums,
    unpack,
    verify_checksums,
    write_archive,
    write_checksums,
)


@pytest.fixture
def deposit(tmp_path):
    """Return a directory of files to archive."""
    root = tmp_path / 'deposit'
    (root / 'models').mkdir(parents=True)
    (root / 'README.md').write_text('A deposit.\n', encoding='utf-8')
    (root / 'models' / 'a.pt').write_bytes(b'weights a')
    (root / 'models' / 'b.pt').write_bytes(b'weights b')
    return root


# --- reproducibility --------------------------------------------------------------------------


def test_the_same_contents_give_the_same_bytes(deposit, tmp_path):
    first = archive_directory(tmp_path / 'first.tar.gz', deposit)

    # a later build, with the source files touched as a fresh checkout would leave them
    time.sleep(0.01)
    for path in deposit.rglob('*'):
        os.utime(path, None)
    second = archive_directory(tmp_path / 'second.tar.gz', deposit)

    assert first.read_bytes() == second.read_bytes()


def test_changed_contents_give_different_bytes(deposit, tmp_path):
    first = archive_directory(tmp_path / 'first.tar.gz', deposit)
    (deposit / 'models' / 'a.pt').write_bytes(b'weights a, revised')
    second = archive_directory(tmp_path / 'second.tar.gz', deposit)

    assert first.read_bytes() != second.read_bytes()


def test_the_order_members_are_given_in_does_not_matter(tmp_path, deposit):
    members = {
        'README.md': deposit / 'README.md',
        'models/a.pt': deposit / 'models' / 'a.pt',
    }
    forwards = write_archive(tmp_path / 'forwards.tar.gz', members)
    backwards = write_archive(tmp_path / 'backwards.tar.gz', dict(reversed(list(members.items()))))

    assert forwards.read_bytes() == backwards.read_bytes()


def test_the_gzip_header_carries_no_name_or_timestamp(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)

    header = archive.read_bytes()[:10]
    flags, stamp = header[3], int.from_bytes(header[4:8], 'little')

    assert stamp == EPOCH
    assert not flags & 0x08, 'FNAME is set, so the source filename is embedded'


# --- member metadata --------------------------------------------------------------------------


def test_host_specific_metadata_is_stripped(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)

    with tarfile.open(archive) as tar:
        members = tar.getmembers()

    assert members, 'the archive is empty'
    for member in members:
        assert member.mtime == EPOCH
        assert member.uid == member.gid == 0
        assert member.uname == member.gname == ''
        assert member.mode == 0o644


def test_an_executable_bit_does_not_survive(deposit, tmp_path):
    script = deposit / 'run.sh'
    script.write_text('#!/bin/sh\n', encoding='utf-8')
    script.chmod(0o755)

    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)

    with tarfile.open(archive) as tar:
        assert tar.getmember('run.sh').mode == 0o644


def test_a_directory_keeps_a_traversable_mode():
    info = tarfile.TarInfo('models')
    info.type = tarfile.DIRTYPE

    assert normalise(info).mode == 0o755


def test_the_timestamp_can_be_pinned_to_something_else(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit, mtime=1600000000)

    with tarfile.open(archive) as tar:
        assert tar.getmembers()[0].mtime == 1600000000
    with gzip.open(archive) as handle:
        assert handle.read()


# --- contents ---------------------------------------------------------------------------------


def test_every_file_is_stored_under_its_path_relative_to_the_source(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)

    with tarfile.open(archive) as tar:
        assert set(tar.getnames()) == {'README.md', 'models/a.pt', 'models/b.pt'}


def test_members_can_be_stored_under_names_of_the_callers_choosing(deposit, tmp_path):
    archive = write_archive(
        tmp_path / 'deposit.tar.gz',
        {'la/pos/model.pt': deposit / 'models' / 'a.pt'},
    )

    with tarfile.open(archive) as tar:
        assert tar.getnames() == ['la/pos/model.pt']
        stored = tar.extractfile('la/pos/model.pt')
        assert stored is not None
        assert stored.read() == b'weights a'


def test_the_parent_directory_is_created(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'nested' / 'dir' / 'deposit.tar.gz', deposit)

    assert archive.exists()


# --- digests and checksum files -----------------------------------------------------------------


def test_digest_matches_hashlib(deposit):
    path = deposit / 'README.md'

    assert digest(path) == hashlib.sha256(path.read_bytes()).hexdigest()


def test_digest_takes_another_algorithm(deposit):
    path = deposit / 'README.md'

    assert digest(path, 'md5') == hashlib.md5(path.read_bytes()).hexdigest()


def test_a_file_larger_than_one_block_hashes_correctly(tmp_path):
    path = tmp_path / 'big.bin'
    payload = b'x' * (3 * (1 << 20) + 17)
    path.write_bytes(payload)

    assert digest(path) == hashlib.sha256(payload).hexdigest()


def test_the_checksum_file_is_in_the_format_shasum_reads(deposit):
    paths = [deposit / 'README.md', deposit / 'models' / 'a.pt']

    sums = write_checksums(paths, deposit / 'SHA256SUMS')

    lines = sums.read_text(encoding='utf-8').splitlines()
    assert lines == [
        f'{digest(deposit / "README.md")}  README.md',
        f'{digest(deposit / "models" / "a.pt")}  models/a.pt',
    ]


def test_the_checksum_file_is_verified_by_shasum(deposit):
    """The point of the format is that the standard tool reads it."""
    import shutil
    import subprocess

    if not shutil.which('shasum'):
        pytest.skip('shasum is not available')

    write_checksums([deposit / 'README.md', deposit / 'models' / 'a.pt'], deposit / 'SHA256SUMS')
    result = subprocess.run(
        ['shasum', '-a', '256', '-c', 'SHA256SUMS'],
        cwd=deposit,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_the_checksum_file_is_deterministic(deposit):
    paths = list(deposit.rglob('*.pt'))

    first = write_checksums(paths, deposit / 'A').read_text(encoding='utf-8')
    second = write_checksums(list(reversed(paths)), deposit / 'B').read_text(encoding='utf-8')

    assert first == second


# --- writing beside the target ------------------------------------------------------------------------


def test_a_hard_link_to_the_old_archive_keeps_its_bytes(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'out' / 'deposit.tar.gz', deposit)
    linked = tmp_path / 'linked.tar.gz'
    os.link(archive, linked)
    old = linked.read_bytes()

    (deposit / 'README.md').write_text('A changed deposit.\n', encoding='utf-8')
    archive_directory(archive, deposit)

    assert linked.read_bytes() == old, 'the link still holds the archive it was made to'
    assert archive.read_bytes() != old
    assert not list(archive.parent.glob('*.partial'))


def test_a_failed_write_leaves_the_target_as_it_was(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)
    before = archive.read_bytes()

    with pytest.raises(FileNotFoundError):
        write_archive(archive, {'README.md': deposit / 'README.md', 'gone.txt': deposit / 'gone.txt'})

    assert archive.read_bytes() == before
    assert not list(tmp_path.glob('*.partial'))


def _names(archive):
    """Return the member names of an archive."""
    with tarfile.open(archive) as tar:
        return tar.getnames()


def test_verify_reads_every_member_back(deposit, tmp_path):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit, verify=True)
    assert _names(archive) == ['README.md', 'models/a.pt', 'models/b.pt']


def test_verify_refuses_a_member_that_differs_and_keeps_the_old_archive(deposit, tmp_path, monkeypatch):
    archive = archive_directory(tmp_path / 'deposit.tar.gz', deposit)
    before = archive.read_bytes()
    real = archive_module.digest
    monkeypatch.setattr(archive_module, 'digest', lambda path, *args: 'x' if path.name == 'a.pt' else real(path, *args))

    with pytest.raises(ValueError, match=r'models/a.pt differs from'):
        archive_directory(archive, deposit, verify=True)

    assert archive.read_bytes() == before
    assert not list(tmp_path.glob('*.partial'))


def test_verify_reads_back_the_files_of_a_directory_member(deposit, tmp_path):
    archive = write_archive(tmp_path / 'deposit.tar.gz', {'deposit': deposit}, verify=True)
    assert 'deposit/models/a.pt' in _names(archive)


# --- checksum files -----------------------------------------------------------------------------------


def test_a_checksum_file_reads_back(deposit):
    written = write_checksums(list(deposit.rglob('*.pt')), deposit / CHECKSUMS_NAME)

    assert read_checksums(written) == {
        'models/a.pt': hashlib.sha256(b'weights a').hexdigest(),
        'models/b.pt': hashlib.sha256(b'weights b').hexdigest(),
    }


def test_verify_checksums_finds_the_missing_and_the_differing(deposit):
    written = write_checksums([deposit / 'README.md', *deposit.rglob('*.pt')], deposit / CHECKSUMS_NAME)
    assert verify_checksums(written).ok

    (deposit / 'models' / 'a.pt').unlink()
    (deposit / 'models' / 'b.pt').write_bytes(b'other weights')

    result = verify_checksums(written)
    assert (result.missing, result.differing, result.ok) == (['models/a.pt'], ['models/b.pt'], False)


def test_checksums_given_as_a_mapping_need_their_folder(deposit):
    entries = {'README.md': digest(deposit / 'README.md')}

    assert verify_checksums(entries, deposit).ok
    with pytest.raises(ValueError, match='need the base folder'):
        verify_checksums(entries)


def test_member_checksums_name_each_file_as_inside_the_archive(deposit, tmp_path):
    archive = write_archive(tmp_path / 'deposit.tar.gz', {'deposit': deposit})

    listed = read_checksums(member_checksums(archive, tmp_path / 'deposit.sha256'))

    assert listed == {
        'deposit/README.md': digest(deposit / 'README.md'),
        'deposit/models/a.pt': digest(deposit / 'models' / 'a.pt'),
        'deposit/models/b.pt': digest(deposit / 'models' / 'b.pt'),
    }


# --- unpacking ----------------------------------------------------------------------------------------


def _tar(path, members):
    """Write a gzipped tar of (name, bytes or None for a directory, or a link target as a str) members."""
    with tarfile.open(path, 'w:gz') as tar:
        for name, content in members:
            info = tarfile.TarInfo(name)
            if content is None:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif isinstance(content, str):
                info.type, info.linkname = tarfile.SYMTYPE, content
                tar.addfile(info)
            else:
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
    return path


@pytest.fixture
def packed(deposit, tmp_path):
    """Return an archive of the deposit under 'deposit/', and its member checksums."""
    archive = write_archive(tmp_path / 'deposit.tar.gz', {'deposit': deposit})
    return archive, read_checksums(member_checksums(archive, tmp_path / 'deposit.sha256'))


def test_unpack_places_every_file(packed, tmp_path):
    archive, checksums = packed

    placed = unpack(archive, tmp_path / 'data', root='deposit', checksums=checksums)

    assert placed == ['deposit/README.md', 'deposit/models/a.pt', 'deposit/models/b.pt']
    assert verify_checksums(checksums, tmp_path / 'data').ok
    assert not [path for path in (tmp_path / 'data').iterdir() if path.name.startswith('.unpack-')]


@pytest.mark.parametrize(
    ('members', 'message'),
    [
        ([('../evil.txt', b'x')], 'outside the destination'),
        ([('/etc/evil', b'x')], 'outside the destination'),
        ([('other/file.txt', b'x')], 'outside deposit/'),
        ([('deposit/link', '/etc/passwd')], 'not a regular file'),
    ],
)
def test_unpack_refuses_a_member_outside_its_folder_or_not_a_file(tmp_path, members, message):
    archive = _tar(tmp_path / 'bad.tar.gz', [('deposit', None), ('deposit/ok.txt', b'fine'), *members])

    with pytest.raises(ValueError, match=message):
        unpack(archive, tmp_path / 'data', root='deposit')

    assert list((tmp_path / 'data').iterdir()) == [], 'nothing placed, not even the files before the bad one'


def test_unpack_refuses_a_file_its_checksums_do_not_list_or_record_otherwise(packed, tmp_path):
    archive, checksums = packed
    data = tmp_path / 'data'
    (data / 'deposit').mkdir(parents=True)
    (data / 'deposit' / 'README.md').write_text('kept\n', encoding='utf-8')

    unlisted = {name: value for name, value in checksums.items() if name != 'deposit/models/b.pt'}
    with pytest.raises(ValueError, match='not listed in its checksums'):
        unpack(archive, data, checksums=unlisted)
    wrong = {**checksums, 'deposit/models/a.pt': '0' * 64}
    with pytest.raises(ValueError, match='other bytes than its checksum records'):
        unpack(archive, data, checksums=wrong)
    with pytest.raises(ValueError, match='lacks 1 of the files expected'):
        unpack(archive, data, checksums={**checksums, 'deposit/models/c.pt': '0' * 64})

    assert (data / 'deposit' / 'README.md').read_text(encoding='utf-8') == 'kept\n', 'the destination is as it was'
    assert not (data / 'deposit' / 'models').exists()


def test_a_partial_set_is_completed_with_what_verify_checksums_finds(packed, tmp_path):
    archive, checksums = packed
    data = tmp_path / 'data'
    unpack(archive, data, checksums=checksums)
    (data / 'deposit' / 'models' / 'a.pt').unlink()
    (data / 'deposit' / 'README.md').write_text('edited\n', encoding='utf-8')

    found = verify_checksums(checksums, data)
    placed = unpack(archive, data, checksums=checksums, wanted=found.missing + found.differing)

    assert placed == ['deposit/README.md', 'deposit/models/a.pt']
    assert verify_checksums(checksums, data).ok


def test_a_wanted_file_missing_from_the_archive_is_refused(packed, tmp_path):
    archive, _checksums = packed

    with pytest.raises(ValueError, match='lacks 1 of the files expected'):
        unpack(archive, tmp_path / 'data', wanted=['deposit/missing.txt'])


# --- assembling a deposit -----------------------------------------------------------------------------


@pytest.fixture
def built(deposit, tmp_path):
    """Return an archive and a README to deposit."""
    archive = archive_directory(tmp_path / 'build' / 'models-v1.tar.gz', deposit / 'models')
    readme = deposit / 'README.md'
    return {'models.tar.gz': archive, 'README.md': readme}


def test_dist_links_each_file_under_its_public_name_with_one_checksum_file(built, tmp_path, capsys):
    upload = tmp_path / 'dist'

    sums = dist(upload, built, verify=True)

    assert sums == upload / CHECKSUMS_NAME
    assert (upload / 'models.tar.gz').samefile(built['models.tar.gz'])
    assert read_checksums(sums) == {name: digest(path) for name, path in built.items()}
    output = capsys.readouterr().out
    assert hashlib.md5((upload / 'README.md').read_bytes(), usedforsecurity=False).hexdigest() in output
    assert 'every file verified' in output


def test_dist_relinks_a_file_rebuilt_since(built, deposit, tmp_path):
    upload = tmp_path / 'dist'
    dist(upload, built)
    (deposit / 'models' / 'a.pt').write_bytes(b'new weights a')
    archive_directory(built['models.tar.gz'], deposit / 'models')
    assert not (upload / 'models.tar.gz').samefile(built['models.tar.gz']), 'the rebuild left the old link alone'

    dist(upload, built, verify=True)

    assert (upload / 'models.tar.gz').samefile(built['models.tar.gz'])


def test_dist_copies_where_a_link_is_impossible(built, tmp_path, monkeypatch):
    def refuse(*_args):
        raise OSError(18, 'Invalid cross-device link')

    monkeypatch.setattr(os, 'link', refuse)

    dist(tmp_path / 'dist', built, verify=True)

    copied = tmp_path / 'dist' / 'models.tar.gz'
    assert not copied.samefile(built['models.tar.gz'])
    assert copied.read_bytes() == built['models.tar.gz'].read_bytes()


def test_dist_refuses_a_stray_file_and_a_name_with_a_folder(built, tmp_path):
    upload = tmp_path / 'dist'
    upload.mkdir()
    (upload / 'notes.txt').write_text('private\n', encoding='utf-8')

    with pytest.raises(ValueError, match=r'notes\.txt'):
        dist(upload, built)
    with pytest.raises(ValueError, match='may not hold'):
        dist(tmp_path / 'other', {'models/v1.tar.gz': built['models.tar.gz']})
