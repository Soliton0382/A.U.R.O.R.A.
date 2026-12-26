#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# Publish this installation's code to a separate clean folder that holds the git repository, so that the
# owner's working installation (vault, chats, keys, plugin settings, models) never meets git.
#
#   bash sys/core/script/dev_publish.sh /path/to/mirror                       # copy + checks, nothing committed
#   bash sys/core/script/dev_publish.sh /path/to/mirror --commit "message"    # + commit in the mirror
#   bash sys/core/script/dev_publish.sh /path/to/mirror --commit "message" --push
#
# What is copied: exactly the files git would publish from here (tracked + untracked not ignored by
# .gitignore). Files gone from here are removed from the mirror (its .git stays).
# Checks before any commit, each one stops the script:
#   - no forbidden path (vault, user files, status, logs, models, runtime, .env, keys, signatures, .claude);
#   - no file over 5 MB;
#   - no secret-looking string (private keys, API tokens);
#   - none of the owner's personal patterns, listed one regex per line in ~/.config/aurora/publish_deny.txt
#     (kept outside the repository on purpose: the list itself is personal);
#   - the mirror's code is the code the owner signed, byte for byte (C1116), before anything of it runs;
#   - every Python file compiles; the test suite passes on the mirror's code;
#   - each port (Aurora_mac, Aurora_windows: they live in the mirror only) builds from this code, its anchors found
#     once, and its platform tests pass (a moved line of the Linux code is caught here, not on a user's Mac).
set -euo pipefail
export LC_ALL=C                       # one byte order for sort and comm

# C1116: CODE is the tree this script runs from — publish.sh's verified copy (aurora-root verify --export), so that
# nothing the services' account can rewrite runs while publishing; SRC is the installation the files are taken from
CODE="$(cd "$(dirname "$0")/../../.." && pwd)"
SRC="${PUBLISH_SRC:-$CODE}"
SRC="$(cd "$SRC" && pwd)"
DST="${1:?mirror folder}"; shift
MSG=""; PUSH=0
while [ $# -gt 0 ]; do
  case "$1" in
    --commit) MSG="$2"; shift ;;
    --push) PUSH=1 ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
  shift
done
DST="$(realpath -m "$DST")"
[ "$DST" != "$SRC" ] || { echo "the mirror must be another folder"; exit 1; }
mkdir -p "$DST"
DENY="${AURORA_PUBLISH_DENY:-$HOME/.config/aurora/publish_deny.txt}"
LIST="$(mktemp)"; GITTMP="$(mktemp -d)"; trap 'rm -rf "$LIST" "$GITTMP"' EXIT

say() { echo -e "\e[1m$*\e[0m"; }
fail() { echo -e "\e[31mSTOP: $*\e[0m"; exit 1; }
# a script of the verified copy, on the installation's data (sys_config's INSTALL_ROOT)
run_signed() { local s="$1"; shift; INSTALL_ROOT="$SRC" "$SRC/.venv/bin/python" "$CODE/sys/core/script/$s" "$@"; }
[ "$CODE" = "$SRC" ] || echo "running from the copy as signed: $CODE"

say "== .env.example from the schema (never behind the settings)"
run_signed sys_env_sync.py --example

say "== dependencies: lock and known vulnerabilities"
[ "$SRC/requirements.lock" -nt "$SRC/requirements.txt" ] || fail "requirements.txt changed: regenerate requirements.lock (pip-compile --generate-hashes)"
if command -v pip-audit >/dev/null; then
  # N195 (owner, 23 Dec, after C1066): a vulnerability whose fix cannot be downloaded yet (none named, or named and
  # not on PyPI) waits — rechecked every day by sys_cve, it does not stop the publish; one with a fix out still stops
  # it. No network or any error: no exception at all, pip-audit decides alone (the safe side).
  read -r -a IGNORE <<< "$(run_signed sys_venv_cve.py --waiting-ignores 2>/dev/null || true)"
  [ "${#IGNORE[@]}" -gt 0 ] && echo "  waiting for a downloadable fix (rechecked daily, N195): ${IGNORE[*]//--ignore-vuln /}"
  pip-audit --disable-pip --require-hashes "${IGNORE[@]}" -r "$SRC/requirements.lock" || fail "known vulnerabilities above"
else
  echo "  pip-audit not installed: vulnerability scan skipped (pipx install pip-audit)"
fi

