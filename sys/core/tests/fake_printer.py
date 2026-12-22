# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A fake printer of the LAN-only MQTT family for the tests (N180 phase A; docs/local/N180_ricerca.md §7): it follows
the facts verified in the family's own SDK (🟢), and where only a document or a guess was available it says so.

  - UDP discovery: {"id": 0, "method": 7000} → the serial, model, token_status, lan_status;
  - an MQTT 3.1.1 broker (aurora.prt_mqtt's codec, the broker's side): user «elegoo» and the access code (the published
    default when token_status is 0), else CONNACK 5; registration with at most `max_clients` («too many clients»
    beyond); PING → PONG, a client silent for `ping_timeout` dropped; the methods 1001, 1002, 1020–1023, 1042, 1044,
    1047, 1036 (the history with its timelapses), 1051, 2005 (the multi-material unit, when `canvas` is set) with
    plausible state; 6000 deltas with a growing `sequence` (an option skips some);
  - HTTP `PUT /upload` checking the token, the offsets and the MD5, `GET /download`, `/system/info` 404 (phase B);
  - MJPEG on another port, two frames, only after 1042 {"enable": 1}.
Every port is chosen by the system (bind 127.0.0.1:0) and read back from `ports`; nothing binds elsewhere.
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aurora import prt_mqtt as M  # noqa: E402

HOST = "127.0.0.1"
USER, DEFAULT = "elegoo", "123456"


