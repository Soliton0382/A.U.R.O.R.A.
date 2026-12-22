#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# Aurora for macOS: remove it from this Mac (C1061) — uninstall.sh's choices, the Mac's way. build.py puts it at the
# top of the built tree, so it is in Aurora's folder (~/Aurora/uninstall.sh) after install.sh:
#   1) keep data, settings and projects (.env, sys/vault, sys/status, sys/plugins, usr): the launchd agents, Caddy's
#      root, the environment and the programs' folders go; bash Aurora_mac/install.sh --root <the same folder> brings
#      it back (an update: the choices in .env stay)
#   2) remove EVERYTHING — after a double confirmation; usr/ (the people's documents) is moved to your home unless you
#      type a third confirmation; /Library/Application Support/Aurora (the code of conduct's key) goes too
# Never touched: the Homebrew packages (python@3.14, caddy, ffmpeg, poppler: listed at the end), other folders. Only
# the agents (~/Library/LaunchAgents/com.aurora.*.plist) whose working folder is this one are removed.
#
#   bash ~/Aurora/uninstall.sh                # asks
#   bash ~/Aurora/uninstall.sh --dry-run [1|2] # shows what a choice would do, changes nothing
#   ... --root /path/to/Aurora                # another folder
# Every answer can come from AURORA_UNINSTALL_<NAME>: CHOICE (1/2), CONFIRM («RIMUOVI AURORA»), SURE («SI»),
# DOCUMENTS («CANCELLA ANCHE I DOCUMENTI» to delete usr/ too), MODELS (y/n, choice 1). Written for bash 3.2.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"; DRY=0; CHOICE="${AURORA_UNINSTALL_CHOICE:-}"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; case "${2:-}" in 1|2) CHOICE="$2"; shift ;; esac ;;
    --root) shift; ROOT="$(cd "$1" && pwd)" || exit 1 ;;
    -h|--help) sed -n '4,19p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done
IT=0; case "${LANG:-}" in it*) IT=1 ;; esac
t() { if [ "$IT" = 1 ]; then echo "$1"; else echo "$2"; fi; }
step() { echo; printf '\033[1;36m━━ %s ━━\033[0m\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
run() { if [ "$DRY" = 1 ]; then echo "    [dry-run] $*"; else "$@"; fi; }
ask() {  # ask "question" NAME -> the answer; AURORA_UNINSTALL_<NAME> answers without asking
  local v="AURORA_UNINSTALL_$2" a=""
  if [ -n "$(eval echo "\${$v:-}")" ]; then eval echo "\${$v}"; return; fi
  [ "$DRY" = 1 ] && return
  read -r -p "  $1 " a </dev/tty || true
  echo "$a"
}
[ "$(id -u)" != 0 ] || { echo "$(t 'Lancialo come utente normale: sudo verrà chiesto quando serve.' 'Run it as a normal user: sudo is asked when needed.')"; exit 1; }
[ "$(uname -s)" = Darwin ] || { echo "$(t 'questo è il disinstallatore per il Mac' 'this is the Mac uninstaller')"; exit 1; }
[ -f "$ROOT/BUILD.json" ] || [ -f "$ROOT/.env" ] || { echo "$(t 'Nessuna installazione di Aurora in' 'No Aurora installation in') $ROOT (BUILD.json / .env)"; exit 1; }
cd "$ROOT" || exit 1

# the agents of this folder only: their plist names it as the working folder (another installation's stay)
AGENTS=""
for f in "$HOME"/Library/LaunchAgents/com.aurora.*.plist; do
  [ -f "$f" ] && [ ! -L "$f" ] || continue
  wd=$(/usr/bin/plutil -extract WorkingDirectory raw -o - "$f" 2>/dev/null || true)
  [ "$wd" = "$ROOT" ] && AGENTS="$AGENTS $f"
done
step "$(t 'Rimozione di Aurora' 'Removing Aurora') — $ROOT"
echo "  $(t 'Agenti launchd' 'launchd agents'):$(for f in $AGENTS; do printf ' %s' "$(basename "$f" .plist)"; done)"
echo "  1) $(t 'Togli Aurora, TIENI dati, impostazioni e progetti (.env, vault, stato, plugin, usr)' 'Remove Aurora, KEEP data, settings and projects (.env, vault, state, plugins, usr)')"
echo "  2) $(t 'Rimuovi TUTTO: anche i dati, la chiave in /Library/Application Support/Aurora, la cartella' 'Remove EVERYTHING: the data too, the key in /Library/Application Support/Aurora, the folder')"
echo "  0) $(t 'Annulla' 'Cancel')"
[ -n "$CHOICE" ] || CHOICE=$(ask ">" CHOICE)
[ "$DRY" = 1 ] && [ -z "$CHOICE" ] && CHOICE=1
case "$CHOICE" in 1|2) ;; *) echo "$(t 'Annullato.' 'Cancelled.')"; exit 0 ;; esac
if [ "$CHOICE" = 2 ] && [ "$DRY" = 0 ]; then
  warn "$(t 'Prima di tutto un backup, e conserva il codice di recupero della chiave.' 'A backup first, and keep the key recovery code.')"
  [ "$(ask "$(t 'Per rimuovere TUTTO scrivi' 'To remove EVERYTHING type') RIMUOVI AURORA:" CONFIRM)" = "RIMUOVI AURORA" ] || { echo "$(t 'Annullato.' 'Cancelled.')"; exit 0; }
  case "$(ask "$(t 'Sicuro? Senza un backup i dati non si recuperano. Scrivi' 'Sure? Without a backup the data cannot be recovered. Type') SI:" SURE)" in
    SI|YES) ;; *) echo "$(t 'Annullato.' 'Cancelled.')"; exit 0 ;;
  esac
