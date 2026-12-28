# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The machine's antivirus on received files (sys_avscan; owner, 28 Dec): the file copied into Aurora's inbox under a
random name, root's helper asked over its socket (here a stand-in that answers like aurora-avscan), the copy removed;
a threat refused everywhere (chat/knowledge file check, 3D models), «required» refuses what was not found clean, «auto»
lets it in; root's helper itself refuses anything but a name of the inbox. Invented files only."""
import socket
import subprocess
import threading
from pathlib import Path

import pytest

from aurora import prt_library, sec_filecheck, sys_avscan

HELPER = Path(__file__).resolve().parents[2] / "deploy" / "avscan" / "aurora-avscan"


class Helper:
    """root's helper's stand-in: reads the name, looks at the file in the inbox, answers like aurora-avscan."""

    def __init__(self, path: Path, inbox: Path):
        self.path, self.inbox, self.seen, self.logs, self.asked = str(path), inbox, [], {}, []
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(self.path)
        self.srv.listen(4)
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            name = c.makefile().readline().strip()
            if name == "engine":
                c.sendall(b"engine clamav ClamAV 1.4.2\n#rc 0\n")
                c.close()
                continue
            if name in ("health", "exclusions", "scans"):          # the antivirus' own state, as a driver tells it
                c.sendall({"health": b"health suspicious 2026-12-01T09:00:00.000\n",
                           "exclusions": b"exclusion SAV-2_policy.xml /mnt/backup/\nexclusion SAV-2_policy.xml *.iso\n"
                                         b"exclusion on_access.json /mnt/backup/\n",
                           "scans": b"scan 1796000000 Scan Now | End of Scan: 0 threats\n"
                                    b"scan 1796000001 scheduled_scan_controller | Configured number of Exclusions: 8\n"}[name]
                          + b"#rc 0\n")
                c.close()
                continue
            if name.startswith("events "):                     # the antivirus' news: «at inode size», new lines
                _, key, ino, off = name.split()
                self.asked.append((key, int(ino), int(off)))
                lines = self.logs.get(key, [])
                body = "".join(f"{ln}\n" for ln in lines) if off != "-1" else ""
                c.sendall(f"at 7 {sum(len(x) + 1 for x in lines)}\n{body}#rc 0\n".encode())
                c.close()
                continue
            data = (self.inbox / name).read_bytes()
            self.seen.append((name, data))
            if b"EICAR" in data:
                c.sendall(b"threat Detected EICAR-AV-Test\n#rc 24\n")
                if b"QUARANTINE" in data:                       # the antivirus takes the copy just after answering
                    threading.Timer(0.3, (self.inbox / name).unlink).start()
            elif b"LOCKED" in data:
                c.sendall(b"encrypted\n#rc 16\n")
            else:
                c.sendall(b"clean\n#rc 0\n")
            c.close()


@pytest.fixture
def helper(cfg, tmp_path, monkeypatch):
    box = sys_avscan.inbox(cfg)
    box.mkdir(parents=True)
    h = Helper(tmp_path / "avscand.sock", box)
    monkeypatch.setattr(sys_avscan, "SOCKET", h.path)
    monkeypatch.setattr(sys_avscan, "QUARANTINE_WAIT", 1.0)
    monkeypatch.setattr(sys_avscan.scan, "__kwdefaults__", {"data": None, "path": None, "sock": h.path, "label": ""})
    monkeypatch.setattr(sys_avscan.guard, "__kwdefaults__", {"data": None, "path": None, "sock": h.path})
    return h


def test_clean_threat_and_the_copy_removed(cfg, helper):
    assert sys_avscan.guard(cfg, label="nota.txt", data=b"just words")["verdict"] == "clean"
    name, data = helper.seen[0]
    assert len(name) == 32 and int(name, 16) >= 0 and data == b"just words"
    assert list(sys_avscan.inbox(cfg).iterdir()) == []                       # nothing left in the inbox
    with pytest.raises(sys_avscan.Threat, match="EICAR-AV-Test"):
        sys_avscan.guard(cfg, label="x.pdf", data=b"...EICAR...")
    assert list(sys_avscan.inbox(cfg).iterdir()) == []


def test_auto_lets_an_unchecked_file_in_required_does_not(cfg, helper, tmp_path):
    assert sys_avscan.guard(cfg, label="a.zip", data=b"LOCKED")["verdict"] == "encrypted"   # auto: logged, kept
    cfg.values["AURORA_AVSCAN"] = "required"
    with pytest.raises(sys_avscan.Unscanned, match="encrypted"):
        sys_avscan.guard(cfg, label="a.zip", data=b"LOCKED")
    assert sys_avscan.guard(cfg, label="b.txt", data=b"ok")["verdict"] == "clean"
    cfg.values["AURORA_AVSCAN"] = "off"
    assert sys_avscan.guard(cfg, label="c", data=b"EICAR")["verdict"] == "off" and len(helper.seen) == 3


