#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# Remove Aurora from this computer (owner, 2026-10-06), guided:
#   1) keep your data, settings and projects — services, environment, programs (and, if you say so, the models) go;
#      a reinstall in this folder starts again where you were (install.sh keeps the .env, the vault, usr/);
#   2) remove everything — after a double confirmation; first make a backup (the NAS copy is never touched).
# Never touched: the backups on the NAS, the NVIDIA driver, CUDA, the apt packages (listed at the end).
#
#   bash uninstall.sh                # asks
#   bash uninstall.sh --dry-run [1|2] # shows what a choice would do, changes nothing
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
IT=1; case "${LANG:-}" in it*|"") IT=1 ;; *) IT=0 ;; esac
t() { if [ "$IT" = 1 ]; then echo "$1"; else echo "$2"; fi; }
step() { echo; echo -e "\e[1;36m━━ $* ━━\e[0m"; }
ok() { echo -e "  \e[32m✓\e[0m $*"; }
warn() { echo -e "  \e[33m!\e[0m $*"; }
run() { if [ "$DRY" = 1 ]; then echo "    [dry-run] $*"; else "$@"; fi; }
[ "$(id -u)" != 0 ] || { echo "$(t 'Lancialo come utente normale: sudo verrà chiesto quando serve.' 'Run it as a normal user: sudo is asked when needed.')"; exit 1; }
# C556: nothing of the folder runs as the owner (and with his sudo) unless it is as he signed it — asked to root's copy
if [ -x /usr/local/sbin/aurora-root ] && ! /usr/local/sbin/aurora-root verify; then
  echo "$(t 'Il codice non è come firmato: guarda la lista, poi sudo aurora-root sign e di nuovo.' 'The code is not as signed: read the list, then sudo aurora-root sign and again.')"; exit 1
fi
export PYTHONPYCACHEPREFIX="${XDG_CACHE_HOME:-$HOME/.cache}/aurora-pycache"

# only the units this installation put there, with their drop-in and .wants folders — never other files with a
# similar name (an older installation's copies stay the owner's). C574: the names are read from /etc/systemd/system
# itself (root's folder), never from sys/deploy/systemd (a folder the services' account writes): an «aurora…» unit
# of a plain name whose service names this folder; its timer, path and target with them (written by the same
# generator, they name no folder)
UNITS=""
MINE=""
GEN="sys/core/script/sys_install_services.py"
ours() { [ -f "$1" ] && [ ! -L "$1" ] && case "$(basename "$1")" in *[!A-Za-z0-9@._-]*) false ;; *) true ;; esac; }
for f in /etc/systemd/system/aurora*.service; do
  ours "$f" && grep -qF -- "$ROOT" "$f" && MINE="$MINE $(basename "$f")"
done
for f in /etc/systemd/system/aurora*.timer /etc/systemd/system/aurora*.path /etc/systemd/system/aurora*.target; do
  ours "$f" && head -1 "$f" | grep -q "^# Generated .*$GEN\$" || continue
  u=$(basename "$f")
  case "$u" in
    *.target) [ -n "$MINE" ] && MINE="$MINE $u" ;;
    *) case " $MINE " in *" ${u%.*}.service "*) MINE="$MINE $u" ;; esac ;;
  esac
done
for u in $MINE; do
  for x in "$u" "$u.d" "$u.wants"; do [ -e "/etc/systemd/system/$x" ] && UNITS="$UNITS $x"; done
done
step "$(t 'Rimozione di Aurora' 'Removing Aurora') — $ROOT"
echo "  $(t 'Servizi installati' 'Installed services'): ${UNITS:-—}"
echo "  1) $(t 'Togli Aurora, TIENI dati, impostazioni e progetti (vault, usr/, .env, plugin, stato): una reinstallazione qui riparte da dove eri' 'Remove Aurora, KEEP data, settings and projects (vault, usr/, .env, plugins, state): a reinstall here starts where you were')"
echo "  2) $(t 'Rimuovi TUTTO: anche i dati, le chiavi in ~/.config/aurora e /etc/aurora, la cartella' 'Remove EVERYTHING: the data too, the keys in ~/.config/aurora and /etc/aurora, the folder')"
echo "  0) $(t 'Annulla' 'Cancel')"
if [ "$DRY" = 1 ]; then CHOICE=${2:-1}; echo "  > $CHOICE"; else read -r -p "  > " CHOICE; fi
case "$CHOICE" in 1|2) ;; *) echo "$(t 'Annullato.' 'Cancelled.')"; exit 0 ;; esac

