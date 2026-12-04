# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The UPS: power lost, power back, and this computer shut down cleanly before the battery is flat (owner, 2026-10-28:
«la possibilità di gestire spegnimento per batteria ups quasi scarica… ups collegato via usb o via web (il mio nas può
gestire il server ups)»).

Aurora speaks the network UPS protocol (NUT, TCP 3493), which NAS units serve for the UPS plugged into them and
which a local NUT server serves for a UPS on this computer's USB: so one client covers both. AURORA_UPS_SERVERS are
tried in order (host or host:port); with a user, Aurora logs in as a secondary so the UPS's server waits for it before
cutting the power.

The watch (aurora-rem's thread, every POLL_S): on battery → a notification; back on the mains → another; low —
the UPS's own LB, a forced shutdown (FSD) from its server, or charge/runtime under AURORA_UPS_SHUTDOWN_CHARGE /
AURORA_UPS_SHUTDOWN_RUNTIME_S while on battery — seen CONFIRM reads in a row → with AURORA_UPS_MODE shutdown, a last
notification, the devices ticked for it shut down first (the computers over SSH: sys_power_hosts; the firewalls:
sec_firewalls, sec_fwpower), and `systemctl poweroff`
(allowed by Aurora's polkit rule); with notify, only told.
"""
from __future__ import annotations

import json
import socket
import subprocess
import time

from . import sys_config, sys_log
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

PORT = 3493
POLL_S = 15
CONFIRM = 2                                   # low seen twice in a row (30 s): one odd read never powers off
KEEP = ("ups.status", "battery.charge", "battery.runtime", "input.voltage", "ups.load", "ups.model", "ups.mfr",
        "device.model", "device.mfr")


class NutError(RuntimeError):
    pass


class Client:
    """One connection to a NUT server: LIST VAR, and the optional login as a secondary."""

    def __init__(self, server: str, ups: str, user: str = "", password: str = "", timeout: float = 5.0):
        self.server, self.ups = server.strip(), ups
        host, sep, port = self.server.rpartition(":")
        if not sep or not port.isdigit():
            host, port = self.server, str(PORT)
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        self.f = self.sock.makefile("rw", encoding="utf-8", newline="\n")
        self.login_error = ""
        if user:                           # refused: still read (reading needs no login), the page says so (28 Oct)
            try:
                for cmd in (f"USERNAME {user}", f"PASSWORD {password}", f"LOGIN {ups}"):
                    self._ok(cmd)
            except NutError as e:
                self.login_error = str(e)

    def _say(self, cmd: str) -> str:
        self.f.write(cmd + "\n")
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise NutError("connection closed")
        return line.strip()

    def _ok(self, cmd: str) -> None:
        r = self._say(cmd)
        if not r.startswith("OK"):
            raise NutError(f"{cmd.split()[0]}: {r}")

    def vars(self) -> dict:
        first = self._say(f"LIST VAR {self.ups}")
        if not first.startswith("BEGIN"):
            raise NutError(first)                       # ERR ACCESS-DENIED, ERR UNKNOWN-UPS…
        out = {}
        while (line := self.f.readline().strip()) and not line.startswith("END"):
            _, _, name, value = line.split(" ", 3)
            out[name] = value.strip('"')
        return out

    def close(self) -> None:
        try:
            self.f.write("LOGOUT\n")
            self.f.flush()
        except OSError:
            pass
        self.sock.close()


def judge(v: dict, charge_min: float, runtime_min: float) -> dict:
    """What the UPS's variables say: on battery, low (LB, FSD, or under the limits while on battery)."""
    flags = set(str(v.get("ups.status", "")).split())
    on_battery = "OB" in flags
    charge = _num(v.get("battery.charge"))
    runtime = _num(v.get("battery.runtime"))
    why = []
    # FSD only with OB (audit, 9 Nov): the protocol has no authentication, and a forged «FSD» alone must not power off
    # the house; a real forced shutdown comes on battery
    if "FSD" in flags and on_battery:
        why.append("forced shutdown from the UPS's server")
    if on_battery and "LB" in flags:
        why.append("the UPS says low battery")
    if on_battery and charge is not None and charge <= charge_min:
        why.append(f"charge {charge:.0f} % ≤ {charge_min:.0f} %")
    if on_battery and runtime is not None and runtime <= runtime_min:
        why.append(f"runtime {runtime:.0f} s ≤ {runtime_min:.0f} s")
    return {"on_battery": on_battery, "online": "OL" in flags, "low": bool(why), "why": why,
            "charge": charge, "runtime": runtime, "flags": sorted(flags)}


def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class Watch:
    """The state between two reads; step() returns the events of this read."""

    def __init__(self, cfg: sys_config.Config, connect=Client, poweroff=None, tell=None, others_off=None):
        self.cfg, self.connect = cfg, connect
        self.poweroff = poweroff or _poweroff
        self.others_off = others_off or (lambda: _others_off(cfg))
        self.tell = tell or (lambda event, title, body: _tell(cfg, event, title, body))
        self.client: Client | None = None
        self.was_battery = False
        self.lows = 0
        self.down_since: float | None = None
        self.battery_since: float | None = None
        self.asked_at, self.can_off = 0.0, ""
        self.told_down = self.told_low = self.shutting = False
        self.told_failed = self.told_cannot = False
        self.log = sys_log.get_logger("ups")

    def _read(self) -> tuple[dict, str]:
        if self.client:
            try:
                return self.client.vars(), self.client.server
            except (OSError, NutError):
                self.client.close()
                self.client = None
        errors = []
        for server in self.cfg["AURORA_UPS_SERVERS"]:
            try:
                self.client = self.connect(server, self.cfg["AURORA_UPS_NAME"], self.cfg["AURORA_UPS_USER"],
                                           self.cfg["AURORA_UPS_PASSWORD"])
                return self.client.vars(), server
            except (OSError, NutError) as e:
                errors.append(f"{server}: {e}")
                self.client = None
        raise NutError("; ".join(errors) or "no UPS server set")

    def step(self, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        events: list[str] = []
        try:
            v, server = self._read()
        except NutError as e:
            self.down_since = now if self.down_since is None else self.down_since
            if now - self.down_since >= 300 and not self.told_down:     # 5 minutes: not a blip
                self.told_down = True
                events.append("unreachable")
                self.log.warning("UPS server not reachable for 5 minutes: %s", e)
            _save(self.cfg, {"at": now, "reachable": False, "error": str(e)[:300]})
            return events
        if self.told_down:
            events.append("reachable")
        self.down_since, self.told_down = None, False
        j = judge(v, self.cfg["AURORA_UPS_SHUTDOWN_CHARGE"], self.cfg["AURORA_UPS_SHUTDOWN_RUNTIME_S"])
        # owner, 9 Nov: «aurora deve spegnersi punto»: nobody to ask when the power goes (the screen is not on the UPS);
        # after AURORA_UPS_SHUTDOWN_AFTER_S on battery she goes down whatever the charge, the firewall first
        self.battery_since = (self.battery_since or now) if j["on_battery"] else None
        after = int(self.cfg["AURORA_UPS_SHUTDOWN_AFTER_S"] or 0)
        if after and self.battery_since is not None and now - self.battery_since >= after:
            j["low"] = True
            j["why"].append(f"on battery for {now - self.battery_since:.0f} s ≥ {after} s")
        state = f"{j['charge']:.0f} %" if j["charge"] is not None else "?"
        if j["runtime"] is not None:
            state += f", {j['runtime'] / 60:.0f} min"
        if j["on_battery"] and not self.was_battery:
            events.append("power_lost")
            self.tell("ups.power_lost", _t("⚡ Corrente mancata: Aurora va a batteria", "⚡ Power lost: Aurora runs on battery"), f"UPS {state}")
        if self.was_battery and not j["on_battery"]:
            events.append("power_back")
            self.lows, self.told_low = 0, False
            self.tell("ups.power_back", _t("🔌 Corrente tornata", "🔌 Power is back"), f"UPS {state}")
        self.was_battery = j["on_battery"]
        self.lows = self.lows + 1 if j["low"] else 0
        if self.lows >= CONFIRM and not self.shutting:
            events.append("low")
            why = ", ".join(j["why"])
            if self.cfg["AURORA_UPS_MODE"] == "shutdown":
                self.shutting = True
                events.append("shutdown")
                self.log.warning("UPS low (%s): powering off", why)
                self.tell("ups.shutdown", _t("🔋 Batteria quasi scarica: spengo il computer", "🔋 Battery nearly empty: I am powering the computer off"),
                          f"{why}. UPS {state}")
                try:                               # after the last notification: without the firewall nothing goes out
                    gone = self.others_off()
                    if gone:
                        events.append("others_off")
                        self.log.warning("UPS: shut down first: %s", ", ".join(gone))
                except Exception as e:  # noqa: BLE001 — this computer is powered off whatever the others did
                    self.log.warning("UPS: the other devices not all shut down: %s", e)
                err = self.poweroff()
                if err:                            # audit, 9 Nov: never silent, tried again at the next read
                    self.shutting = False
                    events.append("poweroff_failed")
                    self.log.error("UPS: power-off refused: %s", err)
                    if not self.told_failed:
                        self.told_failed = True
                        self.tell("ups.poweroff_failed", _t("⚠️ Non riesco a spegnere il computer", "⚠️ I cannot power the computer off"),
                                  _t(f"{err[:160]}. Riprovo; serve sys_install_services.py con AURORA_UPS_MODE=shutdown.", f"{err[:160]}. I try again; sys_install_services.py with AURORA_UPS_MODE=shutdown is needed."))
            elif not self.told_low:
                self.told_low = True
                self.log.warning("UPS low (%s): mode notify, not powering off", why)
                self.tell("ups.low", _t("🔋 Batteria UPS quasi scarica", "🔋 The UPS battery is nearly empty"), _t(f"{why}. Lo spegnimento automatico è spento.", f"{why}. The automatic power-off is turned off."))
        if now - self.asked_at > 3600:                  # may this account power off with nobody to ask? (logind, polkit)
            self.asked_at, self.can_off = now, can_power_off()
            if self.cfg["AURORA_UPS_MODE"] == "shutdown" and self.can_off in ("challenge", "no") and not self.told_cannot:
                self.told_cannot = True                 # the mode turned on after the installer: polkit not written
                self.log.warning("UPS: mode shutdown but logind says %s to powering off", self.can_off)
                self.tell("ups.cannot_poweroff", _t("⚠️ Spegnimento automatico: permesso mancante", "⚠️ Automatic power-off: permission missing"),
                          _t("Rilancia sys_install_services.py: senza il permesso polkit lo spegnimento fallirebbe.", "Run sys_install_services.py again: without the polkit permission the power-off would fail."))
        login = getattr(self.client, "login_error", "")
        _save(self.cfg, {"at": now, "reachable": True, "server": server, **j, **({"login_refused": login} if login else {}),
                         "vars": {k: v[k] for k in KEEP if k in v}, "mode": self.cfg["AURORA_UPS_MODE"],
                         "can_power_off": self.can_off})
        return events


def _save(cfg: sys_config.Config, state: dict) -> None:
    f = cfg.path("AURORA_STATUS_DIR") / "ups.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def status(cfg: sys_config.Config) -> dict:
    """The last read, for the page and the health."""
    f = cfg.path("AURORA_STATUS_DIR") / "ups.json"
    try:
        st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    return {"mode": cfg["AURORA_UPS_MODE"], "servers": len(cfg["AURORA_UPS_SERVERS"]),
            "charge_min": cfg["AURORA_UPS_SHUTDOWN_CHARGE"], "runtime_min": cfg["AURORA_UPS_SHUTDOWN_RUNTIME_S"], **st}


def _tell(cfg: sys_config.Config, event: str, title: str, body: str) -> None:
    from . import sys_push
    msg = {"title": title, "body": body, "view": "status", "tag": "aurora-ups"}
    try:
        sys_push.send(msg, cfg)
        sys_push.remember(msg, event, ["push"], cfg)
    except Exception as e:  # noqa: BLE001 — the power-off never waits on a notification
        sys_log.get_logger("ups").warning("UPS notification not sent: %s", e)


def _others_off(cfg: sys_config.Config) -> list[str]:
    """The ticked devices, before this computer: the computers over SSH first (they may be reached through the
    firewall), then the firewalls. Each one's failure is logged and the next goes on."""
    from . import sec_firewalls, sec_fwpower, sys_power_hosts
    log, done = sys_log.get_logger("ups"), []
    for h in sys_power_hosts.ups_targets(cfg):
        try:
            if sys_power_hosts.run(cfg, h, "shutdown")["ok"]:
                done.append(h["name"])
        except Exception as e:  # noqa: BLE001 — the next device still goes down
            log.warning("UPS: %s not shut down: %s", h["name"], e)
    for fw in sec_firewalls.ups_targets(cfg):
        try:
            sec_fwpower.act(fw["cfg"], "shutdown")
            done.append(fw["name"])
        except Exception as e:  # noqa: BLE001
            log.warning("UPS: firewall %s not shut down: %s", fw["name"], e)
    return done


def can_power_off() -> str:
    """logind's answer for this account: "yes" (polkit lets it, nobody asked), "challenge" (a password would be asked:
    the power-off would fail with nobody there), "no", or "" when not known (not Linux, no bus)."""
    try:
        r = subprocess.run(["busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "CanPowerOff"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip().removeprefix("s ").strip('"') if r.returncode == 0 else ""


def _poweroff() -> str:
    """"" when the power-off was accepted, else why not (polkit refused, no systemctl)."""
    # systemd stops every service in order (Aurora's units first among them) before the power goes
    try:
        r = subprocess.run(["systemctl", "poweroff"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}: {e}"
    return "" if r.returncode == 0 else (r.stderr.strip() or f"exit {r.returncode}")
