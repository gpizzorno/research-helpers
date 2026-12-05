"""Fetching a Zenodo record's files, against a local server answering like Zenodo's records API."""

from __future__ import annotations

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from research_helpers.archive import CHECKSUMS_NAME
from research_helpers.cli import main
from research_helpers.zenodo import download, fetch, fetch_record, record_files, record_id

CONTENTS = {'models.tar.gz': b'the bytes of an archive', 'README.md': b'# Models\n'}


class Deposit:
    """A record as Zenodo would serve it: the concept id 100 redirects to version 102."""

    def __init__(self) -> None:
        """Hold the files recorded, and those served, which a test may change."""
        sums = ''.join(f'{hashlib.sha256(CONTENTS[name]).hexdigest()}  {name}\n' for name in sorted(CONTENTS))
        self.recorded = {**CONTENTS, CHECKSUMS_NAME: sums.encode()}
        self.served = dict(self.recorded)
        self.requests: list[str] = []
        self.base = ''

    def record(self) -> dict:
        """Return the record's JSON."""
        files = [
            {
                'key': name,
                'size': len(content),
                'checksum': f'md5:{hashlib.md5(content, usedforsecurity=False).hexdigest()}',
                'links': {'self': f'{self.base}/files/{name}'},
            }
            for name, content in self.recorded.items()
        ]
        return {'id': 102, 'metadata': {'version': 'v2'}, 'files': files}


@pytest.fixture
def deposit():
    """Serve a record on a local port, and return it with the API's address set."""
    served = Deposit()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            served.requests.append(self.path)
            if self.path == '/api/records/100':
                self.send_response(302)
                self.send_header('Location', '/api/records/102')
                self.end_headers()
                return
            if self.path == '/api/records/102':
                body = json.dumps(served.record()).encode()
            elif self.path.startswith('/files/') and self.path[7:] in served.served:
                body = served.served[self.path[7:]]
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002 -- the parameter's name in the base class
            """Keep the test output quiet."""

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    served.base = f'http://127.0.0.1:{server.server_address[1]}'
    yield served
    server.shutdown()
    server.server_close()


def api(deposit):
    """Return the records endpoint of the local server."""
    return f'{deposit.base}/api/records'


@pytest.mark.parametrize(
    'name',
    [
        '10.5281/zenodo.1234567',
        'https://doi.org/10.5281/zenodo.1234567',
        'https://zenodo.org/records/1234567/',
        '1234567',
    ],
)
def test_a_record_id_is_read_from_a_doi_a_url_or_an_id(name):
    assert record_id(name) == '1234567'


def test_a_name_without_a_record_id_is_refused():
    with pytest.raises(ValueError, match='no Zenodo record id'):
        record_id('the deposit')


def test_a_concept_doi_gives_the_latest_version(deposit):
    record = fetch_record('10.5281/zenodo.100', api=api(deposit))

    assert record['id'] == 102
    assert deposit.requests[:2] == ['/api/records/100', '/api/records/102']
    assert (
        record_files(record)['README.md'].md5 == hashlib.md5(CONTENTS['README.md'], usedforsecurity=False).hexdigest()
    )


def test_a_record_that_cannot_be_read_says_so(deposit):
    with pytest.raises(RuntimeError, match='returned 404'):
        fetch_record('999', api=api(deposit))


def test_every_file_is_fetched_and_checked(deposit, tmp_path):
    fetched = fetch('10.5281/zenodo.100', tmp_path / 'data', api=api(deposit))

    assert [path.name for path in fetched] == ['README.md', CHECKSUMS_NAME, 'models.tar.gz']
    assert {path.name: path.read_bytes() for path in fetched} == deposit.recorded
    assert sorted(path.name for path in (tmp_path / 'data').iterdir()) == ['README.md', CHECKSUMS_NAME, 'models.tar.gz']


def test_a_file_present_with_the_recorded_bytes_is_not_fetched_again(deposit, tmp_path):
    fetch('100', tmp_path, api=api(deposit))
    deposit.requests.clear()
    (tmp_path / 'README.md').write_bytes(b'edited\n')

    fetched = fetch('100', tmp_path, api=api(deposit))

    assert [path.name for path in fetched] == ['README.md']
    assert '/files/models.tar.gz' not in deposit.requests
    assert (tmp_path / 'README.md').read_bytes() == CONTENTS['README.md']
    assert [path.name for path in fetch('100', tmp_path, api=api(deposit), force=True)] == sorted(deposit.recorded)


def test_a_file_with_other_bytes_is_refused_and_not_placed(deposit, tmp_path):
    deposit.served['models.tar.gz'] = b'the bytes of an archivX'

    with pytest.raises(RuntimeError, match=r'models\.tar\.gz failed its checks'):
        fetch('100', tmp_path, api=api(deposit))

    assert not (tmp_path / 'models.tar.gz').exists()
    assert not [path for path in tmp_path.iterdir() if path.name.startswith('.fetch-')]


def test_a_file_cut_short_is_refused(deposit, tmp_path):
    deposit.served['models.tar.gz'] = b'the bytes'

    with pytest.raises(RuntimeError, match='bytes arrived of the'):
        fetch('100', tmp_path, api=api(deposit), names=['models.tar.gz'])
    with pytest.raises(RuntimeError, match='bytes arrived of the'):
        download(f'{deposit.base}/files/models.tar.gz', tmp_path / 'one.tar.gz', size=len(CONTENTS['models.tar.gz']))

    assert not list(tmp_path.glob('*.partial'))
    assert not (tmp_path / 'one.tar.gz').exists()


def test_a_record_without_a_checksum_file_is_checked_by_its_md5s(deposit, tmp_path):
    del deposit.recorded[CHECKSUMS_NAME]
    deposit.served['README.md'] = b'# Modelz\n'

    with pytest.raises(RuntimeError, match=r'README\.md failed its checks'):
        fetch('100', tmp_path, api=api(deposit))

    deposit.served['README.md'] = CONTENTS['README.md']
    assert [path.name for path in fetch('100', tmp_path, api=api(deposit))] == ['README.md', 'models.tar.gz']


def test_only_the_files_named_are_fetched_and_an_unknown_name_is_refused(deposit, tmp_path):
    assert [path.name for path in fetch('100', tmp_path, api=api(deposit), names=['README.md'])] == ['README.md']
    assert '/files/models.tar.gz' not in deposit.requests

    with pytest.raises(ValueError, match=r'has no notes\.txt'):
        fetch('100', tmp_path, api=api(deposit), names=['notes.txt'])


def test_the_commands_list_and_fetch_a_record(deposit, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr('research_helpers.zenodo.API', api(deposit))

    assert main(['zenodo', 'list', '10.5281/zenodo.100']) == 0
    listing = capsys.readouterr().out
    assert listing.startswith('record 102 (version v2)\n')
    assert 'models.tar.gz' in listing

    assert main(['zenodo', 'fetch', '100', '--into', str(tmp_path), '--file', 'README.md']) == 0
    assert capsys.readouterr().out == f'fetched {tmp_path / "README.md"}\n'
    assert main(['zenodo', 'fetch', '100', '--into', str(tmp_path), '--file', 'README.md']) == 0
    assert 'nothing to fetch' in capsys.readouterr().out
    assert main(['zenodo', 'fetch', '999', '--into', str(tmp_path)]) == 1