if [ "$CHOICE" = 2 ] && [ "$DRY" = 0 ]; then
  warn "$(t 'Prima di tutto un backup: 🧩 Plugin → backup → 💾 Esegui ora, e conserva il codice di recupero della chiave.' 'A backup first: 🧩 Plugins → backup → 💾 Run now, and keep the key recovery code.')"
  read -r -p "  $(t 'Per rimuovere TUTTO scrivi' 'To remove EVERYTHING type') RIMUOVI AURORA: " C1
  [ "$C1" = "RIMUOVI AURORA" ] || { echo "$(t 'Annullato.' 'Cancelled.')"; exit 0; }
  read -r -p "  $(t 'Sicuro? Senza un backup i dati non si recuperano. Scrivi' 'Sure? Without a backup the data cannot be recovered. Type') SI: " C2
  [ "$C2" = "SI" ] || [ "$C2" = "YES" ] || { echo "$(t 'Annullato.' 'Cancelled.')"; exit 0; }
fi

step "$(t 'Servizi' 'Services')"
if [ -n "$UNITS" ]; then
  run sudo systemctl disable --now aurora.target aurora-backup.timer
  for u in $UNITS; do case "$u" in *.d|*.wants) ;; *) run sudo systemctl disable --now "$u" ;; esac; done
  if mountpoint -q /mnt/aurora-nas 2>/dev/null; then run sudo umount /mnt/aurora-nas; fi
  for u in $UNITS; do run sudo rm -rf "/etc/systemd/system/$u"; done
  run sudo systemctl daemon-reload
  ok "$(t 'servizi fermati e tolti' 'services stopped and removed')"
fi
# C1055: root's folders (rules.d, credstore.encrypted) are not the owner's to look into — asked with sudo, else never seen
if sudo test -f /etc/polkit-1/rules.d/50-aurora.rules; then run sudo rm -f /etc/polkit-1/rules.d/50-aurora.rules; ok "polkit"; fi
# N152: Aurora Desktop (launcher, login unit, menu entry, icon) before root's copy goes, accessibility put back first;
# the owner's personal library (~/.local/state/aurora-desk) is his and stays
if [ -e /usr/local/bin/aurora-desk ] && [ -x /usr/local/sbin/aurora-root ]; then
  run sudo /usr/local/sbin/aurora-root uninstall desk; ok "Aurora Desktop"
fi
# Evidentia (an add-on): its service, backup timer, NAS mount and settings; its archive and its backups stay (27 Nov:
# it ran only where Aurora Desktop was installed too — now on its own)
if [ -f /etc/aurora/evidentia.env ] && [ -x /usr/local/sbin/aurora-root ]; then
  run sudo /usr/local/sbin/aurora-root uninstall evidentia; ok "$(t 'Evidentia (il suo archivio resta)' 'Evidentia (its archive stays)')"
fi
# 3D printing (N180 C): the slicer installed system-wide by root's step, Aurora's presets, and its runtime only when
# that step brought it and no other system app uses it — asked; a user's own Flatpak (yours) is never touched
if [ -f /var/lib/aurora-slicer/installed.json ] && [ -x /usr/local/sbin/aurora-root ]; then
  P3D=s
  [ "$DRY" = 0 ] && read -r -p "  $(t 'Togliere lo slicer di sistema della stampa 3D e i preset di Aurora? [S/n]' 'Remove the system-wide 3D printing slicer and Aurora'"'"'s presets? [Y/n]') " P3D
  case "${P3D:-s}" in n|N) ok "$(t 'slicer di sistema tenuto' 'system-wide slicer kept')" ;;
    *) run sudo /usr/local/sbin/aurora-root uninstall slicer; ok "$(t 'slicer di sistema (il tuo Flatpak utente resta)' 'system-wide slicer (your own user Flatpak stays)')" ;;
  esac
