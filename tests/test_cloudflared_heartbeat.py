"""The tunnel heartbeat must record success only when /ready answers 200."""
import http.server
import threading

import pytest

import cloudflared_heartbeat as hb


def serve(*statuses):
    """Answer with each status in turn, then keep repeating the last one."""
    remaining = list(statuses)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(remaining.pop(0) if len(remaining) > 1 else remaining[0])
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run(monkeypatch, url):
    calls = []
    monkeypatch.setattr(hb, "URL", url)
    monkeypatch.setattr(hb, "RETRY_SECONDS", 0, raising=False)
    monkeypatch.setattr(hb.subprocess, "run", lambda args, **kw: calls.append(args))
    return hb.main(), calls


@pytest.mark.parametrize("status,code,action", [(200, 0, "success"), (503, 1, "failure")])
def test_reports_what_ready_says(monkeypatch, status, code, action):
    server = serve(status)
    try:
        result, calls = run(monkeypatch, "http://127.0.0.1:%d/ready" % server.server_port)
    finally:
        server.shutdown()
        server.server_close()
    assert result == code
    assert calls[0][2:4] == [action, "cloudflared-ssh"]
    assert calls[1][1:] == ["cloudflared-ssh", str(code)]


def test_nothing_listening_is_a_failure(monkeypatch):
    server = serve(200)
    port = server.server_port
    server.shutdown()
    server.server_close()
    result, calls = run(monkeypatch, "http://127.0.0.1:%d/ready" % port)
    assert result == 1
    assert calls[0][2] == "failure"


def test_waits_for_a_tunnel_that_is_still_connecting(monkeypatch):
    """Right after a boot, /ready says 503 for a while. That is not an outage."""
    server = serve(503, 503, 200)
    try:
        result, calls = run(monkeypatch, "http://127.0.0.1:%d/ready" % server.server_port)
    finally:
        server.shutdown()
        server.server_close()
    assert result == 0
    assert [c[2] for c in calls if "jobstate.py" in c[1]] == ["success"]
    assert calls[-1][1:] == ["cloudflared-ssh", "0"]
