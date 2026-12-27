// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📥 The user's 3D models folder (N180 §13 D1, D3; prt_library): a model the user downloaded in their own browser,
// put here with the licence they read; the list with each licence; «Preparo e stampo?»: slice with your spools, then
// upload and an approval card (the print never starts without it). Aurora never browses or downloads from a model
// library: the page only links to the one the admin set (the library's terms forbid automated access, R1).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t, lang } from "../i18n.js";
import { compareTable } from "./printers_compare.js";
import { lithoForm } from "./printers_litho.js";

const enc = encodeURIComponent;
// the tiles' drawing: raised when Aurora draws them differently, so a browser drops the pictures it kept a day (C1034)
const DRAWING = 2;
const spoolName = (s) => `${s.material} ${s.colour || ""}`.trim() + (s.slot ? ` · slot ${s.slot}` : "");
const hm = (s) => { const m = Math.round((s || 0) / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; };
const mb = (n) => `${(n / 2 ** 20).toFixed(1)} MB`;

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

function text(name, value = "", placeholder = "") {
  const i = el("input"); i.type = "text"; i.name = name; i.value = value || ""; i.placeholder = placeholder;
  i.autocomplete = "off"; i.spellcheck = false;
  return i;
}

// the licence as the user read it on the model's page (kind, page address, author)
function licenceFields(o, lic) {
  const kind = select(o.kinds.map((k) => [k, t(`lib.kind.${k}`)]), lic?.kind || "unknown");
  const source = text("source", lic?.source, "https://…");
  const author = text("author", lic?.author);
  return { kind, source, author, rows: [field(t("lib.kind"), kind), field(t("lib.source"), source), field(t("lib.author"), author)],
    value: () => ({ kind: kind.value, source: source.value.trim(), author: author.value.trim() }) };
}

function upload(o, done) {
  const f = el("form", "import");
  const file = el("input"); file.type = "file"; file.accept = ".3mf,.stl,.obj,.step,.stp"; file.required = true;
  const lic = licenceFields(o, null);
  const go = el("button", "", `📥 ${t("lib.put")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(field(t("lib.file"), file), ...lic.rows, go, out);
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const x = file.files[0];
    if (!x) return;
    if (x.size > o.limit_mb * 2 ** 20) { out.textContent = t("lib.too_big", { mb: o.limit_mb }); out.className = "result error"; return; }
    const q = new URLSearchParams({ name: x.name, ...lic.value() });
    go.disabled = true; out.textContent = t("lib.putting"); out.className = "result";
    try {
      await call(`/v1/aurora/models3d?${q}`, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: x });
      out.textContent = ""; f.reset(); await done();
    } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
    go.disabled = false;
  });
  return f;
}

function sent(box, job, printers) {
  const reach = printers.filter((p) => p.reachable);
  if (!reach.length) { box.append(el("p", "muted", t("pj.no_printer"))); return; }
  const which = select(reach.map((p) => [p.id, p.name]));
  const plate = select(job.plates.map((p) => [String(p.n), `${t("lib.plate")} ${p.n}`]));
  const send = el("button", "", t("pj.send")); send.type = "button";
  const tl = el("input"); tl.type = "checkbox";            // 🎞️ the printer records its timelapse (N180 D4)
  const tlLabel = el("label", "prt-tl-toggle"); tlLabel.append(tl, document.createTextNode(` 🎞️ ${t("tl.toggle")}`));
  // 📏 levelling before the print (owner, 20 Dec: «a ogni stampa impiega eoni prima che cominci»): the user's last
  // choice, off the first time
  const lv = el("input"); lv.type = "checkbox";
  try { lv.checked = localStorage.getItem("aurora.print.level") === "1"; } catch { lv.checked = false; }
  lv.addEventListener("change", () => { try { localStorage.setItem("aurora.print.level", lv.checked ? "1" : "0"); } catch { /* private mode */ } });
  const lvLabel = el("label", "prt-tl-toggle"); lvLabel.append(lv, document.createTextNode(` 📏 ${t("lib.level")}`));
  // 📏 N192: a printer set to level every N prints ticks it when this print is the Nth (the user may still change it)
  const lvPlan = el("p", "muted");
  const plan = async () => {
    try {
      const r = await call(`/v1/aurora/printers/${enc(which.value)}/level`);
      if (r.every) { lv.checked = r.due; lvPlan.textContent = t("lib.level_plan", { n: r.every, since: r.since }); }
      else lvPlan.textContent = "";
    } catch { lvPlan.textContent = ""; }
  };
  which.addEventListener("change", plan); plan();
  const said = el("p", "result");
  send.addEventListener("click", async () => {
    send.disabled = true; said.textContent = t("pj.sending"); said.className = "result";
    try {
      const r = await call(`/v1/aurora/models3d/jobs/${enc(job.id)}/send`,
        { method: "POST", body: JSON.stringify({ printer: which.value, plate: Number(plate.value), options: { timelapse: tl.checked, level: lv.checked } }) });
      said.textContent = t("lib.approve_here");
      // ✅ the approval on the same page (owner, 21 Dec: «non ho nessuna campanella da approvare»): the print still
      // never starts without it, but it is one tap here, not a trip to the Approvals page
      const yes = el("button", "approve", t("lib.approve_now")), no = el("button", "", t("lib.reject_now"));
      yes.type = no.type = "button";
      const decide = async (d) => {
        yes.disabled = no.disabled = true;
        try {
          await call(`/v1/aurora/approvals/${enc(r.approval)}/${d}`, { method: "POST" });
          said.textContent = t(d === "approve" ? "lib.started" : "lib.rejected"); yes.remove(); no.remove();
        } catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; yes.disabled = no.disabled = false; }
      };
      yes.addEventListener("click", () => decide("approve")); no.addEventListener("click", () => decide("reject"));
      said.after(yes, no);
    } catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
    send.disabled = false;
  });
  box.append(field(t("pj.printer"), which), ...(job.plates.length > 1 ? [field(t("lib.plate"), plate)] : []), tlLabel, lvLabel,
    lvPlan, el("p", "muted", t("lib.level_hint")), send, said);
}

// C1036: spools loaded in a printer first (by slot), then the others; the loaded one nearest a colour (CIE Lab)
const loaded = (s) => Boolean(s.slot && s.printer);

function lab(hex) {
  const h = String(hex || "").replace("#", "");
  if (!/^[0-9a-fA-F]{6}/.test(h)) return null;
  const lin = (v) => { v /= 255; return v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92; };
  const [r, g, b] = [0, 2, 4].map((i) => lin(parseInt(h.slice(i, i + 2), 16)));
  const f = (v) => (v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047), y = f(0.2126 * r + 0.7152 * g + 0.0722 * b);
  const z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}

function nearest(spools, hex) {
  const c = lab(hex);
  if (!c) return null;
  let best = null, d = Infinity;
  for (const s of spools.filter(loaded)) {
    const l = lab(s.hex);
    const e = l ? Math.hypot(l[0] - c[0], l[1] - c[1], l[2] - c[2]) : Infinity;
    if (e < d) { d = e; best = s.id; }
  }
  return best;
}

function spoolSelect(spools, value) {
  const s = el("select");
  const opt = (x) => { const o = el("option", "", spoolName(x)); o.value = x.id; return o; };
  s.append(...spools.filter(loaded).sort((a, b) => (a.printer > b.printer) - (a.printer < b.printer) || a.slot - b.slot).map(opt));
  const rest = spools.filter((x) => !loaded(x));
  if (rest.length) { const g = el("optgroup"); g.label = t("lib.not_loaded"); g.append(...rest.map(opt)); s.append(g); }
  if (value) s.value = value;
  return s;
}

function prepare(o, m) {
  const box = el("div", "prj-print-job");
  if (!o.slicer.ok) box.append(el("p", "error", `${t("pj.no_slicer")} (${o.slicer.why})`));
  if (!o.spools.length) { box.append(el("p", "muted", t("pj.no_spools"))); return box; }
  const nozzles = Object.keys(o.presets).sort();
  if (!nozzles.length) { box.append(el("p", "error", t("pj.no_presets"))); return box; }
  // C1035 (owner, 20 Dec: the filament choice was not kept): the form opens with the model's last job's nozzle,
  // process and spools; a first time, with one row per colour the project asks for
  const last = m.last_job || {};
  const noz = select(nozzles.map((n) => [n, `${n} mm`]),
    nozzles.includes(last.nozzle) ? last.nozzle : nozzles.includes("0.4") ? "0.4" : nozzles[0]);
  const proc = el("select");
  const fillProc = () => {
    const list = o.presets[noz.value].process;
    proc.replaceChildren(...list.map((p) => { const x = el("option", "", p); x.value = p; return x; }));
    const std = list.find((p) => /Standard/.test(p)); if (std) proc.value = std;
    if (last.process && list.includes(last.process)) proc.value = last.process;      // C1035: the last choice
  };
  noz.addEventListener("change", fillProc); fillProc();
  // C1036 (owner, 20 Dec): one row per colour the model needs, the spools loaded in the printer first (by slot),
  // the model drawn above in the colours chosen; a filament no part uses is said so
  const fils = el("div", "prt-fils");
  const ids = new Set(o.spools.map((s) => s.id)), cols = m.colours || [];
  const byId = new Map(o.spools.map((s) => [s.id, s]));
  const pic = el("img", "prt-model-pic prt-paint-pic"); pic.alt = m.name; pic.hidden = true;
  const picNote = el("p", "muted", t("lib.paint_wait"));
  let used = null, timer = 0;
  const repaint = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const c = [...fils.querySelectorAll("select")].map((x) => (byId.get(x.value)?.hex || "").replace("#", "")).join(",");
      pic.src = `/v1/aurora/models3d/${enc(m.id)}/colours.png?c=${enc(c)}&v=${m.mtime}`;
    }, 250);
  };
  pic.addEventListener("load", () => { pic.hidden = false; picNote.remove(); });
  pic.addEventListener("error", () => { pic.hidden = true; picNote.textContent = t("lib.paint_none"); });
  const mark = (row, k) => {
    const off = used !== null && !used.includes(k);
    row.classList.toggle("prt-fil-unused", off);
    row.querySelector(".prt-fil-tag")?.remove();
    if (off) row.append(el("span", "mch-tag prt-fil-tag", t("lib.fil_unused")));
  };
  const addFil = (id) => {
    const k = fils.children.length, c = cols[k];
    const pick = ids.has(id) ? id : nearest(o.spools, c) || (o.spools.find(loaded) || o.spools[0]).id;
    const sel = spoolSelect(o.spools, pick);
    const row = field(`T${k}`, sel);
    const to = el("span", "prt-colour", "●");
    const paintTo = () => { const h = byId.get(sel.value)?.hex; to.style.color = h || ""; to.title = h || t("lib.no_hex"); };
    sel.addEventListener("change", () => { paintTo(); repaint(); });
    paintTo();
    const from = el("span", "prt-colour", "●");
    if (c) { from.style.color = c; from.title = c; } else from.style.visibility = "hidden";
    row.prepend(from, el("span", "muted", "→"), to);
    mark(row, k);
    fils.append(row);
  };
  const past = (last.spools || []).filter(Boolean);
  for (let k = 0; k < Math.max(1, past.length, cols.length); k++) addFil(past[k]);
  call(`/v1/aurora/models3d/${enc(m.id)}/paint`).then((r) => {
    used = r.used || null;
    showAuthor(r.author || {});
    [...fils.children].forEach((row, k) => mark(row, k));
    repaint();
  }).catch(() => { picNote.textContent = t("lib.paint_none"); });
  const more = el("button", "", `➕ ${t("lib.more_fil")}`); more.type = "button";
  more.addEventListener("click", () => { if (fils.children.length < 16) { addFil(); repaint(); } });
  const less = el("button", "", `➖ ${t("lib.less_fil")}`); less.type = "button";
  less.addEventListener("click", () => { if (fils.children.length > 1) { fils.lastChild.remove(); repaint(); } });
  // Owner, 23 Dec (the dolphin failed twice before supports and 210 °C): the last print's fixes, ticked by default
  const fixes = [];
  if (last.overrides && last.overrides.supports && last.overrides.supports !== "off") fixes.push(t("lib.fix_supports"));
  if (last.nozzle_temp) fixes.push(`${last.nozzle_temp} °C`);
  const keep = el("input"); keep.type = "checkbox"; keep.checked = true;
  // C1070: the settings the model's author saved in the 3MF, offered ticked (the last print's fixes win over them)
  let author = {};
  const useAuthor = el("input"); useAuthor.type = "checkbox"; useAuthor.checked = true;
  const authorLabel = el("label", "", ""); authorLabel.hidden = true;
  const showAuthor = (a) => {
    author = a;
    const bits = [];
    if (a.process && o.presets[noz.value].process.includes(a.process)) {
      bits.push(a.process.split(" @")[0]);
      if (!last.process) proc.value = a.process;
    }
    if (a.nozzle_temp) bits.push(`${a.nozzle_temp} °C`);
    if (a.walls) bits.push(`${a.walls} ${t("lib.walls")}`);
    const sup = { off: t("lib.supports_off"), plate: t("lib.supports_plate"), everywhere: t("lib.supports_everywhere") };
    if (sup[a.supports]) bits.push(`${t("lib.supports")}: ${sup[a.supports]}`);
    if (!bits.length) return;
    authorLabel.replaceChildren(useAuthor, ` ${t("lib.author_settings")}: ${bits.join(", ")}`);
    authorLabel.hidden = false;
  };
  const keepLabel = el("label", "", "");
  if (fixes.length) keepLabel.append(keep, ` ${t("lib.keep_fixes")}: ${fixes.join(", ")}`);
  const bodyFixes = () => {
    const ov = {}; let temp;
    if (useAuthor.checked && !authorLabel.hidden) {
      for (const k of ["supports", "walls", "density"]) if (author[k] !== undefined) ov[k] = author[k];
      temp = author.nozzle_temp;
    }
    if (fixes.length && keep.checked) { Object.assign(ov, last.overrides || {}); temp = last.nozzle_temp || temp; }
    for (const f of chosen()) { Object.assign(ov, f.overrides || {}); if (f.nozzle_temp) temp = f.nozzle_temp; }   // 🔍 N196
    return { ...(Object.keys(ov).length ? { overrides: ov } : {}), ...(temp ? { nozzle_temp: temp } : {}) };
  };
  // 🔍 N196: the model checked before slicing — each finding a fix, ticked by default; the slice and the comparison
  // take the ticked ones; «measure» slices the choice and each fix side by side (the cost in minutes and grams)
  const checkBox = el("div", "prt-precheck");
  let found = [];
  const chosen = () => found.filter((f) => f.fix && f.box.checked).map((f) => f.fix);
  const chk = el("button", "", `🔍 ${t("lib.precheck")}`); chk.type = "button";
  chk.addEventListener("click", async () => {
    chk.disabled = true; checkBox.replaceChildren(el("p", "muted", t("lib.prechecking")));
    try {
      found = [];
      const before = bodyFixes();
      const r = await call(`/v1/aurora/models3d/${enc(m.id)}/precheck`, { method: "POST", body: JSON.stringify(before) });
      const fa = r.facts;
      const parts = [el("p", "muted", t("lib.pre_facts", { c: fa.contact_mm2, o: fa.overhang_mm2, h: fa.height_mm, n: fa.parts ?? "—" }))];
      if (!r.findings.length) parts.push(el("p", "ok", `✅ ${t("lib.pre_none")}`));
      for (const f of r.findings) {
        const box = el("input"); box.type = "checkbox"; box.checked = !!f.fix; box.disabled = !f.fix;
        const lab = el("label", "prt-pre-row"); lab.append(box, ` ${lang.startsWith("it") ? f.it : f.en}`);
        found.push({ ...f, box }); parts.push(lab);
      }
      if (found.some((f) => f.fix)) {
        const cost = el("button", "", `⚖️ ${t("lib.pre_cost")}`); cost.type = "button";
        cost.addEventListener("click", async () => {
          cost.disabled = true; out.replaceChildren(el("p", "muted", t("lib.comparing")));
          const baseOv = before.overrides || {};
          const variants = [{ label: t("lib.cmp_v_base"), key: "base", overrides: baseOv }]
            .concat(found.filter((f) => f.fix && f.fix.overrides).slice(0, 3).map((f) => ({ label: f.key, key: f.key, overrides: { ...baseOv, ...(f.fix.overrides || {}) } })));
          try {
            const r2 = await call(`/v1/aurora/models3d/${enc(m.id)}/compare`, { method: "POST", body: JSON.stringify({
              nozzle: noz.value, process: proc.value, spools: [...fils.querySelectorAll("select")].map((x) => x.value),
              ...(before.nozzle_temp ? { nozzle_temp: before.nozzle_temp } : {}), overrides: {}, variants }) });
            out.replaceChildren(compareTable(r2, o.printers, sent));
          } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
          cost.disabled = false;
        });
        parts.push(cost, el("p", "muted", t("lib.pre_hint")));
      }
      checkBox.replaceChildren(...parts);
    } catch (e) { checkBox.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
    chk.disabled = false;
  });
  const go = el("button", "", t("pj.slice")); go.type = "button"; go.disabled = !o.slicer.ok;
  const out = el("div", "prj-print-result");
  go.addEventListener("click", async () => {
    const spools = [...fils.querySelectorAll("select")].map((s) => s.value);
    // C1042: the page redraw 1.2 s after any action (main.js «aurora:acted») wiped the slicing's result and sent the
    // user back to the model (owner, 21 Dec: «mi sbatte fuori»): the job box stays as it is while it is on screen
    box.dataset.busy = "1";
    go.disabled = true; out.replaceChildren(el("p", "muted", t("pj.slicing")));
    try {
      const { job } = await call(`/v1/aurora/models3d/${enc(m.id)}/job`,
        { method: "POST", body: JSON.stringify({ nozzle: noz.value, process: proc.value, spools,
          ...bodyFixes() }) });
      out.replaceChildren();
      for (const p of job.plates) {
        const st = p.stats || {};
        out.append(el("p", "", `${t("lib.plate")} ${p.n}: ` + t("pj.result", { time: hm(st.time_s), g: st.weight_g, layers: st.layers,
          purge: Math.round(((st.weight_g || 0) - (st.filaments || []).reduce((a, f) => a + (f.model_g || 0), 0)) * 100) / 100 })));
      }
      for (const w of job.warnings || []) out.append(el("p", "error", `⚠️ ${w}`));
      // 💾 each plate's G-code for a USB stick (owner, 20 Dec), before the printer choice: it works without one
      const usb = el("div", "keys-btns");
      for (const p of job.plates) {
        const a = el("a", "button", `💾 ${t("lib.usb", { n: p.n })}`);
        a.href = `/v1/aurora/models3d/jobs/${enc(job.id)}/plates/${p.n}/gcode`; a.download = p.file || "";
        usb.append(a);
      }
      out.append(usb, el("p", "muted", t("lib.usb_hint")));
      sent(out, job, o.printers);
    } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
    go.disabled = false;
  });
  // ⚖️ the same model sliced in a few ways, time and grams side by side (owner, 26 Dec: «2–3 varianti… ore e grammi»)
  const cmp = el("button", "", `⚖️ ${t("lib.compare")}`); cmp.type = "button"; cmp.disabled = !o.slicer.ok;
  cmp.addEventListener("click", async () => {
    box.dataset.busy = "1";
    cmp.disabled = go.disabled = true; out.replaceChildren(el("p", "muted", t("lib.comparing")));
    try {
      const r = await call(`/v1/aurora/models3d/${enc(m.id)}/compare`, { method: "POST", body: JSON.stringify({
        nozzle: noz.value, process: proc.value, spools: [...fils.querySelectorAll("select")].map((x) => x.value), ...bodyFixes() }) });
      out.replaceChildren(compareTable(r, o.printers, sent));
    } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
    cmp.disabled = go.disabled = !o.slicer.ok;
  });
  box.append(el("p", "muted", t("lib.fil_hint")), field(t("pj.nozzle"), noz), field(t("pj.process"), proc), pic, picNote,
    fils, more, less, authorLabel, ...(fixes.length ? [keepLabel] : []), chk, checkBox, go, cmp, out);
  return box;
}

function licenceForm(o, m, done) {
  const f = el("form", "import");
  const lic = licenceFields(o, m.licence);
  const go = el("button", "", `💾 ${t("settings.save")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(...lic.rows, go, out);
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await call(`/v1/aurora/models3d/${enc(m.id)}/licence`, { method: "PUT", body: JSON.stringify(lic.value()) });
      await done();
    } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
  });
  return f;
}

