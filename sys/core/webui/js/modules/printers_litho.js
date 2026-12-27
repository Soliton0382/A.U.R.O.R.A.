// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🖼️ A photo made into a lithophane (N191, prt_lithophane): the photo, the plate's width and its two thicknesses;
// the model joins the user's 3D models as their own design and prints from there.
import { call } from "../api.js";
import { el, toBase64 } from "../dom.js";
import { t } from "../i18n.js";

export function lithoForm(done) {
  const box = el("details", "prt-litho");
  box.append(el("summary", "", `🖼️ ${t("litho.title")}`));
  const file = el("input"); file.type = "file"; file.accept = "image/*";
  const num = (v, min, max, step) => { const x = el("input"); x.type = "number"; x.value = v; x.min = min; x.max = max; x.step = step; return x; };
  const width = num(100, 20, 250, 1), thin = num(0.8, 0.4, 5, 0.1), thick = num(3, 1, 10, 0.1);
  const row = (label, input) => { const l = el("label", "field"); l.append(el("span", "", label), input); return l; };
  const out = el("p", "muted");
  const go = el("button", "", `🖼️ ${t("litho.make")}`); go.type = "button";
  go.addEventListener("click", async () => {
    const f = file.files?.[0];
    if (!f) return;
    go.disabled = true; out.className = "muted"; out.textContent = t("litho.making");
    try {
      const r = await call("/v1/aurora/models3d/lithophane", { method: "POST", body: JSON.stringify({
        name: f.name.replace(/\.[^.]+$/, ""), data: await toBase64(f), width_mm: Number(width.value),
        thin_mm: Number(thin.value), thick_mm: Number(thick.value) }) });
      out.className = "ok";
      out.textContent = `✅ ${t("litho.done", { w: r.facts.width_mm, h: r.facts.height_mm })}`;
      await done();
    } catch (e) { out.className = "error"; out.textContent = t("ev.error", { m: e.message }); }
    go.disabled = false;
  });
  box.append(el("p", "muted", t("litho.hint")), file, row(t("litho.width"), width), row(t("litho.thin"), thin),
    row(t("litho.thick"), thick), go, out);
  return box;
}
