// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🖥️ A run on the desktop, followed over the conversation like a video (owner, 2 Dec: «la barra come quella per la
// generazione dei media … e poi in chat viene indicato da Aurora il risultato»; PRED_N157_BAR 135fc26d). It shows only
// what root filtered (the step, how many, its name) and the procedure's id; the result comes as its own card.
import { call } from "../api.js";
import { bus } from "../bus.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const IDLE_MS = 15000, BUSY_MS = 2000;

export function deskBar(messages) {
  const bar = el("div", "video-progress desk-progress hidden");
  messages.before(bar);
  let busy = false, thinking = false, timer = null, refused = false;
  const tick = async () => {
    timer = null;
    if (!document.hidden && !refused) {
      let s = null;
      try { s = await call("/v1/aurora/desk/now"); } catch (e) { if (e.status === 401 || e.status === 403) refused = true; }
      busy = !!s?.busy;
      bar.classList.toggle("hidden", !busy);
      if (busy) draw(bar, s);
    }
    if (!refused) timer = setTimeout(tick, busy || thinking ? BUSY_MS : IDLE_MS);
  };
  bus.on("thinking", ({ active }) => {             // a run of the chat may ask the desktop: look closer meanwhile
    thinking = active;
    if (active && timer) { clearTimeout(timer); timer = setTimeout(tick, BUSY_MS); }
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && timer) { clearTimeout(timer); tick(); }
  });
  tick();
}

function draw(bar, s) {
  const of = Number.isInteger(s.of) && s.of > 0 ? s.of : 0;
  const step = Number.isInteger(s.step) ? Math.min(s.step, of || s.step) : 0;
  const line = s.state === "waiting"
    ? t("chat.desk_waiting", { title: s.title })
    : of ? t("chat.desk_step", { title: s.title, step, of, name: s.name || "" })
      : t("chat.desk_starting", { title: s.title });
  const fill = el("div", "video-fill");
  fill.style.width = `${of ? Math.round(100 * step / of) : 0}%`;
  const track = el("div", "video-track");
  track.append(fill);
  bar.replaceChildren(el("div", "", line), track);
}