// a model as a tile, the Projects page's way (owner, 20 Dec: «elenco dei modelli stile quadrettini … anteprima»): its
// picture (drawn once by Aurora, C1028), name, licence, date, the last job's grams and time, «Prepara e stampa»
function tile(m, open) {
  const c = el("div", "mch-card prj-card prt-tile");
  c.tabIndex = 0; c.setAttribute("role", "button");
  const cover = el("img", "prj-cover");
  Object.assign(cover, { loading: "lazy", alt: "", src: `/v1/aurora/models3d/${enc(m.id)}/thumb?v=${m.mtime}.${DRAWING}` });
  cover.addEventListener("error", () => cover.replaceWith(el("div", "prj-cover prt-cover-none", "🧊")));
  const head = el("div", "mch-head");
  head.append(el("strong", "prt-tile-name", `📦 ${m.name}`));
  const unknown = !m.licence || m.licence.kind === "unknown";
  if (unknown) head.append(el("span", "mch-tag prj-never", "⚠️"));
  const j = m.last_job;
  const go = el("button", "approve", `🖨️ ${t("lib.prepare_print")}`); go.type = "button";
  go.addEventListener("click", (ev) => { ev.stopPropagation(); open(m, true); });
  c.append(cover, head, el("div", "mch-line", `${t("lib.licence")}: ${m.licence_line}`),
    el("div", "muted", `${new Date(m.mtime * 1000).toLocaleDateString()} · ${mb(m.bytes)}`),
    el("div", "mch-price", j ? `⚖️ ${j.weight_g} g · ⏱️ ${hm(j.time_s)}` : t("lib.no_job")), go);
  c.addEventListener("click", () => open(m, false));
  c.addEventListener("keydown", (ev) => { if (ev.key === "Enter") open(m, false); });
  return c;
}

