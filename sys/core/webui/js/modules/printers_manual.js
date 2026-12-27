// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📘 The printer's manual (prt_manual): its link, «Leggi il manuale» (downloaded, read — OCR when its pages are
// pictures —, the maintenance checks proposed with the manual's own words and page), the chosen ones added as the
// printer's own checks. An interval only when the manual writes one.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t, lang } from "../i18n.js";

export function manualBox(base, onAccepted) {
  const box = el("div", "prt-manual");
  const url = el("input"); url.type = "url"; url.placeholder = "https://…/manual.pdf"; url.className = "prt-manual-url";
  const out = el("div");
  const btn = (label, fn) => { const b = el("button", "", label); b.type = "button"; b.addEventListener("click", async () => { b.disabled = true; try { await fn(); } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); } b.disabled = false; }); return b; };
  let timer = null;
  const draw = (m) => {
    url.value = m.url || "";
    if (m.reading) {
      out.replaceChildren(el("p", "muted", `⏳ ${t("man.reading")}`));
      clearTimeout(timer); timer = setTimeout(async () => draw(await call(`${base}/manual`)), 4000);
      return;
    }
    if (m.status === "error") { out.replaceChildren(el("p", "error", t("man.error", { e: m.error }))); return; }
    if (m.status !== "read") { out.replaceChildren(); return; }
    const it = lang.startsWith("it");
    const rows = (m.proposals || []).map((p) => {
      const b = el("input"); b.type = "checkbox"; b.checked = true; b.dataset.key = p.key;
      const lab = el("label", "prt-manual-row");
      const every = p.every_h ? t("man.every_h", { h: p.every_h }) : p.every_prints ? t("man.every_prints", { n: p.every_prints }) : t("man.no_interval");
      lab.append(b, el("strong", "", ` ${it ? p.it : p.en}`), el("span", "muted", ` · ${every}${p.page ? ` · p. ${p.page}` : ""}`),
        el("q", "prt-manual-quote", p.quote));
      return lab;
    });
    const head = el("p", "muted", t("man.read", { pages: m.pages, n: (m.proposals || []).length }));
    const accept = btn(`➕ ${t("man.accept")}`, async () => {
      const keys = [...out.querySelectorAll("input[data-key]")].filter((x) => x.checked).map((x) => x.dataset.key);
      onAccepted(await call(`${base}/manual/accept`, { method: "POST", body: JSON.stringify({ keys }) }));
    });
    out.replaceChildren(head, ...rows, ...(rows.length ? [accept] : [el("p", "muted", t("man.none"))]));
  };
  const save = btn(`💾 ${t("man.save")}`, async () => draw(await call(`${base}/manual`, { method: "PUT", body: JSON.stringify({ url: url.value.trim() }) })));
  const read = btn(`📘 ${t("man.read_btn")}`, async () => {
    await call(`${base}/manual`, { method: "PUT", body: JSON.stringify({ url: url.value.trim() }) });
    draw(await call(`${base}/manual/read`, { method: "POST" }));
  });
  const label = el("label", "field"); label.append(el("span", "", t("man.link")), url);
  box.append(el("h4", "", `📘 ${t("man.title")}`), label, save, read, el("p", "muted", t("man.hint")), out);
  call(`${base}/manual`).then(draw).catch(() => {});
  return box;
}
