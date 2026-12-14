import hashlib
import io
import socket
import tempfile
import unittest
from pathlib import Path

from file_store import FileStore
from protocol import PROTOCOL_VERSION, recv_frame, send_frame
from release_manifest import ReleaseManifest
from server import FileServer


class ReleaseStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = FileStore(self.root / 'store')

    def source(self, directory, name, content):
        root = self.root / directory
        root.mkdir(exist_ok=True)
        path = root / name
        path.write_bytes(content)
        return path

    def request(self, address, kind, **fields):
        with socket.create_connection(address, timeout=2) as sock:
            send_frame(sock, {'version': PROTOCOL_VERSION, 'type': kind, **fields})
            return recv_frame(sock)

    def test_same_filename_has_distinct_immutable_transfer_identity_across_versions(self):
        self.store.put('config.dat', io.BytesIO(b'loose'))
        one = self.source('one', 'config.dat', b'first')
        two = self.source('two', 'config.dat', b'second')
        v1 = self.store.publish_release('App', 'v1', 'first set', [one])
        v2 = self.store.publish_release('App', 'v2', 'second set', [two])
        self.assertEqual(v1.package_id, v2.package_id)
        self.assertNotEqual(v1.version_id, v2.version_id)
        transfer1, transfer2 = v1.files[0].transfer_name, v2.files[0].transfer_name
        self.assertNotEqual(transfer1, transfer2)
        self.assertEqual(v1, self.store.publish_release('App', 'v1', 'first set', [one]))
        self.assertEqual(v1, ReleaseManifest.from_dict(v1.to_dict()))
        with self.assertRaises(ValueError):
            self.store.publish_release('App', 'v1', 'first set', [two])
        with self.assertRaises(ValueError):
            self.store.put(transfer1.upper(), io.BytesIO(b'unrelated'))

        server = FileServer(self.store, host='127.0.0.1', port=0)
        server.start()
        self.addCleanup(server.shutdown)
        address = server.address
        files, _ = self.request(address, 'LIST_FILES')
        self.assertEqual(['config.dat'], [item['filename'] for item in files['files']])
        for name, content in [(transfer1, b'first'), (transfer2, b'second'), ('config.dat', b'loose')]:
            info, _ = self.request(address, 'FILE_INFO_REQUEST', filename=name)
            self.assertEqual(hashlib.sha256(content).hexdigest(), info['file_sha256'])
            _, data = self.request(address, 'GET_CHUNK', filename=name, chunk_id=0, offset=0, length=len(content))
            self.assertEqual(content, data)

    def test_rejects_windows_name_collision_before_publishing(self):
        first = self.source('one', 'Readme.txt', b'first')
        second = self.source('two', 'README.TXT', b'second')
        with self.assertRaises(ValueError):
            self.store.publish_release('App', 'v1', '', [first, second])
        self.assertEqual([], self.store.release_page(None, 10))

    def test_late_import_failure_leaves_prepared_objects_inaccessible(self):
        first = self.source('one', 'a.txt', b'first')
        second = self.root / 'b.txt'
        with self.assertRaises(OSError):
            self.store.publish_release('App', 'v1', '', [first, second])
        self.assertEqual([], self.store.release_page(None, 10))
        second.write_bytes(b'second')
        draft = self.store.prepare_release(self.store.repository_id, 'App', 'v1', '', [first, second])
        self.assertIsNone(self.store.get_release(draft.version_id))
        for item in draft.files:
            self.assertIsNone(self.store.get_transfer(item.transfer_name))
        v1 = self.store.publish_release('App', 'v1', '', [first, second])
        self.assertEqual([v1.summary()], self.store.release_page(None, 10))
        reopened = FileStore(self.store.root)
        self.assertEqual(self.store.repository_id, reopened.repository_id)
        self.assertEqual(v1, reopened.get_release(v1.version_id))

    def test_manifest_rejects_noncanonical_names_and_identity(self):
        path = self.source('one', 'config.dat', b'first')
        released = self.store.publish_release('App', 'v1', '', [path])
        for field, invalid in [('name', '../config.dat'), ('transfer_name', 'config.dat'),
                               ('sha256', 'F' * 64), ('size', True)]:
            with self.subTest(field=field):
                wire = released.to_dict()
                wire['files'][0][field] = invalid
                with self.assertRaises(ValueError):
                    ReleaseManifest.from_dict(wire)
        wire = released.to_dict()
        wire['version'] = 'v2'
        with self.assertRaises(ValueError):
            ReleaseManifest.from_dict(wire)

    def test_public_release_and_manifest_lists_page_without_loose_files(self):
        path = self.source('one', 'config.dat', b'first')
        last = None
        for version in range(33):
            last = self.store.publish_release('App', f'v{version}', '', [path])
        files = [self.source('two', f'{index:03}.txt', b'x') for index in range(65)]
        release = self.store.publish_release('App', 'long', '', files)
        server = FileServer(self.store, host='127.0.0.1', port=0)
        server.start()
        self.addCleanup(server.shutdown)
        address = server.address
        cursor, found = None, {}
        while True:
            page, _ = self.request(address, 'LIST_RELEASES', after=cursor)
            self.assertEqual('RELEASE_LIST', page['type'])
            self.assertTrue(page['releases'])
            for summary in page['releases']:
                self.assertNotIn(summary['version_id'], found)
                found[summary['version_id']] = summary
            cursor = page['next_after']
            if cursor is None:
                break
            self.assertEqual(32, len(page['releases']))
        self.assertEqual(34, len(found))
        self.assertEqual(last.summary(), found[last.version_id])
        first, _ = self.request(address, 'GET_RELEASE_MANIFEST', version_id=release.version_id)
        second, _ = self.request(address, 'GET_RELEASE_MANIFEST', version_id=release.version_id,
                                 after=first['next_after'])
        self.assertEqual(64, first['next_after'])
        self.assertIsNone(second['next_after'])
        self.assertEqual(release.summary(), first['release'])
        self.assertEqual(release.to_dict()['files'], first['files'] + second['files'])
        absent, _ = self.request(address, 'GET_RELEASE_MANIFEST', version_id='0' * 64)
        self.assertEqual('FILE_NOT_FOUND', absent['code'])

    def test_catalogue_pages_by_utf8_size_for_large_release_notes(self):
        path = self.source('one', 'config.dat', b'first')
        notes = '🚀' * 2000
        for version in range(9):
            self.store.publish_release('App', f'v{version}', notes, [path])
        server = FileServer(self.store, host='127.0.0.1', port=0)
        server.start()
        self.addCleanup(server.shutdown)
        first, _ = self.request(server.address, 'LIST_RELEASES')
        self.assertIsNotNone(first['next_after'])
        second, _ = self.request(server.address, 'LIST_RELEASES', after=first['next_after'])
        self.assertIsNone(second['next_after'])
        summaries = first['releases'] + second['releases']
        self.assertEqual({f'v{index}' for index in range(9)}, {summary['version'] for summary in summaries})
        self.assertTrue(all(summary['notes'] == notes for summary in summaries))