def test_without_the_helper(cfg):
    got = sys_avscan.guard(cfg, label="x", data=b"x", sock="/nonexistent/avscand.sock")
    assert got["verdict"] == "absent"
    cfg.values["AURORA_AVSCAN"] = "required"
    with pytest.raises(sys_avscan.Unscanned):
        sys_avscan.guard(cfg, label="x", data=b"x", sock="/nonexistent/avscand.sock")


def test_a_threat_is_refused_in_the_chat_check_and_in_the_3d_models(cfg, helper, monkeypatch):
    monkeypatch.setattr(sec_filecheck, "check", lambda data, name, c: {"blocked": False, "sha256": "0"})
    with pytest.raises(ValueError, match="antivirus"):
        sec_filecheck.gate(cfg, "fattura.pdf", b"%PDF EICAR")
    sec_filecheck.gate(cfg, "nota.pdf", b"%PDF fine")
    inc = prt_library.Incoming(cfg, None, "gancio.stl", {"kind": "cc0"})
    inc.write(b"solid EICAR\nendsolid\n")
    with pytest.raises(prt_library.Invalid, match="antivirus"):
        inc.commit()
    assert prt_library.items(cfg, None) == [] and not inc.tmp.exists()


def test_health_documents_project_tables_and_pictures_meet_the_antivirus_too(cfg, helper, monkeypatch):
    """C1172 (owner, 29 Dec: «aurora deve potersi difendere»): every file received and kept, not only the chat's."""
    from aurora import hlt_store, prj_cover, prj_provenance
    monkeypatch.setattr(sec_filecheck, "check", lambda data, name, c: {"blocked": False, "sha256": "0"})
    with pytest.raises(ValueError, match="antivirus"):
        hlt_store.add_document(cfg, "exams", "referto.pdf", b"%PDF EICAR")
    with pytest.raises(ValueError, match="antivirus"):
        prj_provenance.record_owner_bytes(cfg, "prova", "dati/misure.csv", b"a,b\nEICAR,1\n", "upload")
    monkeypatch.setattr(prj_cover, "_root", lambda c, p: None)
    with pytest.raises(ValueError, match="antivirus"):
        prj_cover.put(cfg, "prova", b"\x89PNG\r\n\x1a\nEICAR")


@pytest.mark.parametrize("line", ["../../etc/shadow", "/etc/shadow", "0" * 31, "0" * 32 + " x", ""])
def test_root_s_helper_takes_only_a_name_of_the_inbox(line):
    r = subprocess.run(["bash", str(HELPER), "--serve"], input=line + "\n", capture_output=True, text=True, timeout=20)
    assert r.stdout.startswith("error") and r.stdout.rstrip().endswith("#rc 2")


def test_the_antivirus_news_from_where_aurora_left_off(cfg, helper, monkeypatch):
    """N200 option A (owner, 28 Dec): its logs' detections and quarantines told; the first look starts at the end."""
    from aurora import sys_log
    traced = []
    monkeypatch.setattr(sys_log, "trace", lambda comp, ev, p=None, **k: traced.append((ev, p)))
    helper.logs = {"quarantine": ["old quarantine before Aurora looked"]}
    assert sys_avscan.events(cfg, sock=helper.path) == []                     # first look: the cursor only
    assert {k for k, _, off in helper.asked} == set(sys_avscan.LOGS) and all(o == -1 for *_, o in helper.asked)
    helper.logs = {"main": ["Detected EICAR-AV-Test in /home/x/eicar.com"]}
    new = sys_avscan.events(cfg, sock=helper.path)
    assert [(n["log"], n["line"]) for n in new] == [("main", "Detected EICAR-AV-Test in /home/x/eicar.com")]
    assert [x for x in traced if x[0] == "security.antivirus"] == [("security.antivirus", {"log": "main", "what": "Detected EICAR-AV-Test in /home/x/eicar.com"})]
    assert [n["log"] for n in sys_avscan.news(cfg)] == ["main"]
    assert ("main", 7, 0) in helper.asked                                       # asked from the cursor it was given
    assert sys_avscan.events(cfg, sock="/nonexistent/x.sock") == []


def test_the_helper_says_which_antivirus_it_found(helper):
    """«av agnostica» (owner, 28 Dec): a driver per product in root's helper; Aurora asks which one."""
    assert sys_avscan.engine(helper.path) == {"driver": "clamav", "name": "ClamAV 1.4.2"}
    assert sys_avscan.engine("/nonexistent/x.sock") == {}


