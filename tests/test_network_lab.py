import pytest

from client import DownloadCancelled, DownloadController
from tools.simulator.lab import run_lab


def test_failover_requeues_s3_data_to_a_surviving_source():
    events = []
    result, = run_lab('failover', DownloadController(), on_event=events.append,
                      sample_bytes=1_048_576)
    retried = {e.chunk_id for e in events if e.kind == 'chunk_requeued' and e.server == 'S3'}
    assert retried
    assert all(any(e.kind == 'chunk' and e.chunk_id == chunk and e.server in ('S1', 'S2')
                   for e in events) for chunk in retried)
    assert result.download.per_server_bytes['S3'] > 0
    assert result.download.bytes_written == 1_048_576
    assert result.download.file_sha256 == run_lab('normal', DownloadController(), sample_bytes=1_048_576)[0].download.file_sha256


def test_loss_scenario_retries_and_still_completes():
    events = []
    result, = run_lab('loss', DownloadController(), on_event=events.append, sample_bytes=1_048_576)
    assert any(e.kind == 'chunk_requeued' and e.server == 'S2' for e in events)
    assert result.download.bytes_written == 1_048_576


def test_comparison_uses_same_payload_and_reports_real_contributions():
    one, three = run_lab('compare', DownloadController(), sample_bytes=1_048_576)
    assert one.download.file_sha256 == three.download.file_sha256
    assert one.download.per_server_bytes == {'S1': 1_048_576}
    assert len([amount for amount in three.download.per_server_bytes.values() if amount]) == 3
    assert one.seconds > 0 and three.seconds > 0


def test_slow_route_still_contributes_without_holding_up_the_other_sources():
    result, = run_lab('slow', DownloadController(), sample_bytes=1_048_576)
    amounts = result.download.per_server_bytes
    assert 0 < amounts['S2'] < amounts['S1']
    assert sum(amounts.values()) == 1_048_576
 
 
def test_lab_stops_without_starting_second_run():
    control = DownloadController()
    runs = []

    def cancel_first(event):
        if event.kind == 'chunk':
            control.cancel()

    with pytest.raises(DownloadCancelled):
        run_lab('compare', control, on_run=runs.append, on_event=cancel_first, sample_bytes=1_048_576)
    assert runs == [1]
