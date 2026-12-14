"""
Module Router: Mô phỏng Router R đứng giữa Client C1 và các Server S1, S2, S3.

Đặc điểm theo đề bài:
1. Nhánh Server - Router có băng thông giới hạn (100 ~ 1000 Kbps) và có thể mất gói (Packet Loss).
2. Nhánh Router - C1 băng thông cao (10 Mbps).
3. Đóng vai trò làm Network Proxy điều phối lưu lượng.
"""

import random
import socket
import threading
from typing import List, Dict, Any

from .rate_limiter import TokenBucketLimiter


class RouterChannel(threading.Thread):
    """Một kênh chuyển tiếp dữ liệu của Router ứng với 1 Server cụ thể."""
    def __init__(
        self,
        channel_id: str,
        listen_port: int,
        target_host: str,
        target_port: int,
        bandwidth_bps: int,
        packet_loss_rate: float = 0.0
    ):
        super().__init__(daemon=True)
        self.channel_id = channel_id
        self.listen_port = listen_port
        self.target_host = target_host
        self.target_port = target_port
        self.limiter = TokenBucketLimiter(bandwidth_bps)
        self.loss_rate = packet_loss_rate
        self._stopped = threading.Event()
        self._lock = threading.Lock()
        self._connections: set[socket.socket] = set()
        self._listener: socket.socket | None = None
 
    def start(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind(("127.0.0.1", self.listen_port))
            listener.listen(20)
            listener.settimeout(0.1)
        except OSError:
            listener.close()
            raise
        self.listen_port = listener.getsockname()[1]
        self._listener = listener
        super().start()
 
    def run(self):
        listener = self._listener
        while not self._stopped.is_set():
            try:
                client, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with self._lock:
                if self._stopped.is_set():
                    client.close()
                    break
                self._connections.add(client)
            threading.Thread(target=self._handle_proxy, args=(client,), daemon=True).start()
 
    @staticmethod
    def _close(*connections):
        for conn in connections:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()
 
    def _handle_proxy(self, client: socket.socket):
        try:
            target = socket.create_connection((self.target_host, self.target_port), timeout=2)
            target.settimeout(None)
        except OSError:
            with self._lock:
                self._connections.discard(client)
            client.close()
            return
 
        with self._lock:
            if client not in self._connections:
                target.close()
                return
            self._connections.add(target)
 
        def forward(src: socket.socket, dst: socket.socket, limit: bool):
            try:
                while data := src.recv(8192):
                    if limit:
                        self.limiter.limit(len(data))
                        # A dropped response is modelled as an interrupted TCP connection.
                        if self.loss_rate and random.random() < self.loss_rate:
                            break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                with self._lock:
                    self._connections.difference_update((client, target))
                self._close(client, target)
 
        threading.Thread(target=forward, args=(client, target, False), daemon=True).start()
        forward(target, client, True)
 
    def disconnect(self):
        """Drop open streams but keep accepting new connections."""
        with self._lock:
            connections = tuple(self._connections)
            self._connections.clear()
        self._close(*connections)
 
    def stop(self):
        self._stopped.set()
        if self._listener is not None:
            self._listener.close()
        self.disconnect()
        if self.is_alive():
            self.join()
 
 
class NetworkRouter:
    """Mô phỏng toàn bộ Router R với các kênh nối tới S1, S2, S3."""
    def __init__(self, routes_config: List[Dict[str, Any]]):
        self.channels: List[RouterChannel] = []
        for cfg in routes_config:
            ch = RouterChannel(
                channel_id=cfg["channel_id"],
                listen_port=cfg["listen_port"],
                target_host=cfg["target_host"],
                target_port=cfg["target_port"],
                bandwidth_bps=cfg["bandwidth_bps"],
                packet_loss_rate=cfg.get("packet_loss_rate", 0.0)
            )
            self.channels.append(ch)

    def start(self):
        for ch in self.channels:
            ch.start()
        print("[Router R] Đã khởi động các kênh chuyển tiếp:")
        for ch in self.channels:
            bw_kbps = ch.limiter.rate_bytes_per_sec * 8 / 1000
            print(f"  • {ch.channel_id}: Router Port {ch.listen_port} ➔ Target {ch.target_port} "
                  f"[Băng thông: {bw_kbps:.0f} Kbps, Rớt gói: {ch.loss_rate * 100:.1f}%]")

    def stop(self):
        for ch in self.channels:
            ch.stop()
        print("[Router R] Đã dừng tất cả các kênh.")
