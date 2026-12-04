// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🧵 A user's filament spools (N180 phase A, prt_spools), in 🖨️ 3D printers: material, the vendor's filament profile,
// colour, grams left, RFID, the slot of the multi-material unit. Phase B assigns a spool to each part or layer range.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const FIELDS = [["material", "text"], ["profile", "text"], ["colour", "text"], ["hex", "text"], ["diameter", "number"],
  ["initial_g", "number"], ["remaining_g", "number"], ["slot", "number"], ["notes", "text"]];

function spoolForm(s, printers, done) {
  const f = el("form", "import");
  const inputs = {};
  for (const [k, type] of FIELDS) {
    const i = el("input"); i.type = type; i.name = k; i.value = s?.[k] ?? (k === "diameter" ? "1.75" : "");
    if (type === "number") i.step = "any";
    if (k === "material") i.required = true;
    inputs[k] = i;
    const row = el("label", "plug-field"); row.append(el("span", "", t(`spl.${k}`)), i); f.append(row);
  }
  const rfid = el("input"); rfid.type = "checkbox"; rfid.checked = !!s?.rfid;
  const r1 = el("label", "plug-field"); r1.append(el("span", "", t("spl.rfid")), rfid); f.append(r1);
  const pr = el("select");
  for (const p of [{ id: "", name: "—" }, ...printers]) { const o = el("option", "", p.name); o.value = p.id; pr.append(o); }
  pr.value = s?.printer || "";
  const r2 = el("label", "plug-field"); r2.append(el("span", "", t("spl.printer")), pr); f.append(r2);
  const go = el("button", "", s ? `💾 ${t("settings.save")}` : `➕ ${t("spl.add")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(go, out);
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const body = { rfid: rfid.checked, printer: pr.value };
    for (const [k, type] of FIELDS) {
      const v = inputs[k].value.trim();
      body[k] = type === "number" ? (v === "" ? null : Number(v)) : v;
    }
    if (body.initial_g === null) delete body.initial_g;
    if (body.remaining_g === null) delete body.remaining_g;
    try {
      await call(s ? `/v1/aurora/spools/${encodeURIComponent(s.id)}` : "/v1/aurora/spools",
        { method: s ? "PUT" : "POST", body: JSON.stringify(body) });
      await done();
    } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
  });
  return f;
}

export async function renderSpools(box, printers) {
  const draw = async () => {
    const { spools } = await call("/v1/aurora/spools");
    const rows = spools.map((s) => {
      const d = el("details", "report");
      const where = s.slot ? ` · ${t("spl.slot")} ${s.slot}` : "";
      const sum = el("summary", "", `🧵 ${s.material} ${s.colour || ""} · ${s.remaining_g}/${s.initial_g} g${where}${s.rfid ? " · RFID" : ""}`);
      if (s.hex) { const sw = el("span", "", " ●"); sw.style.color = s.hex; sum.append(sw); }
      const del = el("button", "", `🗑️ ${t("prt.remove")}`); del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm(t("spl.remove.q"))) return;
        await call(`/v1/aurora/spools/${encodeURIComponent(s.id)}`, { method: "DELETE" }); await draw();
      });
      d.append(sum, el("p", "muted", s.profile || ""), spoolForm(s, printers, draw), del);
      return d;
    });
    box.replaceChildren(el("h3", "setting-cat", `🧵 ${t("spl.title")}`), el("p", "muted", t("spl.hint")),
      ...(rows.length ? rows : [el("p", "muted", t("spl.none"))]), el("h4", "", t("spl.new")), spoolForm(null, printers, draw));
  };
  await draw();
}
