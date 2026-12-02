// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📻 The player's small helpers (moved out of dj_player.js: the module size rule): its modes, a time as m:ss, a
// track's shown name, its kind and icon, the rows before the playlist scrolls.
export const MODES = ["spectrum", "scope", "milk"];
export const PRESET_S = 14;                                   // a MilkDrop preset this long, then the next
export const mmss = (s) => (Number.isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "--:--");
export const nice = (name) => name.replace(/\.(mp3|wav|flac|ogg|m4a|aac|opus|webm)$/i, "").replace(/-\d{8}-\d{4}$/, "").replace(/[-_]+/g, " ");
export const kindOf = (it) => (it.song ? "song" : it.set ? "set" : it.kind === "mixes" ? "mix" : "mine");
export const ICON = { song: "🎤", set: "🎛️", mix: "💿", mine: "🎵" };
// rows shown before the playlist scrolls (owner, 27 Oct: «un massimo di X brani visualizzati in base a chi siamo sul
// cellulare (pwa o app) o browser»): the phone app, an installed PWA or a narrow screen 6; a computer's browser 12
export const ROWS = () => (/AuroraApp/.test(navigator.userAgent) || matchMedia("(display-mode: standalone)").matches
  || matchMedia("(max-width: 700px)").matches ? 6 : 12);
