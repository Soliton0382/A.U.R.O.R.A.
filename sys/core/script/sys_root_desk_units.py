# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The systemd units of the desktop verifier and the owner's runner (N157), written by `aurora-root install desk`
(sys_root_desk.py, which re-exports these names). Moved out of sys_root_desk.py unchanged (the module size rule,
M399) when stage 4b part (a) added the brake's socket."""

LIB = "/usr/local/lib/aurora"
PY = "/usr/bin/python3 -I -B -X pycache_prefix=/nonexistent/aurora-desk"

VERIFIER_SOCKET = f"""[Unit]
Description=Aurora's desktop verifier: its socket (N157; only the account aurora may speak, SO_PEERCRED says who)

[Socket]
ListenStream=/run/aurora-desk/verifier.sock
FileDescriptorName=verifier
Service=aurora-desk-verifier.service
SocketUser=root
SocketGroup=aurora
SocketMode=0660
DirectoryMode=0755
Accept=no

[Install]
WantedBy=sockets.target
"""
# C1018: CAP_SYS_PTRACE — root reads /proc/<pid>/exe of the owner's app for a free plan's table (F5, by executable);
# without it ProtectProc=invisible hid the owner's processes and readlink needs ptrace-read: «no such process»
VERIFIER_SERVICE = f"""[Unit]
Description=Aurora's desktop verifier (N157): a procedure as the owner signed it, values in their limits, the phone's yes
Requires=aurora-desk-verifier.socket
Wants=aurora-desk-runner.socket aurora-desk-brake.socket
StartLimitIntervalSec=600
StartLimitBurst=5

[Service]
ExecStart={PY} {LIB}/sys/core/desk/verifier_service.py
Sockets=aurora-desk-verifier.socket aurora-desk-runner.socket aurora-desk-brake.socket
User=root
CapabilityBoundingSet=CAP_DAC_READ_SEARCH CAP_SYS_PTRACE
AmbientCapabilities=
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
PrivateNetwork=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_UNIX
SystemCallArchitectures=native
SystemCallFilter=@system-service
UMask=0077
LimitCORE=0
MemoryMax=256M
TasksMax=16
ProtectProc=invisible
ProcSubset=pid
RemoveIPC=yes
StateDirectory=aurora-desk
StateDirectoryMode=0700
LogsDirectory=aurora-desk
LogsDirectoryMode=0700
Restart=on-failure
"""

def runner_socket(group: str) -> str:
    """N157 4a (review 4.2): the owner's runner calls root here; the group is the owner's, SO_PEERCRED decides."""
    return f"""[Unit]
Description=Aurora's desktop verifier: the owner's runner connects here (N157 stage 4a; SO_PEERCRED = the owner)

[Socket]
ListenStream=/run/aurora-desk/runner.sock
FileDescriptorName=runner
Service=aurora-desk-verifier.service
SocketUser=root
SocketGroup={group}
SocketMode=0660
DirectoryMode=0755
Accept=no

[Install]
WantedBy=sockets.target
"""


RUNNER_UNIT = f"""[Unit]
Description=Aurora Desktop's runner (N157 4a): a procedure approved on the phone, run where root says, in a window
After=graphical-session.target
PartOf=graphical-session.target

[Service]
ExecStart={PY} {LIB}/sys/core/desk/runner.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes

[Install]
WantedBy=graphical-session.target
"""


def brake_socket(group: str) -> str:
    """N157 4b (N1): Aurora Desktop's brake and heartbeat reach root here, never through verifier.sock (Aurora could fake
    the heartbeat) nor runner.sock (it keeps the latest connection only); the owner's group, SO_PEERCRED decides."""
    return f"""[Unit]
Description=Aurora's desktop verifier: the brake and its heartbeat from Aurora Desktop (N157 4b; SO_PEERCRED = the owner)

[Socket]
ListenStream=/run/aurora-desk/brake.sock
FileDescriptorName=brake
Service=aurora-desk-verifier.service
SocketUser=root
SocketGroup={group}
SocketMode=0660
DirectoryMode=0755
Accept=no

[Install]
WantedBy=sockets.target
"""
