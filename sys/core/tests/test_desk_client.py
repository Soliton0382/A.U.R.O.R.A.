# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N169 (owner, 27 Nov): Aurora's window for a computer without Aurora — one package from the WebUI (📱 App →
🖥️), its installer for the user (nothing as root), the window's modules only (never the learning part)."""
import io
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_holds_the_window_its_form_and_its_installer():
    sys.path.insert(0, str(ROOT))
    from desk.client import package
    names = tarfile.open(fileobj=io.BytesIO(package.build())).getnames()
    assert "aurora-desk-client/install.sh" in names and "aurora-desk-client/requirements.txt" in names
    assert {"aurora-desk-client/check.sh", "aurora-desk-client/prereq.sh", "aurora-desk-client/README.md"} <= set(names)
    assert "aurora-desk-client/desk/app/web.py" in names and "aurora-desk-client/desk/app/connect_form.py" in names
    # the window only: never the learning part nor Aurora Desktop's own tray (the window's tray is web_tray, C1187)
    assert not any("recorder" in n or "learned" in n or n.endswith("/desk/app/tray.py") for n in names)
    assert "aurora-desk-client/desk/app/web_tray.py" in names
    api = (ROOT / "aurora" / "api" / "phone_app.py").read_text(encoding="utf-8")
    assert '@router.get("/v1/aurora/app/desk", dependencies=[Depends(auth)])' in api and "package.build()" in api


def test_the_installer_is_the_user_s_and_pins_what_was_tried():
    sh = (ROOT / "desk" / "client" / "install.sh").read_text(encoding="utf-8")
    assert subprocess.run(["sh", "-n", str(ROOT / "desk" / "client" / "install.sh")]).returncode == 0
    assert "$HOME/.local" in sh and "--remove" in sh
    # owner, 30 Dec: the installer checks the system and installs what is needed — sudo only for prereq.sh (apt, its
    # fixed list); pip never as root, and install.sh refuses to run as root
    assert [l for l in sh.splitlines() if "sudo " in l and not l.lstrip().startswith(("#", "echo", "[ "))] == [
        '  sudo sh "$HERE/prereq.sh" || { echo "❌ L\'installazione dei pacchetti di sistema non è andata: il motivo è scritto qui sopra." >&2; exit 1; }']
    pre = (ROOT / "desk" / "client" / "prereq.sh").read_text(encoding="utf-8")
    assert "apt-get install" in pre and "pip" not in pre.replace("never runs pip", "")
    assert subprocess.run(["sh", "-n", str(ROOT / "desk" / "client" / "check.sh")]).returncode == 0
    req = (ROOT / "desk" / "client" / "requirements.txt").read_text(encoding="utf-8")
    assert "PyQt6==6.10.2" in req and "PyQt6-WebEngine==6.10.0" in req


def _fake_apt(tmp_path, offered):
    # a system where nothing is installed yet and apt offers only the names in «offered»
    (tmp_path / "dpkg-query").write_text("#!/bin/sh\nexit 0\n")
    names = " ".join(offered)
    (tmp_path / "apt-cache").write_text(
        "#!/bin/sh\ncase \" " + names + " \" in *\" $2 \"*) echo \"  Candidate: 1.0\";; *) echo \"  Candidate: (none)\";; esac\n")
    for f in ("dpkg-query", "apt-cache"):
        (tmp_path / f).chmod(0o755)


def test_the_check_picks_this_system_s_own_package_names(tmp_path):
    # C1185 (owner, 30 Dec, Linux Mint: «python3-venv non lo trovava ma 3.12-venv si»): each need takes the first name
    # this system's apt offers, the venv package by the system Python's own version
    pyv = subprocess.run(["python3", "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                         capture_output=True, text=True).stdout.strip()
    _fake_apt(tmp_path, [f"python{pyv}-venv", "python3-pip", "libasound2", "libnss3"])
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path)}
    check = str(ROOT / "desk" / "client" / "check.sh")
    out = subprocess.run(["sh", check, "--missing"], env=env, capture_output=True, text=True).stdout.split()
    assert f"python{pyv}-venv" in out and "libasound2" in out and "python3-venv" not in out
    unres = subprocess.run(["sh", check, "--unresolved"], env=env, capture_output=True, text=True).stdout.split()
    assert "libgbm1" in unres and not any("atspi" in u for u in unres)          # AT-SPI is optional: a warning only
    facts = subprocess.run(["sh", check, "--facts"], env=env, capture_output=True, text=True).stdout
    assert f"VENV_PACKAGE=python{pyv}-venv" in facts


def test_prereq_never_exits_in_silence():
    # C1185: under «set -e» the first check's exit code 2 ended prereq.sh right after the password, saying nothing
    pre = (ROOT / "desk" / "client" / "prereq.sh").read_text(encoding="utf-8")
    assert "set -e" not in pre and "|| rc=$?" in pre and "apt-get update ||" in pre
    sh = (ROOT / "desk" / "client" / "install.sh").read_text(encoding="utf-8")
    assert 'sudo sh "$HERE/prereq.sh" ||' in sh and "QtWebEngineWidgets" in sh and "system.env" in sh


def test_a_half_made_environment_is_rebuilt_not_reused():
    # C1186 (owner, 31 Dec, Mint: «no module named pip» in the venv under .local): an environment left by an earlier
    # attempt, with a python but no pip, was reused as it was
    sh = (ROOT / "desk" / "client" / "install.sh").read_text(encoding="utf-8")
    assert "-m pip --version" in sh and "ensurepip --upgrade" in sh and "lo ricreo" in sh


def test_the_computer_package_has_its_tray_and_only_it():
    # C1187 (owner, 31 Dec: «ora è collegato ma non vedo niente nella systemtray»): the package's launcher turns the
    # tray on and starts it at login; on Aurora's own machine (no DESK_WEB_TRAY) web.py shows no second icon
    sh = (ROOT / "desk" / "client" / "install.sh").read_text(encoding="utf-8")
    assert "export DESK_WEB_TRAY=1" in sh and "autostart/aurora-desk-client.desktop" in sh and "--background" in sh
    assert '"$AUTOSTART"' in sh.split("--remove", 2)[2].split("exit 0", 1)[0]          # --remove takes it away too
    pkg = (ROOT / "desk" / "client" / "package.py").read_text(encoding="utf-8")
    assert "desk/app/web_tray.py" in pkg
    tray = (ROOT / "desk" / "app" / "web_tray.py").read_text(encoding="utf-8")
    assert 'os.environ.get("DESK_WEB_TRAY") == "1"' in tray and "isSystemTrayAvailable" in tray


def test_a_second_start_always_shows_the_window_and_errors_are_logged():
    # C1188 (owner, 31 Dec, Mint: after the tray, «non si apre manco la finestra»): the window started hidden at login
    # waited for readyRead to show itself; a failing tray never hides it; the launcher writes stderr to aurora.log
    web = (ROOT / "desk" / "app" / "web.py").read_text(encoding="utf-8")
    assert "c.readyRead.connect(c.readAll)\n            w.showNormal()" in web and "window only" in web
    sh = (ROOT / "desk" / "client" / "install.sh").read_text(encoding="utf-8")
    assert "aurora-desk/aurora.log" in sh and '2>> "\\$LOG"' in sh
    # C1189 (owner's aurora.log: «cannot import name 'web_tray'»: the running API served the package list it had
    # imported before package.py changed): a package without the tray module still opens the window
    assert "except ImportError as e:" in web and "web_tray = None" in web
