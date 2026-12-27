#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# Aurora's antivirus check of received files (owner, 28 Dec), through whatever antivirus the machine has (a driver per
# product in aurora-avscan: Sophos Protection for Linux, ClamAV):  sudo aurora-root install avscan [--engine NAME]
# (--engine when several are installed; to take it away: sudo aurora-root install avscan --remove)
# What it puts in the system: /usr/local/sbin/aurora-avscan (scans one file of Aurora's inbox, nothing else),
# /etc/aurora/avscan-inbox (where the inbox is), aurora-avscand.socket + aurora-avscand@.service (how Aurora's hardened
# services reach it: they cannot use sudo, C194). No sudoers rule: nobody runs it by hand.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
if [ -z "${AURORA_DEPLOY:-}" ]; then        # run by aurora-root only: this folder is a copy checked against the signature
  echo "usa: sudo aurora-root install avscan"; exit 1
fi
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="${INSTALL_ROOT:?}"                              # Aurora's folder: data only, never code run as root
if [ -z "${SVC_ACCOUNT:-}" ] && id -u aurora >/dev/null 2>&1; then SVC_ACCOUNT=aurora; fi
USER_SVC="${SVC_ACCOUNT:-${SUDO_USER:-$(stat -c %U "$ROOT")}}"
GROUP_SVC="$(id -gn "$USER_SVC")"
if [ "${1:-}" = "--remove" ]; then
  systemctl disable --now aurora-avscand.socket 2>/dev/null || true
  for f in /etc/systemd/system/aurora-avscand.socket /etc/systemd/system/aurora-avscand@.service \
           /usr/local/sbin/aurora-avscan /etc/aurora/avscan-inbox /etc/aurora/avscan-engine; do
    [ -e "$f" ] && unlink "$f"
  done
  systemctl daemon-reload
  echo "taken away (the inbox $ROOT/sys/status/avscan stays: Aurora empties it)"
  exit 0
fi
if [ "${1:-}" = "--engine" ]; then
  [[ "${2:-}" =~ ^(sophos|clamav)$ ]] || { echo "--engine: sophos or clamav"; exit 1; }
  install -d -m 0755 /etc/aurora; printf '%s\n' "$2" > /etc/aurora/avscan-engine; chmod 0644 /etc/aurora/avscan-engine
fi
INBOX="$ROOT/sys/status/avscan"
install -d -m 2770 -o "$USER_SVC" -g "$GROUP_SVC" "$INBOX"
install -m 0755 -o root -g root "$HERE/aurora-avscan" /usr/local/sbin/aurora-avscan
install -d -m 0755 /etc/aurora
printf '%s\n' "$INBOX" > /etc/aurora/avscan-inbox
chmod 0644 /etc/aurora/avscan-inbox
sed "s/@GROUP@/$GROUP_SVC/" "$HERE/aurora-avscand.socket" > /etc/systemd/system/aurora-avscand.socket
install -m 0644 "$HERE/aurora-avscand@.service" /etc/systemd/system/aurora-avscand@.service
systemctl daemon-reload
systemctl enable aurora-avscand.socket
systemctl restart aurora-avscand.socket
echo "✅ Aurora's antivirus check ready (socket /run/aurora-avscand.sock, inbox $INBOX)"
ask() { printf '%s\n' "$1" | sudo -u "$USER_SVC" python3 -c 'import socket,sys; s=socket.socket(socket.AF_UNIX); s.connect("/run/aurora-avscand.sock"); s.sendall(sys.stdin.buffer.read()); s.shutdown(1); print(s.makefile().read())'; }
echo "🛡️  $(ask engine | head -n 1)"
# a harmless file: the answer must be «clean»
T=$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')
printf 'Aurora antivirus check\n' > "$INBOX/$T"; chown "$USER_SVC:$GROUP_SVC" "$INBOX/$T"
if ask "$T" | tee /dev/stderr | grep -q "^clean"; then
  echo "✅ a harmless file scanned: clean"
else
  echo "❌ the check did not answer «clean»: journalctl -u 'aurora-avscand@*'"
fi
unlink "$INBOX/$T" 2>/dev/null || true
