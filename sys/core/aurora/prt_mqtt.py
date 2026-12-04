# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The smallest MQTT 3.1.1 Aurora needs to talk to a LAN printer (N180 phase A): no MQTT library in the venv and none
downloaded, so the subset is written here — CONNECT/CONNACK, SUBSCRIBE/SUBACK, PUBLISH at QoS 0, PINGREQ/PINGRESP,
DISCONNECT (OASIS MQTT 3.1.1, sections 2–3). The fake printer of the tests speaks the same codec from the broker's side.

`Client` is one connection on a socket already connected (the caller made it to the address checked, prt_net): a
reader thread hands each PUBLISH to `on_message(topic, payload)`; nothing here retries or reconnects.
"""
from __future__ import annotations

import socket
import struct
import threading

CONNECT, CONNACK, PUBLISH, SUBSCRIBE, SUBACK, PINGREQ, PINGRESP, DISCONNECT = 1, 2, 3, 8, 9, 12, 13, 14
MAX_PACKET = 4 * 1024 * 1024                 # a printer's state is a few kB: anything bigger is not a printer
CONNACK_TEXT = {0: "accepted", 1: "protocol version refused", 2: "client id refused", 3: "server unavailable",
                4: "bad user name or password", 5: "not authorised"}


class MqttError(OSError):
    """The connection failed or the peer broke the protocol."""


class Refused(MqttError):
    """CONNACK said no; `code` is its return code (4 and 5: the access code is wrong)."""

    def __init__(self, code: int):
        super().__init__(f"connection refused: {CONNACK_TEXT.get(code, code)}")
        self.code = code


# ---- encoding -------------------------------------------------------------------------------------------------------

def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n % 128, n // 128
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _str(s: str | bytes) -> bytes:
    b = s.encode("utf-8") if isinstance(s, str) else s
    return struct.pack("!H", len(b)) + b


def packet(kind: int, body: bytes = b"", flags: int = 0) -> bytes:
    return bytes([(kind << 4) | flags]) + _varint(len(body)) + body


def connect_packet(client_id: str, user: str | None, password: str | None, keepalive: int = 60) -> bytes:
    flags = 0x02 | (0x80 if user is not None else 0) | (0x40 if password is not None else 0)   # clean session
    body = _str("MQTT") + bytes([4, flags]) + struct.pack("!H", keepalive) + _str(client_id)
    if user is not None:
        body += _str(user)
    if password is not None:
        body += _str(password)
    return packet(CONNECT, body)


def publish_packet(topic: str, payload: bytes) -> bytes:
    return packet(PUBLISH, _str(topic) + payload)                       # QoS 0: no packet id


def subscribe_packet(pid: int, topics: list[str]) -> bytes:
    return packet(SUBSCRIBE, struct.pack("!H", pid) + b"".join(_str(t) + b"\x00" for t in topics), 0x02)


# ---- decoding -------------------------------------------------------------------------------------------------------

def _exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise MqttError("connection closed")
        buf += chunk
    return bytes(buf)


def read_packet(sock: socket.socket) -> tuple[int, int, bytes]:
    """(kind, flags, body) of the next packet on `sock`."""
    head = _exact(sock, 1)[0]
    size, mult = 0, 1
    for _ in range(4):
        b = _exact(sock, 1)[0]
        size += (b & 0x7F) * mult
        mult *= 128
        if not b & 0x80:
            break
    else:
        raise MqttError("malformed remaining length")
    if size > MAX_PACKET:
        raise MqttError("packet too large")
    return head >> 4, head & 0x0F, _exact(sock, size) if size else b""


def take_str(body: bytes, at: int) -> tuple[str, int]:
    (n,) = struct.unpack_from("!H", body, at)
    return body[at + 2:at + 2 + n].decode("utf-8", "replace"), at + 2 + n


def parse_publish(flags: int, body: bytes) -> tuple[str, bytes]:
    topic, at = take_str(body, 0)
    if (flags >> 1) & 0x03:                                              # QoS 1/2 carry a packet id
        at += 2
    return topic, body[at:]


def parse_connect(body: bytes) -> dict:
    """The broker's side (the fake printer): {client_id, user, password, keepalive}."""
    name, at = take_str(body, 0)
    if name != "MQTT" or body[at] != 4:
        raise MqttError("not MQTT 3.1.1")
    flags, (keep,) = body[at + 1], struct.unpack_from("!H", body, at + 2)
    cid, at = take_str(body, at + 4)
    user = password = None
    if flags & 0x04:                                                     # a will: topic and message skipped
        _, at = take_str(body, at)
        _, at = take_str(body, at)
    if flags & 0x80:
        user, at = take_str(body, at)
    if flags & 0x40:
        password, at = take_str(body, at)
    return {"client_id": cid, "user": user, "password": password, "keepalive": keep}


