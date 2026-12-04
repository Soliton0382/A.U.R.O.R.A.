# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Phase B of N180 (prt_actions.upload, from a print job; tested against the fake printer): a file sent to a printer of
the LAN-only MQTT family by `PUT /upload` (docs/local/N180_ricerca.md §2, verified in three independent codes).

Pieces of at most 1 MiB, in order, on ONE keep-alive connection; each with Content-Range, the whole file's MD5, its
name and the access code (X-Token). A piece is never sent twice: a retry after HTTP 429 corrupted the file on the
real printer (MD5 error at the end), so any failure ends the upload and the caller starts it again from the first
byte (`Restart`). The address is the one prt_net checked; the code is never in a message.
"""
from __future__ import annotations

import hashlib
import http.client
import json
from pathlib import Path

PIECE = 1024 * 1024
LIMIT = 100 * 1024 * 1024                 # the family's own limit (its documentation)


class Restart(RuntimeError):
    """The upload stopped; start it again from the beginning, never from the piece that failed."""


def send(ip: str, port: int, code: str, path, name: str, timeout: float = 30.0) -> dict:
    p = Path(path)
    size = p.stat().st_size
    if not 0 < size <= LIMIT:
        raise ValueError("a file of 1 byte to 100 MB")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("a plain file name")
    md5 = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(PIECE), b""):
            md5.update(chunk)
    digest, pieces = md5.hexdigest(), 0
    conn = http.client.HTTPConnection(ip, port, timeout=timeout)
    try:
        with p.open("rb") as f:
            start = 0
            while start < size:
                body = f.read(PIECE)
                end = start + len(body) - 1
                conn.request("PUT", "/upload", body=body, headers={
                    "Content-Type": "application/octet-stream", "Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{end}/{size}", "X-File-Name": name, "X-File-MD5": digest,
                    "X-Token": code, "Accept": "application/json"})
                r = conn.getresponse()
                raw = r.read(65537)                     # C887 (N176 L9): a LAN device's answer, bounded
                if len(raw) > 65536:
                    raise Restart(f"an answer too long at byte {start}")
                if r.status != 200:
                    raise Restart(f"HTTP {r.status} at byte {start}" + (": the printer is busy" if r.status == 429 else ""))
                try:
                    err = int((json.loads(raw.decode("utf-8")) or {}).get("error_code", 0))
                except (ValueError, AttributeError, TypeError):
                    raise Restart(f"not an answer at byte {start}") from None
                if err:
                    raise Restart(f"error {err} at byte {start}")
                pieces += 1
                start = end + 1
    except OSError as e:
        raise Restart(f"connection lost ({type(e).__name__})") from None
    finally:
        conn.close()
    return {"uploaded": name, "bytes": size, "pieces": pieces, "md5": digest}