fi

step "$(t 'Servizi' 'Services')"
for f in $AGENTS; do
  label=$(basename "$f" .plist)
  run launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  run rm -f "$f"
done
[ -n "$AGENTS" ] && ok "$(t 'agenti fermati e tolti' 'agents stopped and removed')"
# Caddy's root, trusted by install.sh in the System keychain: named by its file (the agents are stopped: no admin API)
CA="$HOME/Library/Application Support/Caddy/pki/authorities/local/root.crt"
CADDY=$(command -v caddy || ls /opt/homebrew/bin/caddy /usr/local/bin/caddy 2>/dev/null | head -1 || true)
if [ -f "$CA" ] && [ -n "$CADDY" ]; then
  if run sudo "$CADDY" untrust --cert "$CA" 2>/dev/null; then ok "$(t 'certificato locale di Caddy non più fidato' 'Caddy local certificate no longer trusted')"
  else warn "$(t 'certificato di Caddy ancora fidato' 'Caddy certificate still trusted'): sudo $CADDY untrust --cert \"$CA\""; fi
fi

# the documents first, while the key and the Python are still here: what is sealed in usr/ opened in place (N64)
KEEPUSR=""
if [ "$CHOICE" = 2 ] && [ -d usr ]; then
  KEEPUSR="$HOME/Aurora-documenti-$(date +%Y%m%d-%H%M%S)"
  ANS=$(ask "$(t "usr/ (i vostri documenti) va in $KEEPUSR. Per cancellare anche quelli scrivi" "usr/ (your documents) goes to $KEEPUSR. To delete those too type") CANCELLA ANCHE I DOCUMENTI:" DOCUMENTS)
  if [ "$ANS" = "CANCELLA ANCHE I DOCUMENTI" ]; then warn "$(t 'anche usr/ verrà cancellata' 'usr/ will be deleted too')"; KEEPUSR=""
  elif [ -x .venv/bin/python ]; then
    run .venv/bin/python sys/core/script/sys_unseal_export.py | sed 's/^/  /' \
      || warn "$(t 'file sigillati non aperti: restano sigillati' 'sealed files not opened: they stay sealed')"
  else warn "$(t 'niente .venv: i file sigillati in usr/ restano sigillati' 'no .venv: the sealed files in usr/ stay sealed')"; fi
fi

step "$(t 'Programmi' 'Programs')"
for d in .venv sys/runtime; do
  if [ -e "$d" ]; then run rm -rf "$ROOT/$d"; ok "$d"; fi
done
if [ "$CHOICE" = 1 ] && [ -d sys/models ]; then
  case "$(ask "$(t 'Togliere anche i modelli? Reinstallando si riscaricano. [s/N]' 'Remove the models too? A reinstall downloads them again. [y/N]')" MODELS)" in
    s|S|y|Y) run rm -rf "$ROOT/sys/models"; ok "sys/models" ;;
    *) ok "$(t 'modelli tenuti' 'models kept'): sys/models" ;;
  esac
fi
if [ -d "${TMPDIR:-/tmp}/aurora-build-mac" ]; then run rm -rf "${TMPDIR:-/tmp}/aurora-build-mac"; ok "${TMPDIR:-/tmp}/aurora-build-mac"; fi

if [ "$CHOICE" = 1 ]; then
  step "$(t 'Tenuti' 'Kept')"
  for d in .env sys/vault sys/status sys/plugins usr; do [ -e "$d" ] && ok "$d"; done
  echo "  $(t 'Per tornare: bash Aurora_mac/install.sh --root' 'To come back: bash Aurora_mac/install.sh --root') $ROOT"
else
  step "$(t 'Dati e chiavi' 'Data and keys')"
  if [ -n "$KEEPUSR" ]; then
    run mv "$ROOT/usr" "$KEEPUSR" && ok "$(t 'documenti messi al sicuro in' 'documents kept in') $KEEPUSR" \
      || { warn "$(t 'usr/ non spostata: la cartella resta' 'usr/ not moved: the folder stays')"; exit 1; }
  fi
  cd / || exit 1
  run rm -rf "$ROOT"; ok "$ROOT"
  # the code of conduct's key, one per Mac: kept while another installation's agents remain
  if ls "$HOME"/Library/LaunchAgents/com.aurora.*.plist >/dev/null 2>&1 && [ "$DRY" = 0 ]; then
    warn "$(t 'altri agenti com.aurora (un altra installazione): /Library/Application Support/Aurora resta' 'other com.aurora agents (another installation): /Library/Application Support/Aurora stays')"
  elif [ -d "/Library/Application Support/Aurora" ]; then
    run sudo rm -rf "/Library/Application Support/Aurora"; ok "/Library/Application Support/Aurora"
  fi
fi

step "$(t 'Lasciati al loro posto' 'Left in place')"
echo "  $(t 'i pacchetti Homebrew (python@3.14, caddy, ffmpeg, poppler): toglili con brew uninstall se non li usi; ~/Library/Application Support/Caddy (l autorità locale di Caddy)' 'the Homebrew packages (python@3.14, caddy, ffmpeg, poppler): remove them with brew uninstall if unused; ~/Library/Application Support/Caddy (Caddy'"'"'s local authority)')"
echo "  $(t 'nei browser e sul telefono: la vecchia chiave e la WebUI in cache (Cmd+Shift+R, poi la nuova chiave API)' 'in the browsers and on the phone: the old key and the cached WebUI (Cmd+Shift+R, then the new API key)')"
if [ "$DRY" = 1 ]; then echo; warn "$(t 'dry-run: niente è stato cambiato' 'dry-run: nothing was changed')"; fi
exit 0
