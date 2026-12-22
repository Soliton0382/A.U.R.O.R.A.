# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The fake printer's HTTP sides (fake_printer.py): `PUT /upload` as the family's SDK sends it (pieces of at most
1 MiB, Content-Range contiguous, X-Token, X-File-MD5 of the whole file checked at the last piece; 429 when «busy»),
`GET /download`, `GET /system/info` → 404 as on the stock firmware; and the camera's MJPEG (two frames, only after
1042). Both bound to 127.0.0.1 on a port the system chooses."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PIECE = 1024 * 1024
# a 1×1 JPEG (SOI … EOI): what matters to the reader is the frame's markers
JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c19"
                     "12130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b08"
                     "0001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffda000801"
                     "0100003f00d2cf20ffd9")


def http_server(fake) -> ThreadingHTTPServer:
    partial: dict[str, bytearray] = {}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"                    # keep-alive: every piece on one connection

        def log_message(self, *a):
            pass

        def _json(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_PUT(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n)
            fake.puts = getattr(fake, "puts", 0) + 1
            if urlparse(self.path).path != "/upload":
                return self._json(404, {"error_code": 1001})
            if fake.busy_upload and fake.puts >= getattr(fake, "busy_at", 1):
                fake.busy_upload = False                 # busy once, then free again
                return self._json(429, {"error_code": 1009})
            if self.headers.get("X-Token") != fake.password:
                return self._json(401, {"error_code": 1000})
            name, md5 = self.headers.get("X-File-Name") or "", self.headers.get("X-File-MD5") or ""
            try:
                rng = self.headers["Content-Range"].removeprefix("bytes ")
                span, total = rng.split("/")
                a, b = (int(x) for x in span.split("-"))
                total = int(total)
            except (KeyError, ValueError, AttributeError):
                return self._json(200, {"error_code": 1003})
            buf = partial.setdefault(name, bytearray())
            if a == 0:
                buf.clear()
            if a != len(buf) or b - a + 1 != len(body) or len(body) > PIECE:
                partial.pop(name, None)
                return self._json(200, {"error_code": 9000})
            buf += body
            if len(buf) == total:
                data = bytes(partial.pop(name))
                if hashlib.md5(data).hexdigest() != md5:
                    return self._json(200, {"error_code": 9004})
                fake.stored[name] = data
                with fake.lock:
                    fake.files[name] = {"size": len(data), "layer": 10, "print_time": 600}
            return self._json(200, {"error_code": 0, "offset": len(buf) if name in partial else total})

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/download":
                name = (parse_qs(u.query).get("file_name") or [""])[0]
                if (parse_qs(u.query).get("X-Token") or [""])[0] != fake.password:
                    return self._json(401, {"error_code": 1000})
                if name not in fake.stored:
                    return self._json(404, {"error_code": 1002})
                data = fake.stored[name]
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return None
            return self._json(404, {"error_code": 1001})        # /system/info too: 404 as the stock firmware

    srv = ThreadingHTTPServer((HOST, 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def cam_server(fake) -> ThreadingHTTPServer:
    class C(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):                                # any path gives the stream, as the stock firmware
            if not fake.camera_on:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            # a live stream when a test asks one (cam_frames, cam_gap): the connections counted, as the printer's few
            fake.cam_connections = getattr(fake, "cam_connections", 0) + 1
            try:
                for _ in range(getattr(fake, "cam_frames", 2)):
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(JPEG)
                                     + JPEG + b"\r\n")
                    self.wfile.flush()
                    time.sleep(getattr(fake, "cam_gap", 0.0))
            except OSError:                              # the viewer went away
                pass
            finally:
                fake.cam_connections -= 1

    srv = ThreadingHTTPServer((HOST, 0), C)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
