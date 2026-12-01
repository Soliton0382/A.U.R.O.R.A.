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
    "runner_socket": "etc/systemd/system/aurora-desk-runner.socket",          # N157 stage 4a
    "runner_unit": "etc/systemd/user/aurora-desk-runner.service",
}
RUNNER = "aurora-desk-runner.service"
DESK_ETC = "etc/aurora/desk"                              # the verifier's key and settings, root's alone (0700)
VERIFIER_SOCKET = f"""[Unit]
Description=Aurora's desktop verifier: its socket (N157; only the account aurora may speak, SO_PEERCRED says who)

[Socket]
ListenStream=/run/aurora-desk/verifier.sock
FileDescriptorName=verifier
Service=aurora-desk-verifier.service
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
Wants=aurora-desk-runner.socket
StartLimitIntervalSec=600
StartLimitBurst=5

[Service]
ExecStart={PY} {LIB}/sys/core/desk/verifier_service.py
Sockets=aurora-desk-verifier.socket aurora-desk-runner.socket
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

def runner_socket(group: str) -> str:
    """N157 4a (review 4.2): the owner's runner calls root here; the group is the owner's, SO_PEERCRED decides."""
    return f"""[Unit]
Description=Aurora's desktop verifier: the owner's runner connects here (N157 stage 4a; SO_PEERCRED = the owner)

[Socket]
ListenStream=/run/aurora-desk/runner.sock
FileDescriptorName=runner
Service=aurora-desk-verifier.service
SocketUser=root
SocketGroup={group}
SocketMode=0660
DirectoryMode=0755
Accept=no

[Install]
WantedBy=sockets.target
"""


RUNNER_UNIT = f"""[Unit]
Description=Aurora Desktop's runner (N157 4a): a procedure approved on the phone, run where root says, in a window
After=graphical-session.target
PartOf=graphical-session.target

[Service]
ExecStart={PY} {LIB}/sys/core/desk/runner.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes

