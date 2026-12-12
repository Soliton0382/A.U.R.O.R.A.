// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 😴 Nanna (N183, owner 6 Dec 2026: «un pulsante per metterla a nanna così se serve usare le GPU per altri scopi
// passiamo da lì»): at the top of 📊 Status the admin puts Aurora to sleep (the reasoner and the encoder off, the GPUs
// free for another program) and wakes her. The state comes from GET /v1/aurora/sleep: since when, the units stopped,
// each GPU's free memory and what the sleep freed; while a sleep or a wake is going the box asks again every 3 s.
import { call } from "../api.js";
import { clock, el } from "../dom.js";
import { t } from "../i18n.js";

const gb = (mib) => (mib / 1024).toFixed(1);

function message(e) {
  try { return JSON.parse(e.message); } catch { return e.message; }
}

export function sleepBox() {
  const box = el("div", "sleep-box");
  let timer = null;

  async function draw() {
    clearTimeout(timer);
    let s;
    try { s = await call("/v1/aurora/sleep"); } catch { box.replaceChildren(); return; }
    const head = el("div", "sleep-head");
    head.append(el("strong", "", `${s.asleep ? "😴" : "☀️"} ${t(s.asleep ? `sleep.phase.${s.phase}` : "sleep.awake")}`));
    if (s.since) head.append(el("span", "muted", t("sleep.since", { at: clock(s.since) })));
    const btn = el("button", s.asleep ? "approve" : "", s.asleep ? `🌅 ${t("sleep.wake")}` : `😴 ${t("sleep.sleep")}`);
    btn.type = "button";
    btn.disabled = !!s.working;
    btn.addEventListener("click", async () => {
      if (!confirm(t(s.asleep ? "sleep.confirm_wake" : "sleep.confirm_sleep"))) return;
      btn.disabled = true;
      try {
        await call(s.asleep ? "/v1/aurora/wake" : "/v1/aurora/sleep", { method: "POST", body: "{}", quiet: true });
      } catch (e) { alert(`⚠️ ${message(e)}`); }
      draw();
    });
    head.append(btn);
    const rows = [head, el("p", "muted", t(s.asleep ? "sleep.hint_asleep" : "sleep.hint"))];
    if (s.working) rows.push(el("p", "", `⏳ ${t(s.asleep && s.phase !== "falling" ? "sleep.waking" : "sleep.falling")}`));
    if (s.gpus?.length) {
      rows.push(el("div", "sleep-gpus", s.gpus.map((g) => {
        const freed = s.freed_mib?.[String(g.index)];
        return t("sleep.gpu", { i: g.index, free: gb(g.free_mib), total: gb(g.total_mib) })
          + (freed > 0 ? ` (${t("sleep.freed", { gb: gb(freed) })})` : "");
      }).join(" · ")));
    }
    if (s.stopped?.length) rows.push(el("div", "muted", t("sleep.stopped", { units: s.stopped.join(", ") })));
    for (const e of s.errors || []) rows.push(el("p", "error", `⚠️ ${e}`));
    if (s.stuck) rows.push(el("p", "error", `⚠️ ${t("sleep.stuck")}`));
    const w = s.last_wake;
    if (!s.asleep && w) {
      rows.push(el("div", w.healthy ? "muted" : "error", t(w.healthy ? "sleep.woke_ok" : "sleep.woke_bad",
        { at: clock(w.at), level: t(`status.level.${w.health?.level || "warn"}`) })));
      for (const e of w.errors || []) rows.push(el("p", "error", `⚠️ ${e}`));
    }
    box.replaceChildren(...rows);
    if (s.working) timer = setTimeout(draw, 3000);
  }

  box.draw = draw;
  return box;
}
