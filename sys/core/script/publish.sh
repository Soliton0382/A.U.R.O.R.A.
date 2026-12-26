#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# One command to publish (owner, 2026-10-08: «con un comando solo si firma e si pubblica»): the code of conduct signed
# when the code changed (sudo asks the password once), the mirror checked and committed (dev_publish.sh: paths,
# secrets, personal data, tests, the ports built), pushed; with --release also a version: CHANGELOG.md and
# pyproject.toml, a signed tag pushed — GitHub makes the release from it (.github/workflows/release.yml) and runs the
# ports on a real Mac and Windows (ports.yml).
#
#   bash sys/core/script/publish.sh "message"                     # sign + publish + push
#   bash sys/core/script/publish.sh "message" --release 0.2.0     # + version 0.2.0, tag v0.2.0, the GitHub release
#   bash sys/core/script/publish.sh "message" --no-push           # commit in the mirror only
#   bash sys/core/script/publish.sh --check                        # copy and checks, nothing signed or committed
#
# Run it as yourself, not with sudo: the mirror and its git keys are yours; only the signature needs root.
# C1116 (owner, 27 Dec): nothing of the folder runs as you unless it is as signed, and then from a copy of the very
# bytes checked (aurora-root verify --export, a private temporary folder): the services' account can write the
# folder, never the copy. A release's new version is signed here too (one more «s»), no signature needed afterwards.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/../../.." && pwd)"
MIRROR="${AURORA_PUBLISH_MIRROR:-$(dirname "$SRC")/Aurora_git}"
PY="$SRC/.venv/bin/python"
# C556: the folder's bytecode is the services' to write: the owner's Python keeps its own, never loads theirs
export PYTHONPYCACHEPREFIX="${XDG_CACHE_HOME:-$HOME/.cache}/aurora-pycache"
ROOTCMD=/usr/local/sbin/aurora-root
CODE="$SRC"; EXPORT=""; AGENT=0
cleanup() {
  [ -z "${KEEP:-}" ] || restore          # a failure before the commit leaves no version half made
  [ -z "$EXPORT" ] || rm -rf -- "$EXPORT"
  [ "$AGENT" = 0 ] || ssh-agent -k >/dev/null
}
trap cleanup EXIT
# C1116: a fresh copy of the code as signed, CODE pointed at it; 1 when the folder is not as signed (nothing copied).
# Before aurora-root exists (the first time) the folder itself, as before.
fresh() {
  [ -x "$ROOTCMD" ] || { CODE="$SRC"; return 0; }
  [ -z "$EXPORT" ] || rm -rf -- "$EXPORT"
  EXPORT="$(mktemp -d "${TMPDIR:-/tmp}/aurora-publish.XXXXXX")"
  if "$ROOTCMD" verify --export "$EXPORT" >/dev/null; then CODE="$EXPORT"; return 0; fi
  rm -rf -- "$EXPORT"; EXPORT=""; CODE="$SRC"; return 1
}
MSG=""; RELEASE=""; PUSH=1; CHECK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --release) RELEASE="${2#v}"; shift ;;
    --no-push) PUSH=0 ;;
    --check) CHECK=1 ;;
    --mirror) MIRROR="$2"; shift ;;
    -*) echo "unknown option $1"; exit 2 ;;
    *) MSG="$1" ;;
  esac
  shift
done
say() { echo -e "\e[1m$*\e[0m"; }
[ "$(id -u)" != 0 ] || { echo "run it as yourself, not with sudo (sudo is asked only for the signature)"; exit 2; }
[ -d "$MIRROR/.git" ] || { echo "no mirror at $MIRROR (AURORA_PUBLISH_MIRROR or --mirror)"; exit 2; }
if [ "$CHECK" = 1 ]; then                # C556: the checks run the folder's code as the owner: only as signed
  fresh || { "$ROOTCMD" verify || true; echo "sign first (sudo aurora-root sign), then --check"; exit 2; }
  PUBLISH_SRC="$SRC" bash "$CODE/sys/core/script/dev_publish.sh" "$MIRROR"
  exit $?
fi
[ -n "$MSG" ] || { echo 'a message: publish.sh "what changed"'; exit 2; }

