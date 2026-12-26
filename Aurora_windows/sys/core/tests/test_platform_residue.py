# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Nothing left behind (owner, 2026-10-08: «cerchiamo di non lasciare niente alle spalle»). Two nets over the built
tree, outside sys_platform:

 words      Linux-only names in the modules Aurora runs (systemctl, fcntl, /proc, pwd, bwrap...)
 programs   EVERY external program started (subprocess, read from the code's syntax tree), in the modules and in the
            scripts: each one listed here, cross-platform or with its phase in PORTING.md

A new call in the Linux code fails here as soon as the port is built. The same file in both ports."""
import ast
import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
AURORA, SCRIPT = CORE / "aurora", CORE / "script"
PLUGINS = CORE.parent / "plugins"
LINUX_ONLY = re.compile(r'"systemctl"|\bfcntl\b|/proc/|"nvidia-smi"|import pwd|os\.getuid|os\.geteuid|"bwrap"|"pactl"|'
                        r'v4l2|/dev/video|\.venv/bin|journalctl|"sudo"|/usr/share/dict|/dev/null')
WORDS_ALLOWED = {
    ("sys_approvals.py", "fcntl"): "C573: guarded — imported inside, an ImportError (Windows) leaves the thread lock only",
    ("kno_reading.py", "fcntl"): "C776: guarded — imported inside, an ImportError (Windows) writes without the file lock",
    ("sys_config.py", "import pwd"): "guarded: Windows takes getpass (FILES)",
    ("sys_restore_gate.py", "import pwd"): "C899: inside account() only, run by root's restore unit on Linux; the ports restore from a terminal (never a page request to root)",
    ("sys_unit_hardening.py", "import pwd"): "C900: the systemd units' block, used only by sys_install_services (Linux units); the ports install no units",
    ("sys_bugreport.py", '"nvidia-smi"'): "the driver's version in a bug report; not found = «not measured» everywhere",
    ("system.py", "/proc/"): "C389: the API's own memory for the owner's diagnosis; no /proc = «not available on this system»",
    ("core.py", "/proc/"): "C389: the API gives back glibc's free memory every half hour; no /proc (no glibc) = nothing done",
    ("sys_power_hosts.py", "/dev/null"): "ROADMAP N56: inside the commands shown for the target to run, never run here",
    ("sys_ups.py", '"systemctl"'): "ROADMAP N53: the UPS's power-off, Linux's logind; elsewhere the call fails and is logged, the notifications still go (AURORA_UPS_MODE notify is the ports' choice)",
    ("mdl_stt.py", '"nvidia-smi"'): "the free memory of each GPU for Whisper's place (C413); not found = the CPU",
    ("mdl_custom.py", '"nvidia-smi"'): "the GPU memory others hold, for the Models page's fit; not found = 0 (C252)",
    ("aud_song_models.py", '"nvidia-smi"'): "N185: the smallest GPU's memory for the song model's tier; not found = None, the 4B planner is not chosen",
    ("sys_sleep.py", '"systemctl"'): "Aurora's sleep (frees the GPUs): stops and starts the services' units; elsewhere the call fails and the reason is shown",
    ("sys_metrics.py", '"nvidia-smi"'): "who uses each GPU, for the bar's popup (5 Nov): not found = nobody listed",
    ("sys_metrics.py", "/proc/"): "the service a process belongs to, for the bar's popup (5 Nov): not there = «other»",
    ("kno_grid.py", '"bwrap"'): "ROADMAP 105: without bwrap a grid puzzle goes to the reasoning, as before (no cage, nothing is run)",
    ("prj_run.py", "/dev/null"): "C1077: a bwrap argument (sockets of other groups hidden behind /dev/null) — built only inside the bwrap cage, which a port does not offer (phase 4)",
    ("sys_unit_check.py", '"sudo"'): "C1114: a group name in POWERFUL (an account that is root by another name), never run; imported only by aurora-root's sys_root.py (Linux)",
    ("sys_unit_check.py", "import pwd"): "C1114: aurora-root's unit check (sys_root.py, Linux's root launcher); a port installs its services its own way",
    ("kno_compute.py", '"bwrap"'): "N158: without bwrap the compute tool is not offered and the chat answers as before (no cage, nothing is run)",
    ("prj_run.py", '"bwrap"'): "phase 4: without bwrap a project does not run («no cage, nothing is run»)",
    ("prj_proof.py", '"bwrap"'): "N143: without bwrap a Lean proof is not checked («no cage, nothing is compiled»), never run uncaged",
    ("prj_discover.py", '"bwrap"'): "N147: without bwrap no law search is run («no cage, no search is run»), never uncaged",
    ("prj_longrun.py", '"bwrap"'): "N145: without bwrap a long run does not start («no cage, nothing is run»), never run uncaged",
    ("plg_launch.py", "/proc/"): "C672: a docstring — why the secrets leave bubblewrap's environment (/proc/1/environ); the launcher runs only in front of bubblewrap",
    ("prj_gitsafe.py", "/proc/"): "C671: a comment — why the clone's token never goes on argv (/proc/<pid>/cmdline)",
    ("prj_longrun_meter.py", "/proc/"): "C654: the whole run's CPU from the service's cgroup and /proc; long runs need bwrap (Linux only)",
    ("prj_longrun_meter.py", "os.geteuid"): "C654: inside the delegated-cgroup branch only (Linux); never reached where there is no cage",
    ("prj_package.py", "/dev/null"): "N148: the user's cage (bubblewrap) only; the package button says «no cage» elsewhere",
    ("prj_provenance.py", "fcntl"): "C685: guarded — imported in a try, None on Windows (the ledger's lock is then the thread's own)",
    ("prj_run_box.py", "/dev/null"): "C688: the limits in front of bubblewrap only; no cage, no command run (prj_run refuses without bwrap)",
    ("prj_run_disk.py", "/proc/"): "C700, C710: the cage's held files from /proc; loaded only by prj_run_box, in front of bubblewrap",
    ("prj_run_disk.py", "fcntl"): "C707: imported inside carries(), on the bubblewrap path only",
    ("prj_longrun_cage.py", "/proc/"): "N145, C626: the whole run's CPU and memory summed over its process tree from /proc; elsewhere the run's own limits only (no cage there: long runs need bwrap)",
    ("prj_term.py", '"bwrap"'): "phase 4: without bwrap no project terminal («no cage, no terminal»), said on the page",
    ("plg_sandbox.py", '"bwrap"'): "phase 4: without a cage plugins do not run on the Mac or Windows (GUARDS)",
    ("plg_sandbox.py", "/dev/null"): "phase 4: bwrap's own arguments, Linux only",
    ("sec_hostfw.py", '"sudo"'): "phase 4: the host firewall (nft) — not installed elsewhere, it says so",
    ("sys_backup_crypto.py", "import pwd"): "C461: inside seal_host only, run as root by the Linux units' installer; the ports keep the backup's key as a file",
    ("sys_backup_crypto.py", "os.geteuid"): "C461: seal_host, run as root by the Linux units' installer only",
    ("sys_keyring.py", "import pwd"): "N64: inside seal-host only (the services' account by name, Linux's installer as root)",
    ("sys_keyring.py", "os.geteuid"): "N64: seal-host, run as root by the Linux units' installer only; the ports keep Aurora's key as a file of her account",
    ("sec_egress_watch.py", "/proc/"): "ROADMAP N50: a process's service from its cgroup; not found = no Aurora service, the watch sees nothing there",
}
# programs every system has, or that Aurora installs everywhere (phase 3 installs them on the Mac and Windows)
EVERYWHERE = {"ffmpeg", "ffprobe", "git", "curl", "pdfinfo", "pdftoppm", "sys.executable"}
# (file, program): why it may stay — the modules
PROGRAMS_ALLOWED = {
    ("mdl_accounts.py", "_bin(cfg)"): "ROADMAP 106: the claude CLI of AURORA_CLAUDE_CODE_BIN, found with shutil.which as in mdl_cloud",
    ("prt_policy.py", "ip"): "C898: the default gateway, never a printer; not found (the ports) = no gateway known, this machine's addresses, the firewall and the protected ones still refused",
    ("sec_egress.py", "ip"): "this machine's addresses for the egress watch (ROADMAP N50): none found elsewhere, the watch then matches nothing and the services' unit rules do not exist there",
    ("sec_egress_watch.py", "ss"): "ROADMAP N50: the services' sockets; missing = nothing read, nothing told",
    ("sec_egress.py", "ss"): "the process holding a connection to a denied network: '' where missing",
    ("sec_hostaudit.py", "ip"): "the addresses on this machine's guests' bridges (virbr…): missing = none, as before",
    ("sec_hostaudit.py", "ss"): "the Linux branch only; netstat (Mac) and psutil (Windows) otherwise (NETWORK)",
    ("sys_bugreport.py", "nvidia-smi"): "a bug report's driver version: «not measured» where missing",
    ("sys_power_hosts.py", "ssh"): "ROADMAP N56: the house's computers over SSH (OpenSSH is on the Mac and on Windows 10+); missing = the trial says so",
    ("sys_power_hosts.py", "ssh-keygen"): "ROADMAP N56: Aurora's own key for those computers, made once (OpenSSH's)",
    ("sec_fwpower.py", "ssh"): "ROADMAP N55: the firewall's console over SSH through a terminal (pty): Linux and the Mac; Windows has no pty, the restart says so",
    ("sys_ups.py", "systemctl"): "ROADMAP N53: the UPS's power-off through logind, Linux only; elsewhere it fails, logged, notify still works",
    ("mdl_stt.py", "nvidia-smi"): "Whisper's GPU from the free memory (C413): the CPU where missing",
    ("sys_metrics.py", "nvidia-smi"): "who uses each GPU, for the bar's popup (5 Nov): not found = nobody listed",
    ("sys_sshkey.py", "ssh-agent"): "sealed SSH keys (C463): Linux only (_here), a port keeps its key file as it is",
    ("sys_sshkey.py", "ssh-add"): "sealed SSH keys (C463): Linux only (_here), a port keeps its key file as it is",
    ("sys_sshkey.py", "ssh-keygen"): "a sealed key's public half (C463): Linux only (_here); OpenSSH ships it everywhere",
    ("sys_ups.py", "busctl"): "may this account power off (logind, C519's UPS check): not found = not known, said so",
    ("mdl_custom.py", "nvidia-smi"): "the GPU memory others hold (C252): 0 where missing, llama.cpp's --fit decides",
    ("aud_song_models.py", "nvidia-smi"): "N185: the song model's tier from the GPU memory; missing = None, the smaller planner",
    ("prj_term.py", "bwrap"): "phase 4: the terminal's cage, asked once whether it can start (C264); none: said on the page",
    ("net_trace.py", "mtr"): "the visual traceroute: mtr (brew on a Mac; none on Windows, where the page says «mtr is not installed»)",
    ("sec_hostfw.py", "sudo"): "phase 4: the host firewall",
    ("sys_backup_crypto.py", "systemd-creds"): "C461: the backup's key sealed by systemd, from the Linux units' installer only; elsewhere a file of her account (0600)",
    ("sys_keyring.py", "systemd-analyze"): "C459: whether the TPM works, asked by the Linux units' installer only before it seals Aurora's key; the ports keep the key as a file of her account",
    ("sys_keyring.py", "systemd-creds"): "N64: Aurora's key sealed by systemd, from the Linux units' installer only; elsewhere a file of her account (0600)",
    ("plg_deps.py", "apt-get"): "a plugin's program from the system's package, only where apt is (shutil.which): elsewhere said",
    ("plg_deps.py", "dpkg-deb"): "the same package unpacked into the plugin's folder: with apt-get only",
}
# the scripts the owner or the installer runs: all of phase 3 (installers and admin scripts per system)
SCRIPTS_PHASE_3 = {"visudo",                    # C574: aurora-root's sudoers check (Linux's root launcher)
                   "systemctl", "journalctl", "runuser", "systemd-escape", "systemd-mount", "systemd-umount",
                   "nvidia-smi", "cfg['AURORA_CADDY_BIN']",
                   "ip"}                    # sys_root_sync: the root units and the firewall helper are Linux's (phase 3)
# each port's own installer scripts start their system's own programs (phase 3, 9 Oct): the Mac's launchd agents
PORT_SCRIPTS = {("sys_install_agents.py", "launchctl"), ("sys_install_agents.py", "brew")}
PORT_SCRIPTS |= {("dev_demo_video.py", "tesseract")}   # the demo video's privacy check: a developer's tool, Linux only
PORT_SCRIPTS |= {("sys_root.py", "bash"), ("sys_root.py", "/usr/bin/python3")}   # aurora-root (9 Nov): Linux's root launcher (the restore through root's copy too); a port signs and restores its own way
# U6, the services' own account (sys_service_account): Linux's systemd installation only; each port has its own
PORT_SCRIPTS |= {("sys_service_account.py", p) for p in ("bash", "chown", "getfacl", "setfacl", "groupadd", "useradd",
                                                         "usermod", "apt-get", "runuser")}


def _programs(f: Path) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if not (isinstance(n, ast.Call) and n.args and isinstance(n.func, ast.Attribute)):
            continue
        if not (getattr(n.func.value, "id", "") == "subprocess" and n.func.attr in ("run", "Popen", "check_output", "call", "check_call")):
            continue
        a = n.args[0]
        if isinstance(a, ast.List) and a.elts and isinstance(a.elts[0], ast.Constant):
            out.add(str(a.elts[0].value))
        elif isinstance(a, ast.List) and a.elts:
            out.add(ast.unparse(a.elts[0]))
    return out


# the plugins (owner, 2026-10-08: «verifica che anche i vari plugin funzionino… vedi cloudflare»): their own code, beside
# the core's — (plugin, word or program): why it may stay
PLUGIN_WORDS_ALLOWED = {
    ("projects", ".venv/bin"): "C692: a comment and the docstring of project_install (where a wheel's scripts go), no path run",
    ("projects", "journalctl"): "C692: a name in SYSTEM_NAMES, the system programs a wheel's script may never shadow — never run",
    ("dropbox", ".venv/bin"): "the docstring of authorize.py, a command the owner reads (phase 3: per system)",
    ("tiktok", ".venv/bin"): "the docstring of authorize.py, a command the owner reads (phase 3: per system)",
}
PLUGIN_PROGRAMS_ALLOWED = {("facebook", "ffprobe"), ("projects", "git"),
                           ("cad", "_openscad()"), ("patent", "pdftoppm"),
                           ("circuits", "exe"),
                           ("fem", "str(PYTHON)"),   # FEniCSx's own Python (sys/runtime/fenicsx, N155): not in the installers yet (phase 3)
                           ("projects", "sys.executable")}   # the Python running the plugin: pip and venv for a project   # ngspice (circ_sim.ngspice): brew on a Mac, its zip on Windows; missing: said   # poppler: in every installer (EVERYWHERE)   # OpenSCAD: brew on a Mac, its installer on Windows; missing: said       # both in EVERYWHERE's installers
# a plugin started by a program of its own (not Python): it must exist for each system (phase 3, PORTING.md)
PLUGIN_COMMANDS = {"github": "{root}/sys/runtime/github-mcp-server/github-mcp-server"}


def _modules():
    return [f for f in sorted(AURORA.rglob("*.py")) if "sys_platform" not in f.parts]


def test_no_linux_only_word_left_in_the_modules_but_the_listed_ones():
    found = set()
    for f in _modules():
        for line in f.read_text(encoding="utf-8").splitlines():
            code = line.split("#", 1)[0]
            if (m := LINUX_ONLY.search(code)) and not code.strip().startswith(('"', "'")):
                found.add((f.name, m.group(0)))
    assert not found - set(WORDS_ALLOWED), f"Linux-only words not in PORTING.md: {sorted(found - set(WORDS_ALLOWED))}"


def test_every_program_the_modules_start_is_cross_platform_or_listed():
    unexpected = set()
    for f in _modules():
        for prog in _programs(f):
            if prog in EVERYWHERE or (f.name, prog) in PROGRAMS_ALLOWED or prog.startswith(("str(", "cfg[", "self.", "*")):
                continue                                   # a path from the settings: written by the installer (phase 3)
            unexpected.add((f.name, prog))
    assert not unexpected, f"programs not cross-platform and not in PORTING.md: {sorted(unexpected)}"


def test_every_program_the_scripts_start_is_known_and_left_to_phase_3():
    unexpected = set()
    for f in sorted(SCRIPT.glob("*.py")):
        for prog in _programs(f):
            if prog in EVERYWHERE or prog in SCRIPTS_PHASE_3 or (f.name, prog) in PORT_SCRIPTS \
                    or prog.startswith(("str(", "self.", "*")):
                continue
            unexpected.add((f.name, prog))
    assert not unexpected, f"programs of the scripts not in PORTING.md: {sorted(unexpected)}"


def test_the_plugins_code_has_no_linux_only_word_or_program_but_the_listed_ones():
    import json
    words, progs, cmds = set(), set(), {}
    for d in sorted(x for x in PLUGINS.iterdir() if (x / "plugin.json").is_file()):
        m = json.loads((d / "plugin.json").read_text(encoding="utf-8"))
        if (m.get("command") or ["{python}"])[0] != "{python}":
            cmds[d.name] = m["command"][0]
        for f in d.rglob("*.py"):
            for line in f.read_text(encoding="utf-8").splitlines():
                if (w := LINUX_ONLY.search(line.split("#", 1)[0])):
                    words.add((d.name, w.group(0)))
            progs |= {(d.name, prog) for prog in _programs(f)}
    assert not words - set(PLUGIN_WORDS_ALLOWED), f"Linux-only words in plugins: {sorted(words - set(PLUGIN_WORDS_ALLOWED))}"
    assert not progs - PLUGIN_PROGRAMS_ALLOWED, f"programs started by plugins: {sorted(progs - PLUGIN_PROGRAMS_ALLOWED)}"
    assert cmds == PLUGIN_COMMANDS, f"plugins started by their own program: {cmds}"


def test_every_absolute_path_by_default_is_absolute_on_this_port_s_system():
    """Found on a real Windows (8 Oct): «/usr/bin/caddy» is no absolute path there, the configuration refused to load
    with the factory settings. Each port's defaults.json gives its own (build.py applies it)."""
    import json
    import ntpath
    import posixpath
    port = json.loads((CORE.parents[1] / "BUILD.json").read_text(encoding="utf-8"))["port"]
    isabs = ntpath.isabs if port == "Aurora_windows" else posixpath.isabs
    schema = json.loads((CORE / "config" / "settings_schema.json").read_text(encoding="utf-8"))
    bad = [(x["key"], x["recommended"]) for x in schema["settings"] if x["type"] == "path_abs"
           and not (isabs(x["recommended"]) and (port != "Aurora_windows" or ntpath.splitdrive(x["recommended"])[0]))]
    assert not bad, f"factory paths not absolute on {port}: {bad}"
# Evidentia's installer (27 Nov), run by Linux's root: its archive folder made without inherited ACLs (phase 3)
PORT_SCRIPTS |= {("sys_root_evidentia.py", "setfacl")}
