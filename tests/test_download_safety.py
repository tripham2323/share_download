from pathlib import Path
import subprocess
import sys

import pytest

from client import ClientConfig, DownloadError, ServerEndpoint, download
from server import FileServer


@pytest.fixture
def transfer(tmp_path):
    source = tmp_path / 'source.dat'
    source.write_bytes(b'remote contents')
    server = FileServer(source, '127.0.0.1', 0)
    server.start()
    try:
        yield ClientConfig((ServerEndpoint('S1', *server.address),), source.name,
                           tmp_path / 'received.dat', connect_timeout=1, read_timeout=2)
    finally:
        server.shutdown()


def test_existing_destination_is_preserved_by_default(transfer):
    transfer.output.write_bytes(b'local contents')
    with pytest.raises(DownloadError) as error:
        download(transfer)
    assert error.value.code == 'OUTPUT_EXISTS'
    assert transfer.output.read_bytes() == b'local contents'


def test_destination_created_after_start_is_not_overwritten(transfer):
    def create_destination(event):
        if event.kind == 'verifying':
            transfer.output.write_bytes(b'new local file')

    with pytest.raises(DownloadError) as error:
        download(transfer, event_callback=create_destination)
    assert error.value.code == 'OUTPUT_EXISTS'
    assert transfer.output.read_bytes() == b'new local file'


def test_explicit_overwrite_replaces_destination(transfer):
    transfer.output.write_bytes(b'local contents')
    download(transfer, overwrite=True)
    assert transfer.output.read_bytes() == b'remote contents'


def test_another_process_cannot_change_active_partial(transfer):
    endpoint = transfer.servers[0]
    script = '''
from pathlib import Path
import sys
from client import ClientConfig, DownloadError, ServerEndpoint, download
config = ClientConfig((ServerEndpoint('S1', sys.argv[1], int(sys.argv[2])),),
                      sys.argv[3], Path(sys.argv[4]), connect_timeout=1, read_timeout=2)
try:
    download(config)
except DownloadError as error:
    sys.exit(error.code)
'''

    def attempt_competing_download(event):
        if event.kind == 'metadata':
            result = subprocess.run(
                [sys.executable, '-c', script, endpoint.host, str(endpoint.port),
                 transfer.filename, str(transfer.output)], cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, timeout=5,
            )
            assert (result.returncode, result.stderr.strip()) == (1, 'OUTPUT_BUSY')

    download(transfer, save_checkpoint=True, event_callback=attempt_competing_download)
    assert transfer.output.read_bytes() == b'remote contents'
