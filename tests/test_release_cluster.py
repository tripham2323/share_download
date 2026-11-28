import socket
import tempfile
import unittest
from pathlib import Path

from cluster_sync import ClusterError, ClusterService, ClusterSettings
from file_store import FileStore
from protocol import PROTOCOL_VERSION, recv_frame, send_frame
from server import FileServer


class ReleaseClusterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        self.settings = ClusterSettings.create_coordinator('127.0.0.1', port, bind_host='127.0.0.1')
        self.s1 = self.node('S1')

    def node(self, node):
        root = self.root / node
        settings = self.settings if node == 'S1' else ClusterSettings.from_json(self.settings.export_enrollment(node))
        service = ClusterService(settings, FileStore(root / 'store'), root / 'cluster')
        self.addCleanup(service.close)
        service.start()
        return service

    def source(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def sdp_request(self, store, kind, **fields):
        server = FileServer(store, host='127.0.0.1', port=0)
        server.start()
        try:
            with socket.create_connection(server.address, timeout=2) as sock:
                send_frame(sock, {'version': PROTOCOL_VERSION, 'type': kind, **fields})
                return recv_frame(sock)
        finally:
            server.shutdown()

    def test_follower_publish_retry_and_catchup_survive_coordinator_outage(self):
        s2 = self.node('S2')
        source = self.source('config.dat', b'v1-bytes')
        v1 = s2.publish_release('App', 'v1', 'one', [source])
        self.assertEqual(('S1', 'S2'), v1.acknowledged)
        self.assertEqual(v1, s2.publish_release('App', 'v1', 'one', [source]))
        source.write_bytes(b'v2-bytes')
        with self.assertRaises(ClusterError):
            s2.publish_release('App', 'v1', 'one', [source])
        v2 = self.s1.publish_release('App', 'v2', 'two', [source])
        self.assertEqual(('S1',), v2.acknowledged)
        s3 = self.node('S3')
        self.assertIsNone(s3.store.get_release(v1.manifest.version_id))
        self.assertEqual({'v1': ('S1', 'S2', 'S3'), 'v2': ('S1', 'S3')}, {
            package.manifest.version: package.acknowledged for package in s3.refresh().packages
        })
        s2.refresh()
        self.s1.close()
        with self.assertRaises(ClusterError):
            s2.publish_release('App', 'v3', '', [source])
        for follower in (s2, s3):
            for released, expected in [(v1, b'v1-bytes'), (v2, b'v2-bytes')]:
                manifest = released.manifest
                header, _ = self.sdp_request(follower.store, 'GET_RELEASE_MANIFEST', version_id=manifest.version_id)
                self.assertEqual(manifest.summary(), header['release'])
                _, data = self.sdp_request(follower.store, 'GET_CHUNK', filename=manifest.files[0].transfer_name,
                                           offset=0, length=len(expected), chunk_id=0)
                self.assertEqual(expected, data)
        s1 = self.node('S1')
        self.assertEqual({'v1', 'v2'}, {package.manifest.version for package in s1.refresh().packages})

    def test_failed_hash_is_neither_visible_nor_acknowledged_until_catchup(self):
        s2 = self.node('S2')
        first, second = self.source('a.bin', b'one'), self.source('b.bin', b'two')
        release = self.s1.publish_release('App', 'v1', '', [first, second]).manifest
        broken = self.s1.store.get_transfer(release.files[1].transfer_name).path
        broken.write_bytes(b'bad')
        snapshot = s2.refresh()
        self.assertIn(release.version_id, snapshot.package_conflicts)
        self.assertEqual(('S1',), self.s1.refresh().packages[0].acknowledged)
        self.assertEqual([], s2.store.release_page(None, 10))
        self.assertIsNone(s2.store.get_transfer(release.files[0].transfer_name))
        broken.write_bytes(b'two')
        # A verified staged object is retained and must not be pulled again.
        s1_first = self.s1.store.get_transfer(release.files[0].transfer_name).path
        s1_first.write_bytes(b'bad')
        self.assertEqual(('S1', 'S2'), s2.refresh().packages[0].acknowledged)
        self.assertEqual(release, s2.store.get_release(release.version_id))
        self.assertEqual(b'one', s2.store.get_transfer(release.files[0].transfer_name).path.read_bytes())

    def test_local_only_release_never_enters_cluster_catalogue(self):
        s2 = self.node('S2')
        source = self.source('config.dat', b'local-only')
        release = self.s1.store.publish_release('App', 'v1', '', [source], repository_id=self.s1.repository_id)
        self.assertEqual(release, FileStore(self.s1.store.root).get_release(release.version_id))
        self.assertEqual((), self.s1.refresh().packages)
        self.assertEqual((), s2.refresh().packages)
        self.assertIsNone(s2.store.get_release(release.version_id))
        with self.assertRaises(ClusterError):
            self.s1.publish_release('App', 'v1', '', [source])
        self.assertEqual((), s2.refresh().packages)