def parse_subscribe(body: bytes) -> tuple[int, list[str]]:
    (pid,), at, topics = struct.unpack_from("!H", body, 0), 2, []
    while at < len(body):
        t, at = take_str(body, at)
        topics.append(t)
        at += 1                                                          # the requested QoS
    return pid, topics


def matches(pattern: str, topic: str) -> bool:
    """MQTT topic filters: «+» one level, «#» the rest."""
    p, t = pattern.split("/"), topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t) or (part != "+" and part != t[i]):
            return False
    return len(p) == len(t)


# ---- the client -----------------------------------------------------------------------------------------------------

class Client:
    """One MQTT session on `sock` (already connected). `start` runs CONNECT and waits for CONNACK."""

    def __init__(self, sock: socket.socket, on_message, on_close=None):
        self.sock, self.on_message, self.on_close = sock, on_message, on_close
        self._send = threading.Lock()
        self._pid = 0
        self.closed = threading.Event()
        self.acked: dict[int, threading.Event] = {}

    def start(self, client_id: str, user: str | None, password: str | None, keepalive: int = 60,
              timeout: float = 5.0) -> None:
        self.sock.settimeout(timeout)
        self.sock.sendall(connect_packet(client_id, user, password, keepalive))
        kind, _, body = read_packet(self.sock)
        if kind != CONNACK or len(body) < 2:
            raise MqttError("no CONNACK")
        if body[1] != 0:
            raise Refused(body[1])
        self.sock.settimeout(None)
        threading.Thread(target=self._read, name="prt-mqtt", daemon=True).start()

    def send(self, data: bytes) -> None:
        if self.closed.is_set():
            raise MqttError("connection closed")
        with self._send:
            self.sock.sendall(data)

    def subscribe(self, topics: list[str], timeout: float = 5.0) -> None:
        self._pid = self._pid % 65535 + 1
        ev = self.acked[self._pid] = threading.Event()
        self.send(subscribe_packet(self._pid, topics))
        if not ev.wait(timeout):
            raise MqttError("no SUBACK")

    def publish(self, topic: str, payload: bytes) -> None:
        self.send(publish_packet(topic, payload))

    def ping(self) -> None:
        self.send(packet(PINGREQ))

    def close(self) -> None:
        if self.closed.is_set():
            return
        try:
            with self._send:
                self.sock.sendall(packet(DISCONNECT))
        except OSError:
            pass
        self._shut()

    def _shut(self) -> None:
        first = not self.closed.is_set()
        self.closed.set()
        try:
            self.sock.close()
        except OSError:
            pass
        if first and self.on_close:
            self.on_close()

    def _read(self) -> None:
        try:
            while not self.closed.is_set():
                kind, flags, body = read_packet(self.sock)
                if kind == PUBLISH:
                    topic, payload = parse_publish(flags, body)
                    try:
                        self.on_message(topic, payload)
                    except Exception:                                    # noqa: BLE001 — one bad message, not the link
                        pass
                elif kind == SUBACK and len(body) >= 2:
                    ev = self.acked.pop(struct.unpack_from("!H", body, 0)[0], None)
                    if ev:
                        ev.set()
        except (OSError, ValueError, struct.error):
            pass
        finally:
            self._shut()
