"""Pytest configuration for mini-admin-dashboard tests."""

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

# Add parent directory to sys.path so tests can import modules from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def tmp_home(tmp_path):
    """A throwaway $HOME so tests never touch the real ~/.jobcost, ~/.jobstate, etc."""
    return tmp_path


@pytest.fixture
def write_jobstate(tmp_home, monkeypatch):
    """Write a ~/.jobstate/<key>.json fixture file, patching $HOME to tmp_home
    first so control_api/watchdog read it instead of the real machine state.
    """
    monkeypatch.setenv("HOME", str(tmp_home))

    def _write(jobstate_key, **fields):
        state_dir = tmp_home / ".jobstate"
        state_dir.mkdir(parents=True, exist_ok=True)
        data = {"name": jobstate_key}
        data.update(fields)
        (state_dir / (jobstate_key + ".json")).write_text(json.dumps(data))
        return data

    return _write


@pytest.fixture
def write_jobcost(tmp_home, monkeypatch):
    """Write a ~/.jobcost/<job_id>.json fixture file, same $HOME patching as
    write_jobstate."""
    monkeypatch.setenv("HOME", str(tmp_home))

    def _write(job_id, **fields):
        cost_dir = tmp_home / ".jobcost"
        cost_dir.mkdir(parents=True, exist_ok=True)
        (cost_dir / (job_id + ".json")).write_text(json.dumps(fields))
        return fields

    return _write


class _Response:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return json.loads(self._body)


class _Client:
    """Tiny stand-in for a requests.Session, just enough to drive
    control_api's real HTTP server over loopback in tests."""

    def __init__(self, base_url):
        self.base_url = base_url

    def get(self, path):
        return self._request("GET", path)

    def _request(self, method, path):
        request = urllib.request.Request(self.base_url + path, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return _Response(resp.status, resp.read())
        except urllib.error.HTTPError as error:
            return _Response(error.code, error.read())


@pytest.fixture
def client(tmp_home, monkeypatch):
    """A real control_api server, bound to an OS-assigned loopback port and
    running in a background thread, with $HOME patched to tmp_home so it
    reads jobstate/jobcost fixtures instead of the real machine's."""
    monkeypatch.setenv("HOME", str(tmp_home))
    from control_api import build_server

    server = build_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield _Client("http://127.0.0.1:%d" % port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
