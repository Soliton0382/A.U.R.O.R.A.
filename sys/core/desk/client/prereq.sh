#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# Aurora Desktop's system packages (N177 F1; owner, 30 Dec: «un installer completo che esegue la verifica del sistema
# operativo ed installa i pacchetti che servono»). Run by install.sh through sudo, once: it refreshes apt's lists, asks
# check.sh for this system's own names of the packages on its fixed list (python3-venv or python3.12-venv, libasound2t64
# or libasound2…), installs ONLY the missing ones from the system's repositories, and nothing else. It never runs pip,
# never touches Aurora's files, never changes a setting. Every exit says why (C1185: a silent exit after the password).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
fail() { echo "❌ $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || fail "prereq.sh va lanciato con sudo (lo fa install.sh)."
command -v apt-get >/dev/null 2>&1 || fail "apt-get non trovato."

rc=0; sh "$HERE/check.sh" >/dev/null 2>&1 || rc=$?        # 0 complete, 1 unsupported, 2 packages missing
[ "$rc" -ne 1 ] || { sh "$HERE/check.sh"; fail "sistema non supportato: non installo niente."; }
[ "$rc" -ne 0 ] || { echo "Pacchetti di sistema: già tutti presenti."; exit 0; }

export DEBIAN_FRONTEND=noninteractive
echo "🔄 Aggiorno l'elenco dei pacchetti (apt-get update)"
apt-get update || fail "apt-get update non è riuscito: controlla la rete o le sorgenti software, poi rilancia."

# resolved AFTER the update: a name the old lists did not know may be there now
MISSING=$(sh "$HERE/check.sh" --missing)
UNRES=$(sh "$HERE/check.sh" --unresolved)
[ -z "$UNRES" ] || echo "⚠️  Questo sistema non offre nessuno di questi nomi:" $UNRES "(lo segnalo; continuo con il resto)"
if [ -z "$MISSING" ]; then
  [ -n "$UNRES" ] || { echo "Pacchetti di sistema: già tutti presenti."; exit 0; }
  fail "niente da installare, ma mancano:" $UNRES
fi
for p in $MISSING; do                                     # only names produced by check.sh's own list
  case "$p" in *[!a-z0-9.+-]*) fail "nome di pacchetto rifiutato: $p" ;; esac
done
echo "📦 Installo dai repository del sistema:" $MISSING
# shellcheck disable=SC2086
apt-get install -y --no-install-recommends $MISSING || fail "apt-get install non è riuscito (vedi sopra)."
[ -z "$UNRES" ] || fail "installati gli altri, ma mancano ancora:" $UNRES
echo "✅ Pacchetti di sistema installati."
