# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N195: the pinned packages against OSV (fake answers, no network) — found, accepted, told once per new set; the
owner's command raises only the vulnerable pins, installs only when the trial copy's suite passes, puts everything
back otherwise, and rolls back. Invented packages and ids."""
import importlib.util
from pathlib import Path

from aurora import sys_cve

LOCK = ("alpha==1.0.0 \\\n    --hash=sha256:aa\nbeta-pkg==2.3.0 \\\n    --hash=sha256:bb\n"
        "pillow==13.0.0 \\\n    --hash=sha256:cc\n")


def osv(vulns: dict, records: dict, published=("beta-pkg/2.4.1", "alpha/1.0.1")):
    def post(url, j):
        assert url.endswith("/querybatch")
        return {"results": [{"vulns": [{"id": i} for i in vulns.get(q["package"]["name"], [])]} for q in j["queries"]]}

    def get(url):
        if url.startswith(sys_cve.PYPI):                 # PyPI's JSON: files only for the published versions
            nv = "/".join(url[len(sys_cve.PYPI) + 1:].split("/")[:2])
            if nv not in published:
                raise RuntimeError("404")
            return {"urls": [{"filename": "x.whl", "yanked": False}]}
        return records[url.rsplit("/", 1)[1]]
    return post, get


def rec(vid, name, fixed, aliases=()):
    return {"id": vid, "aliases": list(aliases),
            "affected": [{"package": {"ecosystem": "PyPI", "name": name},
                          "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}] + [{"fixed": f} for f in fixed]}]}]}


def test_pins_and_fixes():
    assert sys_cve.pins(LOCK) == {"alpha": "1.0.0", "beta-pkg": "2.3.0", "pillow": "13.0.0"}
    r = rec("GHSA-x", "Beta_Pkg", ["2.2.9", "2.4.1", "3.0.0"])
    assert sys_cve.fixes(r, "beta-pkg", "2.3.0") == ["2.4.1", "3.0.0"]
    assert sys_cve.ids_of(rec("GHSA-x", "a", [], ["CVE-2026-1"])) == ["CVE-2026-1", "GHSA-x"]


def test_a_fix_must_be_downloadable_else_it_waits():
    """Owner, 23 Dec: pillow's fix was announced and not on PyPI — mark it, check again daily, never stop."""
    post, get = osv({"beta-pkg": ["GHSA-1"], "pillow": ["GHSA-2"], "alpha": ["GHSA-4"]},
                    {"GHSA-1": rec("GHSA-1", "beta-pkg", ["2.4.1"], ["CVE-2026-9"]),
                     "GHSA-2": rec("GHSA-2", "pillow", ["13.0.1"], ["CVE-2026-137940"]),   # announced, not out
                     "GHSA-4": rec("GHSA-4", "alpha", [], ["CVE-2026-5"])})                # no fix named
    found = {f["name"]: f for f in sys_cve.scan(LOCK, post, get)}
    assert found["beta-pkg"]["ready"] and found["beta-pkg"]["fix"] == "2.4.1"
    assert not found["pillow"]["ready"] and found["pillow"]["fix"] == "13.0.1"
    assert not found["alpha"]["ready"] and found["alpha"]["fix"] is None
    ign = sys_cve.waiting_ignores(list(found.values()))
    assert "CVE-2026-137940" in ign and "GHSA-2" in ign and "CVE-2026-5" in ign and "CVE-2026-9" not in ign
    t = sys_cve.text(list(found.values()))
    assert t.startswith("pronto: beta-pkg 2.3.0 → 2.4.1") and "in attesa" in t


def test_told_once_per_new_set(cfg):
    post, get = osv({"alpha": ["GHSA-3"]}, {"GHSA-3": rec("GHSA-3", "alpha", ["1.0.1"], ["CVE-2026-7"])})
    (Path(cfg.root) / "requirements.lock").write_text(LOCK)
    told = []
    tell = lambda e, p: told.append((e, p["text"]))
    assert sys_cve.check(cfg, post, get, tell, now=1000.0)["told"]
    assert not sys_cve.check(cfg, post, get, tell, now=1200.0)["told"]                # the same set: not again
    assert len(told) == 1 and told[0][0] == "update.cve" and "alpha 1.0.0 → 1.0.1" in told[0][1]
    assert sys_cve.COMMAND in told[0][1]
    wait_post, wait_get = osv({"alpha": ["GHSA-3"]}, {"GHSA-3": rec("GHSA-3", "alpha", ["1.0.1"], ["CVE-2026-7"])},
                              published=())
    assert sys_cve.check(cfg, wait_post, wait_get, tell, now=1500.0)["told"]          # ready → waiting: told again
    assert sys_cve.load(cfg)["command"] == "" and "in attesa" in told[-1][1]
    assert sys_cve.check(cfg, post, get, tell, now=2000.0)["told"]                    # waiting → ready: told
    assert len(told) == 3
    st = sys_cve.load(cfg)
    assert st["found"][0]["fix"] == "1.0.1" and not sys_cve.due(st, 2000.0 + 3600) and sys_cve.due(st, 2000.0 + 86400)
    clean_post, clean_get = osv({}, {})
    assert sys_cve.check(cfg, clean_post, clean_get, tell, now=3000.0)["found"] == [] and sys_cve.load(cfg)["told"] == ""


