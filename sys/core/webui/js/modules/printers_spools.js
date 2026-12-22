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

// «🔄 Leggi dalla stampante» (owner, 20 Dec): the multi-material unit's slots read now from each printer, the spools
// updated by the server (prt_spools.sync); what happened said per printer.
function readBar(draw, said) {
  const bar = el("div", "");
  const go = el("button", "", t("spl.sync")); go.type = "button";
  const out = el("p", "result", said.text || "");
  go.addEventListener("click", async () => {
    go.disabled = true; out.className = "result"; out.textContent = "…";
    try {
      const { printers: got } = await call("/v1/aurora/spools/sync", { method: "POST", body: "{}" });
      const lines = got.map((p) => {
        if (!p.ok) return t("spl.sync.fail", { p: p.name, m: p.error });
        if (!p.slots) return t("spl.sync.nounit", { p: p.name });
        const r = p.spools || {}; const n = (k) => (r[k] || []).length;
        const u = p.usage ? ` · ${t("spl.usage.done", { c: p.usage.counted.length, n: p.usage.not_counted.length })}` : "";
        return t("spl.sync.done", { p: p.name, n: p.slots.length, k: n("kept"), a: n("assigned"), c: n("created"),
          f: n("freed"), u: n("unknown") }) + u;
      });
      said.text = lines.join(" · ");
      await draw();                                       // the bar is drawn again with what was said
    } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; go.disabled = false; }
  });
  bar.append(go, el("p", "muted", t("spl.sync.hint")), out);
  return bar;
}

// the prints already looked at (prt_usage): which were taken off the spools, which not and why
async function usageList() {
  const d = el("details", "report");
  try {
    const { prints } = await call("/v1/aurora/spools/usage");
    d.append(el("summary", "", t("spl.usage.title", { c: prints.filter((x) => x.counted).length,
      n: prints.filter((x) => !x.counted).length })));
    const ul = el("ul", "");
    for (const x of prints.slice(0, 50)) {
      const g = Object.values(x.spools || {}).reduce((a, b) => a + b, 0);
      ul.append(el("li", x.counted ? "" : "muted", x.counted
        ? `✅ ${x.name} · ${g.toFixed(1)} g · ${t(`spl.how.${x.how}`, { p: Math.round((x.fraction ?? 1) * 100) })}`
        : `➖ ${x.name} · ${t(`spl.why.${x.why}`)}`));
    }
    d.append(ul);
  } catch { d.hidden = true; }
  return d;
}

export async function renderSpools(box, printers) {
  const said = { text: "" };
  const draw = async () => {
    const { spools } = await call("/v1/aurora/spools");
    const rows = spools.map((s) => {
      const d = el("details", "report");
      const where = s.slot ? ` · ${t("spl.slot")} ${s.slot}` : "";
      const up = s.updated?.kind ? ` (${t(`spl.upd.${s.updated.kind}`, { name: s.updated.name || "" })})` : "";
      const sum = el("summary", "", `🧵 ${s.material} ${s.colour || ""} · ${s.remaining_g}/${s.initial_g} g${up}${where}${s.rfid ? " · RFID" : ""}`);
      if (s.hex) { const sw = el("span", "", " ●"); sw.style.color = s.hex; sum.append(sw); }
      const del = el("button", "", `🗑️ ${t("prt.remove")}`); del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm(t("spl.remove.q"))) return;
        await call(`/v1/aurora/spools/${encodeURIComponent(s.id)}`, { method: "DELETE" }); await draw();
      });
      d.append(sum, el("p", "muted", s.profile || ""), spoolForm(s, printers, draw), del);
      return d;
    });
    const list = el("div", "prt-scroll");                 // a long list scrolls inside, never the page (owner, 20 Dec)
    list.append(...(rows.length ? rows : [el("p", "muted", t("spl.none"))]));
    box.replaceChildren(el("h3", "setting-cat", `🧵 ${t("spl.title")}`), el("p", "muted", t("spl.hint")),
      readBar(draw, said), list, await usageList(), el("h4", "", t("spl.new")), spoolForm(null, printers, draw));
  };
  await draw();
}
