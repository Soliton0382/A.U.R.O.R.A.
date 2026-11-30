# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Configuration: the .env file is the only source of values.

- Values are read from the .env file only, never from the process environment,
  so that no second source (systemd drop-ins, shell exports) can silently
  override them. The one exception is AURORA_ENV_FILE, which points to the
  file to read (used by tests and by tools that manage the file).
- Every variable is described in sys/core/config/settings_schema.json. A
  missing variable, a value of the wrong type or a value out of range stops the
  program with a message that lists all the problems at once.
- Paths in .env are relative to AURORA_ROOT. If AURORA_ROOT does not match the
  place the code runs from, loading fails: running with the wrong paths is
  worse than not running.
"""
from __future__ import annotations

import json
import ntpath
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# <root>/sys/core/aurora/sys_config.py; INSTALL_ROOT for the root units' own copy of the code (sys_root_sync:
# /usr/local/lib/aurora), which reads the installation's data — its .env, its schema — and none of its code
CODE_ROOT = Path(os.environ.get("INSTALL_ROOT") or Path(__file__).resolve().parents[3])
SCHEMA_FILE = CODE_ROOT / "sys" / "core" / "config" / "settings_schema.json"
TRUE_WORDS = {"1", "true", "yes", "on"}
FALSE_WORDS = {"0", "false", "no", "off"}


class ConfigError(Exception):
    """Raised when .env or the schema cannot be used. The message lists every problem."""


def env_file_path() -> Path:
    return Path(os.environ.get("AURORA_ENV_FILE") or CODE_ROOT / ".env")


def load_schema(path: Path = SCHEMA_FILE) -> dict:
    with open(path, encoding="utf-8") as f:
        schema = json.load(f)
    keys = [s["key"] for s in schema["settings"]]
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        raise ConfigError(f"settings schema {path}: duplicated keys {duplicates}")
    if path == SCHEMA_FILE:                          # the plugins' own settings (a forged plugin's account, token…)
        schema["settings"] += plugin_settings(set(keys))
    return schema


PLUGIN_TYPES = {"str", "bool", "int", "float"}


def others_keys(plugin: str, plugins_dir: Path | None = None) -> set[str]:
    """The settings that belong to someone other than `plugin`: Aurora's core schema and every other plugin's
    settings_spec (audit 9 Nov: a forged plugin named «api» called AURORA_API_KEY its own)."""
    try:
        out = {s["key"] for s in json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))["settings"]}
    except (OSError, ValueError, KeyError):
        out = set()
    d = plugins_dir or (CODE_ROOT / "sys" / "plugins")
    for mf in d.glob("*/plugin.json"):
        if mf.parent.name == plugin:
            continue
        try:
            out |= {str(s.get("key", "")) for s in json.loads(mf.read_text(encoding="utf-8")).get("settings_spec") or []}
        except (OSError, ValueError, AttributeError):
            continue
    return out


def plugin_settings(taken: set[str], plugins_dir: Path | None = None) -> list[dict]:
    """The settings a plugin declares in its plugin.json («settings_spec»), as schema entries: each named
    AURORA_<PLUGIN>_…, so a plugin can never redefine a setting of Aurora's or another plugin's; a secret is marked
    and so masked in the pages and never passed to another plugin (owner, 2026-10-07: the forged cloudflare plugin's
    token and account were not configurable)."""
    out = []
    for f in sorted((plugins_dir or CODE_ROOT / "sys" / "plugins").glob("*/plugin.json")):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        prefix = f"AURORA_{str(m.get('name', f.parent.name)).upper()}_"
        for s in m.get("settings_spec") or []:
            key = str(s.get("key", ""))
            if not key.startswith(prefix) or key in taken or not key.replace("_", "").isalnum() or not key.isupper():
                continue
            taken.add(key)
            out.append({"key": key, "type": s.get("type") if s.get("type") in PLUGIN_TYPES else "str",
                        "category": "plugins", "recommended": str(s.get("recommended", "")),
                        "evidence": f"plugin {m.get('name', f.parent.name)}",
                        "en": str(s.get("en") or s.get("it") or key), "it": str(s.get("it") or s.get("en") or key),
                        "services": ["aurora-api"], "optional": True, **({"secret": True} if s.get("secret") else {}),
                        # a person's account (an alarm's, a camera's): in their own .env, not the machine's (U3)
                        **({"scope": "user"} if s.get("scope") == "user" else {}),
                        # an installation's own plugin (sys/plugins/local_*, or marked private, C508; ignored by git):
                        # never in .env.example
                        **({"private": True} if f.parent.name.startswith("local_") or m.get("private") else {})})
    return out


def parse_env(text: str, origin: str = ".env") -> dict[str, str]:
    """Strict KEY=VALUE parser: comments, blank lines, optional quotes; no interpolation."""
    values: dict[str, str] = {}
    problems = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            problems.append(f"{origin}:{n}: not KEY=VALUE: {raw!r}")
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key.isidentifier():
            problems.append(f"{origin}:{n}: invalid key {key!r}")
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key in values:
            problems.append(f"{origin}:{n}: {key} defined twice")
            continue
        values[key] = value
    if problems:
        raise ConfigError("\n".join(problems))
    return values


def convert(spec: dict, raw: str) -> Any:
    """Convert one raw string according to its schema entry; raise ValueError with the reason."""
    kind = spec["type"]
    if spec.get("secret") and not raw and not spec.get("optional"):
        raise ValueError("empty secret: run sys/core/script/sys_env_sync.py to generate it")
    if kind in ("str", "path", "path_abs"):
        if kind == "path_abs" and not os.path.isabs(raw):
            raise ValueError("must be an absolute path")
        # on Windows "/x" is not absolute but rooted: joined to AURORA_ROOT it leaves it (C223); a drive too (C:x)
        if kind == "path" and (os.path.isabs(raw) or raw[:1] in ("/", "\\") or ntpath.splitdrive(raw)[0]):
            raise ValueError("must be relative to AURORA_ROOT")
        # C592 (audit F11): «../../etc» is relative too, and left the installation — root's units write where a path
        # setting says (the status folder), and .env is the services' account's to write
        if kind == "path" and ".." in raw.replace("\\", "/").split("/"):
            raise ValueError("must stay inside AURORA_ROOT (no «..»)")
        # only the two escapes a one-line .env value needs; unicode_escape would break accents
        return raw.replace("\\n", "\n").replace("\\t", "\t") if kind == "str" else raw
    if kind in ("int", "float") and raw == "" and spec.get("blank"):
        return None                                      # «blank» (N149): empty means none, e.g. no ceiling
    if kind == "int":
        value = int(raw)
    elif kind == "float":
        value = float(raw)
    elif kind == "bool":
        low = raw.lower()
        if low not in TRUE_WORDS | FALSE_WORDS:
            raise ValueError("must be 1/0, true/false, yes/no or on/off")
        return low in TRUE_WORDS
    elif kind == "enum":
        if raw not in spec["choices"]:
            raise ValueError(f"must be one of {spec['choices']}")
        return raw
    elif kind == "list":
        return [item.strip() for item in raw.split(",") if item.strip()]
    else:
        raise ValueError(f"unknown type {kind!r} in the schema")
    if "min" in spec and value < spec["min"]:
        raise ValueError(f"below the minimum {spec['min']}")
    if "max" in spec and value > spec["max"]:
        raise ValueError(f"above the maximum {spec['max']}")
    return value


@dataclass
class Config:
    values: dict[str, Any]
    specs: dict[str, dict]
    env_file: Path
    unknown_keys: list[str] = field(default_factory=list)
    raw: dict[str, str] = field(default_factory=dict, repr=False)      # the effective values as written in an .env
    base: "Config | None" = field(default=None, repr=False, compare=False)   # the machine's, under a user's view
    user: str | None = None                                             # whose view (multi-user, U3)
    locked: bool = False                                                # sealed secrets this process cannot open (N69)

    @property
    def root(self) -> Path:
        # resolved, as path() resolves: under a symlink (the Mac's /var → /private/var, a /home on another disk) one side
        # resolved and the other not put a user's folders elsewhere — boss lost his own history (a real Mac, 8 Oct)
        return Path(self.values["AURORA_ROOT"]).resolve()

    def __getitem__(self, key: str) -> Any:
        if key not in self.specs:
            raise KeyError(f"{key} is not declared in the settings schema")
        return self.values[key]

    def path(self, key: str) -> Path:
        """Absolute path for a 'path' setting, resolved against AURORA_ROOT."""
        if self.specs[key]["type"] not in ("path", "path_abs"):
            raise KeyError(f"{key} is not a path setting")
        return (self.root / self.values[key]).resolve()


# 🔐 a plugin's own secrets (C463, ROADMAP N69 a): its filtered .env on the disk says «aurenv:KEY» where the value was;
# the value travels in the plugin process's environment alone (read by its account and root only), under this prefix
ENV_REF, PLUGIN_SECRET = "aurenv:", "AURORA_PLUGIN_SECRET_"
# C672: inside a plugin's cage the values come in a file the launcher (plg_launch) made inside the cage from a pipe —
# never in an environment the kernel keeps (/proc/<pid>/environ of the plugin and of bubblewrap, readable by any
# process of the same account in the cage): read once, kept in this process, and the file emptied
PLUGIN_SECRETS_FILE = "AURORA_PLUGIN_SECRETS_FILE"
_plugin_secrets: dict[str, str] | None = None


def plugin_secret(key: str) -> str:
    """A plugin's own secret: from the launcher's file (read once, then emptied) or, without a cage, its environment."""
    global _plugin_secrets
    if _plugin_secrets is None:
        _plugin_secrets = {}
        path = os.environ.pop(PLUGIN_SECRETS_FILE, "")
        if path:
            try:
                with open(path, "r+", encoding="utf-8") as fh:
                    for line in fh.read().splitlines():
                        k, sep, v = line.partition("=")
                        if sep:                          # C677: a JSON string (plg_launch), else as written
                            if v.startswith('"'):
                                try:
                                    v = json.loads(v)
                                except ValueError:
                                    pass
                            _plugin_secrets[k] = v
                    fh.seek(0)
                    fh.truncate()
            except OSError:
                pass
    return _plugin_secrets.get(key) or os.environ.get(PLUGIN_SECRET + key, "")


def load(env_file: Path | None = None, schema_file: Path = SCHEMA_FILE, check_root: bool = True) -> Config:
    env_file = Path(env_file) if env_file else env_file_path()
    if not env_file.is_file():
        raise ConfigError(f"{env_file} not found")
    schema = load_schema(schema_file)
    specs = {s["key"]: s for s in schema["settings"]}
    root = getattr(os, "geteuid", lambda: 1)() == 0
    if root and Path(env_file).is_symlink():         # audit, 9 Nov: root (its units, aurora-root) never reads it through
        raise ConfigError(f"{env_file} is a symbolic link: refused as root")   # a link the services' account planted
    raw = parse_env(env_file.read_text(encoding="utf-8"), str(env_file))
    if os.environ.get("AURORA_PLUGIN"):              # a plugin's filtered .env names its secrets, never holds them (C463)
        raw = {k: (plugin_secret(k) if v == ENV_REF + k else v) for k, v in raw.items()}
    st = env_file.stat()
    shared = _group_name(st.st_gid) == SERVICE_GROUP     # U6: the services' own group reads and writes it too
    if st.st_mode & (0o007 if shared else 0o077) and not root:   # secrets inside: nobody else may read it (never
                                                     # chmod by root: the file is the services', C5 of 9 Nov)
        try:
            env_file.chmod(0o660 if shared else 0o600)
        except OSError:
            pass
    problems, values = [], {}
    for key, spec in specs.items():
        if key not in raw and (spec.get("optional") or spec.get("scope") == "user"):
            raw[key] = spec["recommended"]                 # optional, or a user's (their own .env holds it: U3)
        elif key not in raw and os.environ.get("AURORA_PLUGIN"):
            raw[key] = spec["recommended"]                 # a plugin never dies of a setting just added (C142)
        if key not in raw:
            problems.append(f"{key}: missing in {env_file}")
            continue
        try:
            values[key] = convert(spec, raw[key])
        except ValueError as e:
            problems.append(f"{key}={raw[key]!r}: {e}")
    if check_root and "AURORA_ROOT" in values and Path(values["AURORA_ROOT"]).resolve() != CODE_ROOT:
        problems.append(f"AURORA_ROOT={values['AURORA_ROOT']} but the code runs from {CODE_ROOT}")
    if problems:
        raise ConfigError(f"configuration problems in {env_file}:\n  " + "\n  ".join(problems))
    unknown = sorted(set(raw) - set(specs))
    cfg = Config(values=values, specs=specs, env_file=env_file, unknown_keys=unknown,
                 raw={k: raw[k] for k in specs if k in raw})
    open_secrets(cfg)
    return cfg


# 🔐 The secrets of an .env sealed with Aurora's key (N69, C463; owner, 3 Nov: «cifriamo le ultime cose»): each value one
# line «aurseal1:…», opened here for her services only. Any other process (the owner's scripts, root's units, a plugin
# with its own file) gets them empty: scripts reach the API with the maintenance key (loopback only), root keeps its
# credentials file. Sealing is asked (POST /v1/aurora/settings/seal), and undone the same way.
SEAL_PURPOSE = "settings"
MAINTENANCE_KEY = Path.home() / ".config" / "aurora" / "maintenance.key"
_opened: dict[str, str] = {}                          # a value opened once: the settings are read very often


def _sealed(value: object) -> bool:
    return isinstance(value, str) and value.startswith("aurseal1:")


def open_value(cfg: Config, key: str, value: str) -> str | None:
    """A sealed value in the clear; None when this process has no key."""
    if value in _opened:
        return _opened[value]
    from . import sys_seal
    try:
        plain = sys_seal.open_text(cfg.base or cfg, value, key, None, SEAL_PURPOSE)
    except Exception:                                 # noqa: BLE001 - no key here, or no library (root's Python)
        return None
    _opened[value] = plain
    return plain


def open_secrets(cfg: Config) -> None:
    """Opens in place what is sealed in cfg.raw; what cannot be opened is empty, and cfg.locked says so."""
    for key, value in list(cfg.raw.items()):
        if not _sealed(value):
            continue
        plain = open_value(cfg, key, value)
        if plain is None:
            cfg.locked = True
            plain = ""
            if key == "AURORA_API_KEY" and MAINTENANCE_KEY.is_file():
                try:
                    plain = MAINTENANCE_KEY.read_text(encoding="ascii").strip()
                except OSError:
                    pass
        cfg.raw[key] = plain
        cfg.values[key] = plain                       # never converted again: a required secret may be empty here


def _seal_one(cfg: Config, key: str, value: str) -> str:
    from . import sys_seal
    return sys_seal.seal_text(cfg.base or cfg, value, key, None, SEAL_PURPOSE)


def seal_env(cfg: Config, env: Path, seal: bool = True) -> int:
    """Every secret of an .env sealed (or opened back); the file's other lines as they are. How many changed."""
    if not env.is_file():
        return 0
    raw = parse_env(env.read_text(encoding="utf-8"), str(env))
    changes = {}
    for key, value in raw.items():
        if not cfg.specs.get(key, {}).get("secret") or not value:
            continue
        if seal and not _sealed(value):
            changes[key] = _seal_one(cfg, key, value)
        elif not seal and _sealed(value):
            plain = open_value(cfg, key, value)
            if plain is None:
                raise RuntimeError("this process has no key: nothing opened")
            changes[key] = plain
    if changes:
        write_env(env, changes, plain=True)
    return len(changes)


