// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🖨️ A print job from a project's model (N180 phase B, prt_job): each part with a spool of yours and a role (the
// infill follows it), the nozzle and the process, optionally a colour change at a height; «Affetta» runs the slicer,
// then the slicer's time, grams per spool and layers; «Scarica per chiavetta» (G-code and a sheet, no printer needed),
// «Invia alla stampante» (only to a printer of yours this server reaches: uploaded, then an approval card).
import { call } from "../api.js";
import { el } from "../dom.js";
import { lang, t } from "../i18n.js";

const enc = encodeURIComponent;
const spoolName = (s) => `${s.material} ${s.colour || ""}`.trim() + (s.slot ? ` · slot ${s.slot}` : "");
const hm = (s) => { const m = Math.round((s || 0) / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; };

function select(options, value) {
  const s = el("select");
  for (const [v, label] of options) { const o = el("option", "", label); o.value = v; s.append(o); }
  if (value !== undefined) s.value = value;
  return s;
}

function field(label, input) {
  const row = el("label", "plug-field");
  row.append(el("span", "", label), input);
  return row;
}

function roleText(role, table) {
  const r = table[role] || {};
  const keys = Object.keys(r);
  if (!keys.length) return t("pj.role_process");
  return keys.map((k) => `${t(`pj.k.${k}`)} ${r[k].value}${k === "density" ? " %" : ""}`).join(", ")
    + (keys.some((k) => r[k].source.startsWith("default")) ? ` — ${t("pj.not_measured")}` : "");
}

function result(box, name, job, printers) {
  box.replaceChildren();
  const st = job.stats || {};
  const model = (st.filaments || []).reduce((a, f) => a + (f.model_g || 0), 0);
  box.append(el("p", "", t("pj.result", { time: hm(st.time_s), g: st.weight_g, layers: st.layers,
    purge: Math.round(((st.weight_g || 0) - model) * 100) / 100 })));
  const ul = el("ul", "prj-print-parts");
  for (const f of job.filaments) ul.append(el("li", "", `T${f.t}: ${spoolName(f.spool)} — ${f.weight_g} g (${f.preset})`));
  for (const p of job.parts) ul.append(el("li", "muted", `${p.name}: ${p.role}, ${p.weight_g ?? "?"} g`));
  box.append(ul);
  for (const w of job.warnings || []) box.append(el("p", "error", `⚠️ ${w}`));
  const usb = el("a", "button approve", t("pj.usb"));
  usb.href = `/v1/aurora/projects/${enc(name)}/jobs/${enc(job.id)}/usb.zip?lang=${lang.startsWith("it") ? "it" : "en"}`;
  usb.download = job.file.replace(/\.gcode$/, ".zip");
  box.append(usb);
  const reach = printers.filter((p) => p.reachable);
  if (!reach.length) { box.append(el("p", "muted", t("pj.no_printer"))); return; }
  const which = select(reach.map((p) => [p.id, p.name]));
  const send = el("button", "", t("pj.send")); send.type = "button";
  const said = el("p", "result");
  send.addEventListener("click", async () => {
    send.disabled = true; said.textContent = t("pj.sending"); said.className = "result";
    try {
      const r = await call(`/v1/aurora/projects/${enc(name)}/jobs/${enc(job.id)}/send`,
        { method: "POST", body: JSON.stringify({ printer: which.value }) });
      said.textContent = t("prt.start.asked", { id: r.approval });
    } catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
    send.disabled = false;
  });
  box.append(field(t("pj.printer"), which), send, said);
}

export function jobForm(name, model) {
  const box = el("div", "prj-print-job");
  const base = `/v1/aurora/projects/${enc(name)}/cad/${enc(model)}/job`;
  call(base).then((o) => {
    if (!o.slicer.ok) box.append(el("p", "error", `${t("pj.no_slicer")} (${o.slicer.why})`));
    if (!o.spools.length) { box.append(el("p", "muted", t("pj.no_spools"))); return; }
    const nozzles = Object.keys(o.presets).sort();
    if (!nozzles.length) { box.append(el("p", "error", t("pj.no_presets"))); return; }
    const noz = select(nozzles.map((n) => [n, `${n} mm`]), nozzles.includes("0.4") ? "0.4" : nozzles[0]);
    const proc = el("select");
    const fillProc = () => {
      const list = o.presets[noz.value].process;
      proc.replaceChildren(...list.map((p) => { const x = el("option", "", p); x.value = p; return x; }));
      const std = list.find((p) => /Standard/.test(p)); if (std) proc.value = std;
    };
    noz.addEventListener("change", fillProc); fillProc();
    const spools = [["", "—"], ...o.spools.map((s) => [s.id, spoolName(s)])];
    const roles = Object.keys(o.roles).map((r) => [r, t(`pj.role.${r}`)]);
    const rows = o.parts.map((p) => {
      const on = el("input"); on.type = "checkbox"; on.checked = true;
      const sp = select(spools, o.spools[0].id);
      const role = select(roles, "estetica");
      const why = el("span", "muted", roleText("estetica", o.roles));
      role.addEventListener("change", () => { why.textContent = roleText(role.value, o.roles); });
      const row = el("div", "prj-print-row");
      row.append(on, el("strong", "", ` ${p.sign} · ${p.name || p.file} `), sp, role, why);
      return { p, on, sp, role, row };
    });
    const z = el("input"); z.type = "number"; z.step = "0.1"; z.min = "0"; z.placeholder = "mm";
    const zs = select(spools, "");
    const go = el("button", "", t("pj.slice")); go.type = "button"; go.disabled = !o.slicer.ok;
    const out = el("div", "prj-print-result");
    go.addEventListener("click", async () => {
      const parts = rows.filter((r) => r.on.checked).map((r) => ({ sign: r.p.sign, spool: r.sp.value, role: r.role.value }));
      const body = { nozzle: noz.value, process: proc.value, parts };
      if (z.value && zs.value) body.change = { z: Number(z.value), spool: zs.value };
      go.disabled = true; out.replaceChildren(el("p", "muted", t("pj.slicing")));
      try {
        const { job } = await call(base, { method: "POST", body: JSON.stringify(body) });
        result(out, name, job, o.printers);
      } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
      go.disabled = false;
    });
    const change = el("details");
    change.append(el("summary", "", t("pj.change")), el("p", "muted", t("pj.change_hint")),
      field(t("pj.change_z"), z), field(t("pj.change_spool"), zs));
    box.append(field(t("pj.nozzle"), noz), field(t("pj.process"), proc), ...rows.map((r) => r.row), change, go, out);
  }).catch((e) => box.append(el("p", "error", t("ev.error", { m: e.message }))));
  return box;
}
