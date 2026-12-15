#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# Blender for the 3D scenes of Aurora's videos (N184 step 3): optional, in sys/runtime/blender, nothing in apt or in
# the system. Without it the videos keep the flat animation (kno_story_3d says «Blender not installed»).
#   bash sys/core/script/sys_blender_install.sh                 download the official 5.3.0 tarball (~390 MB, 1.3 GB
#                                                                unpacked), checked by SHA-256 before it is unpacked
#   bash sys/core/script/sys_blender_install.sh FILE.tar.xz     the same tarball already on this machine (no network)
# Already there: only checked (its version, run as in the videos: background, factory settings).
# The SHA-256 is the one of the tarball installed on the first machine (13 Dec 2026); compared with blender.org's
# published checksum: not done yet (written in docs/COMPATIBILITY.md).
set -euo pipefail
cd "$(dirname "$0")/../../.."
D=sys/runtime/blender
VERSION=5.3.0
SHA256=dacb8264197a3f7fda6001285a5a506fc97ee943881261c2c3bd63c882f22e05
URL="https://download.blender.org/release/Blender5.3/blender-$VERSION-linux-x64.tar.xz"
if [ ! -x "$D/blender" ]; then
  mkdir -p sys/runtime/dl
  TAR=sys/runtime/dl/blender-$VERSION-linux-x64.tar.xz
  if [ -n "${1:-}" ]; then cp -f "$1" "$TAR.new"
  else curl -sSfL -o "$TAR.new" "$URL"; fi
  echo "$SHA256  $TAR.new" | sha256sum -c --quiet - || { mv -f "$TAR.new" "$TAR.rejected"; echo "Blender: SHA-256 diverso, non installato" >&2; exit 1; }
  mkdir -p "$D.new"
  tar -xJf "$TAR.new" -C "$D.new" --strip-components=1
  mv "$D.new" "$D"
  rm -f "$TAR.new"                                    # the tarball is not kept: 390 MB
fi
v=$(env -i PATH=/usr/bin:/bin HOME="$PWD/sys/runtime" CUDA_VISIBLE_DEVICES= "$D/blender" -b --factory-startup -noaudio --version 2>/dev/null | head -1)
case "$v" in "Blender $VERSION"*) echo "Blender: $v" ;; *) echo "Blender: non risponde ($v)" >&2; exit 1 ;; esac