# The commit, the tag and the two pushes all use the git SSH key: its passphrase asked once here (kept in the agent
# for an hour), not four times (owner, 2026-10-14: «almeno 4/5 volte quando lancio il comando»).
KEY="$(git -C "$MIRROR" config user.signingkey || true)"
KEY="${KEY%.pub}"
if [ -n "$KEY" ] && [ -f "$KEY" ]; then
  if [ -z "${SSH_AUTH_SOCK:-}" ]; then eval "$(ssh-agent -s)" >/dev/null; AGENT=1; fi
  ssh-add -l >/dev/null 2>&1 || ssh-add -t 3600 "$KEY" || { echo "the SSH key was not unlocked"; exit 2; }
fi

say "== the languages"
# N181: every interface language aligned to English by itself — only what is new or changed, by the local model, at
# most LANG_LIMIT keys each time (a backlog goes on at the next publish; English is shown meanwhile). Run only when the
# folder is as signed (C556): its code runs as the owner; the files it writes are signed in the next step.
if [ "${PUBLISH_LANGUAGES:-1}" = 1 ] && fresh; then
  INSTALL_ROOT="$SRC" "$PY" "$CODE/sys/core/script/i18n_align.py" --limit "${LANG_LIMIT:-400}" | sed 's/^/  /' \
    || echo "  the languages were not aligned (English is shown where they lag): publishing anyway"
else
  echo "  skipped: the folder is not as signed (or PUBLISH_LANGUAGES=0); next publish"
fi

# C556: asked to root's copy with the system's Python (no sudo), never to the folder's own code: until the owner has
# seen the list and signed, nothing of the folder runs as him
conduct() {
  say "== the code of conduct"
  if [ -x "$ROOTCMD" ]; then
    if STATE="$("$ROOTCMD" verify)"; then echo "  nothing changed since the last signature"
    else
      echo "$STATE" | sed 's/^/  /'
      sudo "$ROOTCMD" sign               # root signs (sys_root.py, 9 Nov): the list of what changed, then «s»
      "$ROOTCMD" verify >/dev/null || { echo "  the code is not as signed: nothing published"; exit 2; }
    fi
  else                                   # the first time: the setup, from Aurora's folder
    sudo /usr/bin/python3 -I "$SRC/sys/core/script/sys_root.py" setup
  fi
}
conduct

KEEP=""
restore() {
  [ -n "$KEEP" ] || return 0
  cp "$KEEP/pyproject.toml" "$SRC/"
  if [ -f "$KEEP/CHANGELOG.md" ]; then cp "$KEEP/CHANGELOG.md" "$SRC/"; else rm -f -- "$SRC/CHANGELOG.md"; fi
  echo "pyproject.toml and CHANGELOG.md put back: the same command can be run again"
}
if [ -n "$RELEASE" ]; then
  say "== version $RELEASE"
  KEEP="$(mktemp -d)"
  cp "$SRC/pyproject.toml" "$KEEP/"
  [ ! -f "$SRC/CHANGELOG.md" ] || cp "$SRC/CHANGELOG.md" "$KEEP/"
  fresh || { echo "  the code is not as signed: nothing published"; exit 2; }
  INSTALL_ROOT="$SRC" "$PY" "$CODE/sys/core/script/dev_changelog.py" "$MIRROR" "$RELEASE" "$MSG"
  conduct                                # C1116: pyproject.toml's new version signed now, published only as signed
fi

say "== publish"
# one time for the commit and the tag: the last 19:00 not in the future, never the hour of work (owner, 2026-10-14)
if [ "$(date +%H)" -ge 19 ]; then AT="$(date +%Y-%m-%d)"; else AT="$(date -d yesterday +%Y-%m-%d)"; fi
export GIT_AUTHOR_DATE="${AT}T19:00:00" GIT_COMMITTER_DATE="${AT}T19:00:00"
ARGS=(--commit "$MSG")
[ "$PUSH" = 0 ] || ARGS+=(--push)
fresh || { echo "  the code is not as signed: nothing published"; exit 2; }
PUBLISH_SRC="$SRC" bash "$CODE/sys/core/script/dev_publish.sh" "$MIRROR" "${ARGS[@]}"
KEEP=""

if [ -n "$RELEASE" ]; then
  say "== tag v$RELEASE (signed)"
  git -C "$MIRROR" tag -s "v$RELEASE" -m "Aurora v$RELEASE"
  git -C "$MIRROR" -c gpg.ssh.allowedSignersFile="$MIRROR/sys/core/config/allowed_signers" verify-tag "v$RELEASE"
  if [ "$PUSH" = 1 ]; then
    git -C "$MIRROR" push origin "v$RELEASE"
    echo "GitHub makes the release now (Actions → Release); the ports run on a real Mac and Windows (Actions → Ports)"
  fi
fi
say "== done"