// one model opened: its picture big, the licence (said or corrected), the slicing form
function detail(o, m, back, redraw, slicing) {
  const box = el("div", "prt-model");
  const b = el("button", "", `⬅️ ${t("lib.back")}`); b.type = "button"; b.addEventListener("click", back);
  const pic = el("img", "prt-model-pic");
  Object.assign(pic, { alt: m.name, src: `/v1/aurora/models3d/${enc(m.id)}/thumb?v=${m.mtime}.${DRAWING}` });
  pic.addEventListener("error", () => pic.remove());
  const lic = el("details");
  lic.append(el("summary", "", t("lib.licence_edit")), licenceForm(o, m, redraw));
  const file = el("a", "button", `⬇️ ${t("lib.download")}`);       // the model's own file (owner, 20 Dec)
  file.href = `/v1/aurora/models3d/${enc(m.id)}/file`; file.download = m.name;
  // 🗑️ to the trash (prt_trash): moved, never deleted; back from «Cestino» below the models
  const bin = el("button", "", `🗑️ ${t("trash.move")}`); bin.type = "button";
  const binOut = el("p", "result");
  bin.addEventListener("click", async () => {
    bin.disabled = true;
    try { await call(`/v1/aurora/models3d/${enc(m.id)}`, { method: "DELETE", quiet: true }); back(); await redraw(); }
    catch (e) { binOut.textContent = t("ev.error", { m: e.message }); binOut.className = "result error"; bin.disabled = false; }
  });
  box.append(b, el("h3", "", `📦 ${m.name}`), pic, el("p", "", `${t("lib.licence")}: ${m.licence_line}`),
    el("p", "muted", `${m.rel} · ${mb(m.bytes)}`), file, bin, binOut, lic, el("h4", "", t("lib.prepare")), prepare(o, m));
  if (slicing) setTimeout(() => box.querySelector(".prj-print-job")?.scrollIntoView({ block: "nearest" }), 50);
  return box;
}

