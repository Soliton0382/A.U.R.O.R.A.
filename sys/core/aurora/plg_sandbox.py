# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What a plugin process can see: its own secrets only, and a filesystem it cannot use against Aurora.

env_file()  a .env for one plugin: every ordinary setting, but only the secrets its manifest declares
            ("env", "env_as", "requires"); every other secret reads "redacted". Without it a plugin, which
            loads the configuration like any module of Aurora, would read every key and token of the owner.
wrap()      the plugin's command inside bubblewrap (AURORA_PLUGIN_SANDBOX): the system read-only, the home
            hidden (a private tmpfs), Aurora's folder read-only with its .env replaced by the filtered one,
            the push keys, the registered devices and the other plugins' env files hidden, private /tmp,
            own PID/IPC/UTS namespaces; no network at all unless "sandbox": {"network": true} asks for the host's
            (C568: the default was the host's); with "network": "local" none either, but the local model reached
            through a socket (plg_modelnet); with "proxy" only the places plg_netproxy lets through (always, forged);
            writable only the folders the manifest names in "sandbox": {"write":
            [settings]} (e.g. AURORA_PROJECTS_DIR). The devices only for "devices": true (the senses use the
            camera). Dies with Aurora.
"""
from __future__ import annotations

import os
import shutil
import stat
import sys
import threading
import time
from pathlib import Path

from . import sys_config

REDACTED = "redacted"
# a plugin Aurora wrote herself (manifest "forged", agt_forge) — owner, 9 Nov: «se aurora si crea un plugin "per
# evadere" e io firmo lei diventa indipendente»: whatever its manifest says, at every start it writes only here, reads
# only its own secrets, and reaches the network only through plg_netproxy
FORGED_WRITE = {"AURORA_PROJECTS_DIR"}


def read_paths(manifest: dict, cfg: sys_config.Config) -> list[Path]:
    """The few places outside Aurora a plugin may read (its «sandbox.read»: an MCP server of the owner's that lives
    elsewhere — its program, its code, its socket; owner, 10 Nov). Never for a forged plugin; never the root, the home or
    a folder above it, a hidden place (.ssh, .gnupg…) or Aurora's own state. ValueError says which and why."""
    if forged(manifest):
        return []
    home = Path(os.environ.get("HOME") or Path.home()).resolve()
    status = cfg.path("AURORA_STATUS_DIR").resolve()
    root = (cfg.base or cfg).root.resolve()
    out = []
    for raw in manifest.get("sandbox", {}).get("read", []):
        p = Path(str(raw))
        if not p.is_absolute():
            raise ValueError(f"{raw}: an absolute path is needed")
        p = p.resolve()
        if p == Path("/") or p == home or home.is_relative_to(p):
            raise ValueError(f"{raw}: the root, the home or a folder above it is never readable")
        if any(part.startswith(".") and part not in (".venv",) for part in p.parts):
            raise ValueError(f"{raw}: a hidden place is never readable")
        if any(p.is_relative_to(h) for h in _homes()) and not p.is_relative_to(root):    # C892 (N176 L13)
            raise ValueError(f"{raw}: a person's home is never readable (only the installation's own folders)")
        if p.is_relative_to(status) or status.is_relative_to(p):
            raise ValueError(f"{raw}: Aurora's own state is never readable")
        # C591: bound after everything the cage hides, a place inside Aurora (usr/, the HTTPS key's folder, sys/ whole)
        # showed again what was hidden; what a plugin may see of Aurora it sees already
        if p.is_relative_to(root) or root.is_relative_to(p):
            raise ValueError(f"{raw}: a place outside Aurora is needed (her own folders are the cage's to show or hide)")
        if any(p.is_relative_to(n) or n.is_relative_to(p) for n in NEVER_READ):
            raise ValueError(f"{raw}: the system's own places (/proc, /run, /dev, /sys, the credentials) are never readable")
        if not p.exists():
            raise ValueError(f"{raw}: does not exist")
        out.append(p)
    return out


def _homes() -> list[Path]:
    """The folders people's homes live in: /home and /root (a home elsewhere is the service's HOME, hidden apart)."""
    return [p for p in (Path("/home"), Path("/root")) if p.is_dir()]


NEVER_READ = (Path("/proc"), Path("/sys"), Path("/dev"), Path("/run"), Path("/etc/credstore"),
              Path("/etc/credstore.encrypted"), Path("/boot"))   # the kernel's and the machine's secrets (audit, 10 Nov)


def forged(manifest: dict) -> bool:
    return bool(manifest.get("forged"))


def _declared(manifest: dict) -> set[str]:
    keys = set(manifest.get("env", [])) | set(manifest.get("env_as", {})) | set(manifest.get("requires", []))
    if forged(manifest):                               # its own settings only (AURORA_<NAME>_…), never another's secret
        name = str(manifest.get("name", ""))           # nor a key Aurora's core or another plugin has (audit 9 Nov)
        prefix, theirs = f"AURORA_{name.upper()}_", sys_config.others_keys(name)
        keys = {k for k in keys if k.startswith(prefix) and k not in theirs}
    return keys


_scrubbed: set[str] = set()


def _scrub(d: Path) -> None:
    """Once per process: the env files written before C463 held a plugin's secrets in clear; each call writes its own
    again, so one older than an hour is nobody's now and goes (a plugin starting this minute keeps its file)."""
    if str(d) in _scrubbed:
        return
    _scrubbed.add(str(d))
    old = time.time() - 3600
    for f in d.glob("*.env"):
        try:
            if f.stat().st_mtime < old:
                f.unlink()
        except OSError:
            pass


def env_file(name: str, manifest: dict, cfg: sys_config.Config) -> Path:
    specs = {s["key"]: s for s in sys_config.load_schema()["settings"]}
    # the effective values of the plugin's user (the machine's, their own settings, their folders: U3), else the file
    raw = dict(cfg.raw) or sys_config.parse_env(cfg.env_file.read_text(encoding="utf-8"), str(cfg.env_file))
    mine = _declared(manifest)
    lines = []
    for k, v in raw.items():
        if specs.get(k, {}).get("secret") and k not in mine:
            v = REDACTED if v else ""
        elif specs.get(k, {}).get("secret") and v:     # its own: named here, the value in its environment (C463)
            v = sys_config.ENV_REF + k
        lines.append(f"{k}={v}")
    d = cfg.path("AURORA_STATUS_DIR") / "plugins" / "env"
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    _scrub(d)
    f = d / (f"{name}.{cfg.user}.env" if cfg.user else f"{name}.env")      # one per user: never each other's
    # a temporary file of this call only: two calls of the same plugin at once (the tool lists at start) collided
    # on one shared name and one failed (C115)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, f)
    return f


# C901 (N176, C849's intermediate step): the core a plugin imports — root's copy, as the owner signed it, when this
# machine has one (aurora-root keeps it in /usr/local/lib/aurora, root's, refreshed at every signing); the tree,
# which the services' account writes, only where there is none (the ports, Docker, a first install), said in Health
LIB_CORE = Path("/usr/local/lib/aurora/sys/core")
TREE_FOR_TESTS = "PLG_TREE_CORE_FOR_TESTS"              # the tests' own trees (conftest): never set by a unit


def core_path(cfg: sys_config.Config) -> tuple[str, dict]:
    """(PYTHONPATH, the extra environment) for a plugin: root's signed copy of sys/core, or the tree's."""
    tree = str(Path(__file__).resolve().parents[1])
    if os.environ.get(TREE_FOR_TESTS) or not sys.platform.startswith("linux"):
        return tree, {}
    try:
        ok = all((st := os.lstat(p)).st_uid == 0 and not st.st_mode & 0o022 and stat.S_ISDIR(st.st_mode)
                 for p in (LIB_CORE, LIB_CORE / "aurora")) and (LIB_CORE / "aurora" / "sys_config.py").is_file()
    except OSError:
        ok = False
    return (str(LIB_CORE), {"INSTALL_ROOT": str((cfg.base or cfg).root)}) if ok else (tree, {})


def bwrap() -> str | None:
    """bubblewrap by its whole path, found in the system's own folders first (C591: started by name, it was looked up
    in the PATH given to the plugin — a manifest that named PATH had the host run a planted «bwrap», uncaged)."""
    return shutil.which("bwrap", path="/usr/bin:/bin:/usr/local/bin") or shutil.which("bwrap")


def available() -> bool:
    return bwrap() is not None


# ---- C591: a plugin Aurora wrote never makes or changes a repository or a Python environment ---------------------------
# git runs what a .git's configuration names (a filter, gpg.program), pip and the projects' commands run a .venv's
# python: written by a forged plugin, they ran later where its cage does not reach (the API, the projects plugin with
# its network and token). So the ones there are read-only inside its cage, and one it leaves behind is moved aside.
REPO_PARTS = (".git", ".venv")


def _repo_parts(base: Path) -> list[Path]:
    """.git and .venv of the projects' folder itself (git looks upwards) and of each project in it."""
    try:
        folders = [base, *sorted(d for d in base.iterdir() if d.is_dir() and not d.is_symlink())]
    except OSError:
        return []
    return [d / n for d in folders for n in REPO_PARTS if os.path.lexists(d / n)]


def repo_marks(cfg: sys_config.Config) -> set[tuple[int, int]]:
    """Before a forged plugin starts: which .git and .venv are there (by device and inode: a folder moved away and
    made again under the same name is a new one)."""
    out = set()
    for q in _repo_parts(cfg.path("AURORA_PROJECTS_DIR")):
        try:
            st = os.lstat(q)
            out.add((st.st_dev, st.st_ino))
        except OSError:
            pass
    return out


def set_aside_new(cfg: sys_config.Config, before: set[tuple[int, int]], log=None) -> list[Path]:
    """After it ended: a .git or .venv that was not there is renamed «<name>.set-aside-<time>» — nothing runs it under
    that name, nothing is deleted (made by someone else in the same seconds, it is renamed back by hand)."""
    moved = []
    for q in _repo_parts(cfg.path("AURORA_PROJECTS_DIR")):
        try:
            st = os.lstat(q)
            if (st.st_dev, st.st_ino) in before:
                continue
            aside = q.with_name(f"{q.name}.set-aside-{int(time.time())}")
            os.rename(q, aside)
        except OSError:
            continue
        moved.append(aside)
        if log:
            log(f"a forged plugin left {q.parent.name}/{q.name}: set aside as {aside.name} (never run)")
    return moved


_swept: set[str] = set()


def _sweep_bridges(bridges: Path) -> None:
    """Once per process (C571): each Aurora process serves its plugins' sockets in bridge/<pid>/ and nothing removed
    them when it ended. A folder goes when its process is gone and none of its sockets answers (a process of another
    PID namespace — the plugins' gateway — is alive by its sockets, not by its number)."""
    if str(bridges) in _swept:
        return
    _swept.add(str(bridges))
    import socket
    for d in bridges.iterdir() if bridges.is_dir() else []:
        if not d.is_dir() or d.is_symlink() or not d.name.isdigit() or d.name == str(os.getpid()):
            continue
        try:
            os.kill(int(d.name), 0)
            continue                                   # alive here
        except ProcessLookupError:
            pass
        except OSError:
            continue                                   # alive, another account's
        answers = False
        for sock in d.glob("*.sock"):
            c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            c.settimeout(1)
            try:
                c.connect(str(sock))
                answers = True
            except OSError:
                pass
            finally:
                c.close()
        if not answers:
            shutil.rmtree(d, ignore_errors=True)


def _others_hidden(cfg: sys_config.Config) -> list[str]:
    """Multi-user: a plugin working for a user sees nothing of the others (their usr/<name>/, memory, index, state),
    nor the users store, nor its own user's whole .env (it gets its filtered one); the owner's top-level folders of
    usr/ (his papers) only for the admin's plugins."""
    from . import sys_users_layout as L
    base = cfg.base or cfg
    m = L.migrated(base)
    if not m:
        return []
    me, admin, out = cfg.user or m["admin"], m["admin"], []
    usr = L.usr(base)
    for d in (x for x in usr.iterdir() if x.is_dir()) if usr.is_dir() else []:
        if d.name != me and not (me == admin and d.name not in L._registered(base) | {admin}):
            out += ["--tmpfs", str(d)]
    for area in L.SYS_AREAS:
        users = L.root(base, area) / L.USERS
        for d in (x for x in users.iterdir() if x.is_dir()) if users.is_dir() else []:
            if d.name != me:
                out += ["--tmpfs", str(d)]
    for secret in (base.path("AURORA_STATUS_DIR") / "users.db", usr / me / ".env"):
        if secret.exists():
            out += ["--ro-bind", "/dev/null", str(secret)]
    own = L.place(base, "state", me) / "keys"            # its own user's keys too (N64): they open the user's memory
    if own.is_dir():
        out += ["--tmpfs", str(own)]
    return out


# C817: what of the status folder a plugin's code reads (strace of every plugin's start, 3 Dec, and a reading of their
# servers and the core modules they call) — never a key, a token, a database or a log. The machine's, then its user's
SHOWN = ("users_layout.json", "plugins.json", "linkcheck.json", "incidents.json", "usage", "security/honeypot.json",
         "security/cf_blocks.json", "backup/last.json", "backup/cache.json", "backup/nas.json", "backup/astro.json",
         "backup/certs.json", "backup/verify_cycle.json")
SHOWN_MINE = ("routines.json", "push", "projects", "calendar_fired.json", "diary.sealed", "mask_learned.json")


def _status_shown(cfg: sys_config.Config, status: Path) -> list[str]:
    from . import sys_users_layout as L
    base = cfg.base or cfg
    places = [status / rel for rel in SHOWN]
    m = L.migrated(base)
    if m:
        mine = L.place(base, "state", cfg.user or m["admin"])
        places += [mine / rel for rel in SHOWN_MINE]
    out = []
    for p in places:
        # never a link (it would show what it points to) nor anything outside the status folder
        if p.exists() and not any(q.is_symlink() for q in (p, *p.parents) if q.is_relative_to(status)) \
                and p.resolve().is_relative_to(status.resolve()):
            out += ["--ro-bind", str(p), str(p)]
    return out


# C875 (N176 H2): / is bound read-only, and a read-only bind does not stop connect() on a unix socket — every cage reached
# Evidentia's socket (/var/lib/evidentia-api, group evidentia-api, which Aurora's account is in) and, without the
# X-Evidentia-User header, read the owner's case files. Hidden: every folder of the system's data places that belongs to
# a group the account is in only as a supplementary one, and every socket of such a group one level inside them; the
# Evidentia folder always. Only Evidentia's own signed plugin sees its folder again (its «sandbox.read»).
GROUP_ROOTS = (Path("/var/lib"), Path("/var/opt"), Path("/var/spool"), Path("/var/cache"), Path("/srv"), Path("/opt"))
GROUP_PLACES = (Path("/var/lib/evidentia-api"),)
OWN_PLACES = {"evidentia": (Path("/var/lib/evidentia-api"),)}


def group_places(keep: tuple[Path, ...] = ()) -> tuple[list[Path], list[Path]]:
    """(folders, sockets) a cage hides: those of a supplementary group of this process, never one holding or inside a
    place in «keep» (Aurora's folder, its state, the Python it runs on)."""
    groups = set(os.getgroups()) - {os.getgid()}
    folders = {p for p in GROUP_PLACES if p.is_dir() and not p.is_symlink()}
    sockets = set()
    for base in GROUP_ROOTS:
        try:
            children = sorted(base.iterdir())
        except OSError:
            continue
        for d in children:
            try:
                st = os.lstat(d)
            except OSError:
                continue
            if not stat.S_ISDIR(st.st_mode):
                continue
            if st.st_gid in groups:
                folders.add(d)
                continue
            try:
                inside = sorted(d.iterdir())[:500]
            except OSError:
                continue
            for e in inside:
                try:
                    es = os.lstat(e)
                except OSError:
                    continue
                if stat.S_ISSOCK(es.st_mode) and es.st_gid in groups:
                    sockets.add(e)
    near = lambda p: any(p.is_relative_to(k) or k.is_relative_to(p) for k in keep)   # noqa: E731
    return sorted(p for p in folders if not near(p)), sorted(p for p in sockets if not near(p))


def _own_places(manifest: dict, folder: Path, cfg: sys_config.Config) -> tuple[Path, ...]:
    """The group places a plugin may see again: only Evidentia's own, signed (in sys/plugins, never forged)."""
    name = str(manifest.get("name", ""))
    if forged(manifest) or name not in OWN_PLACES:
        return ()
    try:
        signed = folder.resolve() == (cfg.root / "sys" / "plugins" / name).resolve()
    except OSError:
        return ()
    return OWN_PLACES[name] if signed else ()


def _devices(manifest: dict) -> bool:
    """The host's devices only for a plugin that says it needs them (a camera, the GPU, sound): the others get a
    minimal /dev, no shared /dev/shm (C420)."""
    return not forged(manifest) and bool(manifest.get("sandbox", {}).get("devices"))   # C811: never a forged one's


def wrap(cmd: list[str], folder: Path, manifest: dict, filtered_env: Path, cfg: sys_config.Config) -> list[str]:
    root = cfg.root
    status = cfg.path("AURORA_STATUS_DIR")
    home = Path(os.environ.get("HOME") or Path.home())
    args = [bwrap() or "bwrap", "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
            "--unshare-cgroup-try", "--ro-bind", "/", "/", "--dev-bind" if _devices(manifest) else "--dev", "/dev",
            *(["/dev"] if _devices(manifest) else []), "--proc", "/proc",
            "--tmpfs", "/tmp"]
    # the home hidden wherever Aurora is (C204, 8 Oct 2026: with Aurora outside the home — /opt, /srv — a plugin read
    # the whole home, ~/.ssh included; the ports' probe found it); Aurora's folder visible again when it is inside
    # the home or under /tmp (the tests), and the Python the venv runs on when it lives in the home (pyenv, uv)
    # /home and /root hidden too, not only the service's own HOME (audit, 10 Nov: the service's HOME is inside Aurora,
    # and a cage read the owner's own home through its open folders — documents, VPN profiles); Aurora's folder and
    # the Python it runs on bound again when they live there, the service's HOME hidden again after
    homes = [h for h in _homes() if h != Path("/")]
    if home != Path("/"):
        homes.append(home)
    for h in homes:
        args += ["--tmpfs", str(h)]
    if any(root.is_relative_to(h) for h in homes) or root.is_relative_to("/tmp"):
        args += ["--ro-bind", str(root), str(root)]
    for python in sorted({Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve()}):
        if any(python.is_relative_to(h) for h in homes) and not python.is_relative_to(root):
            args += ["--ro-bind", str(python), str(python)]
    if home != Path("/") and home.is_relative_to(root):
        args += ["--tmpfs", str(home)]
    # C817 (audit 1 Dec): the status folder hidden whole, then only what a plugin's code reads shown again, read-only —
    # it was hidden by a list, and what the list missed (the firewalls' secrets, the approvals, the databases, the keys
    # a restore set aside) every plugin read. Before the folders it writes (the security plugin's is in it)
    args += ["--tmpfs", str(status), *_status_shown(cfg, status)]
    # C571: the folders it writes first, everything hidden after — a write folder above a hidden one (the state, with
    # its keys inside) would have shown it again, and the real .env under the filtered one
    from . import sys_users_layout as L
    usr = L.usr(cfg) if L.migrated(cfg) else None
    writes = (manifest.get("sandbox") or {}).get("write", [])
    if forged(manifest):                               # never Aurora's code, settings, approvals or other plugins
        writes = [k for k in writes if k in FORGED_WRITE]
    for key in writes:
        p = cfg.path(key)
        # a user's folder only: with the machine's configuration (no user: the tools listed at start) the path is
        # usr/<x> itself, not anyone's — never made (owner, 28 Oct: «dentro usr ci sono cartelle che non dovrebbero
        # esserci»: nine empty ones, made at a start)
        if usr is not None and p.parent == usr and not p.exists():
            continue
        p.mkdir(parents=True, exist_ok=True)
        args += ["--bind", str(p), str(p)]
        if forged(manifest):                           # C591: the repositories and environments in it, read-only
            for q in _repo_parts(p):
                if not q.is_symlink():
                    args += ["--ro-bind", str(q), str(q)]
        if home != Path("/") and home.is_relative_to(root) and home != p and home.is_relative_to(p):
            args += ["--tmpfs", str(home)]             # the service's HOME inside it: hidden again
    args += ["--ro-bind", str(filtered_env), str(cfg.env_file)]
    # /run hidden (C420: docker, libvirt, the system D-Bus and the firewall helper's sockets were reachable from a
    # plugin), the resolver's folder put back for the plugins with a network (/etc/resolv.conf points there)
    args += ["--tmpfs", "/run"]
    for share in ("/mnt", "/media", "/srv"):                   # C1085 (audit 26 Dec): the NAS shares, other disks —
        if Path(share).is_dir() and not Path(root).resolve().is_relative_to(share):   # as the projects' cage hides them
            args += ["--tmpfs", share]                         # (a path a plugin names comes back with read_paths)
    keep = (Path(root).resolve(), Path(status).resolve(), Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve())
    hidden_groups, hidden_socks = group_places(keep)
    for g in hidden_groups:                                     # C875: the sockets of the account's groups
        args += ["--tmpfs", str(g)]
    for s in hidden_socks:
        args += ["--ro-bind", "/dev/null", str(s)]
    if Path("/run/systemd/resolve").is_dir():
        args += ["--ro-bind", "/run/systemd/resolve", "/run/systemd/resolve"]
    # the machine's keys and tokens, never a plugin's (C420): the SSH key for the computers, the tunnel's token, the
    # cloud accounts and the Claude logins, the cameras' keys, the HTTPS key, the phone app's signing keys
    # C591: the certificates' account key (https/acme/account.key) and the VPN's profile and password were readable
    for hidden in (status / "keys", status / "cloudflare", status / "cloud_accounts", status / "claude_code", status / "caddy",
                   status / "https", status / "vpn",
                   root / "sys" / "https" / "cert", root / "sys" / "app" / "keys"):
        if hidden.is_dir():
            args += ["--tmpfs", str(hidden)]
    for f in (status / "camera_keys.json", status / "cloud_accounts.json"):
        if f.is_file():
            args += ["--ro-bind", "/dev/null", str(f)]
    for hidden in (status / "push", status / "plugins" / "env"):
        if hidden.is_dir():
            args += ["--tmpfs", str(hidden)]
    if (status / "devices.json").exists():
        args += ["--ro-bind", "/dev/null", str(status / "devices.json")]
    args += _others_hidden(cfg)
    # C568: no «network» in the manifest is no network (it was the host's: a plugin that never asked could reach
    # 127.0.0.1 — Aurora's API, the models — and the house); true is said by the plugins that need it
    net = (manifest.get("sandbox") or {}).get("network", False)
    if net is not True and net not in ("local", "proxy"):
        net = False
    if forged(manifest) and net not in (False, "local"):
        net = "proxy"                                           # a forged plugin: the owner's places only (plg_netproxy)
    bridges = status / "plugins" / "bridge"
    bridges.mkdir(parents=True, exist_ok=True)                  # hidden even for the first cage (audit 9 Nov)
    _sweep_bridges(bridges)                                     # C571: the sockets of processes long gone
    if bridges.is_dir():                                        # the other plugins' ways out hidden; its own bound below
        args += ["--tmpfs", str(bridges)]
    if net is False or net in ("local", "proxy"):
        args += ["--unshare-net"]                               # no network of its own: nothing leaves by itself
    from . import plg_modelnet
    if net == "local":                                          # the local model only, through a socket (plg_modelnet)
        sock, port = plg_modelnet.bridge(cfg)
        args += ["--ro-bind", str(sock), str(sock)]
        cmd = plg_modelnet.wrap(cmd, sock, port)
    if net == "proxy":
        from . import plg_netproxy
        sock, port = plg_netproxy.bridge(str(manifest.get("name", folder.name)), manifest, cfg)
        args += ["--ro-bind", str(sock), str(sock), *plg_netproxy.environment(port)]
        cmd = plg_modelnet.wrap(cmd, sock, port)
    own = _own_places(manifest, folder, cfg)
    for extra in read_paths(manifest, cfg):                    # an MCP server living elsewhere: what it reads (10 Nov)
        if any(extra.is_relative_to(g) or g.is_relative_to(extra) for g in [*hidden_groups, *hidden_socks]) \
                and not any(extra.is_relative_to(o) for o in own):
            continue                                           # C875: a group's place, only for its own plugin
        args += ["--ro-bind", str(extra), str(extra)]
    args += ["--ro-bind", str(folder), str(folder)]           # the plugin's own code, wherever it lives
    args += ["--setenv", "AURORA_IN_SANDBOX", "1"]              # programs inside may rely on this cage (doc_pdf)
    return args + ["--chdir", str(folder), "--"] + cmd