def _script():
    p = Path(__file__).resolve().parents[1] / "script" / "sys_venv_cve.py"
    spec = importlib.util.spec_from_file_location("sys_venv_cve", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_bump_only_the_vulnerable_pins():
    S = _script()
    assert S.bump("alpha==1.0.0\nBeta_Pkg==2.3.0  # pdf\nother>=1\n", {"beta-pkg": "2.4.1"}) == \
        "alpha==1.0.0\nBeta_Pkg==2.4.1  # pdf\nother>=1\n"


def _root(tmp_path):
    r = tmp_path / "root"
    (r / "sys" / "core" / "script").mkdir(parents=True)
    (r / "requirements.txt").write_text("alpha==1.0.0\nbeta-pkg==2.3.0\n")
    (r / "requirements.lock").write_text(LOCK)
    return r


def test_red_suite_puts_everything_back(tmp_path, monkeypatch):
    S = _script()
    monkeypatch.setattr(S, "uv", lambda: "uv")
    r, calls = _root(tmp_path), []

    def run(cmd, cwd=None, timeout=0, env=None):
        calls.append(cmd)
        if "compile" in cmd:
            (r / "requirements.lock").write_text(LOCK.replace("beta-pkg==2.3.0", "beta-pkg==2.4.1"))
        return 1 if "pytest" in cmd else 0
    out = S.update(r, [{"name": "beta-pkg", "version": "2.3.0", "ids": ["CVE-2026-9"], "fix": "2.4.1", "ready": True}], run,
                   keep=tmp_path / "keep")
    assert not out["ok"] and "suite" in out["why"]
    assert (r / "requirements.lock").read_text() == LOCK and "beta-pkg==2.3.0" in (r / "requirements.txt").read_text()
    assert not any("sys_venv_sync.py" in " ".join(c) for c in calls)       # the real .venv never touched


def test_green_suite_installs_and_rollback_goes_back(tmp_path, monkeypatch):
    S = _script()
    monkeypatch.setattr(S, "uv", lambda: "uv")
    r, calls = _root(tmp_path), []

    def run(cmd, cwd=None, timeout=0, env=None):
        calls.append(" ".join(cmd))
        if "compile" in cmd:
            (r / "requirements.lock").write_text(LOCK.replace("beta-pkg==2.3.0", "beta-pkg==2.4.1"))
        return 0
    keep = tmp_path / "keep"
    out = S.update(r, [{"name": "beta-pkg", "version": "2.3.0", "ids": ["CVE-2026-9"], "fix": "2.4.1", "ready": True}], run, keep=keep)
    assert out == {"ok": True, "changed": {"beta-pkg": "2.3.0 → 2.4.1"}, "waiting": []}
    assert "beta-pkg==2.4.1" in (r / "requirements.txt").read_text()
    order = [next(i for i, c in enumerate(calls) if k in c) for k in ("compile", "pytest", "sys_venv_sync.py")]
    assert order == sorted(order)                                          # tried before installed
    back = S.rollback(r, run, keep=keep)
    assert back["ok"] and (r / "requirements.lock").read_text() == LOCK


def test_a_lock_short_of_the_fix_is_refused(tmp_path, monkeypatch):
    S = _script()
    monkeypatch.setattr(S, "uv", lambda: "uv")
    r = _root(tmp_path)
    out = S.update(r, [{"name": "beta-pkg", "version": "2.3.0", "ids": ["CVE-2026-9"], "fix": "2.4.1", "ready": True}],
                   lambda cmd, cwd=None, timeout=0, env=None: 0, keep=tmp_path / "keep")
    assert not out["ok"] and "did not reach" in out["why"] and (r / "requirements.lock").read_text() == LOCK


def test_a_waiting_package_is_not_touched_and_nothing_fails(tmp_path, monkeypatch):
    S = _script()
    monkeypatch.setattr(S, "uv", lambda: "uv")
    r, calls = _root(tmp_path), []
    out = S.update(r, [{"name": "pillow", "version": "13.0.0", "ids": ["CVE-2026-137940"], "fix": None, "ready": False}],
                   lambda cmd, cwd=None, timeout=0, env=None: calls.append(cmd) or 0, keep=tmp_path / "keep")
    assert out == {"ok": True, "changed": {}, "waiting": ["pillow"]} and calls == []
