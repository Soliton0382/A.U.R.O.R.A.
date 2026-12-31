#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# Aurora on a computer where Aurora is not installed (owner, 27 Nov: «se non viene installata sulla stessa macchina
# allora utilizza il medesimo form dell'app android»): the WebUI's window only — the address asked once (the Android
# app's form), the login once, Aurora's notifications on this desktop. Downloaded from Aurora (📱 App → 🖥️ Computer).
# For this user: ~/.local/share/aurora-desk-client (its own Python), ~/.local/bin/aurora, the menu's entry. Before it,
# check.sh says whether this computer is supported (Linux Mint 21+, Ubuntu 22.04+, Debian 12+, x86_64, glibc 2.34+) and
# the missing system packages are installed by prereq.sh through sudo (owner, 30 Dec: «un pacchetto completo pronti via
# che installa quanto di necessario»): apt only, its fixed list only; the rest never runs as root.
#     sh install.sh            check, system packages, install or update
#     sh install.sh --remove   take it away (the login kept in ~/.local/state/aurora-desk goes too)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/aurora-desk-client"
BIN="$HOME/.local/bin/aurora"
MENU="${XDG_DATA_HOME:-$HOME/.local/share}/applications/aurora-desk-client.desktop"
AUTOSTART="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/aurora-desk-client.desktop"   # the tray icon at login (C1187)

if [ "${1:-}" = "--remove" ]; then
  rm -rf "$DEST" "${XDG_STATE_HOME:-$HOME/.local/state}/aurora-desk"
  rm -f "$BIN" "$MENU" "$AUTOSTART"
  echo "Aurora tolta da questo computer."
  exit 0
fi

[ "$(id -u)" -ne 0 ] || { echo "Lancia install.sh come utente normale, senza sudo: la password la chiede lui quando serve." >&2; exit 1; }
echo "🔎 Controllo del sistema"
rc=0; sh "$HERE/check.sh" || rc=$?
[ "$rc" -ne 1 ] || exit 1                               # not supported: nothing installed
if [ "$rc" -eq 2 ]; then
  echo ""
  echo "📦 Servono dei pacchetti di sistema: ti chiedo la password per installarli (apt)."
  sudo sh "$HERE/prereq.sh" || { echo "❌ L'installazione dei pacchetti di sistema non è andata: il motivo è scritto qui sopra." >&2; exit 1; }
  rc=0; sh "$HERE/check.sh" >/dev/null || rc=$?
  [ "$rc" -eq 0 ] || { echo "" >&2; sh "$HERE/check.sh" >&2; echo "❌ Dopo l'installazione mancano ancora dei pacchetti (elenco qui sopra)." >&2; exit 1; }
fi
PY=$(command -v python3)
"$PY" -c 'import venv, ensurepip' 2>/dev/null || { echo "Il modulo venv di Python non funziona ancora (python3-venv)." >&2; exit 1; }
echo ""
echo "🖥️ Installo Aurora per $(id -un)"

mkdir -p "$DEST" "$HOME/.local/bin" "$(dirname "$MENU")"
# C1186: an environment left by an earlier attempt (made before python3-venv was there, or by another Python) has a
# python but no pip: it is rebuilt, never reused as it is
VPY="$DEST/venv/bin/python"
want=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ -e "$DEST/venv" ] && ! { [ -x "$VPY" ] && [ "$("$VPY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" = "$want" ] \
     && "$VPY" -m pip --version >/dev/null 2>&1; }; then
  echo "♻️  L'ambiente Python di un tentativo precedente è incompleto: lo ricreo."
  rm -rf "$DEST/venv"
fi
[ -x "$VPY" ] || "$PY" -m venv --system-site-packages "$DEST/venv"   # the system gi (AT-SPI) for the learning part
"$VPY" -m pip --version >/dev/null 2>&1 || "$VPY" -m ensurepip --upgrade >/dev/null 2>&1 \
  || { echo "❌ pip non c'è nell'ambiente di Aurora e ensurepip non lo installa: manca python$want-venv? Vedi «sh check.sh»." >&2; exit 1; }
"$DEST/venv/bin/python" -m pip install -q --disable-pip-version-check -r "$HERE/requirements.txt"
# what this computer turned out to be, for the launcher and for whoever reads a problem report (owner, 30 Dec: «configurazione
# delle variabili di aurora desktop in base ai pacchetti che si installano»)
sh "$HERE/check.sh" --facts > "$DEST/system.env"
# the browser's libraries really load: a missing system library shows up here, by name, not as a window that never opens
if ! QT_QPA_PLATFORM=offscreen "$DEST/venv/bin/python" -I -c "from PyQt6 import QtWebEngineWidgets" 2>"$DEST/selftest.log"; then
  echo "❌ Qt non si carica su questo computer:" >&2; tail -n 3 "$DEST/selftest.log" >&2
  find "$DEST/venv" -name '*.so*' -path '*Qt6*' -exec ldd {} + 2>/dev/null | awk '/not found/ {print "   manca: " $1}' | sort -u >&2
  exit 1
fi
rm -rf "$DEST/desk"
cp -R "$HERE/desk" "$DEST/desk"

cat > "$BIN" <<EOF
#!/bin/sh
# Aurora's window (written by Aurora's desktop installer)
# Wayland sessions try Qt's Wayland platform first and fall back to X11 (XWayland); X11 sessions use X11
case "\${XDG_SESSION_TYPE:-}" in wayland) : "\${QT_QPA_PLATFORM:=wayland;xcb}" ;; *) : "\${QT_QPA_PLATFORM:=xcb}" ;; esac
export QT_QPA_PLATFORM
# the icon beside the clock (desk/app/web_tray.py): closing the window keeps Aurora there
export DESK_WEB_TRAY=1
# what goes wrong is written down (C1188): ~/.local/state/aurora-desk/aurora.log, the last runs only
LOG="\${XDG_STATE_HOME:-\$HOME/.local/state}/aurora-desk/aurora.log"
mkdir -p "\$(dirname "\$LOG")"
[ ! -f "\$LOG" ] || [ "\$(wc -c < "\$LOG")" -lt 1000000 ] || mv -f "\$LOG" "\$LOG.1"
echo "--- \$(date -Is) \$*" >> "\$LOG"
exec "$DEST/venv/bin/python" -I -B "$DEST/desk/app/web.py" "\$@" 2>> "\$LOG"
EOF
chmod 755 "$BIN"
cat > "$MENU" <<EOF
[Desktop Entry]
Type=Application
Name=Aurora
Comment=Aurora, la tua assistente
Exec=$BIN
Icon=aurora-desk
Terminal=false
Categories=Network;Office;
EOF
mkdir -p "$(dirname "$AUTOSTART")"
cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=Aurora
Comment=Aurora nella system tray
Exec=$BIN --background
Icon=aurora-desk
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons"
mkdir -p "$ICONS"
"$DEST/venv/bin/python" -I -B -c "import sys; sys.path.insert(0, '$DEST'); from desk.app import icon; print(icon.SVG)" \
  > "$ICONS/aurora-desk.svg" 2>/dev/null || true
echo "Aurora installata: cercala nel menu, oppure lancia «aurora». La prima volta ti chiede l'indirizzo della tua Aurora."
echo "Chiudendo la finestra Aurora resta nella system tray, vicino all'orologio; al prossimo accesso parte da sola lì. «Esci» dal suo menu la chiude davvero."
