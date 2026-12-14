"""Offer and discover SDP endpoints on IPv4 LANs; discoveries are not trusted sources."""

from __future__ import annotations

import asyncio
import json
import math
import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from ipaddress import IPv4Address, IPv6Address, ip_address

from zeroconf import (
    BadTypeInNameException, Error as ZeroconfError, InterfaceChoice, IPVersion, NamePartTooLongException,
    ServiceInfo, ServiceStateChange, Zeroconf,
)
from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

from client import ServerEndpoint

SERVICE_TYPE = '_sharedownload._tcp.local.'
_HOST_LABEL = re.compile(r'[a-zA-Z0-9_](?:[a-zA-Z0-9_-]{0,61}[a-zA-Z0-9_])?')


@dataclass(frozen=True, slots=True)
class ConnectionProfile:
    name: str
    servers: tuple[ServerEndpoint, ...]
    repository_id: str | None = None


def _required_text(value: object, label: str) -> str:
    if isinstance(value, str):
        value = value.strip()
        if value and value.isprintable():
            return value
    raise ValueError(f'{label} phải là văn bản không trống.')


def _port(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError('Cổng tải phải nằm trong khoảng 1–65535.')
    return value


def _host(value: object) -> str:
    host = _required_text(value, 'Địa chỉ máy')
    try:
        address = ip_address(host)
    except ValueError:
        try:
            dns_name = host.removesuffix('.').encode('idna').decode('ascii')
        except UnicodeError:
            dns_name = ''
        if (
            len(dns_name) > 253
            or all(ch in '0123456789.' for ch in dns_name)
            or not all(_HOST_LABEL.fullmatch(label) for label in dns_name.split('.'))
        ):
            raise ValueError('Địa chỉ máy không hợp lệ.') from None
        return host
    if (
        address.is_unspecified
        or address.is_multicast
        or (isinstance(address, IPv4Address) and address.is_reserved)
        or (isinstance(address, IPv6Address) and address.scope_id and not _HOST_LABEL.fullmatch(address.scope_id))
    ):
        raise ValueError('Địa chỉ máy không hợp lệ.')
    return str(address)


def _endpoint(name: object, host: object, port: object) -> ServerEndpoint:
    return ServerEndpoint(_required_text(name, 'Nhãn nút'), _host(host), _port(port))


def parse_endpoint(text: str) -> ServerEndpoint:
    """Parse a manual IPv4:port or hostname:port without resolving DNS."""
    host, separator, raw_port = text.strip().rpartition(':')
    if not separator or ':' in host or re.fullmatch(r'[0-9]{1,5}', raw_port) is None:
        raise ValueError('Nhập địa chỉ và cổng tải theo dạng IP:cổng.')
    host, port = _host(host), _port(int(raw_port))
    return ServerEndpoint(f'{host}:{port}', host, port)


def _checked_profile(name: object, servers: Iterable[ServerEndpoint], repository_id: object) -> ConnectionProfile:
    endpoints = tuple(servers)
    if not endpoints:
        raise ValueError('Hồ sơ phải có ít nhất một máy tải.')
    if len({endpoint.name for endpoint in endpoints}) != len(endpoints):
        raise ValueError('Nhãn các máy tải trong hồ sơ không được trùng.')
    return ConnectionProfile(
        _required_text(name, 'Tên kho'), endpoints,
        _required_text(repository_id, 'ID kho') if repository_id is not None else None,
    )


def load_profile(text: str) -> ConnectionProfile:
    """Read a connection profile or the servers from an old client JSON config."""
    try:
        raw = json.loads(text.removeprefix('\ufeff'))
    except json.JSONDecodeError as error:
        raise ValueError('Hồ sơ kết nối không phải JSON hợp lệ.') from error
    if not isinstance(raw, dict) or not isinstance(raw.get('servers'), list):
        raise ValueError('Hồ sơ kết nối phải chứa danh sách servers.')
    servers = []
    for node in raw['servers']:
        if not isinstance(node, dict):
            raise ValueError('Mỗi nút trong hồ sơ phải có nhãn, địa chỉ và cổng tải.')
        servers.append(_endpoint(node.get('name'), node.get('host'), node.get('port')))
    return _checked_profile(raw.get('name', 'Kho tệp'), servers, raw.get('repository_id'))


def dump_profile(profile: ConnectionProfile) -> str:
    """Serialize the public connection fields only, never transfer or admin settings."""
    checked = _checked_profile(
        profile.name, (_endpoint(node.name, node.host, node.port) for node in profile.servers), profile.repository_id,
    )
    raw: dict[str, object] = {'name': checked.name}
    if checked.repository_id is not None:
        raw['repository_id'] = checked.repository_id
    raw['servers'] = [
        {'name': node.name, 'host': node.host, 'port': node.port} for node in checked.servers
    ]
    return json.dumps(raw, ensure_ascii=False, indent=2) + '\n'


def _lan_address(host: str) -> IPv4Address:
    if not isinstance(host, str):
        raise ValueError('Chọn một địa chỉ IPv4 cụ thể trên mạng LAN.')
    try:
        address = IPv4Address(host)
    except ValueError:
        raise ValueError('Chọn một địa chỉ IPv4 cụ thể trên mạng LAN.') from None
    if address.packed[0] == 0 or address.is_loopback or address.is_multicast or address.is_reserved:
        raise ValueError('Chọn một địa chỉ IPv4 cụ thể trên mạng LAN, không dùng loopback.')
    return address


def _txt_value(value: str, label: str) -> bytes:
    encoded = _required_text(value, label).encode('utf-8')
    # A TXT string is at most 255 bytes including its property name and '='.
    if len(encoded) > 244:
        raise ValueError(f'{label} quá dài để công bố trên LAN.')
    return encoded


class Advertisement:
    """Own one registration and its multicast socket for the server lifetime."""

    def __init__(self, zeroconf: Zeroconf) -> None:
        self._zeroconf: Zeroconf | None = zeroconf

    def __enter__(self) -> Advertisement:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        zeroconf, self._zeroconf = self._zeroconf, None
        if zeroconf is not None:
            try:
                zeroconf.close()
            except ZeroconfError as error:
                raise OSError('Không thể dừng công bố kho trên LAN.') from error


def advertise(profile: ConnectionProfile, *, interface: str) -> Advertisement:
    """Publish one endpoint bound to the explicitly selected IPv4 interface."""
    address = _lan_address(interface)
    if len(profile.servers) != 1:
        raise ValueError('Chỉ công bố một máy tải trên giao diện mạng đã chọn.')
    endpoint, = profile.servers
    if _lan_address(endpoint.host) != address:
        raise ValueError('Địa chỉ máy tải phải khớp với giao diện LAN đã chọn.')

    port = _port(endpoint.port)
    label = 'sd-' + sha256(f'{address}:{port}'.encode('ascii')).hexdigest()[:32]
    properties = {
        b'repository': _txt_value(profile.name, 'Tên kho'),
        b'node': _txt_value(endpoint.name, 'Nhãn nút'),
    }
    if profile.repository_id is not None:
        properties[b'id'] = _txt_value(profile.repository_id, 'ID kho')
    info = ServiceInfo(
        SERVICE_TYPE, f'{label}.{SERVICE_TYPE}', server=f'{label}.local.',
        port=port, addresses=[address.packed], properties=properties,
    )
    try:
        zeroconf = Zeroconf(interfaces=[str(address)], ip_version=IPVersion.V4Only)
        try:
            zeroconf.register_service(info)
        except BaseException:
            with suppress(OSError, ZeroconfError):
                zeroconf.close()
            raise
    except ZeroconfError as error:
        raise OSError('Không thể công bố kho trên LAN.') from error
    return Advertisement(zeroconf)


def _decode_txt(properties: dict[bytes, bytes | None], key: bytes) -> str:
    field = properties.get(key)
    if not field:
        raise ValueError('Thiếu thuộc tính công bố LAN.')
    value = field.decode('utf-8')
    if not value.isprintable():
        raise ValueError('Thuộc tính công bố LAN không hợp lệ.')
    return _required_text(value, key.decode('ascii'))


def _service_profile(info: ServiceInfo) -> ConnectionProfile | None:
    if info.type.lower() != SERVICE_TYPE:
        return None
    addresses = info.parsed_addresses(IPVersion.V4Only)
    if len(addresses) != 1:
        return None
    try:
        host = str(_lan_address(addresses[0]))
        props = info.properties
        repository = _decode_txt(props, b'repository')
        node = _decode_txt(props, b'node')
        repository_id = _decode_txt(props, b'id') if b'id' in props else None
        return ConnectionProfile(repository, (ServerEndpoint(node, host, _port(info.port)),), repository_id)
    except ValueError:
        return None


def _group_services(infos: Iterable[ServiceInfo]) -> tuple[ConnectionProfile, ...]:
    groups: dict[tuple[bool, str], list[ConnectionProfile]] = {}
    for info in infos:
        profile = _service_profile(info)
        if profile is not None:
            key = (False, info.key) if profile.repository_id is None else (True, profile.repository_id)
            groups.setdefault(key, []).append(profile)

    result = []
    for candidates in groups.values():
        candidates.sort(key=lambda profile: (profile.servers[0].host, profile.servers[0].port,
                                             profile.servers[0].name, profile.name))
        first = candidates[0]
        endpoints = []
        seen_addresses = set()
        seen_labels = set()
        for candidate in candidates:
            node, = candidate.servers
            address = (node.host, node.port)
            if address in seen_addresses:
                continue
            label = node.name
            suffix = 2
            while label in seen_labels:
                label = f'{node.name} ({suffix})'
                suffix += 1
            endpoints.append(ServerEndpoint(label, *address))
            seen_addresses.add(address)
            seen_labels.add(label)
        result.append(ConnectionProfile(first.name, tuple(endpoints), first.repository_id))
    return tuple(sorted(result, key=lambda profile: (profile.name.casefold(), profile.repository_id or '',
                                                     profile.servers[0].host, profile.servers[0].port)))


async def _browse(duration: float, interface: str | None) -> tuple[ConnectionProfile, ...]:
    interfaces = [interface] if interface is not None else InterfaceChoice.All
    async with AsyncZeroconf(interfaces=interfaces, ip_version=IPVersion.V4Only) as zeroconf:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + duration
        active: dict[str, asyncio.Task[ServiceInfo | None]] = {}
        resolutions: set[asyncio.Task[ServiceInfo | None]] = set()

        async def resolve(service_type: str, name: str, timeout: int) -> ServiceInfo | None:
            try:
                return await zeroconf.async_get_service_info(service_type, name, timeout=timeout)
            except (BadTypeInNameException, NamePartTooLongException):
                return None

        def on_change(zeroconf, service_type, name, state_change):
            key = name.lower()
            previous = active.pop(key, None)
            if previous is not None and not previous.done():
                previous.cancel()
            remaining = int((deadline - loop.time()) * 1000)
            if state_change is not ServiceStateChange.Removed and remaining > 0:
                task = loop.create_task(resolve(service_type, name, remaining))
                active[key] = task
                resolutions.add(task)

        browser = AsyncServiceBrowser(zeroconf.zeroconf, SERVICE_TYPE, handlers=[on_change])
        try:
            await asyncio.sleep(duration)
        finally:
            await browser.async_cancel()
            for task in resolutions:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*resolutions, return_exceptions=True)
        return _group_services(
            info for task in active.values() if not task.cancelled() and (info := task.result()) is not None
        )


def browse(*, duration: float = 1.5, interface: str | None = None) -> tuple[ConnectionProfile, ...]:
    """Collect LAN candidates for a bounded window; call from a blocking worker.

    A completed DNS-SD resolution is not a liveness or identity check. The caller
    must probe the resulting SDP endpoints before allowing a connection.
    """
    if not math.isfinite(duration) or not 0 < duration <= 5:
        raise ValueError('Thời gian tìm kho trên LAN phải lớn hơn 0 và không quá 5 giây.')
    if interface is not None:
        interface = str(_lan_address(interface))
    try:
        return asyncio.run(_browse(duration, interface))
    except ZeroconfError as error:
        raise OSError('Không thể tìm kho trên LAN.') from error
