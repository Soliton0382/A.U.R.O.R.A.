#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# Aurora Desktop on a computer without Aurora (N169, N177 F0): the system check, read only. It changes nothing.
#     sh check.sh                 the report, in plain words
#     sh check.sh --missing       only the missing system packages, resolved to this system's names, one per line
#     sh check.sh --unresolved    the needs for which this system's repositories offer no package (after apt update)
#     sh check.sh --facts         the facts install.sh records (KEY=value lines)
#     sh check.sh --address URL   also try to reach your Aurora (e.g. https://192.168.1.10:8443)
# Exit code: 0 supported and complete, 1 not supported, 2 supported but system packages missing.
set -u

# What the window needs (Qt 6.10 on xcb/Wayland, its browser) and the learning part will need (AT-SPI through the
# system's Python). Each need lists the names it has on Debian/Ubuntu/Mint releases, separated by «|»: the first one
# already installed satisfies it; otherwise the first one this system's apt knows is the one installed (owner, 30 Dec:
# on Mint «python3-venv non lo trovava ma 3.12-venv si»; Ubuntu 24.04 renamed libasound2 to libasound2t64). «@PY@» is
# the system Python's own version (e.g. 3.12). A «?» marks what only the learning part (AT-SPI) or the desktop notifications (notify-send) need: installed when the
# system offers it, a warning and not a stop when it does not. Nothing outside this list is ever installed.
NEEDS="python3-venv|python@PY@-venv python3-pip ?python3-gi ?gir1.2-atspi-2.0 ?at-spi2-core
libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xinerama0 libxcb-shape0
libxkbcommon-x11-0 libnss3 libnspr4 libegl1 libgl1 libgbm1 libfontconfig1 libdbus-1-3 libxcomposite1 libxdamage1
libxrandr2 libxkbfile1 libxshmfence1 libasound2t64|libasound2 ?libnotify-bin"

MODE=report
ADDR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --missing) MODE=missing ;;
    --unresolved) MODE=unresolved ;;
    --facts) MODE=facts ;;
    --address) shift; ADDR="${1:-}" ;;
    *) echo "uso: sh check.sh [--missing|--unresolved|--facts] [--address URL]" >&2; exit 64 ;;
  esac
  shift
done

ok=1
say() { [ "$MODE" = report ] && printf '%s\n' "$*"; return 0; }
bad() { say "❌ $*"; ok=0; }

# --- the operating system ---------------------------------------------------------------------------------------------
ID=""; VER=""; LIKE=""; NAME="?"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  ID="${ID:-}"; VER="${VERSION_ID:-}"; LIKE="${ID_LIKE:-}"; NAME="${PRETTY_NAME:-$ID $VER}"
fi
major=${VER%%.*}
case "$ID" in
  linuxmint) [ -n "$major" ] && [ "$major" -ge 21 ] 2>/dev/null && say "✅ Sistema: $NAME" || bad "Sistema: $NAME — serve Linux Mint 21 o più recente" ;;
  ubuntu)    [ -n "$major" ] && [ "$major" -ge 22 ] 2>/dev/null && say "✅ Sistema: $NAME" || bad "Sistema: $NAME — serve Ubuntu 22.04 o più recente" ;;
  debian)    [ -n "$major" ] && [ "$major" -ge 12 ] 2>/dev/null && say "✅ Sistema: $NAME" || bad "Sistema: $NAME — serve Debian 12 o più recente" ;;
  *) case " $LIKE " in
       *" ubuntu "*|*" debian "*) say "⚠️  Sistema: $NAME — derivato da Debian/Ubuntu, non provato" ;;
       *) bad "Sistema: $NAME — supportati: Linux Mint 21+, Ubuntu 22.04+, Debian 12+" ;;
     esac ;;
esac

ARCH=$(uname -m)
[ "$ARCH" = x86_64 ] && say "✅ Processore: $ARCH" || bad "Processore: $ARCH — serve x86_64 (64 bit)"