def _is_sealed_file(env: Path) -> bool:
    try:
        return any(_sealed(v) for v in parse_env(env.read_text(encoding="utf-8"), str(env)).values())
    except (OSError, ConfigError):
        return False


_cached: Config | None = None


def write_env(env: Path, changes: dict[str, str], drop: set[str] = frozenset(), plain: bool = False) -> None:
    """Set `changes` and remove `drop` in an .env file, keeping its comments and order; atomic, mode 600. In a file
    already sealed a new secret is sealed too (N69), unless `plain` (seal_env itself)."""
    if not plain and changes and env.exists() and _is_sealed_file(env):
        specs = {s["key"]: s for s in load_schema()["settings"]}
        keys = [k for k, v in changes.items() if specs.get(k, {}).get("secret") and v and not _sealed(v)]
        if keys:
            cfg = get()
            changes = {**changes, **{k: _seal_one(cfg, k, changes[k]) for k in keys}}
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    out, done = [], set()
    for line in lines:
        k = line.split("=", 1)[0].strip()
        if line.lstrip().startswith("#") or "=" not in line:
            out.append(line)
        elif k in drop:
            continue
        elif k in changes:
            out.append(f"{k}={changes[k]}")
            done.add(k)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in changes.items() if k not in done]
    env.parent.mkdir(parents=True, exist_ok=True)
    tmp = env.with_name(env.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)     # secrets inside: owner only
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    # U6: written again with the group the file had — the services' own group keeps reading it (0660), else 0600
    try:
        gid = env.stat().st_gid if env.exists() else -1
    except OSError:
        gid = -1
    if gid >= 0 and _group_name(gid) == SERVICE_GROUP:
        try:
            os.chown(tmp, -1, gid)
            os.chmod(tmp, 0o660)
        except OSError:
            os.chmod(tmp, 0o600)
    else:
        os.chmod(tmp, 0o600)
    os.replace(tmp, env)


