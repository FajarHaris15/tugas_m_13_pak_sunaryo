"""Tes otomatis untuk aplikasi API Nilai.

Dijalankan di CI (job ci). Tes yang membutuhkan database dilewati
jika DATABASE_URL tidak diset.
"""
import os
import socket
import subprocess
import sys
import time
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app.py"
DB = os.getenv("DATABASE_URL", "")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(port, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


@pytest.fixture(scope="module")
def server():
    port = free_port()
    env = dict(os.environ, PORT=str(port), APP_VERSION="9.9.9", GIT_COMMIT="testcommit",
               STARTUP_DELAY_SECONDS="0", DATABASE_URL=DB or "postgresql://invalid:invalid@127.0.0.1:1/x")
    proc = subprocess.Popen([sys.executable, str(APP)], env=env)
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if call(port, "GET", "/version")[0] == 200:
                break
        except OSError:
            time.sleep(0.2)
    yield port
    proc.terminate()
    proc.wait(timeout=10)


def test_version_tanpa_database(server):
    status, body = call(server, "GET", "/version")
    assert status == 200
    assert body == {"version": "0.0.0-sengaja-gagal", "commit": "testcommit"}


@pytest.mark.skipif(not DB, reason="DATABASE_URL tidak diset")
def test_startup_dan_ready_setelah_database_siap(server):
    deadline = time.time() + 20
    while time.time() < deadline and call(server, "GET", "/startup")[0] != 200:
        time.sleep(0.5)
    assert call(server, "GET", "/startup")[0] == 200
    assert call(server, "GET", "/ready")[0] == 200
    assert call(server, "GET", "/health")[0] == 200
    assert call(server, "GET", "/live")[0] == 200


@pytest.mark.skipif(not DB, reason="DATABASE_URL tidak diset")
def test_simpan_dan_baca_nilai(server):
    status, _ = call(server, "POST", "/nilai", {"nim": "NIM-TEST-001", "nilai": 90})
    assert status == 201
    status, body = call(server, "GET", "/nilai/NIM-TEST-001")
    assert status == 200 and body == {"nim": "NIM-TEST-001", "nilai": 90}


@pytest.mark.skipif(not DB, reason="DATABASE_URL tidak diset")
def test_injeksi_kegagalan_readiness_dan_pemulihan(server):
    assert call(server, "POST", "/admin/fail?probe=ready")[0] == 200
    assert call(server, "GET", "/ready")[0] == 503
    assert call(server, "GET", "/live")[0] == 200
    assert call(server, "POST", "/admin/recover")[0] == 200
    assert call(server, "GET", "/ready")[0] == 200


def test_input_tidak_valid_ditolak(server):
    assert call(server, "POST", "/nilai", {"nim": "", "nilai": 90})[0] == 400
    assert call(server, "POST", "/nilai", {"nim": "X", "nilai": 150})[0] == 400