fi
# the result of the last restore asked from the page (N164): root's small folder
if [ -d /var/lib/aurora-restore ]; then run sudo rm -rf /var/lib/aurora-restore; ok "/var/lib/aurora-restore"; fi
# root's own copy of the code its units ran (sys_root.sync_lib): nothing runs it any more
if [ -d /usr/local/lib/aurora ]; then run sudo rm -rf /usr/local/lib/aurora; ok "/usr/local/lib/aurora"; fi
# C1055: its launcher with it — left behind it ran nothing and the next install.sh stopped on it («its root copy is
# gone»), choice 1's «a reinstall here starts where you were» too; only the launcher sys_root.py writes (it names root's copy)
if [ -f /usr/local/sbin/aurora-root ] && [ ! -L /usr/local/sbin/aurora-root ] && [ ! -e /usr/local/lib/aurora ] \
   && grep -qxF 'exec /usr/bin/python3 -I /usr/local/lib/aurora/sys/core/script/sys_root.py "$@"' /usr/local/sbin/aurora-root; then
  run sudo rm -f /usr/local/sbin/aurora-root; ok "/usr/local/sbin/aurora-root"
fi
# the signed plugins' venv root built at every signature (C849)
if [ -d /usr/local/lib/aurora-venv ]; then run sudo rm -rf /usr/local/lib/aurora-venv; ok "/usr/local/lib/aurora-venv"; fi
# C1055: the root install.sh trusted is the authority of the Caddy the services' account runs (its home), not the
# owner's; the services are stopped above, so it is named by its file — `caddy untrust` alone asks the admin API,
# which is gone (it failed and said ✓). The owner's own (installations before U6) as before, by its file too.
SVC_HOME=$(getent passwd aurora | cut -d: -f6)
for CA in ${SVC_HOME:+"$SVC_HOME/.local/share/caddy/pki/authorities/local/root.crt"} "$HOME/.local/share/caddy/pki/authorities/local/root.crt"; do
  command -v caddy >/dev/null && sudo test -f "$CA" || continue
  if run sudo caddy untrust --cert "$CA" 2>/dev/null; then ok "$(t 'certificato locale di Caddy non più fidato' 'Caddy local certificate no longer trusted')"
  else warn "$(t 'certificato di Caddy ancora fidato' 'Caddy certificate still trusted'): sudo caddy untrust --cert $CA"; fi
done

