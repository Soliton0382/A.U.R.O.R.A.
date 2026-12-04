# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The first printer driver (N180): the LAN-only MQTT printer family (docs/local/N180_ricerca.md, the facts verified in
its maker's own SDK, Apache-2.0, and in an independent client).

The printer is the broker: MQTT 3.1.1 on 1883 in plain text, user «elegoo» and the access code (the published default
when none is set), then a registration on `<root>/<sn>/api_register` and a PING every 10 s (without it the printer
drops the client after about 65 s). Commands are `{"id", "method", "params"}` on `<root>/<sn>/<client>/api_request`,
answered on `.../api_response` with the same id; the state is pushed on `<root>/<sn>/api_status` as 6000 deltas, merged
here into the full state (1002) kept in memory; after 5 gaps in their `sequence` the full state is asked again.
Discovery: `{"id": 0, "method": 7000}` by UDP to 52700, answered with the serial and whether LAN-only and the access
code are on. The camera (MJPEG on 8080) after method 1042. The upload (HTTP PUT on 80, phase B) is in prt_upload.

One connection per printer (the family accepts about 4 clients in all), opened on first use and closed after
IDLE_S without a call. The access code never goes into a log, an exception or a returned value.
"""
from __future__ import annotations

import http.client
import itertools
import json
import re
import secrets
import socket
import threading
import time

from . import prt_driver, prt_mqtt
from .prt_driver import PrinterError, Unreachable

ROOT, USER, DEFAULT_CODE = "elegoo", "elegoo", "123456"
PORTS = {"mqtt": 1883, "discovery": 52700, "http": 80, "camera": 8080}
PING_S, IDLE_S, ANSWER_S, GAPS = 10.0, 120.0, 5.0, 5
_NEXT = itertools.count(1)       # C864: a client id never shared by two sessions of this process
ERRORS = {1000: "the access code was refused", 1001: "unknown command", 1002: "no such folder",
          1003: "invalid parameter", 1004: "the file could not be written", 1009: "the printer is busy",
          1010: "the printer is not printing", 1012: "no such task", 9000: "upload offset wrong", 9004: "upload MD5 wrong"}


# C887 (N176 L9): what a LAN device sends is bounded — the discovery's answer only from the printer's own address, its
# serial (it goes into the MQTT topics) of the store's letters, the merged state at most STATE_CAP bytes as JSON
SERIAL = re.compile(r"[A-Za-z0-9_-]{1,40}")
STATE_CAP = 256 * 1024


def _too_big(d: dict) -> bool:
    try:
        return len(json.dumps(d)) > STATE_CAP
    except (TypeError, ValueError):
        return True


def _same(a: str, b: str) -> bool:
    import ipaddress
    try:
        return ipaddress.ip_address(str(a).split("%")[0]) == ipaddress.ip_address(str(b).split("%")[0])
    except ValueError:
        return False


def merge(into: dict, delta: dict) -> dict:
    """A 6000 delta into the full state: dictionaries merged level by level, everything else replaced."""
    for k, v in delta.items():
        if isinstance(v, dict) and isinstance(into.get(k), dict):
            merge(into[k], v)
        else:
            into[k] = v
    return into


def _state(ms: dict) -> str:
    st, sub = ms.get("status"), ms.get("sub_status")
    if sub == 2077:
        return "finished"
    if st == 1:
        return "idle"
    if st == 2:
        return {2501: "pausing", 2502: "paused", 2503: "stopping", 2504: "stopping"}.get(sub, "printing")
    if st == 14:
        return "error"
    return "busy" if isinstance(st, int) and st != 0 else "unknown"


def normalise(full: dict, lan_only: bool | None = None) -> dict:
    ms, ps = full.get("machine_status") or {}, full.get("print_status") or {}
    ex, bed = full.get("extruder") or {}, full.get("heater_bed") or {}
    return {"state": _state(ms), "progress": ms.get("progress"), "file": ps.get("filename") or None,
            "layer": ps.get("current_layer"), "layers": ps.get("total_layer"), "remaining_s": ps.get("remaining_time_sec"),
            "temps": {"nozzle": ex.get("temperature"), "nozzle_target": ex.get("target"), "bed": bed.get("temperature"),
                      "bed_target": bed.get("target"),
                      "chamber": (full.get("ztemperature_sensor") or {}).get("temperature")},
            "camera": (full.get("external_device") or {}).get("camera"), "exceptions": ms.get("exception_status") or [],
            "lan_only": lan_only}


def _flag(v) -> bool | None:
    return None if v is None else bool(int(v)) if isinstance(v, (int, str)) and str(v).isdigit() else bool(v)


class LanMqtt(prt_driver.Driver):
    name = "lan_mqtt"
    label = "LAN MQTT (access code)"

    def __init__(self, ip: str, serial: str = "", code: str = "", ports: dict | None = None):
        super().__init__(ip, serial, code, {**PORTS, **(ports or {})})
        self._lock, self._cond = threading.Lock(), threading.Condition()
        self._client: prt_mqtt.Client | None = None
        # C864: four random digits (the SDK's form) collided 1 in ~900 among 5 sessions; the id is free (N180_ricerca)
        self._cid = f"1_PC_{secrets.randbelow(10 ** 6):06d}{next(_NEXT) % 100:02d}"
        self._id, self._waiting = 0, {}
        self._full: dict | None = None
        self._seq, self._gaps, self.refetches = None, 0, 0
        self._registered: dict | None = None
        self._used = self._pong = 0.0
        self.lan_only: bool | None = None
        self.sent: list[int] = []                                      # the methods sent (the tests read it)

    # ---- discovery and reachability ---------------------------------------------------------------------------------
    def discover(self, timeout: float = 1.5) -> dict | None:
        with socket.socket(socket.AF_INET6 if ":" in self.ip else socket.AF_INET, socket.SOCK_DGRAM) as s:
            end = time.monotonic() + timeout
            try:
                s.sendto(json.dumps({"id": 0, "method": 7000}).encode(), (self.ip, self.ports["discovery"]))
                while (left := end - time.monotonic()) > 0:
                    s.settimeout(left)
                    data, sender = s.recvfrom(65536)
                    if not _same(sender[0], self.ip):          # C887: another device of the LAN answering
                        continue
                    found = (json.loads(data.decode("utf-8")) or {}).get("result") or None
                    if isinstance(found, dict) and found.get("sn") is not None and \
                            not SERIAL.fullmatch(str(found.get("sn"))):
                        found = {k: v for k, v in found.items() if k != "sn"}   # C887: never into a topic
                    return found if isinstance(found, dict) else None
            except (OSError, ValueError, AttributeError):
                return None
        return None

    def probe(self, timeout: float = 3.0) -> dict:
        out = {"reachable": False, "how": None, "serial": self.serial or None, "lan_only": None, "code_on": None,
               "auth": None, "detail": ""}
        found = self.discover(min(timeout, 1.5))
        if found:
            out.update(reachable=True, how="udp", serial=found.get("sn") or out["serial"],
                       lan_only=_flag(found.get("lan_status")), code_on=_flag(found.get("token_status")))
            self.serial = self.serial or str(found.get("sn") or "")
            self.lan_only = out["lan_only"]
        if self._client is not None and not self._client.closed.is_set():
            out.update(reachable=True, how=out["how"] or "mqtt", auth="ok")      # the open session: no new client
            return out
        try:
            with socket.create_connection((self.ip, self.ports["mqtt"]), timeout=timeout) as sock:
                c = prt_mqtt.Client(sock, lambda t, p: None)
                c.start(f"{self._cid}_chk", USER, self.code or DEFAULT_CODE, 30, timeout)
                c.close()
            out.update(reachable=True, how=out["how"] or "mqtt", auth="ok")
        except prt_mqtt.Refused as e:
            out.update(reachable=True, how=out["how"] or "mqtt", auth="wrong" if e.code in (4, 5) else "refused")
        except OSError as e:
            out["detail"] = type(e).__name__
        if out["lan_only"] is False:
            out["detail"] = "LAN-only is off on the printer: switch it on in its network settings"
        return out

    # ---- the session ------------------------------------------------------------------------------------------------
    def _topic(self, leaf: str) -> str:
        return f"{ROOT}/{self.serial}/{leaf}"

    def _ensure(self) -> prt_mqtt.Client:
        with self._lock:
            self._used = time.time()
            c = self._client
            if c is not None and not c.closed.is_set():
                return c
            if not self.serial:
                found = self.discover()
                self.serial = str((found or {}).get("sn") or "")
                self.lan_only = _flag((found or {}).get("lan_status"))
            try:
                sock = socket.create_connection((self.ip, self.ports["mqtt"]), timeout=ANSWER_S)
            except OSError as e:
                raise Unreachable(f"the printer does not answer at its address ({type(e).__name__})") from None
            c = prt_mqtt.Client(sock, self._message, self._closed)
            try:
                c.start(self._cid, USER, self.code or DEFAULT_CODE, 60, ANSWER_S)
                if not self.serial:                                    # no discovery: the serial from the first push
                    c.subscribe([f"{ROOT}/+/api_status"])
                    with self._cond:
                        self._cond.wait_for(lambda: bool(self.serial), ANSWER_S)
                    if not self.serial:
                        raise PrinterError("the printer's serial is unknown: write it in the printer's settings")
                req = f"{self._cid}_req"
                c.subscribe([self._topic(f"{self._cid}/api_response"), self._topic("api_status"),
                             self._topic(f"{req}/register_response")])
                self._registered = None
                c.publish(self._topic("api_register"), json.dumps({"client_id": self._cid, "request_id": req}).encode())
                with self._cond:
                    self._cond.wait_for(lambda: self._registered is not None, 3.0)
                err = (self._registered or {}).get("error")
                if err != "ok":
                    raise PrinterError("the printer has too many clients connected (about 4 in all)"
                                       if err == "too many clients" else f"registration refused: {err or 'no answer'}")
            except prt_mqtt.Refused as e:
                c.close()
                raise PrinterError("the access code was refused" if e.code in (4, 5) else str(e), 1000) from None
            except BaseException:
                c.close()
                raise
            self._client, self._pong, self._full, self._seq, self._gaps = c, time.time(), None, None, 0
            threading.Thread(target=self._keep, args=(c,), name="prt-ping", daemon=True).start()
            return c

    def _keep(self, c: prt_mqtt.Client) -> None:
        """PING every PING_S; closed after IDLE_S unused, or when three PINGs went unanswered."""
        while not c.closed.wait(PING_S):
            if time.time() - self._used > IDLE_S or time.time() - self._pong > 3.5 * PING_S:
                c.close()
                return
            try:
                c.publish(self._topic(f"{self._cid}/api_request"), b'{"type":"PING"}')
            except OSError:
                return

    def _closed(self) -> None:
        with self._cond:
            self._full, self._seq = None, None
            for w in self._waiting.values():
                w["event"].set()
            self._cond.notify_all()

    def close(self) -> None:
        c, self._client = self._client, None
        if c is not None:
            c.close()

    def _message(self, topic: str, payload: bytes) -> None:
        msg = json.loads(payload.decode("utf-8"))
        if not isinstance(msg, dict):
            return
        parts = topic.split("/")
        if not self.serial and len(parts) == 3 and parts[2] == "api_status":
            with self._cond:
                self.serial = parts[1]
                self._cond.notify_all()
            return
        if topic.endswith("/register_response"):
            with self._cond:
                if msg.get("client_id") == self._cid:
                    self._registered = msg
                    self._cond.notify_all()
        elif topic.endswith("/api_response"):
            if msg.get("type") == "PONG":
                self._pong = time.time()
                return
            w = self._waiting.get(msg.get("id"))
            if w is not None:
                w["answer"] = msg.get("result") if isinstance(msg.get("result"), dict) else {}
                w["event"].set()
        elif topic.endswith("/api_status") and msg.get("method") == 6000:
            self._delta(msg.get("result") or {})

    def _delta(self, delta: dict) -> None:
        seq = delta.pop("sequence", None)
        again = False
        with self._cond:
            if isinstance(seq, int) and self._seq is not None and seq != self._seq + 1:
                self._gaps += 1
                again = self._gaps >= GAPS
            if isinstance(seq, int):
                self._seq = seq
            if self._full is not None:
                merge(self._full, delta)
                if _too_big(self._full):                       # C887: asked whole again, never grown without end
                    self._full, again = None, True
            if again:
                self._gaps = 0
        if again:                                                      # the continuity lost: the full state again
            threading.Thread(target=self._refetch, daemon=True, name="prt-refetch").start()

    def _refetch(self) -> None:
        try:
            full = self._request(1002)
            with self._cond:
                self._full = None if _too_big(full) else {k: v for k, v in full.items() if k != "error_code"}
                self.refetches += 1
        except PrinterError:
            pass

    def _request(self, method: int, params: dict | None = None, wait: bool = True, timeout: float = ANSWER_S) -> dict:
        c = self._ensure()
        with self._cond:
            self._id += 1
            rid = self._id
        w = {"event": threading.Event(), "answer": None}
        if wait:
            self._waiting[rid] = w
        try:
            c.publish(self._topic(f"{self._cid}/api_request"),
                      json.dumps({"id": rid, "method": method, "params": params or {}}).encode())
            self.sent.append(method)
            if not wait:
                return {"error_code": 0, "pending": True}
            if not w["event"].wait(timeout) or w["answer"] is None:
                raise PrinterError(f"no answer to command {method}")
        finally:
            self._waiting.pop(rid, None)
        ans = w["answer"]
        code = ans.get("error_code", 0)
        if code:
            raise PrinterError(ERRORS.get(code, f"error {code}"), code)
        return ans

    # ---- the operations ---------------------------------------------------------------------------------------------
    def status(self) -> dict:
        self._ensure()
        with self._cond:
            full = None if self._full is None else json.loads(json.dumps(self._full))
        if full is None:
            got = self._request(1002)
            if _too_big(got):
                raise PrinterError("the printer's state is too large to be read")   # C887
            with self._cond:
                self._full = {k: v for k, v in got.items() if k != "error_code"}
                full = json.loads(json.dumps(self._full))
        return normalise(full, self.lan_only)

    def files(self) -> list[dict]:
        got = self._request(1044, {"storage_media": "local", "path": "/"})
        out = []
        for f in got.get("file_list") or []:
            if isinstance(f, dict) and f.get("filename"):
                out.append({"name": str(f["filename"]), "size": f.get("size"), "layers": f.get("layer"),
                            "print_s": f.get("print_time")})
        return out

    def start(self, name: str, slot_map: list[dict] | None = None, options: dict | None = None) -> dict:
        if name not in {f["name"] for f in self.files()}:
            raise PrinterError(f"«{name}» is not on the printer")
        o = options or {}
        slots = [{"t": int(s["t"]), "canvas_id": int(s.get("canvas_id", 0)), "tray_id": int(s["tray_id"])}
                 for s in slot_map or []]
        cfg = {"delay_video": bool(o.get("timelapse", False)), "printer_check": bool(o.get("level", True)),
               "print_layout": "B" if o.get("plate") == "B" else "A", "bedlevel_force": False, "slot_map": slots}
        self._request(1020, {"storage_media": "local", "filename": name, "config": cfg})
        return {"started": name, "slot_map": slots}

    def pause(self) -> dict:
        self._request(1021)
        return {"accepted": True}

    def stop(self) -> dict:
        self._request(1022)
        return {"accepted": True}

    def resume(self) -> dict:
        """Its answer comes only when the printer has resumed (122 s measured on the real family): not waited for."""
        self._request(1023, wait=False)
        return {"accepted": True, "pending": True}

    def camera(self, on: bool = True) -> dict:
        self._request(1042, {"enable": 1 if on else 0})
        return {"on": on, "url": f"http://{self.ip}:{self.ports['camera']}/?action=stream" if on else None}

    def snapshot(self, timeout: float = 5.0, limit: int = 4 * 1024 * 1024) -> bytes:
        """One JPEG frame of the MJPEG stream, read by the server (phase B shows it to the user, never the URL)."""
        conn = http.client.HTTPConnection(self.ip, self.ports["camera"], timeout=timeout)
        try:
            conn.request("GET", "/?action=stream")
            r = conn.getresponse()
            if r.status != 200:
                raise PrinterError(f"camera: HTTP {r.status}")
            buf = b""
            while len(buf) < limit:
                chunk = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
                if not chunk:
                    break
                buf += chunk
                a = buf.find(b"\xff\xd8")
                b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                if b > 0:
                    return buf[a:b + 2]
            raise PrinterError("camera: no frame")
        except OSError as e:
            raise Unreachable(f"camera: {type(e).__name__}") from None
        finally:
            conn.close()

    def upload(self, path, name: str) -> dict:
        from . import prt_upload                                       # phase B: prt_actions.upload
        return prt_upload.send(self.ip, self.ports["http"], self.code or DEFAULT_CODE, path, name)