def add_missing(env: Path | None = None, schema: Path = SCHEMA_FILE) -> list[str]:
    """Keys the schema declares and the .env lacks get their recommended value: an update that brings a new setting
    must not stop Aurora (C139). A key still holding a value the schema once recommended («old_recommended») gets
    today's: the installer wrote every default, so a safer one would otherwise never reach an installation (C446).
    Returns the keys added or moved."""
    env = env or env_file_path()
    current = parse_env(env.read_text(encoding="utf-8")) if env.exists() else {}
    settings = load_schema(schema)["settings"]
    missing = {s["key"]: s["recommended"] for s in settings
               if s["key"] not in current and not s.get("optional") and s.get("scope") != "user"}   # a user's own (C141)
    # C669: once per key and old value — an owner who sets the old value again on purpose keeps it (the engines' «true»
    # went back to «false» at every update); the moves done are kept beside the .env
    done_f = env.with_name(env.name + ".migrated.json")
    try:
        done = json.loads(done_f.read_text(encoding="utf-8")) if done_f.exists() else {}
    except (OSError, ValueError):
        done = {}
    moved = {s["key"]: s["recommended"] for s in settings
             if s["key"] in current and current[s["key"]] in s.get("old_recommended", ())
             and current[s["key"]] != s["recommended"] and current[s["key"]] not in done.get(s["key"], [])}
    missing |= moved
    if missing:
        write_env(env, missing)
    if moved:
        for k in moved:
            done.setdefault(k, []).append(current[k])
        try:
            done_f.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        except OSError:
            pass
    return list(missing)