// 🗑️ «Cestino»: models and designs moved there, «Ripristina», and «Elimina per sempre» only after a second click on
// the same button (no browser dialog: it would stop the page)
export async function renderTrash(box, done) {
  const { items } = await call("/v1/aurora/models3d/trash");
  const sum = el("summary", "", `🗑️ ${t("trash.title", { n: items.length })}`);
  const rows = items.map((it) => {
    const row = el("div", "row prt-trash-row");
    const what = it.kind === "design" ? "📐" : "📦";
    const back = el("button", "", `↩️ ${t("trash.restore")}`); back.type = "button";
    const gone = el("button", "", `❌ ${t("trash.purge")}`); gone.type = "button";
    const out = el("span", "muted");
    back.addEventListener("click", async () => {
      back.disabled = true;
      try { await call(`/v1/aurora/models3d/trash/${enc(it.id)}/restore`, { method: "POST", quiet: true }); await done(); }
      catch (e) { out.textContent = t("ev.error", { m: e.message }); back.disabled = false; }
    });
    gone.addEventListener("click", async () => {
      if (!gone.dataset.sure) { gone.dataset.sure = "1"; gone.textContent = `⚠️ ${t("trash.sure")}`; return; }
      gone.disabled = true;
      try { await call(`/v1/aurora/models3d/trash/${enc(it.id)}`, { method: "DELETE", quiet: true }); await done(); }
      catch (e) { out.textContent = t("ev.error", { m: e.message }); gone.disabled = false; }
    });
    row.append(el("span", "", `${what} ${it.name} · ${new Date(it.at * 1000).toLocaleDateString()}`), back, gone, out);
    if (it.files?.length) row.append(el("div", "muted", t("trash.with", { files: it.files.join(", ") })));   // C1154
    return row;
  });
  const d = el("details", "prt-trash");
  d.append(sum, ...(rows.length ? rows : [el("p", "muted", t("trash.empty"))]));
  box.replaceChildren(d);
}

