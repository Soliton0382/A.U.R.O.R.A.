# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 C: `aurora-root install slicer` in a folder of its own, with a stand-in flatpak and network: flatpak from apt
when missing, Flathub system-wide, the bundle installed system-wide only after its SHA-256 matched the release page,
its version read back, Aurora's presets built from sources checked against the tag's tree into root's folder, the
record; uninstall: the system's app only, the runtime only when this step brought it and nothing else uses it."""
import ast
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import sys_root_slicer as S  # noqa: E402

from aurora import prt_release, prt_slice  # noqa: E402
from slicer_fakes import Flatpak, Net, site  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "script"


def _install(tmp_path, run, net, version="2.5.3", which=lambda n: "/usr/bin/flatpak", **kw):
    return S.install(prefix=tmp_path / "root", version=version, repo=tmp_path / "repo", run=run, fetch=net,
                     which=which, **kw)


def test_installs_system_wide_after_the_sha256_and_writes_the_presets_and_the_record(tmp_path):
    run, net = Flatpak(have_flatpak=False), Net(site("2.5.3"))
    out = _install(tmp_path, run, net, which=lambda n: None)
    cmds = [c for c in run.calls if c[0] in ("apt-get", "flatpak")]
    assert ["apt-get", "install", "-y", "flatpak"] in cmds
    assert ["flatpak", "remote-add", "--system", "--if-not-exists", "flathub", S.FLATHUB] in cmds
    inst = next(c for c in cmds if c[:2] == ["flatpak", "install"])
    assert inst[:3] == ["flatpak", "install", "--system"] and "--bundle" in inst
    assert not any("--user" in c for c in cmds)                                  # never a user's installation
    rec = json.loads((tmp_path / "root" / S.RECORD).read_text())
    assert rec["active"] == "2.5.3" and rec["added_runtime"] == "org.gnome.Platform/x86_64/50" and rec["added_flathub"]
    row = rec["versions"]["2.5.3"]
    assert row["sha256"] == prt_release.parse(site("2.5.3")[f"{prt_release.API}/releases/tags/v2.5.3"],
                                              machine=prt_release.arch())["asset"]["sha256"]
    presets = tmp_path / "root" / S.STATE / "profiles" / "v2.5.3" / "cc2"
    assert row["profiles"] == "/" + str(presets.relative_to(tmp_path / "root"))
    idx = json.loads((presets / "index.json").read_text())
    assert idx["nozzles"]["0.4"]["process"] == ["0.20mm Standard @Elegoo CC2 0.4 nozzle"]
    assert oct((presets / "0.4").stat().st_mode & 0o777) == "0o755"
    assert oct((presets / "index.json").stat().st_mode & 0o777) == "0o644"
    assert oct((tmp_path / "root" / S.RECORD).stat().st_mode & 0o777) == "0o644"
    assert any("sha256 = the release page's" in s for s in out["steps"])


def test_a_bundle_that_is_not_the_page_s_is_never_installed(tmp_path):
    pages = site("2.5.3")
    pages[next(k for k in pages if k.endswith(".flatpak"))] = b"tampered"
    run = Flatpak()
    with pytest.raises(prt_release.ReleaseError, match="sha256"):
        _install(tmp_path, run, Net(pages))
    assert not any(c[:2] == ["flatpak", "install"] for c in run.calls)
    assert not (tmp_path / "root" / S.RECORD).exists()


def test_a_version_that_flatpak_does_not_confirm_stops_before_the_record(tmp_path):
    run = Flatpak(version_after="2.5.2")
    with pytest.raises(prt_release.ReleaseError, match="version 2.5.2"):
        _install(tmp_path, run, Net(site("2.5.3")))
    assert not (tmp_path / "root" / S.RECORD).exists()


def test_the_same_version_again_is_not_downloaded_and_a_new_one_replaces_the_old_presets(tmp_path):
    run = Flatpak()
    _install(tmp_path, run, Net(site("2.5.3")))
    net = Net(site("2.5.3"))
    _install(tmp_path, run, net)
    assert not any(u.endswith(".flatpak") for u in net.asked)                    # the bundle not fetched again
    assert not any("raw.githubusercontent" in u for u in net.asked)              # nor the presets' sources
    _install(tmp_path, run, Net(site("2.6.0")), version="2.6.0")
    rec = json.loads((tmp_path / "root" / S.RECORD).read_text())
    assert rec["active"] == "2.6.0" and set(rec["versions"]) == {"2.5.3", "2.6.0"}
    assert "profiles" not in rec["versions"]["2.5.3"]
    assert not (tmp_path / "root" / S.STATE / "profiles" / "v2.5.3").exists()
    assert rec["added_runtime"] == "org.gnome.Platform/x86_64/50"                 # remembered from the first install


