#!/usr/bin/env python3
"""Easy 3D Repair: local 3D-model repair app. Runs only on your machine (127.0.0.1)."""
import json
import re
import shutil
import tempfile
import threading
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from loaders import SUPPORTED
from repair_core import repair_mesh

HOST, PORT = "127.0.0.1", 8765
ROOT = Path(__file__).parent
WORK = Path(tempfile.mkdtemp(prefix="easy3drepair_"))
MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB
SAVE_DIR = ROOT / "fixed"  # a copy of every repaired file is kept here too
ALLOWED = SUPPORTED
RESULTS = {}          # id -> output path + download name
LOCK = threading.Lock()  # one repair at a time (memory friendly)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._send(200, (ROOT / "static/index.html").read_bytes(),
                              "text/html; charset=utf-8")
        m = re.fullmatch(r"/download/([0-9a-f]{32})", u.path)
        if m and m.group(1) in RESULTS:
            path, name = RESULTS[m.group(1)]
            data = Path(path).read_bytes()
            # HTTP headers must be latin-1: give an ASCII fallback plus the real UTF-8 name
            ascii_name = re.sub(r'[^A-Za-z0-9._ ()-]', "_", name)
            return self._send(200, data, "model/stl", {
                "Content-Disposition":
                    f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/repair":
            return self._send(404, {"error": "not found"})
        q = parse_qs(u.query)
        name = Path(q.get("name", ["model.stl"])[0]).name or "model.stl"
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            return self._send(400, {"error": f"Unsupported file type {ext}"})
        n = int(self.headers.get("Content-Length", 0))
        if n <= 0 or n > MAX_UPLOAD:
            return self._send(400, {"error": "Empty or too large upload"})

        jid = uuid.uuid4().hex
        src = WORK / f"{jid}_in{ext}"
        out = WORK / f"{jid}_out.stl"
        with open(src, "wb") as f:  # stream to disk
            left = n
            while left:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)

        def num(key, cast, default):
            try:
                return cast(q[key][0])
            except (KeyError, ValueError, IndexError):
                return default

        max_hole = num("max_hole", float, None)
        if max_hole is not None and max_hole <= 0:
            max_hole = None
        keep_small = q.get("keep_small", ["0"])[0] == "1"
        logs = []
        try:
            with LOCK:
                rep = repair_mesh(
                    str(src), str(out), log=logs.append,
                    max_hole_mm=max_hole,
                    min_shell_faces=0 if keep_small else 500)
            dl = Path(name).stem + "_fixed.stl"
            RESULTS[jid] = (str(out), dl)
            try:
                SAVE_DIR.mkdir(exist_ok=True)
                saved = SAVE_DIR / dl
                n_ = 1
                while saved.exists():
                    n_ += 1
                    saved = SAVE_DIR / f"{Path(dl).stem}_{n_}.stl"
                shutil.copyfile(out, saved)
                rep["saved_to"] = str(saved)
            except OSError:
                pass
            rep.update(id=jid, download_name=dl, log=logs)
            self._send(200, rep)
        except Exception as e:  # report to the UI instead of crashing
            traceback.print_exc()
            self._send(500, {"error": str(e), "log": logs})
        finally:
            src.unlink(missing_ok=True)


def main():
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Easy 3D Repair running at {url}  (Ctrl+C to stop)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