SERVICE_GROUP = "aurora"                             # the services' own account and group (U6, sys_service_account)


def _group_name(gid: int) -> str:
    try:
        import grp
        return grp.getgrgid(gid).gr_name
    except (ImportError, KeyError):                  # no groups here (Windows), an unknown id
        return ""


def service_user(cfg: "Config") -> str:
    """The user the services run as: AURORA_SERVICE_USER, else the owner of Aurora's folder (the one who installed
    it). Never the user of the calling process: the NAS mount runs as root (C92)."""
    import pwd
    return str(cfg.values.get("AURORA_SERVICE_USER") or "").strip() or pwd.getpwuid(cfg.root.stat().st_uid).pw_name


def _plugin_user(cfg: Config) -> str | None:
    """The user a plugin's process works for, read from its folders (the filtered .env holds usr/<name>/…), or None."""
    usr = (cfg.root / "usr").resolve()
    for k in ("AURORA_UPLOADS_DIR", "AURORA_HEALTH_DIR", "AURORA_DOCUMENTS_DIR", "AURORA_PROJECTS_DIR"):
        try:
            p = (cfg.root / str(cfg.values.get(k) or "")).resolve()
            rel = p.relative_to(usr)
        except (ValueError, TypeError):
            continue
        if len(rel.parts) >= 2:                       # usr/<name>/<area>: a user's folder, not the shared usr/<area>
            return rel.parts[0]
    return None


