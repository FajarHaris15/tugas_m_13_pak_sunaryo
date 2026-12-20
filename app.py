"""API Nilai Mahasiswa - aplikasi latihan DevOps (Kubernetes & CI/CD).

Kontrak endpoint sesuai materi:
  /startup  -> 200 setelah inisialisasi (tabel database siap)
  /live     -> 200 jika proses sehat secara internal
  /ready    -> 200 jika siap melayani (inisialisasi selesai + database terjangkau)
  /health   -> alias /ready (dipakai smoke test CI)
  /version  -> identitas versi dan commit
  /nilai    -> GET daftar nilai, POST simpan nilai (upsert per NIM)
  /nilai/<nim> -> GET satu nilai
Endpoint injeksi kegagalan (khusus latihan, dimatikan dengan ADMIN_ENABLED=false):
  POST /admin/fail?probe=ready|live  -> probe terkait gagal
  POST /admin/recover                -> kegagalan dihentikan
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import psycopg

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
GIT_COMMIT = os.getenv("GIT_COMMIT", "dev")
DATABASE_URL = os.getenv("DATABASE_URL", "")
STARTUP_DELAY = float(os.getenv("STARTUP_DELAY_SECONDS", "5"))
ADMIN_ENABLED = os.getenv("ADMIN_ENABLED", "true").lower() == "true"
PORT = int(os.getenv("PORT", "8080"))

state = {"started": False, "fail_ready": False, "fail_live": False}


def connect():
    return psycopg.connect(DATABASE_URL, connect_timeout=2, autocommit=True)


def init_db():
    """Inisialisasi di latar belakang; mencoba ulang sampai database tersedia."""
    while True:
        try:
            with connect() as conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS nilai (
                         nim TEXT PRIMARY KEY,
                         nilai INTEGER NOT NULL,
                         created_at TIMESTAMPTZ NOT NULL DEFAULT now())"""
                )
            time.sleep(STARTUP_DELAY)
            state["started"] = True
            print("startup selesai", flush=True)
            return
        except Exception as exc:  # database belum siap
            print("menunggu database:", exc, flush=True)
            time.sleep(2)


def db_ok():
    try:
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except Exception:
        return False


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw) if raw else {}

    def log_message(self, fmt, *args):
        print(self.address_string(), fmt % args, flush=True)

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/")
        try:
            if path == "/startup":
                return self._send(200 if state["started"] else 503, {"started": state["started"]})
            if path == "/live":
                return self._send(500 if state["fail_live"] else 200, {"live": not state["fail_live"]})
            if path in ("/ready", "/health"):
                ok = state["started"] and not state["fail_ready"] and db_ok()
                return self._send(200 if ok else 503, {"ready": ok})
            if path == "/version":
                return self._send(200, {"version": APP_VERSION, "commit": GIT_COMMIT})
            if path == "/nilai":
                with connect() as conn:
                    rows = conn.execute("SELECT nim, nilai FROM nilai ORDER BY nim LIMIT 100").fetchall()
                return self._send(200, [{"nim": r[0], "nilai": r[1]} for r in rows])
            if path.startswith("/nilai/"):
                nim = path[len("/nilai/"):]
                with connect() as conn:
                    row = conn.execute("SELECT nim, nilai FROM nilai WHERE nim = %s", (nim,)).fetchone()
                if not row:
                    return self._send(404, {"error": "data tidak ditemukan"})
                return self._send(200, {"nim": row[0], "nilai": row[1]})
            return self._send(404, {"error": "path tidak dikenal"})
        except Exception:
            return self._send(503, {"error": "database tidak tersedia"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        query = parse_qs(parsed.query)
        if path.startswith("/admin/"):
            if not ADMIN_ENABLED:
                return self._send(404, {"error": "path tidak dikenal"})
            if path == "/admin/fail":
                probe = query.get("probe", [""])[0]
                if probe not in ("ready", "live"):
                    return self._send(400, {"error": "probe harus ready atau live"})
                state["fail_" + probe] = True
                return self._send(200, {"injected": probe})
            if path == "/admin/recover":
                state["fail_ready"] = state["fail_live"] = False
                return self._send(200, {"recovered": True})
            return self._send(404, {"error": "path tidak dikenal"})
        if path == "/nilai":
            try:
                data = self._body()
            except json.JSONDecodeError:
                return self._send(400, {"error": "JSON tidak valid"})
            nim = str(data.get("nim", "")).strip()
            nilai = data.get("nilai")
            valid = nim and isinstance(nilai, int) and not isinstance(nilai, bool) and 0 <= nilai <= 100
            if not valid:
                return self._send(400, {"error": "nim wajib diisi, nilai harus bilangan bulat 0-100"})
            try:
                with connect() as conn:
                    conn.execute(
                        "INSERT INTO nilai (nim, nilai) VALUES (%s, %s) "
                        "ON CONFLICT (nim) DO UPDATE SET nilai = EXCLUDED.nilai",
                        (nim, nilai),
                    )
            except Exception:
                return self._send(503, {"error": "database tidak tersedia"})
            return self._send(201, {"nim": nim, "nilai": nilai})
        return self._send(404, {"error": "path tidak dikenal"})


if __name__ == "__main__":
    threading.Thread(target=init_db, daemon=True).start()
    print(f"API Nilai {APP_VERSION} (commit {GIT_COMMIT}) mendengarkan di port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