# Qt 6.10's wheels are built for glibc 2.34 or newer (manylinux_2_34)
GLIBC=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')
gmaj=${GLIBC%%.*}; gmin=${GLIBC#*.}; gmin=${gmin%%.*}
if [ -n "$GLIBC" ] && { [ "$gmaj" -gt 2 ] || { [ "$gmaj" -eq 2 ] && [ "$gmin" -ge 34 ]; }; } 2>/dev/null; then
  say "✅ glibc: $GLIBC"
else
  bad "glibc: ${GLIBC:-?} — serve 2.34 o più recente"
fi

PY=$(command -v python3 || true)
PYV=""
if [ -n "$PY" ] && "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  PYV=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  say "✅ Python: $("$PY" -c 'import platform; print(platform.python_version())') ($PY)"
else
  bad "Python 3.10 o più recente non trovato (python3)"
fi

SESSION="${XDG_SESSION_TYPE:-?}"; DESK="${XDG_CURRENT_DESKTOP:-?}"
case "$SESSION" in
  x11|wayland) say "✅ Desktop: $DESK su $SESSION" ;;
  *) say "⚠️  Desktop: nessuna sessione grafica in questo terminale ($SESSION): lancia il controllo dal desktop" ;;
esac

# --- the system packages, resolved to this system's names ---------------------------------------------------------------
installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "install ok installed"; }
# apt's own answer, in English whatever the desktop's language: a real candidate version, not «(none)»
offered() {
  c=$(LC_ALL=C apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2; exit}')
  [ -n "$c" ] && [ "$c" != "(none)" ]
}
MISSING=""; UNRESOLVED=""; OPTIONAL=""; HAVE=""
if command -v dpkg-query >/dev/null 2>&1 && command -v apt-cache >/dev/null 2>&1; then
  for need in $NEEDS; do
    opt=0; case "$need" in "?"*) opt=1; need=${need#?} ;; esac
    alts=$(printf '%s' "$need" | sed "s/@PY@/${PYV:-3}/g" | tr '|' ' ')
    got=""
    for a in $alts; do installed "$a" && { got=$a; break; }; done
    if [ -n "$got" ]; then HAVE="$HAVE $got"; continue; fi
    for a in $alts; do offered "$a" && { got=$a; break; }; done
    if [ -n "$got" ]; then MISSING="$MISSING $got"
    elif [ $opt -eq 1 ]; then OPTIONAL="$OPTIONAL $(printf '%s' "$alts" | tr ' ' '|')"
    else UNRESOLVED="$UNRESOLVED $(printf '%s' "$alts" | tr ' ' '|')"; fi
  done
else
  bad "dpkg/apt non trovati: non è un sistema Debian/Ubuntu/Mint"
fi

case "$MODE" in
  missing) for p in $MISSING; do echo "$p"; done; exit 0 ;;
  unresolved) for p in $UNRESOLVED; do echo "$p"; done; exit 0 ;;
  facts)
    VENVPKG=""
    for p in $HAVE $MISSING; do case "$p" in python3-venv|python3.*-venv) VENVPKG=$p ;; esac; done
    echo "OS_ID=$ID"; echo "OS_VERSION=$VER"; echo "PYTHON=$PY"; echo "PYTHON_VERSION=$PYV"
    echo "VENV_PACKAGE=$VENVPKG"; echo "SESSION=$SESSION"
    exit 0 ;;
esac
if [ -z "$MISSING$UNRESOLVED" ]; then
  say "✅ Pacchetti di sistema: tutti presenti"
else
  [ -z "$MISSING" ] || say "📦 Pacchetti di sistema da installare (nomi di questo sistema):$MISSING"
  [ -z "$UNRESOLVED" ] || say "📦 Non trovati nei repository (si riprova dopo «apt update»):$UNRESOLVED"
fi
[ -z "$OPTIONAL" ] || say "⚠️  Facoltativi (la parte che impara, le notifiche), non offerti da questo sistema:$OPTIONAL"

# --- your Aurora (optional) ---------------------------------------------------------------------------------------------
if [ -n "$ADDR" ]; then
  case "$ADDR" in
    https://*) ;;
    *) ADDR="https://$ADDR" ;;
  esac
  if command -v curl >/dev/null 2>&1; then
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "$ADDR/health" 2>/dev/null || true)
    case "$code" in
      200) say "✅ Aurora raggiungibile: $ADDR" ;;
      000|"") say "⚠️  Aurora non raggiungibile da qui: $ADDR (rete o certificato)" ;;
      *) say "⚠️  Aurora risponde con il codice $code: $ADDR" ;;
    esac
  else
    say "⚠️  curl non c'è: la raggiungibilità di Aurora non è controllata"
  fi
fi

[ $ok -eq 1 ] || { say ""; say "Questo computer non è supportato."; exit 1; }
[ -z "$MISSING$UNRESOLVED" ] || exit 2
exit 0