say "== files to publish (what .gitignore lets through)"
# a throw-away git directory reads .gitignore: the installation itself needs no repository. C1116: the signed
# .gitignore of the copy and nothing else (no nested one, no global one): the list is the owner's
git init -q --bare "$GITTMP"
git --git-dir="$GITTMP" --work-tree="$SRC" -c core.excludesFile=/dev/null ls-files --others \
  --exclude-from="$CODE/.gitignore" | sort -u > "$LIST"
echo "$(wc -l < "$LIST") files"

say "== forbidden paths"
# the installation's own folders too, not only through .gitignore (audit, 10 Nov: one line lost from it and the
# owner's house would have gone public): local/ anywhere, the owner's own plugins, the app's keys, the install log
if grep -nE '^(sys/(vault|status|logs|models|runtime|sandbox|https|deploy/systemd|tmp)/|usr/|tmp/|\.claude/|CLAUDE\.md$|\.venv|.*\.env$|.*\.sig$|.*MANIFEST\.json$|.*id_(ed25519|rsa|ecdsa).*|(.*/)?local/|sys/plugins/(local_|ha_)[^/]*/|sys/app/keys/|install\.log$)' "$LIST"; then
  fail "forbidden paths above: fix .gitignore"
fi

say "== the root holds only what belongs there"
# a stray file at the top (C306: «0.2.7», a command's error output, public for 4 days) stops the publish
stray=$(grep -v '/' "$LIST" | grep -vxE '\.dockerignore|\.env\.example|\.gitignore|CHANGELOG\.md|CITATION\.cff|LICENSE|NOTICE|THIRD_PARTY_NOTICES\.md|README(\.en)?\.md|SECURITY\.md|install\.sh|uninstall\.sh|pyproject\.toml|requirements\.(txt|lock)' || true)
[ -z "$stray" ] || fail "unexpected files at the root (take them away or add them to this list): $stray"

say "== plugins forged on this machine"
# written for this house, its devices' names in them (C508): public only once someone has looked and tracked them
while read -r f; do
  if grep -qs '"forged"' "$SRC/$f" && ! git -C "$DST" ls-files --error-unmatch "$f" >/dev/null 2>&1; then
    fail "a new forged plugin, not looked at yet: $f (.gitignore it, or read it and add it by hand)"
  fi
done < <(grep -E '^sys/plugins/[^/]+/plugin\.json$' "$LIST")

say "== copy to $DST"
rsync -a --files-from="$LIST" "$SRC/" "$DST/"
# the ports (Aurora_mac, Aurora_windows) are made in the mirror only: never removed from it here
(cd "$DST" && find . -type f -not -path './.git/*' -not -path './Aurora_mac/*' -not -path './Aurora_windows/*' | sed 's#^\./##' | sort) | comm -23 - "$LIST" | while read -r gone; do
  echo "  removed from the mirror: $gone"; rm -f -- "$DST/$gone"
done
find "$DST" -type d -empty -not -path "$DST/.git*" -not -path "$DST/Aurora_mac*" -not -path "$DST/Aurora_windows*" -delete

say "== the code as signed (C1116)"
# what was copied is what the owner signed: a file changed after the check, or code never signed (a forged plugin
# included, C1145), stops here — before the tests, the checks and the ports run any of it
run_signed dev_publish_signed.py "$DST" || fail "code not as signed above: sudo aurora-root sign (look at the list), then publish again"

say "== size"
big=$(cd "$DST" && find . -type f -not -path './.git/*' -size +5M)
[ -z "$big" ] || fail "files over 5 MB: $big"

say "== secrets"
if (cd "$DST" && grep -rnI -E 'BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{20}|github_pat_[A-Za-z0-9_]{20}|sk-ant-[A-Za-z0-9-]{10}|sk-[A-Za-z0-9]{32}|xox[bp]-[A-Za-z0-9-]{10}|AKIA[0-9A-Z]{16}|[0-9]{8,10}:AA[A-Za-z0-9_-]{30}' --exclude-dir=.git .); then
  fail "secret-looking strings above"
fi

say "== personal data ($DENY)"
if [ -s "$DENY" ]; then
  if (cd "$DST" && grep -rnI -i -E -f "$DENY" --exclude-dir=.git .); then fail "personal data above"; fi
  echo "none of $(grep -c . "$DENY") patterns found"
else
  echo "  no deny list: create $DENY (one regex per line: your name, e-mail, domain, home address, LAN addresses...)"
  [ -z "$MSG" ] || fail "a commit needs the personal-data check"
fi

say "== private data Aurora knows (masker terms, firewall devices)"
run_signed dev_privacy_scan.py "$DST" || fail "private data above (file:line, kind)"

