"""The tunnel heartbeat must record success only when /ready answers 200."""
import http.server
import threading

import pytest

import cloudflared_heartbeat as hb


def serve(status):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run(monkeypatch, url):
    calls = []
    monkeypatch.setattr(hb, "URL", url)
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
