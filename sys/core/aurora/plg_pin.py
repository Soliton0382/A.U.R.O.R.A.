# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The manifest a forged plugin was approved with, pinned (C815, audit of 1 Dec; owner, 3 Dec: «do it»).

A plugin Aurora writes herself (the forge, manifest «forged») is not under the owner's signature: its cage holds it to
what its plugin.json says (hosts, effects, folders, settings). Before this, that plugin.json was trusted as it was found
at every start — a process writing the plugins' folder could widen a forged plugin's hosts or effects after the owner
approved it, or turn a signed plugin into a «forged» one (it then left the signature's check). Now:

  - at install (the owner's approval, or the forge «by herself» where he set it) the sha256 of its plugin.json is kept
    sealed (sys_seal, its own purpose «plugin-pin», each value bound to the plugin's name: a pin copied to another
    name does not open);
  - at every load (plg_host) the manifest's sha256 is compared with its pin: a plugin with no pin, or with another
    manifest, is not started — said in its card and in one «audit:» line of the plugins' log;
  - the forged plugins present on 4 Dec are pinned here, in the code the owner signs (ADOPTED): no trust on first use,
    a deleted pin store gives nothing back.

The signed plugins need none of this: their plugin.json is in the owner's signed code list, checked at every scan
(sys_ethics.unsigned_plugins). What this does not stop, said plainly: a process that holds Aurora's own key (one of her
services, compromised) can seal a pin of its own — the key is hers, the signature is the owner's alone.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from . import sys_config

PURPOSE = "plugin-pin"
FILE = "plugin_pins.json"
# the forged plugins of 4 Dec 2026, their plugin.json as they were then: pinned by the owner's signature of this file
ADOPTED = {
    "backup_files": "6ed249bc70a4041d8daece7efb5d9af58bd220b7293266d24ffbef9dff17d6cc",
    "cloud": "6715868d54d067a8f8d5eac734bbc70d9fd093da19ea3b5fd862d120ea87999f",
    "logs": "e8b95725f39708902b0fd45ae5e7bfbcba73947828aced5c2708e2ea767e1e36",
    "ntfy": "fc1788170ecea2666c09b5ff33ef543460ec28188cd6a1813d2a32bf3a938f87",
    "pyenv": "1d28884ea603edaa8dea01dda6f6f18e7ad5881630c8b6c5855657a6cbdca08c",
    "routines": "268c2243a35d27284459421ab52f3e7afbc38cea6701f0b772b8b91580a8e70f",
    "runs": "2782503eb61f9cf183f22573d926e0e148a91a5d1ee2b076be8786a83d3eb4da",
    "vista": "94518e7f8af51fef9a50d6c631fcfca2df64708e222eeabb402a6a881b3e8f6c",
}
_lock = threading.Lock()
_seen: dict[tuple, str | None] = {}                     # (name, digest, the store's stamp) -> the verdict


def digest(folder: Path) -> str:
    return hashlib.sha256((Path(folder) / "plugin.json").read_bytes()).hexdigest()


def _machine(cfg: sys_config.Config) -> sys_config.Config:
    return cfg.base or cfg                               # the machine's store and key, never a user's view of them


def store(cfg: sys_config.Config) -> Path:
    return _machine(cfg).path("AURORA_STATUS_DIR") / FILE


def _label(name: str) -> str:
    return f"plugin-pin:{name}"


def _load(cfg: sys_config.Config) -> dict:
    f = store(cfg)
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def pin(cfg: sys_config.Config, name: str, folder: Path, how: str) -> str:
    """Keep the sealed sha256 of `folder`'s plugin.json for `name`; `how`: «approved» or «auto» (the forge by herself)."""
    from . import sys_seal
    import time
    m, d = _machine(cfg), digest(folder)
    value = sys_seal.seal_text(m, d, _label(name), None, PURPOSE)
    with _lock:
        data = _load(cfg)
        data[name] = {"sha256": value, "how": how, "at": round(time.time())}
        f = store(cfg)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)   # the backup (as the services) reads it
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            h.write(json.dumps(data, indent=1))
        os.replace(tmp, f)
        _seen.clear()
    return d


def install(cfg: sys_config.Config, stage: str, expect: str | None = None, how: str = "approved") -> Path:
    """agt_forge.install, then the installed manifest pinned: the one way a forged plugin goes live (C815)."""
    from . import agt_forge
    dest = agt_forge.install(cfg, stage, expect=expect)
    pin(cfg, dest.name, dest, how)
    return dest


def problem(cfg: sys_config.Config, name: str, folder: Path) -> str | None:
    """Why a forged plugin's manifest is not the one approved, or None."""
    try:
        d = digest(folder)
    except OSError as e:
        return f"its manifest cannot be read ({type(e).__name__})"
    if ADOPTED.get(name) == d:                            # pinned by the owner's signature of this file
        return None
    f = store(cfg)
    try:
        st = f.stat()
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        stamp = None
    key = (str(Path(folder).resolve()), name, d, stamp)
    if key in _seen:
        return _seen[key]
    entry = _load(cfg).get(name)
    if not isinstance(entry, dict) or not entry.get("sha256"):
        why = ("not approved: a forged plugin starts only with the manifest the owner approved (C815) — "
               "forge it again, or ask the owner to approve it")
    else:
        from . import sys_seal
        try:
            want = sys_seal.open_text(_machine(cfg), str(entry["sha256"]), _label(name), None, PURPOSE)
            if not sys_seal.is_sealed(entry["sha256"]):
                raise ValueError("not sealed")
        except Exception as e:                           # noqa: BLE001 — changed, another name's, no key here
            why = f"its approval does not open ({type(e).__name__}): not started (C815)"
        else:
            why = None if want == d else ("its plugin.json changed after the owner approved it: not started (C815) — "
                                          "forge it again, or put the approved manifest back")
    _seen[key] = why
    return why