say "== times of day in the documents (owner, 2026-10-14: «non ci sono orari nei documenti vero?»)"
"$SRC/.venv/bin/python" "$DST/sys/core/script/doc_times.py" --check || fail "times of day above: doc_times.py --fix, or <!-- schedule --> for a time Aurora is set to"
"$SRC/.venv/bin/python" "$DST/sys/core/script/doc_callmap.py" --check || fail "the call map above: python sys/core/script/doc_callmap.py, and every new file in docs/MODULE_MAP.md"

say "== code"
PY="$SRC/.venv/bin/python"
(cd "$DST" && "$PY" -m compileall -q sys/core sys/plugins >/dev/null) || fail "Python files that do not compile"
find "$DST" -name __pycache__ -type d -prune -exec rm -rf {} +
TESTS="$( (cd "$DST/sys/core" && PYTHONDONTWRITEBYTECODE=1 timeout 1800 "$PY" -m pytest -q -o addopts="" -p no:cacheprovider tests --ignore=tests/test_models_gpu.py) | tail -2)" \
  || { echo "$TESTS"; fail "tests failed on the mirror"; }
echo "$TESTS"
# The README badge carries the count just measured, in the source and in the mirror (it said 878 long after 1304)
PASSED="$(grep -oE '[0-9]+ passed' <<<"$TESTS" | tr -cd '0-9')" || fail "no «N passed» in the test summary"
for f in README.md README.en.md; do
  for d in "$SRC" "$DST"; do sed -i -E "s/badge\/tests-[0-9]+%20passed/badge\/tests-$PASSED%20passed/" "$d/$f"; done
done
echo "README badge: $PASSED passed"
# and the lines of code of what is published (doc_loc: the code's own, no bundled libraries, no ports' copies)
LOC="$(run_signed doc_loc.py "$DST" --badge)" || fail "no count of the lines of code"
for f in README.md README.en.md; do
  for d in "$SRC" "$DST"; do sed -i -E "s/badge\/code-[0-9]+k?%20lines/badge\/code-$LOC%20lines/" "$d/$f"; done
done
echo "README badge: $LOC lines of code"
find "$DST" -name __pycache__ -type d -prune -exec rm -rf {} +

say "== ports (built from this code, platform tests)"
PORTS="$(mktemp -d)"
for port in Aurora_mac Aurora_windows; do
  [ -f "$DST/$port/build.py" ] || { echo "  $port: not in the mirror"; continue; }
  (cd "$DST" && PYTHONDONTWRITEBYTECODE=1 "$PY" "$port/build.py" --test --out "$PORTS/$port" > "$PORTS/$port.log" 2>&1) \
    || { tail -20 "$PORTS/$port.log"; fail "$port does not build or its platform tests fail (log above)"; }
  echo "  $port: $(grep -o '^== rewrites ([0-9]*)' "$PORTS/$port.log" | tr -cd '0-9') rewrites applied," \
       "$(grep -E '^[.sF]+ +\[' "$PORTS/$port.log" | tr -cd '.' | wc -c) platform tests passed"
done
rm -r -- "$PORTS"
find "$DST" -name __pycache__ -type d -prune -exec rm -rf {} +

cd "$DST"
[ -d .git ] || { git init -q -b main; say "== new repository in $DST"; }
git add -A
say "== changes"
git status --short | head -40; echo "$(git status --short | wc -l) changed"
if [ -n "$MSG" ]; then
  git diff --cached --quiet && { echo "nothing to commit"; exit 0; }
  # «a && b» does not stop a «set -e» script: a refused commit (its signature) went on to push nothing and tag the
  # commit before (v0.2.18 on 13 Oct) — now it stops here
  # the commit's time is not the hour it was made (owner, 2026-10-14): the last 19:00 that is not in the future,
  # for the author and the committer (and the tag, made with the same variables by publish.sh)
  if [ -z "${GIT_COMMITTER_DATE:-}" ]; then
    if [ "$(date +%H)" -ge 19 ]; then AT="$(date +%Y-%m-%d)"; else AT="$(date -d yesterday +%Y-%m-%d)"; fi
    export GIT_AUTHOR_DATE="${AT}T19:00:00" GIT_COMMITTER_DATE="${AT}T19:00:00"
  fi
  git commit -q -m "$MSG" || fail "the commit was refused (its signature? the output above): nothing pushed, no tag"
  git log --oneline -1
  if [ "$PUSH" = 1 ]; then git push -u origin main; fi
else
  echo "(no commit: add --commit \"message\")"
fi
