"""LAN records and profiles are testable without multicast sockets."""

import asyncio
import ipaddress
import json
import unittest
from unittest.mock import AsyncMock, patch

from zeroconf import IPVersion, NonUniqueNameException, NotRunningException, ServiceInfo, ServiceStateChange

from client import ServerEndpoint
from lan_discovery import (
    SERVICE_TYPE,
    ConnectionProfile,
    _group_services,
    advertise,
    browse,
    dump_profile,
    load_profile,
    parse_endpoint,
)


def _record(instance, host, *, port=5000, repo_id=None, node=b'S1'):
    properties = {b'repository': 'Kho tệp'.encode(), b'node': node}
    if repo_id is not None:
        properties[b'id'] = repo_id
    return ServiceInfo(
        SERVICE_TYPE,
        f'{instance}.{SERVICE_TYPE}',
        server=f'{instance}.local.',
        addresses=[ipaddress.ip_address(host).packed],
        port=port,
        properties=properties,
    )


class DiscoveryTests(unittest.TestCase):
    def test_grouping_uses_configured_id_and_keeps_standalone_nodes_separate(self):
        records = [
            _record('s2', '192.168.1.22', repo_id=b'warehouse-A'),
            _record('s1', '192.168.1.21', repo_id=b'warehouse-A'),
            _record('dup-s1', '192.168.1.21', repo_id=b'warehouse-A'),
            _record('other-s1', '192.168.1.23', repo_id=b'warehouse-B'),
            _record('solo-s1', '192.168.1.24'),
            _record('solo-s2', '192.168.1.25'),
        ]
        groups = _group_services(records)
        self.assertEqual(groups, _group_services(reversed(records)))
        self.assertEqual(len(groups), 4)
        self.assertEqual({group.name for group in groups}, {'Kho tệp'})
        configured = {group.repository_id: group.servers for group in groups if group.repository_id}
        self.assertEqual(configured, {
            'warehouse-A': (
                ServerEndpoint('S1', '192.168.1.21', 5000),
                ServerEndpoint('S1 (2)', '192.168.1.22', 5000),
            ),
            'warehouse-B': (ServerEndpoint('S1', '192.168.1.23', 5000),),
        })
        self.assertCountEqual([group.servers for group in groups if group.repository_id is None], [
            (ServerEndpoint('S1', '192.168.1.24', 5000),),
            (ServerEndpoint('S1', '192.168.1.25', 5000),),
        ])

    def test_discovery_rejects_invalid_wire_records(self):
        records = [
            _record('loopback', '127.8.0.2'),
            _record('wildcard', '0.0.0.0'),
            _record('broadcast', '255.255.255.255'),
            _record('multicast', '224.0.0.1'),
            _record('ipv6', 'fd00::a'),
            _record('zero-port', '192.168.1.1', port=0),
            _record('broken-utf8', '192.168.1.2', node=b'\xff'),
            _record('control-char', '192.168.1.3', node=b'S\n1'),
            _record('empty-id', '192.168.1.4', repo_id=b''),
            ServiceInfo(SERVICE_TYPE, f'no-txt.{SERVICE_TYPE}', port=5000,
                        parsed_addresses=['192.168.1.5']),
        ]
        self.assertEqual(_group_services(records), ())

    def test_advertisement_is_bound_to_one_nonloopback_interface(self):
        endpoint = ServerEndpoint('S2', '192.168.1.15', 5002)
        profile = ConnectionProfile('Kho tệp', (endpoint,), 'warehouse-A')
        with patch('lan_discovery.Zeroconf', autospec=True) as factory:
            with advertise(profile, interface='192.168.1.15'):
                factory.assert_called_once_with(interfaces=['192.168.1.15'], ip_version=IPVersion.V4Only)
                record = factory.return_value.register_service.call_args.args[0]
                self.assertEqual(record.parsed_addresses(), ['192.168.1.15'])
                self.assertEqual(record.port, 5002)
                self.assertEqual(record.properties, {
                    b'repository': 'Kho tệp'.encode(), b'id': b'warehouse-A', b'node': b'S2',
                })
            factory.return_value.close.assert_called_once()

    def test_publication_rejects_loopback_wildcard_and_interface_mismatch_before_opening_socket(self):
        with patch('lan_discovery.Zeroconf', autospec=True) as factory:
            for host, interface in (
                ('127.8.0.1', '127.8.0.1'), ('0.0.0.0', '0.0.0.0'),
                ('192.168.1.11', '192.168.1.15'), ('192.168.1.11', '127.0.0.1'),
            ):
                with self.subTest(host=host, interface=interface), self.assertRaises(ValueError):
                    advertise(ConnectionProfile('Kho', (ServerEndpoint('S1', host, 5001),)), interface=interface)
            factory.assert_not_called()

    def test_failed_publication_closes_zeroconf_and_raises_oserror(self):
        profile = ConnectionProfile('Kho', (ServerEndpoint('S1', '192.168.1.15', 5001),))
        with patch('lan_discovery.Zeroconf', autospec=True) as factory:
            factory.return_value.register_service.side_effect = NonUniqueNameException()
            with self.assertRaises(OSError):
                advertise(profile, interface='192.168.1.15')
            factory.return_value.close.assert_called_once()

    def test_failed_browse_raises_oserror(self):
        with patch('lan_discovery.AsyncZeroconf', side_effect=NotRunningException):
            with self.assertRaises(OSError):
                browse(duration=0.05)

    def test_browse_discards_removed_candidates_and_closes_its_scoped_browser(self):
        live = _record('live', '192.168.1.15', node=b'Live')
        departed = _record('departed', '192.168.1.16', node=b'Departed')
        records = {record.name: record for record in (live, departed)}
        with (
            patch('lan_discovery.AsyncZeroconf', autospec=True) as zeroconf,
            patch('lan_discovery.AsyncServiceBrowser', autospec=True) as browser,
        ):
            discovery = zeroconf.return_value.__aenter__.return_value
            discovery.async_get_service_info = AsyncMock(side_effect=lambda _, name, timeout: records[name])

            def start(raw, service_type, *, handlers):
                self.assertIs(raw, discovery.zeroconf)
                self.assertEqual(service_type, SERVICE_TYPE)
                callback, = handlers
                callback(raw, service_type, live.name, ServiceStateChange.Added)
                callback(raw, service_type, departed.name, ServiceStateChange.Added)
                asyncio.get_running_loop().call_soon(
                    callback, raw, service_type, departed.name, ServiceStateChange.Removed,
                )
                return browser.return_value

            browser.side_effect = start
            self.assertEqual(browse(duration=0.05, interface='192.168.1.10'), (
                ConnectionProfile('Kho tệp', (ServerEndpoint('Live', '192.168.1.15', 5000),)),
            ))
            zeroconf.assert_called_once_with(interfaces=['192.168.1.10'], ip_version=IPVersion.V4Only)
            browser.return_value.async_cancel.assert_awaited_once()
            zeroconf.return_value.__aexit__.assert_awaited_once()