def test_the_services_sources_are_reused_only_where_they_match(tmp_path):
    from slicer_fakes import vendor_files
    files = vendor_files()
    local = tmp_path / "repo" / S.SERVICE_SOURCES / "v2.5.3"
    for rel, b in files.items():
        (local / rel).parent.mkdir(parents=True, exist_ok=True)
        (local / rel).write_bytes(b)
    (local / next(iter(files))).write_text('{"name": "planted"}')
    out = _install(tmp_path, Flatpak(), Net(site("2.5.3")))
    assert f"{len(files)} files checked, {len(files) - 1} reused" in out["steps"][-2]


def test_dry_run_changes_nothing(tmp_path):
    run = Flatpak()
    out = _install(tmp_path, run, Net(site("2.5.3")), dry=True)
    assert out["dry"] and run.calls == [] and not (tmp_path / "root").exists()
    assert any("--system" in s and "--bundle" in s for s in out["steps"])


def test_uninstall_touches_the_system_s_installation_only_and_the_runtime_only_when_ours(tmp_path):
    run = Flatpak()
    _install(tmp_path, run, Net(site("2.5.3")))
    run.apps["user"] = "2.5.3"                                                     # the owner's own copy
    gone = S.uninstall(prefix=tmp_path / "root", run=run)
    assert run.apps == {"user": "2.5.3"} and not any("--user" in c for c in run.calls)
    assert "runtime org.gnome.Platform/x86_64/50" in gone and not (tmp_path / "root" / S.STATE).exists()
    assert "remote orcaslicer-origin" in gone and "remote flathub" in gone


def test_uninstall_keeps_a_runtime_that_was_there_or_that_another_app_uses(tmp_path):
    for run in (Flatpak(runtime_there=True), Flatpak(other_app_on_runtime=True)):
        root = tmp_path / str(id(run))
        S.install(prefix=root, version="2.5.3", repo=tmp_path, run=run, fetch=Net(site("2.5.3")), which=lambda n: "x")
        gone = S.uninstall(prefix=root, run=run)
        assert not any(g.startswith("runtime ") for g in gone)
        assert any("kept" in g for g in gone)
        assert "org.gnome.Platform" in run.runtimes["system"]


def test_root_carries_and_protects_the_step_and_the_services_command_matches():
    src = (SCRIPT / "sys_root.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
             for t in n.targets if getattr(t, "id", "") in ("LIB_SCRIPTS", "ADDONS")}
    assert "sys_root_slicer.py" in names["LIB_SCRIPTS"] and names["ADDONS"]["slicer"] == "sys_root_slicer"
    from aurora import sys_ethics
    for f in ("sys/core/script/sys_root_slicer.py", "sys/core/aurora/prt_release.py", "sys/core/aurora/prt_profiles.py"):
        assert f in sys_ethics.PROTECTED
    assert prt_slice.SYSTEM_CMD.startswith(S.SYSTEM_HINT.rstrip(" …"))
    assert "--system" in prt_slice.SYSTEM_CMD and "--unshare=network" in prt_slice.SYSTEM_CMD
    assert "{profiles}" not in prt_slice.SYSTEM_CMD                                # root's folder never exposed
    assert sum(1 for _ in src.splitlines()) <= 709                                 # sys_root does not grow
    # the step imports only the standard library and Aurora's own modules: root runs it with the system's Python
    mods = {a.name.split(".")[0] for n in ast.walk(ast.parse((SCRIPT / "sys_root_slicer.py").read_text()))
            if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module.split(".")[0] for n in ast.walk(ast.parse((SCRIPT / "sys_root_slicer.py").read_text()))
             if isinstance(n, ast.ImportFrom) and n.module}
    assert mods <= {"__future__", "json", "os", "shutil", "subprocess", "sys", "tempfile", "time", "pathlib", "aurora"}


def test_install_sh_asks_once_and_uninstall_sh_asks_before_removing():
    top = SCRIPT.parents[2]
    inst = (top / "install.sh").read_text(encoding="utf-8")
    assert "--with-print3d" in inst and "aurora-root install slicer" in inst and "umask 022" in inst
    assert "PRINT3D" in inst
    un = (top / "uninstall.sh").read_text(encoding="utf-8")
    block = un[un.index("aurora-slicer/installed.json"):un.index("aurora-root uninstall slicer")]
    assert "read -r -p" in block
    assert un.index("aurora-root uninstall slicer") < un.index('rm -rf /usr/local/lib/aurora')   # before root's copy goes