def _view(cfg: Config) -> Config:
    """After the migration to the per-user layout a process works as the admin unless told otherwise (U3): their
    settings and folders. A plugin's own process never: its .env is already the filtered one of its user."""
    if os.environ.get("AURORA_PLUGIN"):
        # whose work: its folders are its user's (usr/<name>/…), so is its key — 6 October: a user's health data,
        # sealed with their key, did not open in the plugin, which used the admin's ("the sealed file does not open")
        cfg.user = cfg.user or _plugin_user(cfg)
        return cfg
    from . import sys_user_config, sys_users_layout
    m = sys_users_layout.migrated(cfg)
    return sys_user_config.for_user(cfg, m["admin"]) if m else cfg


def get() -> Config:
    """The configuration of this process (loaded once; the admin's view after the migration), as seen by the user
    whose request is being served (sys_context: their settings and folders)."""
    global _cached
    if _cached is None:
        _cached = _view(load())
    from . import sys_context
    who = sys_context.user()
    if who and who != _cached.user and not os.environ.get("AURORA_PLUGIN"):
        from . import sys_user_config
        return sys_user_config.for_user(_cached, who)
    return _cached


def reload() -> Config:
    global _cached
    _cached = _view(load())
    return _cached


def on_after_restart(cfg, key: str) -> bool:
    """A setting this process read off while the machine's .env now says on (C723: a PUT set it true, the feature still
    said «off»): True only then. Read from the file each time; any doubt (no file, a bad value) says False."""
    try:
        if cfg[key]:
            return False
        base = getattr(cfg, "base", None) or cfg
        raw = parse_env(Path(base.env_file).read_text(encoding="utf-8")).get(key)
        return raw is not None and bool(convert(base.specs[key], raw))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, ConfigError):
        return False


def off_said(cfg, key: str, sentence: str) -> str:
    """`sentence` («… is off (KEY)»), or, on in the .env but read off by this process, that the restart of aurora-api
    turns it on (C723: the owner saw «on» in the settings and «off» in the project)."""
    if on_after_restart(cfg, key):
        return (sentence.replace(f" ({key})", "") + f" in this process ({key} read false when it started), on in the "
                "settings — acceso nelle impostazioni: attivo dopo il riavvio di aurora-api")
    return sentence


OWNER_MARK = "%OWNER%"


def personal(text: str, cfg: Config | None = None) -> str:
    """Prompts name the owner through AURORA_OWNER_NAME: the code carries only %OWNER%, never a person's name."""
    return text.replace(OWNER_MARK, (cfg or get())["AURORA_OWNER_NAME"]) if OWNER_MARK in text else text