class ConnectionProfileTests(unittest.TestCase):
    def test_round_trip_preserves_only_public_connection_fields(self):
        raw = {
            'name': 'Kho nhóm', 'repository_id': 'warehouse-A',
            'token': 'management-token', 'private_key': 'management-key',
            'servers': [{'name': 'S1', 'host': '192.168.1.1', 'port': 5001, 'token': 'server-token'}],
        }
        profile = load_profile(json.dumps(raw))
        self.assertEqual(profile, ConnectionProfile(
            'Kho nhóm', (ServerEndpoint('S1', '192.168.1.1', 5001),), 'warehouse-A',
        ))
        self.assertEqual(json.loads(dump_profile(profile)), {
            'name': 'Kho nhóm', 'repository_id': 'warehouse-A',
            'servers': [{'name': 'S1', 'host': '192.168.1.1', 'port': 5001}],
        })

    def test_legacy_servers_open_including_local_demo_without_importing_transfer_paths(self):
        original = (
            '\ufeff{"servers": [{"name": "S1", "host": "127.0.0.1", "port": 5001},'
            '{"name": "S2", "host": "s2.example.lan", "port": 5002}],'
            '"filename": "secret.dat", "output": "private/secret.dat"}'
        )
        profile = load_profile(original)
        self.assertEqual(profile.repository_id, None)
        self.assertEqual(profile.servers, (
            ServerEndpoint('S1', '127.0.0.1', 5001), ServerEndpoint('S2', 's2.example.lan', 5002),
        ))
        self.assertEqual(set(json.loads(dump_profile(profile))), {'name', 'servers'})

    def test_invalid_profiles_raise_before_use(self):
        valid_node = {'name': 'S1', 'host': '192.168.1.1', 'port': 5000}
        for data in (
            [], {'servers': []}, {'servers': [None]}, {'servers': [valid_node, valid_node]},
            {'servers': [{**valid_node, 'port': True}]}, {'servers': [{**valid_node, 'port': '5000'}]},
            {'servers': [{**valid_node, 'host': 'user:pass@host'}]},
            {'name': '', 'servers': [valid_node]}, {'repository_id': [], 'servers': [valid_node]},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                load_profile(json.dumps(data))
        with self.assertRaises(ValueError):
            load_profile('{')

    def test_manual_endpoint_accepts_ipv4_and_hostnames_without_dns(self):
        self.assertEqual(parse_endpoint(' 192.168.1.15:5002 '),
                         ServerEndpoint('192.168.1.15:5002', '192.168.1.15', 5002))
        self.assertEqual(parse_endpoint('s2.example.lan:65535'),
                         ServerEndpoint('s2.example.lan:65535', 's2.example.lan', 65535))

    def test_manual_endpoint_rejects_malformed_hosts_and_ports(self):
        for text in (
            '', '192.168.1.1', ':5000', '192.168.1.1:', '192.168.1.1:0',
            '192.168.1.1:65536', '192.168.1.1:-1', '192.168.1.1:+1', '192.168.1.1:１２',
            '0.0.0.0:5000', '999.168.1.1:5000', 'host with space:5000', 'https://host:5000',
            'user@host:5000', '::1:5000',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_endpoint(text)