// `onLoad(o)`: the same answer for the «Community» tab (its address, the Downloads watcher)
export async function renderLibrary(box, onLoad) {
  const per = 24;                                         // a page of tiles; never an endless list (owner, 20 Dec)
  let page = 0, o = null, opened = null;
  const grid = el("div", "prj-grid");
  const scroll = el("div", "prt-scroll"); scroll.append(grid);
  const pager = el("div", "keys-btns prt-pager");
  const list = el("div", "");
  const one = el("div", ""); one.hidden = true;
  const open = (m, slicing) => {
    opened = m.id;
    one.replaceChildren(detail(o, m, () => { opened = null; one.hidden = true; one.replaceChildren(); list.hidden = false; }, draw, slicing));
    list.hidden = true; one.hidden = false;
  };
  const drawPage = () => {
    const pages = Math.max(1, Math.ceil(o.models.length / per));
    page = Math.min(page, pages - 1);
    grid.replaceChildren(...(o.models.length ? o.models.slice(page * per, page * per + per).map((m) => tile(m, open))
      : [el("p", "muted", t("lib.none"))]));
    pager.replaceChildren();
    if (pages > 1) {
      const prev = el("button", "", "◀"); prev.type = "button"; prev.disabled = page === 0;
      const next = el("button", "", "▶"); next.type = "button"; next.disabled = page >= pages - 1;
      prev.addEventListener("click", () => { page -= 1; drawPage(); scroll.scrollTop = 0; });
      next.addEventListener("click", () => { page += 1; drawPage(); scroll.scrollTop = 0; });
      pager.append(prev, el("span", "muted", `${page + 1} / ${pages}`), next);
    }
  };
  const bin = el("div", "");
  async function draw() {
    o = await call("/v1/aurora/models3d");
    onLoad?.(o);
    drawPage();
    renderTrash(bin, draw).catch(() => bin.replaceChildren());
    const still = opened && o.models.find((m) => m.id === opened);
    if (still) open(still, false);
  }
  const more = el("details");
  more.append(el("summary", "", `📥 ${t("lib.new")}`));
  list.append(el("p", "muted", t("lib.hint")), scroll, pager, more, bin);
  box.replaceChildren(el("h3", "setting-cat", `📥 ${t("lib.title")}`), list, one);
  await draw();
  more.append(upload(o, draw));
  list.insertBefore(lithoForm(draw), bin);                // 🖼️ N191
}
