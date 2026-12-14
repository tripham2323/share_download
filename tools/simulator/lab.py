"""Exercise the real client over isolated loopback servers and shaped routes."""

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal

from client import ClientConfig, DownloadController, DownloadEvent, DownloadResult, ServerEndpoint, download
from server import FileServer
from tools.simulator.router import RouterChannel

LabScenario = Literal['normal', 'slow', 'loss', 'failover', 'compare']


@dataclass(frozen=True)
class LabRun:
    sources: int
    seconds: float
    download: DownloadResult
    requeues: int


def run_lab(scenario: LabScenario, controller: DownloadController, *,
            on_run: Callable[[int], None] | None = None,
            on_event: Callable[[DownloadEvent], None] | None = None,
            sample_bytes: int = 4 * 1024 * 1024) -> tuple[LabRun, ...]:
    controller.check()
    with TemporaryDirectory(prefix='sharedownload-lab-') as directory:
        root = Path(directory)
        source = root / 'mau-lab.dat'
        block = bytes(range(256)) * 256
        with source.open('wb') as target:
            for offset in range(0, sample_bytes, len(block)):
                controller.check()
                remaining = sample_bytes - offset
                target.write(block if remaining >= len(block) else block[:remaining])
        runs = []
        for count in (1, 3) if scenario == 'compare' else (3,):
            controller.check()
            if on_run is not None:
                on_run(count)
            runs.append(_trial(source, count, scenario, controller, on_event))
        return tuple(runs)


def _trial(source: Path, count: int, scenario: LabScenario,
           controller: DownloadController, on_event: Callable[[DownloadEvent], None] | None) -> LabRun:
    names = ('S1', 'S2', 'S3')[:count]
    rates = (8000, 300 if scenario == 'slow' else 5600, 3600)
    routes = {}
    with ExitStack() as cleanup:
        for name, kbps in zip(names, rates):
            controller.check()
            server = FileServer(source, '127.0.0.1', 0)
            cleanup.callback(server.shutdown)
            server.start()
            route = RouterChannel(name, 0, *server.address, bandwidth_bps=kbps * 1000)
            cleanup.callback(route.stop)
            route.start()
            routes[name] = route

        endpoints = tuple(ServerEndpoint(name, '127.0.0.1', routes[name].listen_port) for name in names)
        config = ClientConfig(endpoints, source.name, source.with_name(f'result-{count}.dat'),
                              chunk_size=65_536, connect_timeout=2, read_timeout=4)
        fault_source = {'loss': 'S2', 'failover': 'S3'}.get(scenario)
        first_complete = False
        fault_applied = False
        requeues = 0

        def event(update: DownloadEvent):
            nonlocal first_complete, fault_applied, requeues
            if fault_source and update.server == fault_source and not fault_applied:
                if update.kind == 'chunk':
                    first_complete = True
                elif update.kind == 'chunk_start' and first_complete:
                    fault_applied = True
                    if scenario == 'failover':
                        routes[fault_source].stop()
                    else:
                        routes[fault_source].disconnect()
                    if on_event is not None:
                        on_event(DownloadEvent('lab_fault', server=fault_source, chunk_id=update.chunk_id))
            if update.kind == 'chunk_requeued':
                requeues += 1
            if on_event is not None:
                on_event(update)

        started = monotonic()
        result = download(config, controller=controller, event_callback=event)
        return LabRun(count, monotonic() - started, result, requeues)
