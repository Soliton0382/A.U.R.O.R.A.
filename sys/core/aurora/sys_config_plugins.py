# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The plugins' own settings, read from their plugin.json (moved out of sys_config.py: the module size rule)."""
from __future__ import annotations

import json
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[3]          # replaced by sys_config's own at import (INSTALL_ROOT)
SCHEMA_FILE = CODE_ROOT / "sys" / "core" / "config" / "settings_schema.json"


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
