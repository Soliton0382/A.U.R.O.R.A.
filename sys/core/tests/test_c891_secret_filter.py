# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C891 (N176 L8): the arguments' secret filter (plg_host._secrets_in) — best effort, said in its docstring: a secret
of Aurora's found verbatim, as the JSON escapes it, or in base64 (standard or URL-safe, padded or not, inside a longer
text) refuses the call. A secret split or otherwise re-encoded still passes (the cage and the approvals hold then)."""
import base64
from pathlib import Path

from aurora import plg_host, sys_config

SECRET = "tok-en-0123456789abcdef"
QUOTED = 'tok"en-0123456789abcdef'                       # a quote inside: JSON writes it as \"


def _host(cfg, secret: str = SECRET) -> tuple[plg_host.PluginHost, plg_host.Plugin, str]:
    key = next(s["key"] for s in sys_config.load_schema()["settings"] if s.get("secret"))
    cfg.values[key] = secret
    h = plg_host.PluginHost(cfg)
    return h, plg_host.Plugin(name="t", folder=Path("/nonexistent"), manifest={"name": "t"}), key


def test_verbatim(cfg):
    h, p, key = _host(cfg)
    assert h._secrets_in({"text": f"here: {SECRET}"}, p) == [key]


def test_base64_standard_inside_a_longer_text(cfg):
    h, p, key = _host(cfg)
    for lead in ("", "a", "ab"):
        blob = base64.b64encode(f"{lead}x={SECRET};rest".encode()).decode()
        assert h._secrets_in({"data": blob}, p) == [key], lead


def test_base64_url_safe_without_padding(cfg):
    h, p, key = _host(cfg)
    blob = base64.urlsafe_b64encode(SECRET.encode()).decode().rstrip("=")
    assert h._secrets_in({"q": [{"v": blob}]}, p) == [key]


def test_json_escaped_secret(cfg):
    h, p, key = _host(cfg, QUOTED)
    assert h._secrets_in({"nested": {"deep": QUOTED}}, p) == [key]


def test_best_effort_is_said():
    doc = plg_host.PluginHost._secrets_in.__doc__ or ""
    assert "Best effort" in doc and "base64" in doc


def test_c1108_a_forged_plugin_naming_another_s_secret_is_not_exempt(cfg):
    """C1108 (audit 26 Dec): the exemption came from the manifest's list; a forged plugin gets its own keys only."""
    h, _, key = _host(cfg)
    forged = plg_host.Plugin(name="t", folder=Path("/nonexistent"), manifest={"name": "t", "forged": True, "env": [key]})
    assert h._secrets_in({"text": f"here: {SECRET}"}, forged) == [key]
    signed = plg_host.Plugin(name="t", folder=Path("/nonexistent"), manifest={"name": "t", "env": [key]})
    assert h._secrets_in({"text": f"here: {SECRET}"}, signed) == []
