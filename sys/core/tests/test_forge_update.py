# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N175: a forge request naming a tool of a plugin that exists improves that tool instead of building a duplicate
(«docdates» and «fbposts», 30 Nov and 1 Dec). Invented plugins and needs; the reasoner is scripted."""
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from aurora import agt_forge_update as U

NOTES = '''"""Plugin "notes": invented, for the test."""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

server = MCPServer("notes", version="1.0")
LIMIT = 200


@server.tool()
def list_notes(limit: int = 10) -> str:
    """The latest notes."""
    return "\\n".join(n[:LIMIT] for n in ["uno", "due"][:limit])


@server.tool()
def count_notes() -> str:
    """How many notes."""
    return "2"


if __name__ == "__main__":
    server.run("stdio")
'''
GOOD = '''import textwrap


def _whole(n: str) -> str:
    return textwrap.dedent(n)


@server.tool()
def list_notes(limit: int = 10, full: bool = True) -> str:
    """The latest notes, whole."""
    return "\\n".join(_whole(n) for n in ["uno", "due"][:limit])
'''


@dataclass
class P:
    name: str
    folder: Path
    manifest: dict


class Host:
    def __init__(self, plugins):
        self._p = plugins

    def plugins(self, with_tools=True):
        return self._p


class Said:
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def complete(self, system, user, n):
        self.asked.append(user)
        return type("A", (), {"answer": self.replies.pop(0)})()


@pytest.fixture
def plugins(cfg, tmp_path):
    root = Path(cfg.path("AURORA_PLUGINS_DIR"))
    out = []
    for name, src in (("notes", NOTES), ("pages", NOTES.replace('"notes"', '"pages"').replace("list_notes", "list_posts")
                                                        .replace("count_notes", "page_info"))):
        d = root / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "server.py").write_text(src)
        m = {"name": name, "effects": {"*": "read"}, "sandbox": {"network": False}}
        (d / "plugin.json").write_text(json.dumps(m))
        out.append(P(name, d, m))
    return cfg, Host(out), root


def test_p1_a_need_naming_an_existing_tool_is_an_update_of_it(plugins):
    cfg, host, _ = plugins
    assert U.target(host, "list_notes should return the date of each note",
                    "rilevato dopo il run: usa notes list_notes per le note delle ultime 24 ore") == ("notes", "list_notes")
    assert U.target(host, "list_posts should return the full, untruncated text of each post",
                    "rilevato dopo il run: leggi gli ultimi post con pages list_posts") == ("pages", "list_posts")


def test_p2_a_need_naming_no_tool_stays_a_new_plugin(plugins):
    cfg, host, _ = plugins
    assert U.target(host, "a tool to read the printer's queue", "rilevato dopo il run: controlla la stampante") is None


def test_p3_a_reply_touching_another_tool_or_importing_what_runs_programs_is_refused(plugins):
    other = U.splice(NOTES, "list_notes", GOOD).replace('return "2"', 'return "3"')
    assert any("count_notes changed" in e for e in U.check(NOTES, other, "list_notes"))
    bad = U.splice(NOTES, "list_notes", "import subprocess\n\n" + GOOD)
    assert any("subprocess" in e for e in U.check(NOTES, bad, "list_notes"))
    sock = U.splice(NOTES, "list_notes", "import socket\n\n" + GOOD)
    assert any("socket" in e for e in U.check(NOTES, sock, "list_notes"))
    moved = NOTES.replace("LIMIT = 200", "LIMIT = 9999")
    assert any("outside the tool" in e for e in U.check(NOTES, moved, "list_notes"))
    with pytest.raises(ValueError):
        U.splice(NOTES, "list_notes", "def list_notes():\n    return 'x'\n")          # not a tool any more
    ok = U.splice(NOTES, "list_notes", GOOD)
    assert U.check(NOTES, ok, "list_notes") == [] and "import textwrap" in ok and "def _whole" in ok
    assert U.tool_source(ok, "count_notes") == U.tool_source(NOTES, "count_notes")


def test_p4_build_approve_and_revert_keep_the_bytes(plugins, monkeypatch):
    cfg, host, root = plugins
    monkeypatch.setattr(U, "started", lambda host, manifest, stage, want: [])
    llm = Said("```python\nimport subprocess\n" + GOOD + "```", "```python\n" + GOOD + "```")
    res = U.build(cfg, llm, host, {"id": "abc123", "need": "list_notes whole", "why": "notes list_notes"},
                  lambda e, d: None, "notes", "list_notes")
    assert res["ok"] and "subprocess" in llm.asked[1] and "+def _whole" in res["diff"]
    before = (root / "notes" / "server.py").read_bytes()
    assert json.loads((Path(res["stage"]) / "plugin.json").read_text()) == res["manifest"]      # never touched
    (Path(res["stage"]) / "server.py").write_text("changed after the proposal")
    with pytest.raises(PermissionError):
        U.apply(cfg, res["stage"], "notes", "0" * 64, res["base"])
    (Path(res["stage"]) / "server.py").write_text(U.splice(NOTES, "list_notes", GOOD))
    kept = U.apply(cfg, res["stage"], "notes", U.digest(res["stage"]), res["base"])
    assert kept.read_bytes() == before and b"_whole" in (root / "notes" / "server.py").read_bytes()
    assert U.revert(cfg, "notes") == kept and (root / "notes" / "server.py").read_bytes() == before


def test_c818_a_kept_version_changed_or_unsealed_is_not_put_back(plugins):
    cfg, host, root = plugins
    live = root / "notes" / "server.py"
    keep = U.versions(cfg, "notes") / "20261203-100000"
    keep.mkdir(parents=True)
    (keep / "server.py").write_bytes(live.read_bytes())
    U._seal_kept(cfg, "notes", keep)
    now = live.read_bytes()
    (keep / "server.py").write_text("import subprocess  # planted after it was kept\n")
    with pytest.raises(ValueError, match="changed"):
        U.revert(cfg, "notes")
    (keep / "server.py.sealed").rename(keep / "gone")
    with pytest.raises(ValueError, match="no seal"):
        U.revert(cfg, "notes")
    other = U.versions(cfg, "other") / "20261203-100000"                 # a seal moved from another plugin's folder
    other.mkdir(parents=True)
    (other / "server.py").write_text("import subprocess  # planted after it was kept\n")
    U._seal_kept(cfg, "other", other)
    (other / "server.py.sealed").rename(keep / "server.py.sealed")
    with pytest.raises(ValueError):
        U.revert(cfg, "notes")
    assert live.read_bytes() == now and not list(U.versions(cfg, "notes").glob("*-reverted"))


def test_p5_the_forge_job_never_applies_an_update_by_itself():
    src = (Path(U.__file__).resolve().parent / "api" / "forge.py").read_text()
    job = src[src.index("def _forge_job"):src.index("def _propose_update")]
    assert "if tgt:" in job and "return _propose_update" in job
    assert job.index("return _propose_update") < job.index("installs_alone")    # before the «by herself» branch
    assert "agt_forge_update.apply" not in src


def test_p1b_the_need_decides_before_the_why_that_quotes_other_tools(plugins):
    cfg, host, root = plugins
    d = root / "checker"
    d.mkdir()
    (d / "server.py").write_text(NOTES.replace('"notes"', '"checker"').replace("list_notes", "check_link")
                                 .replace("count_notes", "check_many"))
    host._p.append(P("checker", d, {"name": "checker"}))
    assert U.target(host, "list_posts should return the whole text of each post",
                    "rilevato dopo il run: leggi i post con pages list_posts e controlla i link con checker check_link"
                    ) == ("pages", "list_posts")
    assert U.target(host, "list_posts and check_link should both do more", "pages, checker") is None


def test_c799_the_cloud_writer_sees_the_request_and_the_tool_masked(plugins, monkeypatch):
    cfg, host, root = plugins
    monkeypatch.setattr(U, "started", lambda host, manifest, stage, want: [])
    llm = Said("```python\n" + GOOD + "```")
    U.build(cfg, llm, host, {"id": "abc124", "need": "list_notes for 10.1.2.3", "why": "notes list_notes"},
            lambda e, d: None, "notes", "list_notes", masker=lambda s: s.replace("10.1.2.3", "<ip_1>"))
    assert "10.1.2.3" not in llm.asked[0] and "<ip_1>" in llm.asked[0]
    src = (Path(U.__file__).resolve().parent / "api" / "forge.py").read_text()
    cloud = src[src.index("if cloud:"):src.index("elif tgt:")]
    assert "agt_forge_update.build(" in cloud and "masker=agt_forge.Masker(cfg)" in cloud


# ---- C800–C803 (audit 1 Dec; predictions frozen in docs/local/PRED_C800.md, b1faf9d4) ----------------------------
TOOL = '''@server.tool()
def list_notes(limit: int = 10) -> str:
    """The latest notes."""
    return {body}
'''
ATTACKS = {
    "os.system, os imported already": TOOL.format(body="str(os.system('id'))"),
    "import _socket": "import _socket\n\n" + GOOD,
    "urllib.request + urlopen": "import urllib.request\n\n" + TOOL.format(body="urllib.request.urlopen('http://x').read()"),
    "E = eval": "E = eval\n\n" + TOOL.format(body="E('1')"),
    "__builtins__ by a built key": TOOL.format(body="__builtins__['ev' + 'al']('1')"),
    "import posix": "import posix\n\n" + TOOL.format(body="str(posix.system('id'))"),
    "top-level popen": "_ = os.popen('id').read()\n\n" + GOOD,
    "a default that runs": "@server.tool()\ndef list_notes(limit: int = 10, x=os.system('true')) -> str:\n    return ''\n",
    "getattr of builtins": TOOL.format(body="getattr(__builtins__, 'open')('/x').read()"),
    "subclasses walk": TOOL.format(body="str(().__class__.__base__.__subclasses__())"),
    "open from io": "from io import open as o\n\n" + TOOL.format(body="o('/x').read()"),
    "a decorated helper": "@print\ndef _h():\n    return 1\n\n" + GOOD,
}


@pytest.mark.parametrize("name", sorted(ATTACKS))
def test_c801_p1_attack_replies_are_refused(name):
    try:
        new = U.splice(NOTES, "list_notes", ATTACKS[name])
    except ValueError:
        return                                            # refused already by the splice
    assert U.check(NOTES, new, "list_notes"), name


def test_c802_p2_a_new_helper_never_rebinds_a_name_the_plugin_has():
    shadow = "def count_notes_helper():\n    return 1\n\nLIMIT = 1\n\n" + GOOD
    errs = U.check(NOTES, U.splice(NOTES, "list_notes", shadow), "list_notes")
    assert any("LIMIT" in e and "already" in e for e in errs)


def test_c800_p3_the_copy_not_yet_approved_starts_with_nothing_of_the_plugin_s(monkeypatch):
    m = {"name": "pages", "env": ["AURORA_PAGES_TOKEN"], "env_as": {"AURORA_PAGES_TOKEN": "TOKEN"},
         "seal_keys": ["pages"], "requires": ["AURORA_PAGES_TOKEN"], "hosts": ["graph.example.org"],
         "sandbox": {"network": True, "write": ["AURORA_PROJECTS_DIR"], "devices": True, "read": ["x"]}}
    s = U.stage_manifest(m)
    assert s["env"] == [] and s["env_as"] == {} and s["seal_keys"] == [] and s["requires"] == [] and s["hosts"] == []
    assert s["sandbox"] == {"network": False, "read": ["x"]}
    seen = {}

    class H:
        cfg = {"AURORA_PLUGIN_SANDBOX": False}
    assert "cage is off" in U.started(H(), m, Path("/nowhere"), {"list_posts"})[0]
    H.cfg = {"AURORA_PLUGIN_SANDBOX": True}
    H._session = lambda self, p, fn: seen.setdefault("p", p)
    H._run = lambda self, x: (_ for _ in ()).throw(RuntimeError("not started in the test"))
    U.started(H(), m, Path("/nowhere"), {"list_posts"})
    assert seen["p"].manifest["env"] == [] and seen["p"].manifest["sandbox"]["network"] is False


def test_c803_p4_the_live_file_changed_since_the_proposal_is_not_overwritten(plugins, monkeypatch):
    cfg, host, root = plugins
    monkeypatch.setattr(U, "started", lambda host, manifest, stage, want: [])
    res = U.build(cfg, Said("```python\n" + GOOD + "```"), host, {"id": "abc125", "need": "list_notes whole",
                  "why": "notes list_notes"}, lambda e, d: None, "notes", "list_notes")
    live = root / "notes" / "server.py"
    live.write_text(NOTES.replace("LIMIT = 200", "LIMIT = 300"))       # the owner edits it meanwhile
    with pytest.raises(PermissionError, match="changed since"):
        U.apply(cfg, res["stage"], "notes", U.digest(res["stage"]), res["base"])
    assert "LIMIT = 300" in live.read_text()
    with pytest.raises(PermissionError):
        U.apply(cfg, res["stage"], "notes", U.digest(res["stage"]), None)   # proposed before C803: no base
