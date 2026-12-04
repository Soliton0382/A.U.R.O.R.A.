# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C966: self-repair could not run its sandbox's tests since 9 Nov — the self plugin started the projects' cage (bwrap)
inside its own bwrap cage, and a kernel restricting unprivileged user namespaces (Ubuntu's AppArmor «unpriv_bwrap»)
refuses the nested one. The agent's run_tests on a sandbox is now answered by Aurora's own process, with the same cage
started at the first level: these tests hold the route and what the cage still takes away."""
import shutil
import socket
import sys
import subprocess
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

import conftest
from aurora import sys_tests
from aurora.agt_loop import Agent
from test_agents import FakeHost, FakeLLM, call, fake_pipeline

ROOT = Path(__file__).resolve().parents[3]


class SelfHost(FakeHost):
    def plugins(self):
        tools = [{"name": "run_tests", "description": "tests", "input_schema": {}, "effect": "write_local"}]
        return [SimpleNamespace(name="self", available=True, tools=tools)]

    def get(self, plugin):
        return SimpleNamespace(manifest={})


def _cage_ok() -> bool:
    return bool(shutil.which("bwrap")) and not conftest.in_a_user_namespace()


def test_a_sandbox_s_tests_are_run_by_the_host_never_by_the_plugin(cfg, monkeypatch):
    (cfg.path("AURORA_SANDBOX_DIR") / "box-one").mkdir(parents=True)
    runs = []
    monkeypatch.setattr(sys_tests, "run_suite", lambda base, select="", caged=False, **k: runs.append(
        (Path(base).name, select, caged)) or {"ok": True, "passed": 3, "failed": 0, "summary": "3 passed",
                                              "seconds": 0.1, "output": ""})
    llm = FakeLLM([call("self__run_tests", sandbox_id="box-one", select="defence"),
                   call("self__run_tests"),                                  # the live code: the plugin's, as before
                   call("self__run_tests", sandbox_id="../.."),
                   call("finish", summary="ok")])
    agent = Agent(fake_pipeline(llm), cfg)
    agent.host = SelfHost()
    agent.run("prova i test", lambda e, p: None, "r1")
    assert runs == [("box-one", "defence", True)]                            # caged, in this process
    assert agent.host.calls == [("self", "run_tests", {})]                   # only the live code's run reached it
    seen = " ".join(str(m) for m in llm.seen)
    assert "PASSED on sandbox box-one" in seen and "no sandbox '../..'" in seen


def test_a_nested_cage_is_refused_where_the_kernel_restricts_it():
    """The cause, kept as a fact of the machine: from a plugin-like cage the projects' cage does not start here."""
    if not _cage_ok():
        pytest.skip("no bubblewrap, or this run is itself caged")
    inner = [shutil.which("bwrap"), "--unshare-all", "--ro-bind", "/", "/", "--dev", "/dev", "--", "/bin/true"]
    outer = [shutil.which("bwrap"), "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc",
             "--unshare-uts", "--unshare-cgroup-try", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
             "--tmpfs", "/tmp", "--", *inner]                                # plg_sandbox.wrap's own first flags
    r = subprocess.run(outer, capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        pytest.skip("this kernel allows a nested cage: the route through the host is not needed here, still taken")
    assert "namespace" in r.stderr, r.stderr[-300:]


PROBE = '''
import os, socket, stat
from pathlib import Path

BOX, ROOT, PORT = {box!r}, {root!r}, {port}


def test_no_network():
    for addr in (("127.0.0.1", PORT), ("1.1.1.1", 53)):
        s = socket.socket()
        s.settimeout(2)
        try:
            s.connect(addr)
            raise AssertionError(f"reached {{addr}}")
        except OSError:
            pass
        finally:
            s.close()


def test_no_home_no_env():
    assert os.environ.get("HOME") == "/tmp" and not any(Path("/root").iterdir())
    # /home empty but for the folders leading to Aurora's own (hidden in turn) when she lives in a home
    shown = [p for p in Path("/home").rglob("*") if not Path(ROOT).is_relative_to(p)]
    assert not [p for p in shown if not p.is_relative_to(ROOT)], shown[:5]
    # Aurora's folder hidden but for her Python and, when installed, FEniCSx (N155), read only
    seen = [p.relative_to(ROOT).as_posix() for p in Path(ROOT).rglob("*") if not p.is_dir()
            and not p.is_relative_to(Path(ROOT, ".venv")) and not p.is_relative_to(Path(ROOT, "sys/runtime/fenicsx"))]
    assert not seen, seen[:5]
    assert not Path(ROOT, ".env").exists() and not Path(ROOT, "sys", "status").exists()


def test_the_sandbox_is_read_only_the_scratch_is_not():
    try:
        Path(BOX, "sys", "core", "planted.py").write_text("x")
        raise AssertionError("the sandbox was writable")
    except OSError:
        pass
    Path("scratch.txt").write_text("ok")


def test_no_host_socket():
    assert not [p for p in Path("/run").rglob("*") if p.is_socket()]
    assert not Path({sock!r}).exists()
    assert not stat.S_ISSOCK(os.fstat(0).st_mode)
'''


def test_the_host_route_runs_a_sandbox_caged(cfg, tmp_path):
    if not _cage_ok():
        pytest.skip("no bubblewrap, or this run is itself caged")
    box = cfg.path("AURORA_SANDBOX_DIR") / "box-caged"
    (box / "sys" / "core" / "tests").mkdir(parents=True)
    listener = socket.socket()                                               # a host service the cage must not reach
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    host_sock = tmp_path / "host.sock"                                       # and a host socket, by its path
    unix = socket.socket(socket.AF_UNIX)
    unix.bind(str(host_sock))
    unix.listen(1)
    try:
        (box / "sys" / "core" / "tests" / "test_probe.py").write_text(textwrap.dedent(PROBE.format(
            box=str(box), root=str(Path(sys.prefix).resolve().parent), port=listener.getsockname()[1], sock=str(host_sock))))
        agent = Agent(SimpleNamespace(llm=None, _for=lambda role: None), cfg)
        r = agent._box_tests({"sandbox_id": "box-caged"}, lambda e, p: None)
    finally:
        listener.close()
        unix.close()
    if "bwrap" in r["text"] and "namespace" in r["text"]:
        pytest.skip(f"bubblewrap cannot start here: {r['text'][:160]}")
    assert r["text"].startswith("PASSED on sandbox box-caged"), r["text"][-2000:]
    assert not (box / "sys" / "core" / "planted.py").exists()


def test_the_cage_shows_every_folder_a_sandbox_copies_for_the_tests():
    """C967: C965 copied sys/evidentia and sys/deploy into the sandbox, the cage hid them (not in LIVE_READ): ~45 tests
    failed in the cage, so the host's own propose_change refused every repair too."""
    from test_c965_sandbox_has_what_tests_read import _read_by_tests
    missing = [d for d in sorted(_read_by_tests()) if f"sys/{d}" not in sys_tests.LIVE_READ]
    assert not missing, f"sys_tests.LIVE_READ hides sys/{missing} from a sandbox's caged suite"


SECCOMP_SUIDSGID = '''
import ctypes, struct
LD, JEQ, JSET, RET, ALLOW, DENY = 0x20, 0x15, 0x45, 0x06, 0x7fff0000, 0x00050001
prog = [(LD,0,0,4),(JEQ,0,15,0xc000003e),(LD,0,0,0),(JEQ,8,0,90),(JEQ,7,0,91),(JEQ,6,0,83),(JEQ,5,0,133),
        (JEQ,6,0,268),(JEQ,5,0,452),(JEQ,4,0,258),(JEQ,3,0,259),(RET,0,0,ALLOW),
        (LD,0,0,24),(JSET,2,3,0o6000),(LD,0,0,32),(JSET,0,1,0o6000),(RET,0,0,DENY),(RET,0,0,ALLOW)]
buf = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *i) for i in prog))
class F(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]
f = F(len(prog), ctypes.cast(buf, ctypes.c_void_p))
libc = ctypes.CDLL(None, use_errno=True)
assert libc.prctl(38, 1, 0, 0, 0) == 0 and libc.prctl(22, 2, ctypes.byref(f), 0, 0) == 0
'''


def test_a_setgid_folder_is_copied_under_the_services_unit(tmp_path):
    """C971: aurora-api's unit has RestrictSUIDSGID=yes, inherited by every cage it starts; the tree's folders are
    setgid, and a test copying one (copytree → copystat) failed there — 60 errors in the self-repair suite. The same
    filter (chmod with S_ISUID/S_ISGID refused) installed in a child: conftest notices it and the copy works."""
    import platform
    if not sys.platform.startswith("linux") or platform.machine() != "x86_64":
        pytest.skip("the filter is written for Linux x86_64")
    src = tmp_path / "lib"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "a.json").write_text("{}")
    for d in (src, src / "sub"):
        d.chmod(0o2775)
    probe = SECCOMP_SUIDSGID + textwrap.dedent(f'''
        import os, shutil, sys
        sys.path[:0] = [{str(ROOT / "sys/core")!r}, {str(ROOT / "sys/core/tests")!r}]
        try:
            os.chmod({str(src)!r}, 0o2775)
            print("NOT REFUSED")
        except PermissionError:
            pass
        import conftest
        assert conftest.SETGID_REFUSED
        shutil.copytree({str(src)!r}, {str(tmp_path / "copy")!r})
        os.mkdir({str(tmp_path / "made")!r}, 0o2770)          # C972: Evidentia's archive makes its folders so
        print("COPIED")
        ''')
    r = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "COPIED", r.stdout + r.stderr[-1500:]
    assert (tmp_path / "copy" / "sub" / "a.json").exists()


def test_the_backup_tests_never_list_the_machine_s_archives():
    """C972: evd_backup lists EVD_ARCHIVE_DIR (default /var/lib/evidentia, the machine's real archives); two test files
    left it out — as the owner they read his folder, as the services' account they failed on it."""
    from pathlib import Path as P
    for f in sorted(P(__file__).parent.glob("test_*.py")):
        text = f.read_text(encoding="utf-8")
        if "evd_backup" in text and "EVD_DATA_DIR=" in text:
            assert "EVD_ARCHIVE_DIR=" in text, f.name