[Install]
WantedBy=graphical-session.target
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
    import grp
    import pwd
    owner = os.environ.get("SUDO_USER", "")
    try:
        group = grp.getgrgid(pwd.getpwnam(owner).pw_gid).gr_name if owner and owner != "root" else "root"
    except KeyError:
        group = "root"
    _put(write, prefix, "runner_socket", runner_socket(group), 0o644)        # N157 4a: the owner's runner
    _put(write, prefix, "runner_unit", RUNNER_UNIT, 0o644)
    if prefix == Path("/"):
        run(["/usr/bin/systemctl", "--global", "enable", UNIT], check=False)
        run(["/usr/bin/systemctl", "--global", "enable", RUNNER], check=False)
        run(["/usr/bin/systemctl", "daemon-reload"], check=False)
        if (prefix / DESK_ETC / "verifier_key.pem").is_file():   # paired: the socket listens; else after `desk pair`
            # C828: a socket refuses to listen while its service already runs; stopped first, the next connection
            # starts the new code with both sockets
            run(["/usr/bin/systemctl", "stop", "aurora-desk-verifier.service"], check=False)
            run(["/usr/bin/systemctl", "enable", "--now", "aurora-desk-verifier.socket"], check=False)
            run(["/usr/bin/systemctl", "enable", "--now", "aurora-desk-runner.socket"], check=False)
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
        run(["/usr/bin/systemctl", "--global", "disable", RUNNER], check=False)
        run(["/usr/bin/systemctl", "disable", "--now", "aurora-desk-verifier.socket", "aurora-desk-runner.socket",
             "aurora-desk-verifier.service"],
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


STATUS_URL = "https://android.googleapis.com/attestation/status"   # Google's revocation list (N157 3b)


def record_signer(write, lines: list[str], new: bool = False, prefix: Path = Path("/")) -> str:
    """N157 3b: the APK's signer that `app build` read inside its private folder, kept for `desk phone` (a phone key is
    trusted for the app signed with it only). A signer that changes is a warning, kept only with --new-signer."""
    import re
    found = [m.group(1) for line in lines if (m := re.fullmatch(r"APK signer SHA-256: ([0-9a-f]{64})\s*", line))]
    if len(found) != 1:
        print("  ⚠ app build: the APK's signer not read: `desk phone` will refuse until the next build", file=sys.stderr)
        return ""
    path = prefix / DESK_ETC / "app_signer.sha256"
    old = path.read_text().strip() if path.is_file() and not path.is_symlink() else ""
    if old and old != found[0] and not new:
        print(f"  ⚠ l'APK è firmato con un certificato DIVERSO da prima ({old[:8]}… → {found[0][:8]}…): non lo registro. "
              "Se l'hai cambiato tu: sudo aurora-root app build --new-signer", file=sys.stderr)
        return ""
    etc = prefix / DESK_ETC
    if not etc.is_dir():
        etc.mkdir(parents=True, mode=0o700)
    write(path, (found[0] + "\n").encode(), 0o644, (0, 0))
    print(f"  firmatario dell'app registrato per l'appaiamento: {found[0][:8]}…{found[0][-5:]}")
    return found[0]


def _read_small(path: Path, limit: int = 64 * 1024) -> bytes:
    """A file Aurora wrote, read by root: never through a link, never more than `limit`."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        import stat
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"{path} is not a plain file")
        data = os.read(fd, limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        raise ValueError(f"{path} is larger than {limit // 1024} KB")
    return data


def _fetch_status(url: str = STATUS_URL, limit: int = 8 * 1024 * 1024) -> dict:
    import urllib.request
    with urllib.request.urlopen(url, timeout=20) as r:          # noqa: S310 — a fixed https address
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("the revocation list is too large")
    out = json.loads(data)
    if not isinstance(out.get("entries"), dict):
        raise ValueError("the revocation list has no entries")
    return out


def phone(write, repo: Path, prefix: Path = Path("/"), fetch=_fetch_status, ask=input, run=subprocess.run,
          roots_file: Path | None = None) -> int:
    """`aurora-root desk phone` (N157 3b): the phone's key that Aurora carried (status/desk/phone.json), its
    attestation checked (desk/attest.py), its fingerprint compared by the owner, then app_key.pem (0600 root)."""
    import base64 as b64
    from cryptography.hazmat.primitives import serialization
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from desk import attest
    etc = prefix / DESK_ETC
    try:
        conf = json.loads((etc / "verifier.json").read_text(encoding="utf-8"))
        vkey = serialization.load_pem_private_key((etc / "verifier_key.pem").read_bytes(), password=None)
    except (OSError, ValueError):
        print("desk phone: first `sudo aurora-root desk pair`", file=sys.stderr)
        return 1
    signer_f = etc / "app_signer.sha256"
    signer = signer_f.read_text().strip() if signer_f.is_file() and not signer_f.is_symlink() else ""
    if len(signer) != 64:
        print("desk phone: first `sudo aurora-root app build` (the app's signer is read there)", file=sys.stderr)
        return 1
    try:
        # C826: Aurora's status folder is AURORA_STATUS_DIR, «sys/status» as recommended (root read «status»)
        spool = next((p for p in (repo / "sys" / "status" / "desk" / "phone.json", repo / "status" / "desk" / "phone.json")
                      if p.is_file() or p.is_symlink()), repo / "sys" / "status" / "desk" / "phone.json")
        sent = json.loads(_read_small(spool))
        chain = [b64.b64decode(c, validate=True) for c in sent["chain"]][:attest.MAX_CHAIN + 1]
        install = str(sent["install"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"desk phone: no phone key from Aurora yet (open the app's pairing notification first): {e}", file=sys.stderr)
        return 1
    if install != conf.get("install_id"):
        print("desk phone: the phone answered another pairing (run `desk pair` and pair the phone again)", file=sys.stderr)
        return 1
    vspki = vkey.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    roots = attest.roots_of((roots_file or Path(attest.__file__).parent / "attest_roots.json").read_text(encoding="utf-8"))
    try:
        status = fetch()
    except (OSError, ValueError) as e:
        print(f"desk phone: Google's revocation list not reachable ({e}): refused, try again later", file=sys.stderr)
        return 1
    facts, problems = attest.check(chain, roots, status, attest.challenge(install, vspki), signer)
    if problems:
        print("  ✖ la chiave del telefono NON è affidabile:")
        for p in problems:
            print(f"    - {p}")
        return 1
    print(f"  ✔ chiave nell'hardware del telefono ({facts['level']}), dell'app di Aurora, sbloccabile solo da te a ogni uso")
    print(f"  impronta del telefono: {attest.fingerprint(facts['spki'])}")
    if ask("  È la stessa che mostra il telefono? [s/N] ").strip().lower() not in ("s", "si", "sì", "y", "yes"):
        print("  non salvata: niente è cambiato")
        return 1
    pem = serialization.load_der_public_key(facts["spki"]).public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    write(etc / "app_key.pem", pem, 0o600, (0, 0))
    if prefix == Path("/"):
        run(["/usr/bin/systemctl", "try-restart", "aurora-desk-verifier.service"], check=False)
    print("  🔑 telefono appaiato: da ora il PC agisce solo con la tua approvazione sul telefono")
    return 0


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
        print("  Aurora porta al telefono la chiave pubblica (nessun segreto): apri la notifica «Appaiare il PC»,")
        print("  confronta l'impronta qui sopra con quella del telefono, poi: sudo aurora-root desk phone")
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
    if action == "phone":
        return phone(write, Path((extra or ["."])[0]))
    print("desk: install, uninstall, pair or phone", file=sys.stderr)
    return 1
