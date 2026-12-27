# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1116 (install part): an update runs the folder's scripts and tests as the owner, and the services' account can write
the folder — so before `aurora-root verify` install.sh stops the account's units and timers (never root's), refuses when
another process of the account runs, and starts what it stopped whenever it ends. The functions are run as written,
systemctl, ps, sudo and getent replaced by scratch stand-ins: no test touches the real units."""
import os
import subprocess
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[3] / "install.sh"

UNITS = {"aurora-api.service": "aurora", "aurora-llm.service": "aurora", "aurora-nft.service": "",
         "aurora-desk-verifier.service": "root", "aurora-backup.service": "aurora"}
TIMERS = {"aurora-backup.timer": "aurora-backup.service"}


def _functions() -> str:
    s = INSTALL.read_text(encoding="utf-8")
    a = s.index('HELD=""\nrelease_services()')
    return s[a:s.index("if [ -x /usr/local/sbin/aurora-root ]; then\n  AR_REPO=", a)]


def _run(tmp_path, other: str = "", account: bool = True, dies: bool = True):
    """→ (exit code, output, what systemctl was asked to stop/start)."""
    b = tmp_path / "bin"
    b.mkdir()
    log, stopped = tmp_path / "calls", tmp_path / "stopped"
    active = "\n".join(list(UNITS) + list(TIMERS))
    users = " ".join(f'{u}={w or "-"}' for u, w in UNITS.items())
    shims = {
        "getent": f"#!/bin/sh\nexit {0 if account else 2}\n",
        "sudo": '#!/bin/sh\n[ "$1" = -n ] && shift\nexec "$@"\n',
        "systemctl": f"""#!/bin/bash
case "$1" in
  list-units) printf '%s\\n' "{active}" | sed 's/$/ loaded active running x/' ;;
  show) unit="${{@: -1}}"
        if [ "$2" = -p ] && [ "$3" = Unit ]; then case "$unit" in aurora-backup.timer) echo aurora-backup.service ;; esac
        else for kv in {users}; do [ "${{kv%%=*}}" = "$unit" ] && {{ v="${{kv#*=}}"; [ "$v" = - ] || echo "$v"; }}; done; fi ;;
  stop) echo "stop ${{*:2}}" >> {log}; {'touch ' + str(stopped) if dies else ':'} ;;
  start) echo "start ${{*:2}}" >> {log} ;;
esac
""",
        "ps": f"""#!/bin/bash
if [ "$3" = -o ] && [ "$4" = unit= ]; then
  [ -e {stopped} ] || printf 'aurora-api.service\\naurora-llm.service\\n{other}'
  exit 0
fi
[ -e {stopped} ] && exit 1
[ "$3" = -o ] && echo "123 python"
exit 0
""",
    }
    for name, text in shims.items():
        (b / name).write_text(text)
        (b / name).chmod(0o755)
    script = f'set -euo pipefail\nIT=0\nt() {{ echo "$2"; }}\n{_functions()}\nhold_services\necho "HELD:$HELD"\n'
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}"}
    r = subprocess.run(["bash", "-c", script.replace("seq 30", "seq 2")], capture_output=True, text=True,
                       timeout=60, env=env)
    return r.returncode, r.stdout, log.read_text().splitlines() if log.exists() else []


def test_the_account_s_units_and_timer_stop_and_start_again_root_s_never(tmp_path):
    code, out, calls = _run(tmp_path)
    mine = "aurora-api.service aurora-llm.service aurora-backup.service aurora-backup.timer"
    assert code == 0 and calls[0].split()[0] == "stop" and sorted(calls[0].split()[1:]) == sorted(mine.split())
    assert calls[-1].split()[0] == "start" and sorted(calls[-1].split()[1:]) == sorted(mine.split())   # at the end
    assert "aurora-nft" not in " ".join(calls) and "desk-verifier" not in " ".join(calls)


def test_another_process_of_the_account_stops_the_install_untouched(tmp_path):
    code, out, calls = _run(tmp_path, other="session-3.scope\\n")
    assert code == 1 and "session-3.scope" in out and "HELD:" not in out and calls == []


def test_no_account_no_hold(tmp_path):
    code, out, calls = _run(tmp_path, account=False)
    assert code == 0 and "HELD:\n" in out and calls == []


def test_processes_that_outlive_the_stop_end_the_install_and_the_units_come_back(tmp_path):
    code, out, calls = _run(tmp_path, dies=False)
    assert code == 1 and "still alive" in out and "123 python" in out
    assert [c.split()[0] for c in calls] == ["stop", "start"]


def test_the_hold_comes_before_the_check():
    s = INSTALL.read_text(encoding="utf-8")
    assert s.index("  hold_services\n") < s.index("AR_SAID=$(/usr/local/sbin/aurora-root verify")
    assert s.count("  hold_services\n") == 1