def test_root_s_helper_knows_its_drivers_and_refuses_unknown_logs():
    text = HELPER.read_text()
    assert "ENGINE=sophos" in text and "ENGINE=clamav" in text and "/etc/aurora/avscan-engine" in text
    r = subprocess.run(["bash", str(HELPER), "--serve"], input="events av 1 0\n", capture_output=True, text=True,
                       timeout=20)
    assert r.stdout.startswith("error")                                        # only main, quarantine, onaccess


def test_a_threat_s_copy_is_left_to_the_antivirus_a_while(cfg, helper):
    """Live 28 Dec (EICAR): removed at once, the antivirus' quarantine failed and it called the machine «suspicious»."""
    import time
    t = time.time()
    with pytest.raises(sys_avscan.Threat):
        sys_avscan.guard(cfg, label="q.bin", data=b"EICAR QUARANTINE")
    assert 0.25 <= time.time() - t < 1.0                                       # waited for it, not for the whole wait
    assert list(sys_avscan.inbox(cfg).iterdir()) == []


def test_the_antivirus_page_account(cfg, helper, monkeypatch):
    """Owner, 28 Dec: «esclusioni presenti, rilevamenti fatti e risolti o attivi, scansioni fatte da Aurora, AV
    rilevato»; a refusal is an incident (Incidents and defence), closed like any other."""
    from aurora import sys_avscan_report
    from aurora.sec_incidents import Incidents
    sys_avscan.guard(cfg, label="notes.txt", data=b"harmless")
    with pytest.raises(sys_avscan.Threat):
        sys_avscan.guard(cfg, label="bad.bin", data=b"EICAR")
    r = sys_avscan_report.report(cfg)
    assert r["engine"]["driver"] == "clamav" and r["health"] == {"state": "suspicious", "since": "2026-12-01T09:00:00.000"}
    assert r["exclusions"] == [{"what": "/mnt/backup/", "where": "SAV-2_policy.xml, on_access.json"},
                               {"what": "*.iso", "where": "SAV-2_policy.xml"}]
    assert r["engine_scans"] == [{"at": 1796000000, "name": "Scan Now", "last": "End of Scan: 0 threats"}]
    assert [(s["file"], s["verdict"]) for s in r["scans"]] == [("bad.bin", "threat"), ("notes.txt", "clean")]
    assert r["counts"] | {} == {**r["counts"], "scans": 2, "clean": 1, "threats": 1, "open": 1, "closed": 0, "exclusions": 2}
    det = r["detections"][0]
    assert det["kind"] == "antivirus" and det["severity"] == "high" and det["source"] == sys_avscan_report.SOURCE_AURORA
    Incidents(cfg).update(det["id"], status="closed")
    assert sys_avscan_report.report(cfg)["counts"]["closed"] == 1


def test_only_detections_become_incidents(cfg, helper, monkeypatch):
    """A state line («Threat health changed») is news for the log tab, not an alarm."""
    from aurora import sys_avscan_report, sys_log
    from aurora.sec_incidents import Incidents
    monkeypatch.setattr(sys_log, "trace", lambda *a, **k: None)
    sys_avscan.events(cfg, sock=helper.path)
    helper.logs = {"main": ["av <> Threat health changed to suspicious", "av <> 1 EICAR-AV-Test infection discovered."]}
    new = sys_avscan.events(cfg, sock=helper.path)
    assert [n["detection"] for n in new] == [False, True]
    found = [i for i in Incidents(cfg).list() if i["kind"] == "antivirus"]
    assert len(found) == 1 and found[0]["source"] == sys_avscan_report.SOURCE_LOG + "main"
    assert sys_avscan_report.is_detection("safestore <> Cannot quarantine /x as it does not exist")
    assert sys_avscan_report.is_detection("/tmp/x: Eicar-Signature FOUND")