step "$(t 'Programmi' 'Programs')"
# formal proofs (N143/N144): sys/runtime/lean goes with sys/runtime below; a folder set elsewhere in AURORA_LEAN_HOME
# only if sys_proofs_install.sh created it (its .installed-by-aurora), never a Lean that was there before Aurora
LEAN_HOME=$(sed -n 's/^AURORA_LEAN_HOME=//p' .env 2>/dev/null | tail -1)
case "$LEAN_HOME" in
  ""|sys/runtime|sys/runtime/*|"$ROOT/sys/runtime"|"$ROOT"/sys/runtime/*) ;;
  *) [ "${LEAN_HOME#/}" = "$LEAN_HOME" ] && LEAN_HOME="$ROOT/$LEAN_HOME"
     LEAN_REAL=$(realpath -m -- "$LEAN_HOME" 2>/dev/null || echo "$LEAN_HOME")
     # C656: never a folder inside Aurora's own (the data the owner keeps: usr/, sys/vault…), and only a folder that
     # holds exactly what sys_proofs_install.sh makes (elan/, workspace/, its marker)
     ODD=$(find "$LEAN_REAL" -mindepth 1 -maxdepth 1 ! -name elan ! -name workspace ! -name .installed-by-aurora 2>/dev/null | head -1)
     case "$LEAN_REAL/" in
       "$ROOT"/*) ok "$(t 'Lean tenuto: AURORA_LEAN_HOME è dentro la cartella di Aurora' 'Lean kept: AURORA_LEAN_HOME is inside Aurora'\''s folder'): $LEAN_HOME" ;;
       *) if [ -f "$LEAN_REAL/.installed-by-aurora" ] && [ ! -L "$LEAN_HOME" ] && [ -z "$ODD" ]; then
            run rm -rf "$LEAN_REAL"; ok "Lean + Mathlib ($LEAN_REAL)"
          elif [ -d "$LEAN_REAL" ]; then ok "$(t 'Lean tenuto, non installato da Aurora' 'Lean kept, not installed by Aurora'): $LEAN_HOME"; fi ;;
     esac ;;
esac
[ -d sys/runtime/lean ] && ok "$(t 'Lean + Mathlib (sys/runtime/lean) va con sys/runtime' 'Lean + Mathlib (sys/runtime/lean) goes with sys/runtime')"
[ -d sys/runtime/fenicsx ] && ok "$(t 'FEniCSx (sys/runtime/fenicsx) va con sys/runtime' 'FEniCSx (sys/runtime/fenicsx) goes with sys/runtime')"
# sudo: since U6 the runtime is the services' account's (sys_service_account), not the owner's to delete alone
# C1055: with choice 2 the .venv stays until the folder goes — the documents' unsealing below runs with its Python
# (removed here first, it failed with «Failed to find executable» and the sealed files stayed sealed for good)
for d in .venv sys/runtime; do
  [ "$CHOICE" = 2 ] && [ "$d" = .venv ] && continue
  if [ -e "$d" ]; then run sudo rm -rf "$ROOT/$d"; ok "$d"; fi
done
if [ -d sys/models ]; then
  SIZE=$(du -sh sys/models 2>/dev/null | cut -f1)
  DROP=n
  if [ "$CHOICE" = 2 ]; then DROP=y
  elif [ "$DRY" = 0 ]; then
    read -r -p "  $(t "Togliere anche i modelli ($SIZE)? Reinstallando si riscaricano. [s/N]" "Remove the models too ($SIZE)? A reinstall downloads them again. [y/N]") " M
    case "$M" in s|S|y|Y) DROP=y ;; esac
  fi
  if [ "$DROP" = y ]; then run rm -rf "$ROOT/sys/models"; ok "sys/models ($SIZE)"
  else ok "$(t 'modelli tenuti' 'models kept'): sys/models ($SIZE)"; fi
fi

if [ "$CHOICE" = 1 ]; then
  step "$(t 'Tenuti' 'Kept')"
  for d in .env sys/vault sys/status sys/plugins usr; do [ -e "$d" ] && ok "$d"; done
  echo "  $(t 'Per tornare: bash install.sh in questa cartella — è un aggiornamento: nessuna domanda, le scelte del .env restano.' 'To come back: bash install.sh in this folder — an update: no question asked, the choices in .env stay.')"
else
  step "$(t 'Dati e chiavi' 'Data and keys')"
  CRED=$(sudo head -c 512 sys/status/keys/aurora.sealed 2>/dev/null | head -1)   # Aurora's own key, sealed by systemd (N64)
  # C592 (audit F10): the marker is a file the services' account writes, and what it names is deleted with sudo and
  # handed to systemd — only a sealed credential's own name in root's folder, no «/» or «..» after it, never a link
  case "$CRED" in
    /etc/credstore.encrypted/aurora-*)
      case "${CRED#/etc/credstore.encrypted/}" in *[!A-Za-z0-9._-]*|*..*) CRED="" ;; esac
      if [ -n "$CRED" ] && [ -L "$CRED" ]; then CRED=""; fi ;;
    *) CRED="" ;;
  esac
  if [ -d /etc/aurora ]; then run sudo rm -rf /etc/aurora; ok "/etc/aurora"; fi
  if [ -d "$HOME/.config/aurora" ]; then run rm -rf "$HOME/.config/aurora"; ok "~/.config/aurora"; fi
  # usr/ holds the people's own documents (papers, projects, health): kept outside unless asked a third time
  if [ -d usr ]; then
    KEEPUSR="$HOME/Aurora-documenti-$(date +%Y%m%d-%H%M%S)"
    ANS=""
    [ "$DRY" = 0 ] && read -r -p "  $(t "usr/ (i vostri documenti, papers, progetti, salute) va in $KEEPUSR. Per cancellare anche quelli scrivi" "usr/ (your documents, papers, projects, health) goes to $KEEPUSR. To delete those too type") CANCELLA ANCHE I DOCUMENTI: " ANS
    if [ "$ANS" = "CANCELLA ANCHE I DOCUMENTI" ]; then warn "$(t 'anche usr/ verrà cancellata' 'usr/ will be deleted too')"
    else
      # N64: what is sealed in them (health, calendar, uploads) opened first, while Aurora's key still exists — after
      # the keys go it would never open again; the sealed key is the services' only: given to this one run by systemd
      if [ -n "$CRED" ]; then
        run sudo systemd-run --wait --pipe --quiet -p User=aurora -p Group=aurora -p "WorkingDirectory=$ROOT" \
          -p "LoadCredentialEncrypted=aurora-key:$CRED" "$ROOT/.venv/bin/python" sys/core/script/sys_unseal_export.py
      elif getent passwd aurora >/dev/null; then
        run sudo -u aurora -g aurora .venv/bin/python sys/core/script/sys_unseal_export.py
      fi
      # the documents become the owner's again before they leave (U6: they were the services' account's, which goes
      # away below — kept as they were, they would belong to nobody and stay unreadable)
      run sudo chown -R "$(id -un):$(id -gn)" "$ROOT/usr"
      run mv "$ROOT/usr" "$KEEPUSR"; ok "$(t 'documenti messi al sicuro in' 'documents kept in') $KEEPUSR"
    fi
  fi
  cd /
  run sudo rm -rf "$ROOT"; ok "$ROOT"
  if [ -n "$CRED" ] && sudo test -e "$CRED"; then run sudo rm -f "$CRED"; ok "$(t 'chiave di Aurora distrutta' 'Aurora key destroyed')"; fi
  # the services' own account (U6): its group, the owner's membership, its ACL on the folders above
  if getent passwd aurora >/dev/null; then
    for p in $(dirname "$ROOT") $(dirname "$(dirname "$ROOT")") "$HOME"; do
      [ -d "$p" ] && command -v setfacl >/dev/null && run sudo setfacl -x u:aurora "$p" 2>/dev/null
    done
    run sudo userdel aurora; ok "$(t 'account aurora tolto' 'account aurora removed')"
  fi
  if getent group aurora >/dev/null; then run sudo groupdel aurora; ok "$(t 'gruppo aurora tolto' 'group aurora removed')"; fi
  # the folder was the git clone: a clean installation starts from a new one (the owner's colleague, 9 Oct)
  echo "  $(t 'Per una installazione pulita:' 'For a clean installation:') git clone https://github.com/Soliton0382/A.U.R.O.R.A..git aurora && cd aurora && bash install.sh"
fi

step "$(t 'Lasciati al loro posto' 'Left in place')"
echo "  $(t 'i backup sul NAS; il driver NVIDIA e CUDA; i pacchetti apt installati per Aurora (ffmpeg, poppler-utils, caddy…): togli quelli che non usi con' 'the backups on the NAS; the NVIDIA driver and CUDA; the apt packages installed for Aurora (ffmpeg, poppler-utils, caddy…): remove those you do not use with') sudo apt remove …"
# the browsers keep the old key and the old WebUI (its service worker): after a new installation they must forget
# them (the owner's colleague, 9 Oct: only the background and the stars)
echo "  $(t 'nei browser e sul telefono: la vecchia chiave e la WebUI in cache. Dopo una nuova installazione, nel browser: impostazioni del sito → Cancella dati (o Ctrl+Shift+R), poi la nuova chiave API; sul telefono togli e rimetti l app.' 'in the browsers and on the phone: the old key and the cached WebUI. After a new installation, in the browser: site settings → Clear data (or Ctrl+Shift+R), then the new API key; on the phone remove and add the app again.')"
if [ "$DRY" = 1 ]; then echo; warn "$(t 'dry-run: niente è stato cambiato' 'dry-run: nothing was changed')"; fi
exit 0