class FakePrinter:
    def __init__(self, code: str = "4242", serial: str = "FAKE0000000001", token_status=1, lan_status=1,
                 max_clients: int = 4, ping_timeout: float = 65.0, resume_delay: float = 0.5, tick: float = 0.1,
                 skip_every: int = 0, stop_delay: float = 0.0, files: dict | None = None, discovery: bool = True):
        self.code, self.serial, self.token_status, self.lan_status = code, serial, token_status, lan_status
        self.max_clients, self.ping_timeout, self.resume_delay, self.tick = max_clients, ping_timeout, resume_delay, tick
        self.skip_every, self.discovery, self.stop_delay = skip_every, discovery, stop_delay
        self.files = dict(files or {"benchy.gcode": {"size": 1234567, "layer": 251, "print_time": 5137}})
        self.stored: dict[str, bytes] = {}
        self.ports: dict[str, int] = {}
        self.lock = threading.RLock()
        self.conns: list[dict] = []
        self.registered: dict[str, float] = {}         # client id → its last PING
        self.connects = self.refused_connects = 0
        self.methods: list[int] = []
        self.camera_on = False
        self.busy_upload = False
        self.history: list[dict] = []                  # 1036's history_task_list (N180 D4)
        self.canvas: dict | None = None                # 2005's canvas_info; None: no unit (1001, 🟡 a guess)
        self.seq = 0
        self.state = {"machine_status": {"status": 1, "sub_status": 0, "exception_status": [], "progress": 0},
                      "print_status": {"filename": "", "print_duration": 0, "total_duration": 0,
                                       "remaining_time_sec": 0, "current_layer": 0, "total_layer": 0},
                      "extruder": {"temperature": 24.5, "target": 0}, "heater_bed": {"temperature": 23.0, "target": 0},
                      "ztemperature_sensor": {"temperature": 22.0}, "external_device": {"camera": True}}
        self._stop = threading.Event()
        self._socks: list[socket.socket] = []

    # ---- lifecycle --------------------------------------------------------------------------------------------------
    def start(self) -> "FakePrinter":
        from fake_printer_http import cam_server, http_server
        if self.discovery:
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.bind((HOST, 0))
            self.ports["discovery"] = u.getsockname()[1]
            self._socks.append(u)
            self._thread(self._udp, u)
        else:                                            # a port where nothing answers
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.bind((HOST, 0))
            self.ports["discovery"] = u.getsockname()[1]
            self._socks.append(u)
        t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        t.bind((HOST, 0))
        t.listen(16)
        self.ports["mqtt"] = t.getsockname()[1]
        self._socks.append(t)
        self._thread(self._accept, t)
        self._http, self._cam = http_server(self), cam_server(self)
        self.ports["http"], self.ports["camera"] = self._http.server_address[1], self._cam.server_address[1]
        self._thread(self._ticker)
        self._thread(self._reaper)
        return self

    def stop(self) -> None:
        self._stop.set()
        for s in self._socks:
            try:
                s.close()
            except OSError:
                pass
        with self.lock:
            for c in list(self.conns):
                self._drop(c)
        for srv in (self._http, self._cam):
            srv.shutdown()
            srv.server_close()

    def _thread(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    @property
    def password(self) -> str:
        return self.code if self.token_status else DEFAULT

    # ---- discovery --------------------------------------------------------------------------------------------------
    def _udp(self, u: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                data, addr = u.recvfrom(4096)
                msg = json.loads(data.decode())
            except (OSError, ValueError):
                if self._stop.is_set():
                    return
                continue
            if msg.get("method") == 7000:
                res = {"host_name": "Fake LAN printer", "machine_model": "Fake LAN printer", "sn": self.serial,
                       "token_status": self.token_status, "lan_status": self.lan_status}
                u.sendto(json.dumps({"id": msg.get("id", 0), "result": res}).encode(), addr)

    # ---- the broker -------------------------------------------------------------------------------------------------
    def _accept(self, t: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                s, _ = t.accept()
            except OSError:
                return
            self._thread(self._session, s)

    def _drop(self, c: dict) -> None:
        with self.lock:
            if c in self.conns:
                self.conns.remove(c)
            if c.get("cid"):
                self.registered.pop(c["cid"], None)
        try:
            c["sock"].shutdown(socket.SHUT_RDWR)        # a FIN even while its reader thread waits in recv
        except OSError:
            pass
        try:
            c["sock"].close()
        except OSError:
            pass

    def _session(self, s: socket.socket) -> None:
        c = {"sock": s, "filters": [], "cid": None, "send": threading.Lock()}
        try:
            kind, _, body = M.read_packet(s)
            if kind != M.CONNECT:
                s.close()
                return
            hello = M.parse_connect(body)
            if hello["user"] != USER or hello["password"] != self.password:
                with self.lock:
                    self.refused_connects += 1
                s.sendall(M.packet(M.CONNACK, b"\x00\x05"))
                s.close()
                return
            s.sendall(M.packet(M.CONNACK, b"\x00\x00"))
            with self.lock:
                self.connects += 1
                self.conns.append(c)
            while not self._stop.is_set():
                kind, flags, body = M.read_packet(s)
                if kind == M.SUBSCRIBE:
                    pid, topics = M.parse_subscribe(body)
                    c["filters"] += topics
                    self._send(c, M.packet(M.SUBACK, pid.to_bytes(2, "big") + b"\x00" * len(topics)))
                    with self.lock:
                        if any(M.matches(f, f"elegoo/{self.serial}/api_status") for f in topics) and "+" in "".join(topics):
                            self._publish(f"elegoo/{self.serial}/api_status", {"method": 6000, "result": {}})
                elif kind == M.PUBLISH:
                    topic, payload = M.parse_publish(flags, body)
                    self._on_publish(c, topic, json.loads(payload.decode()))
                elif kind == M.PINGREQ:
                    self._send(c, M.packet(M.PINGRESP))
                elif kind == M.DISCONNECT:
                    break
        except (OSError, ValueError):
            pass
        finally:
            self._drop(c)

    def _send(self, c: dict, data: bytes) -> None:
        try:
            with c["send"]:
                c["sock"].sendall(data)
        except OSError:
            pass

    def _publish(self, topic: str, msg: dict) -> None:
        data = M.publish_packet(topic, json.dumps(msg).encode())
        with self.lock:
            targets = [c for c in self.conns if any(M.matches(f, topic) for f in c["filters"])]
        for c in targets:
            self._send(c, data)

    def _on_publish(self, c: dict, topic: str, msg: dict) -> None:
        root = f"elegoo/{self.serial}/"
        if not topic.startswith(root):
            return
        leaf = topic[len(root):]
        if leaf == "api_register":
            cid, req = str(msg.get("client_id")), str(msg.get("request_id"))
            with self.lock:
                full = len(self.registered) >= self.max_clients and cid not in self.registered
                if not full:
                    self.registered[cid] = time.time()
                    c["cid"] = cid
            self._publish(f"{root}{req}/register_response", {"client_id": cid, "error": "too many clients" if full else "ok"})
            return
        cid, _, end = leaf.partition("/")
        if end != "api_request" or cid not in self.registered:
            return
        reply = f"{root}{cid}/api_response"
        if msg.get("type") == "PING":
            with self.lock:
                self.registered[cid] = time.time()
            self._publish(reply, {"type": "PONG"})
            return
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        with self.lock:
            self.methods.append(method)
        if method == 1022 and self.stop_delay and self.state["machine_status"]["status"] == 2:   # C1067: answers late
            def late_stop():
                with self.lock:
                    self._set(machine_status={"status": 1, "sub_status": 2504, "progress": 0},
                              extruder={"target": 0}, heater_bed={"target": 0})
                self._publish(reply, {"id": rid, "method": method, "result": {"error_code": 0}})
            threading.Timer(self.stop_delay, late_stop).start()
            return
        if method == 1023 and self.state["machine_status"]["sub_status"] in (2501, 2502):
            def later():
                with self.lock:
                    self._set(machine_status={"sub_status": 2075})
                self._publish(reply, {"id": rid, "method": method, "result": {"error_code": 0}})
            threading.Timer(self.resume_delay, later).start()
            return
        result = self._method(method, params)
        self._publish(reply, {"id": rid, "method": method, "result": result})

    def _set(self, **parts) -> None:
        """Change the state and push the change as a 6000 delta (caller holds the lock)."""
        from aurora.prt_lanmqtt import merge
        merge(self.state, json.loads(json.dumps(parts)))
        self._delta(parts)

    def _delta(self, parts: dict) -> None:
        self.seq += 2 if self.skip_every and self.seq % self.skip_every == 0 and self.seq else 1
        self._publish(f"elegoo/{self.serial}/api_status", {"method": 6000, "result": {"sequence": self.seq, **parts}})

    def _method(self, method, p: dict) -> dict:
        ms = self.state["machine_status"]
        with self.lock:
            if method == 1001:
                return {"error_code": 0, "hostname": "Fake LAN printer", "machine_model": "Fake LAN printer",
                        "sn": self.serial, "software_version": {"ota_version": "02.01.01.07"},
                        "camera_connected": True, "max_video_connections": 2, "video_connections": 0}
            if method == 1002:
                return {"error_code": 0, **json.loads(json.dumps(self.state))}
            if method == 1044:
                return {"error_code": 0, "file_list": [{"filename": n, "create_time": 1764800000, **f}
                                                       for n, f in self.files.items()]}
            if method == 1020:
                name = p.get("filename")
                if name not in self.files:
                    return {"error_code": 1003}                          # 🔴 a guess: the real answer is unknown
                if ms["status"] == 2:
                    return {"error_code": 1009}
                f = self.files[name]
                self.last_start = p
                self._set(machine_status={"status": 2, "sub_status": 2075, "progress": 0},
                          print_status={"filename": name, "total_layer": f.get("layer", 0), "current_layer": 0,
                                        "remaining_time_sec": f.get("print_time", 0)},
                          extruder={"target": 220}, heater_bed={"target": 60})
                return {"error_code": 0}
            if method in (1021, 1022, 1023):
                if ms["status"] != 2:
                    return {"error_code": 1010}
                if method == 1021:
                    self._set(machine_status={"sub_status": 2502})
                elif method == 1022:
                    self._set(machine_status={"status": 1, "sub_status": 2504, "progress": 0},
                              extruder={"target": 0}, heater_bed={"target": 0})
                return {"error_code": 0}
            if method == 1036:
                return {"error_code": 0, "history_task_list": json.loads(json.dumps(self.history)),
                        "total": len(self.history)}
            if method == 1051:
                for h in self.history:                   # the video made at once (the real one: ~30 s, state 12)
                    if isinstance(h, dict) and h.get("time_lapse_video_url") == p.get("url"):
                        name = "video/" + p["url"].removeprefix("picture/") + ".mp4"
                        h.update(time_lapse_video_status=2, time_lapse_video_url=name)
                        self.stored[name] = b"\x00\x00\x00\x18ftypmp42rendered"
                return {"error_code": 0}
            if method == 2005 and self.canvas is not None:
                return {"error_code": 0, "canvas_info": json.loads(json.dumps(self.canvas))}
            if method == 1042:
                self.camera_on = bool(p.get("enable"))
                return {"error_code": 0}
            if method == 1029:                               # the light: {"power": 0/1}, the state's led.status
                self._set(led={"status": 1 if p.get("power") else 0})
                return {"error_code": 0}
            if method == 1047:
                if not isinstance(p.get("file_path"), list):
                    return {"error_code": 1003}
                for n in p["file_path"]:
                    self.files.pop(n, None)
                return {"error_code": 0}
            return {"error_code": 1001}

    # ---- time -------------------------------------------------------------------------------------------------------
    def _ticker(self) -> None:
        while not self._stop.wait(self.tick):
            with self.lock:
                ms = self.state["machine_status"]
                if ms["status"] == 2 and ms["sub_status"] == 2075:
                    prog = min(100, ms["progress"] + 5)
                    layers = self.state["print_status"]["total_layer"]
                    parts = {"machine_status": {"progress": prog},
                             "print_status": {"current_layer": layers * prog // 100}, "extruder": {"temperature": 219.6}}
                    if prog >= 100:
                        parts["machine_status"].update(status=1, sub_status=2077)
                    self._set(**parts)

    def _reaper(self) -> None:
        while not self._stop.wait(0.05):
            now = time.time()
            with self.lock:
                late = [c for c in self.conns if c.get("cid") and now - self.registered.get(c["cid"], now) > self.ping_timeout]
            for c in late:
                self._drop(c)
