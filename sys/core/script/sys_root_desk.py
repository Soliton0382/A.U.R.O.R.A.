# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""`aurora-root install desk` / `uninstall desk` (N152, Aurora Desktop version 1; design bozza 8 §1, §2, §10 R1/R9).

Run by root's copy of sys_root.py after the signature and root's copy (sync_lib, which carries sys/core/desk/) are
done. It writes, all owned by root:
  /usr/local/bin/aurora-desk                     the launcher: a transient user unit with a random name (no drop-in of
                                                 the owner's applies), an environment written out (env -i), the
                                                 system's Python -I -B from root's copy, no core dumps, no network
                                                 sockets, accessibility put back when the unit stops (ExecStopPost)
  /etc/systemd/user/aurora-desk-a11y-fix.service accessibility put back at login after an interrupted demonstration
                                                 (enabled with --global; disabled and removed by uninstall)
  /usr/local/share/applications/aurora-desk.desktop  the menu entry (its name = the app's Wayland id)
  /usr/local/share/icons/hicolor/scalable/apps/aurora-desk.svg  the icon (from desk/app/icon.py, signed)
  /etc/xdg/autostart/aurora-desk.desktop         in the tray at login (--tray; idle: accessibility stays off)
  /usr/local/share/applications/aurora.desktop   «Aurora»: the WebUI in a window of its own (--web, N156); its unit
                                                 has network sockets and no system-call filter, the page blocks
                                                 every host but Aurora's
Uninstall puts accessibility back as the owner first, then removes exactly these files. The owner's personal library
(~/.local/state/aurora-desk) is never touched by either. Every path sits under `prefix` (default /) so a test can
install and uninstall in a folder of its own (D10)."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

LIB = "/usr/local/lib/aurora"
PY = "/usr/bin/python3 -I -B -X pycache_prefix=/nonexistent/aurora-desk"
APP = f"{LIB}/sys/core/desk/app"
UNIT = "aurora-desk-a11y-fix.service"
WEB_URL = "http://127.0.0.1:9700/"                      # Aurora on this computer (AURORA_API_PORT's default)
FILES = {
    "launcher": "usr/local/bin/aurora-desk",
    "unit": f"etc/systemd/user/{UNIT}",
    "desktop": "usr/local/share/applications/aurora-desk.desktop",
    "icon": "usr/local/share/icons/hicolor/scalable/apps/aurora-desk.svg",
    "autostart": "etc/xdg/autostart/aurora-desk.desktop",
    "web_desktop": "usr/local/share/applications/aurora.desktop",
    "verifier_socket": "etc/systemd/system/aurora-desk-verifier.socket",      # N157 stage 2
    "verifier_service": "etc/systemd/system/aurora-desk-verifier.service",
}
DESK_ETC = "etc/aurora/desk"                              # the verifier's key and settings, root's alone (0700)
VERIFIER_SOCKET = f"""[Unit]
Description=Aurora's desktop verifier: its socket (N157; only the account aurora may speak, SO_PEERCRED says who)

[Socket]
ListenStream=/run/aurora-desk/verifier.sock
SocketUser=root
SocketGroup=aurora
SocketMode=0660
DirectoryMode=0755
Accept=no

[Install]
WantedBy=sockets.target
"""
VERIFIER_SERVICE = f"""[Unit]
Description=Aurora's desktop verifier (N157): a procedure as the owner signed it, values in their limits, the phone's yes
Requires=aurora-desk-verifier.socket
StartLimitIntervalSec=600
StartLimitBurst=5

[Service]
ExecStart={PY} {LIB}/sys/core/desk/verifier_service.py
User=root
CapabilityBoundingSet=CAP_DAC_READ_SEARCH
AmbientCapabilities=
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateNetwork=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_UNIX
SystemCallArchitectures=native
SystemCallFilter=@system-service
UMask=0077
LimitCORE=0
MemoryMax=256M
TasksMax=16
ProtectProc=invisible
ProcSubset=pid
RemoveIPC=yes
StateDirectory=aurora-desk
StateDirectoryMode=0700
LogsDirectory=aurora-desk
LogsDirectoryMode=0700
Restart=on-failure
"""

LAUNCHER = f"""#!/bin/sh
# Aurora Desktop (N152): written by `aurora-root install desk`. Root's signed copy, never the repository's; an
# environment written out (env -i: nothing inherited from the session's manager but what is listed); a transient user
# unit with a random name, so no drop-in under ~/.config/systemd/user applies; accessibility put back when it stops.
case "$XDG_RUNTIME_DIR" in /run/user/[0-9]*) ;; *) echo "aurora-desk: no session" >&2; exit 1 ;; esac
case "$WAYLAND_DISPLAY" in wayland-[0-9]*) ;; *) echo "aurora-desk: Wayland only" >&2; exit 1 ;; esac
case "$*" in "" | --tray | --web | --web-setup) ;; *) echo "aurora-desk: only --tray, --web or --web-setup" >&2; exit 1 ;; esac
setup=0; [ "$*" = "--web-setup" ] && setup=1
id=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
if [ "$*" = "--web" ] || [ "$*" = "--web-setup" ]; then
  # N156: the WebUI window. Network sockets (Aurora is reached over HTTP), no system-call filter (Chromium's own
  # sandbox needs its namespaces); the page itself blocks every host but Aurora's (desk/app/web.py).
  # Mesa only, never the NVIDIA vendor library: the screen is on the integrated GPU and the RTX cards hold Aurora's
  # models (owner, 26 Nov; measured: without these 21 NVIDIA handles, with them 0 and only the integrated render node)
  exec /usr/bin/systemd-run --user --quiet --collect --unit="aurora-web-$id" \\
    -p LimitCORE=0 -p "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK" \\
    /usr/bin/env -i PATH=/usr/bin:/bin HOME="$HOME" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \\
      WAYLAND_DISPLAY="$WAYLAND_DISPLAY" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \\
      LANG="${{LANG:-C.UTF-8}}" LANGUAGE="${{LANGUAGE:-}}" QT_QPA_PLATFORM=wayland \\
      DESK_WEB_URL={WEB_URL} DESK_WEB_SETUP="$setup" \\
      __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json __GLX_VENDOR_LIBRARY_NAME=mesa \\
      CUDA_VISIBLE_DEVICES= VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/radeon_icd.json \\
      {PY} {APP}/web.py
fi
exec /usr/bin/systemd-run --user --quiet --collect --unit="aurora-desk-$id" \\
  -p LimitCORE=0 -p NoNewPrivileges=yes -p RestrictAddressFamilies=AF_UNIX -p SystemCallArchitectures=native \\
  -p "SystemCallFilter=~io_uring_setup io_uring_enter io_uring_register" -p SystemCallErrorNumber=EPERM \\
  -p "ExecStopPost={PY} {APP}/a11y_fix.py" \\
  /usr/bin/env -i PATH=/usr/bin:/bin HOME="$HOME" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \\
    WAYLAND_DISPLAY="$WAYLAND_DISPLAY" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \\
    LANG="${{LANG:-C.UTF-8}}" LANGUAGE="${{LANGUAGE:-}}" QT_QPA_PLATFORM=wayland \\
    {PY} {APP}/aurora_desk.py $*
"""

UNIT_TEXT = f"""[Unit]
Description=Aurora Desktop: accessibility put back after an interrupted demonstration
After=dbus.socket
Before=plasma-workspace.target graphical-session.target

[Service]
Type=oneshot
ExecStart={PY} {APP}/a11y_fix.py

[Install]
WantedBy=default.target
"""

AUTOSTART = """[Desktop Entry]
Type=Application
Name=Aurora Desktop
Comment=Aurora Desktop nell'area di notifica (non fa nulla finché non premi «Mostrami»)
Exec=/usr/local/bin/aurora-desk --tray
Icon=aurora-desk
Terminal=false
NoDisplay=true
X-KDE-autostart-phase=2
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=Aurora Desktop
GenericName=Aurora impara dal desktop
Comment=Aurora impara da una tua dimostrazione; non agisce sul desktop (versione 1)
Exec=/usr/local/bin/aurora-desk
Icon=aurora-desk
Terminal=false
Categories=Utility;
StartupNotify=true
"""


WEB_DESKTOP = """[Desktop Entry]
Type=Application
Name=Aurora
GenericName=Aurora, l'app sul computer
Comment=La WebUI di Aurora in una finestra sua, senza browser (N156)
Exec=/usr/local/bin/aurora-desk --web
Icon=aurora-desk
Terminal=false
Categories=Utility;
StartupNotify=true
StartupWMClass=aurora-desk
"""


def _icon_svg() -> str:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from desk.app import icon
    return icon.SVG


def _put(write, prefix: Path, key: str, text: str, mode: int) -> None:
    path = prefix / FILES[key]
    for d in reversed([path.parent, *path.parent.parents]):
        if d == prefix or prefix not in [d, *d.parents]:
            continue
        if not d.exists():
            d.mkdir(mode=0o755)
    write(path, text.encode(), mode, (0, 0))


def install(write, prefix: Path = Path("/"), run=subprocess.run) -> list:
    """Write the four files with `write` (sys_root._write: no link on the way, root-owned, atomic); enable the login
    unit for every user (only when prefix is /). Returns what was written."""
    _put(write, prefix, "launcher", LAUNCHER, 0o755)
    _put(write, prefix, "unit", UNIT_TEXT, 0o644)
    _put(write, prefix, "desktop", DESKTOP, 0o644)
    _put(write, prefix, "icon", _icon_svg(), 0o644)
    _put(write, prefix, "autostart", AUTOSTART, 0o644)
    _put(write, prefix, "web_desktop", WEB_DESKTOP, 0o644)  # «Aurora» in the menu: the WebUI window (N156)     # in the tray at login (Settings → Autostart turns it off)
    _put(write, prefix, "verifier_socket", VERIFIER_SOCKET, 0o644)      # N157 stage 2: root's verifier, on its socket
    _put(write, prefix, "verifier_service", VERIFIER_SERVICE, 0o644)
    if prefix == Path("/"):
        run(["/usr/bin/systemctl", "--global", "enable", UNIT], check=False)
        run(["/usr/bin/systemctl", "daemon-reload"], check=False)
        if (prefix / DESK_ETC / "verifier_key.pem").is_file():   # paired: the socket listens; else after `desk pair`
            run(["/usr/bin/systemctl", "enable", "--now", "aurora-desk-verifier.socket"], check=False)
    return [str(prefix / f) for f in FILES.values()]


def owner_restore(run=subprocess.run) -> str:
    """Accessibility put back as the owner (the one who ran sudo), on his session bus, before anything is removed."""
    uid = os.environ.get("SUDO_UID")
    if not uid or not uid.isdigit():
        return "no owner session (not run through sudo): the login unit is gone, put it back by hand if needed"
    bus = f"/run/user/{uid}/bus"
    if not os.path.exists(bus):
        return "the owner has no session now"
    r = run(["/usr/sbin/runuser", "-u", os.environ.get("SUDO_USER", ""), "--", "/usr/bin/env", "-i",
             f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}", f"XDG_RUNTIME_DIR=/run/user/{uid}",
             f"HOME={Path('~' + os.environ.get('SUDO_USER', '')).expanduser()}", "PATH=/usr/bin:/bin",
             *PY.split(), f"{APP}/a11y_fix.py"], capture_output=True, text=True, check=False)
    return (r.stdout or r.stderr).strip()


def uninstall(prefix: Path = Path("/"), run=subprocess.run) -> list:
    """Put accessibility back (owner), disable the login unit, remove exactly the installed files. Returns removed."""
    if prefix == Path("/"):
        print(f"  accessibilità: {owner_restore(run)}")
        run(["/usr/bin/systemctl", "--global", "disable", UNIT], check=False)
        run(["/usr/bin/systemctl", "disable", "--now", "aurora-desk-verifier.socket", "aurora-desk-verifier.service"],
            check=False)
    gone = []
    for rel in FILES.values():
        p = prefix / rel
        if p.is_symlink():
            print(f"  {p}: a link, left alone (not ours)")
            continue
        if p.exists():
            p.unlink()
            gone.append(str(p))
    return gone


def _allowed(home: Path, extra: list[str]) -> list[str]:
    """The folders a procedure may write in: the owner's Documents (either name), and each --allow DIR given, which must
    lie in the owner's home, not hidden, not a link (the verifier checks every value again)."""
    out = [str(home / d) for d in ("Documenti", "Documents") if (home / d).is_dir() and not (home / d).is_symlink()]
    for a in extra:
        p = Path(a).expanduser()
        if not p.is_absolute() or home not in p.parents or any(x.startswith(".") for x in p.relative_to(home).parts) \
                or p.is_symlink() or not p.is_dir():
            raise ValueError(f"--allow {a}: a folder of yours, not hidden, not a link")
        out.append(str(p))
    return sorted(set(out))


def fingerprint(der: bytes) -> str:
    h = hashlib.sha256(der).hexdigest()[:32].upper()
    return " ".join(h[i:i + 4] for i in range(0, 32, 4))


def pair(write, prefix: Path = Path("/"), owner: str = "", extra: list[str] | None = None, run=subprocess.run) -> dict:
    """`aurora-root desk pair` (N157, bozza 3 and review 3): a new ECDSA P-256 key of the verifier, 0600 root in
    /etc/aurora/desk; the settings (aurora's uid, the owner's home, the allowed folders); the phone's key of before
    removed (a new pairing revokes the old one). What leaves, on the owner's terminal only: the public key, the
    installation's id, the fingerprint to compare by eye. Never a secret on the screen."""
    import pwd
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    who = pwd.getpwnam(owner)
    home = Path(who.pw_dir)
    etc = prefix / DESK_ETC
    for d in reversed([etc, *etc.parents]):
        if d == prefix or prefix not in [d, *d.parents]:
            continue
        if d.is_symlink():
            raise ValueError(f"{d} is a link: refused")
        if not d.exists():
            d.mkdir(mode=0o700 if d == etc else 0o755)
    os.chmod(etc, 0o700)
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    install_id = secrets.token_hex(8)
    conf = {"install_id": install_id, "aurora_uid": pwd.getpwnam("aurora").pw_uid, "home": str(home),
            "allowed": _allowed(home, extra or [])}
    write(etc / "verifier_key.pem", pem, 0o600, (0, 0))
    write(etc / "verifier.json", (json.dumps(conf, indent=1) + "\n").encode(), 0o600, (0, 0))
    app = etc / "app_key.pem"
    revoked = app.is_file() and not app.is_symlink()
    if revoked:
        app.unlink()
    payload = json.dumps({"v": 1, "install": install_id, "pub": base64.b64encode(der).decode()}, separators=(",", ":"))
    if prefix == Path("/"):                              # review of 1 Dec: install, then pair — the socket must listen
        run(["/usr/bin/systemctl", "daemon-reload"], check=False)
        run(["/usr/bin/systemctl", "enable", "--now", "aurora-desk-verifier.socket"], check=False)
        run(["/usr/bin/systemctl", "try-restart", "aurora-desk-verifier.service"], check=False)
    return {"payload": payload, "fingerprint": fingerprint(der), "allowed": conf["allowed"], "revoked": revoked}


def main(action: str, write, yes: bool, extra: list[str] | None = None) -> int:
    if action == "pair":
        owner = os.environ.get("SUDO_USER", "")
        if not owner or owner == "root":
            print("desk pair: from the owner's terminal, with sudo (sudo aurora-root desk pair)", file=sys.stderr)
            return 1
        args, allow = list(extra or []), []
        while args:
            a = args.pop(0)
            if a == "--allow" and args:
                allow.append(args.pop(0))
            else:
                print(f"desk pair: unknown {a!r} (only --allow DIR)", file=sys.stderr)
                return 1
        try:
            out = pair(write, owner=owner, extra=allow)
        except (KeyError, ValueError) as e:
            print(f"desk pair: {e}", file=sys.stderr)
            return 1
        print("  🔑 nuova chiave del verificatore (resta in /etc/aurora/desk, solo root)")
        if out["revoked"]:
            print("  ✖ il telefono appaiato prima non vale più: va appaiato di nuovo")
        print(f"  cartelle dove una procedura può scrivere: {', '.join(out['allowed']) or '— (nessuna: solo lettura)'}")
        print(f"  impronta da confrontare sul telefono: {out['fingerprint']}")
        print("  il testo da leggere col telefono (per vederlo come QR: qrencode -t ANSIUTF8 '<testo>'):")
        print(f"  {out['payload']}")
        print("  Nel QR c'è solo la chiave pubblica: nessun segreto. L'app che la legge arriva dopo C749.")
        return 0
    if action == "install":
        for p in install(write):
            print(f"  scritto {p}")
        print("  Aurora Desktop nel menu delle applicazioni (se non compare subito: esci e rientra, o kbuildsycoca6). "
              "La tua libreria personale resta in ~/.local/state/aurora-desk.")
        return 0
    if action == "uninstall":
        for p in uninstall():
            print(f"  tolto {p}")
        print("  La tua libreria personale (~/.local/state/aurora-desk) non l'ho toccata: è tua.")
        return 0
    print("desk: install, uninstall or pair", file=sys.stderr)
    return 1