def test_the_vendor_icon_only_from_its_home_and_only_a_bitmap(cfg, monkeypatch):
    """Owner, 28 Dec: the vendor's favicon, renewed by itself; an SVG (it could carry a script) is never kept."""
    from aurora import sys_avscan_icon as I
    page = ('<link rel="mask-icon" href="/m.svg"><link rel="icon" href="/i.svg"><link rel="shortcut icon" '
            'href="../assets/favicon.ico?v=2"><link rel="icon" href="http://plain.example/x.png">')
    assert I.candidates(page, "https://www.clamav.net/a/") == ["https://www.clamav.net/assets/favicon.ico?v=2",
                                                               "https://www.clamav.net/favicon.ico"]
    assert I.kind(b"\x00\x00\x01\x00rest") == "image/x-icon" and I.kind(b"<svg onload=x>") is None
    fetched = []

    class R:
        def __init__(self, body): self.status_code, self.content = 200, body

    def request(method, url, **k):                       # C1165: through net_public, every hop https
        assert k["https_only"] and k["max_bytes"] in (I.PAGE_MOST, I.MOST)
        fetched.append(url)
        return R(page.encode() if url.endswith("/") else (b"<svg/>" if "assets" in url else b"\x89PNG\r\n\x1a\nimg"))

    from aurora import net_public
    monkeypatch.setattr(net_public, "request", request)
    m = I.refresh(cfg, "clamav")
    assert m["sha"] and m["src"] == "https://www.clamav.net/favicon.ico"           # the SVG in disguise skipped
    assert I.icon(cfg, "clamav")[1] == "image/png"
    assert I.refresh(cfg, "clamav") == m and len(fetched) == 3                    # not again before a week
    assert I.refresh(cfg, "unknown") == {}                                         # no home page, no request


def test_a_file_name_in_a_log_line_is_not_a_detection():
    # C1165: words inside quoted names and paths do not make an incident; the antivirus' own words still do
    from aurora.sys_avscan_report import is_detection
    assert not is_detection("INFO onaccess <> opened '/home/u/detected quarantined.txt'")
    assert not is_detection("INFO MountMonitor <> /mnt/detected/x mounted")
    assert is_detection("INFO safestore <> Quarantined /home/u/x successfully")
    assert is_detection("/srv/a/file: Eicar-Signature FOUND")


def test_the_quarantines_own_rescan_is_not_a_new_detection():
    """C1171: every few hours the quarantine looks again at what it holds; those lines opened an incident each time."""
    from aurora.sys_avscan_report import is_detection
    assert not is_detection("INFO [1] safestore <> SafeStore Database Rescan request received. Number of quarantined "
                            "files to Rescan: 3")
    assert not is_detection("INFO [1] safestore <> Requesting metadata rescan of quarantined file (original path "
                            "'/run/x/abc', object ID 'e1')")
    assert is_detection("INFO [1] safestore <> Quarantined /run/x/abc successfully")
    assert is_detection('WARN [2] OnAccessImpl <> ScanRequestHandler-6 detected "/run/x/abc is infected with EICAR-AV-Test (Open)')


def test_an_old_incident_made_only_of_rescans_is_not_listed():
    """C1180: the incidents opened by the rescans before C1171 stayed at the top of the detections, closed."""
    from aurora.sys_avscan_report import SOURCE_AURORA, upkeep_only
    rescan = "INFO [1] safestore <> SafeStore Database Rescan request received. Number of quarantined files to Rescan: 3"
    meta = "INFO [1] safestore <> Requesting metadata rescan of quarantined file (original path '/run/x/abc')"
    real = "INFO [1] safestore <> Quarantined /run/x/abc successfully"
    assert upkeep_only({"source": "antivirus · quarantine", "detail": {"what": rescan}, "samples": [rescan, meta]})
    assert not upkeep_only({"source": "antivirus · quarantine", "detail": {"what": rescan}, "samples": [rescan, real]})
    assert not upkeep_only({"source": "antivirus · quarantine", "detail": {"what": real}, "samples": []})
    assert not upkeep_only({"source": SOURCE_AURORA, "detail": {"what": "rescan.txt refused"}, "samples": []})
    assert not upkeep_only({"source": "antivirus · quarantine", "detail": {}, "samples": []})


def test_root_copies_the_inbox_file_through_one_descriptor(tmp_path):
    # C1165: the helper's copy refuses a link, a second name, another owner's file and a pipe; copies a plain file
    import os
    text = HELPER.read_text(encoding="utf-8")
    code = text.split("COPY_PY='", 1)[1].split("\n'\n", 1)[0]
    (tmp_path / "ok").write_bytes(b"x")
    (tmp_path / "lnk").symlink_to("/etc/hostname")
    os.mkfifo(tmp_path / "ff")
    me = str(os.getuid())

    def copy(name, uid=me):
        out = tmp_path / f"{name}.out"
        return subprocess.run(["python3", "-I", "-c", code, str(tmp_path / name), str(out), uid],
                              capture_output=True, timeout=10).returncode, out
    rc, out = copy("ok")
    assert rc == 0 and out.read_bytes() == b"x"
    assert copy("lnk")[0] != 0 and copy("ff")[0] != 0 and copy("ok", "0")[0] != 0
    os.link(tmp_path / "ok", tmp_path / "second")
    assert copy("second")[0] != 0
