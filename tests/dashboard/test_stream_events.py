import json
import threading
import time


def _read_events(client, n, timeout=2.0):
    """Read n SSE events (or until timeout) from the stream response."""
    r = client.get("/stream/events", buffered=False)
    assert r.status_code == 200
    assert r.mimetype == "text/event-stream"
    events, buf = [], b""
    deadline = time.time() + timeout
    for chunk in r.response:
        buf += chunk
        while b"\n\n" in buf:
            block, _, buf = buf.partition(b"\n\n")
            if block.startswith(b":"):
                continue  # heartbeat comment
            data_lines = [l[6:] for l in block.split(b"\n") if l.startswith(b"data: ")]
            if data_lines:
                events.append(json.loads(b"".join(data_lines).decode()))
            if len(events) >= n:
                return events
        if time.time() > deadline:
            break
    return events


def test_snapshot_arrives_on_connect(client, fixture_ledger):
    events = _read_events(client, n=1)
    assert len(events) == 1
    assert events[0]["type"] == "snapshot"
    assert "pipeline_counts" in events[0]["payload"]


def test_emitted_events_stream_to_connected_client(app, client, fixture_ledger):
    from orchestrator.events import emit, Event
    from orchestrator.ledger import insert_signal, seed_test_parents

    # Seed the researcher so insert_signal passes the strict FK check.
    seed_test_parents(fixture_ledger, researcher_id="r_stream")

    def _later():
        time.sleep(0.1)
        insert_signal(fixture_ledger, signal_id="sig_s1", researcher_id="r_stream", payload={})
    threading.Thread(target=_later, daemon=True).start()

    events = _read_events(client, n=2)
    types = [e["type"] for e in events]
    assert types[0] == "snapshot"
    assert "signal.submitted" in types


def test_heartbeat_comment_line_sent_periodically(client, monkeypatch):
    # With heartbeat interval forced to 0.05s, we should see a ":\n\n"
    # comment block within 300ms.
    from orchestrator.routes import stream
    monkeypatch.setattr(stream, "HEARTBEAT_INTERVAL_SEC", 0.05)
    r = client.get("/stream/events", buffered=False)
    buf, deadline, saw_heartbeat = b"", time.time() + 0.3, False
    for chunk in r.response:
        buf += chunk
        if b":\n\n" in buf or b": heartbeat\n\n" in buf:
            saw_heartbeat = True
            break
        if time.time() > deadline:
            break
    assert saw_heartbeat
