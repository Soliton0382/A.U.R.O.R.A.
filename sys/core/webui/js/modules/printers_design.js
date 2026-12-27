// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📐 «Progetta da foto» (ROADMAP N189 F1–F3; prt_design): photos with a caliper and the measures written by the user,
// the designer (the local model) writes a parametric OpenSCAD model; each version keeps its preview, its STL, its
// assumptions and its named dimensions — a dimension changed by hand makes a new version at once, a correction in
// words asks the designer again; a version goes into «3D models» and prints from there (the usual approval card).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { renderTrash } from "./printers_library.js";

const enc = encodeURIComponent;
const POLL_MS = 4000;
let timer = null;

function field(label, input) {
  const row = el("label", "plug-field");
  row.append(el("span", "", label), input);
  return row;
}

function area(placeholder, value = "") {
  const a = el("textarea"); a.rows = 4; a.placeholder = placeholder; a.value = value || ""; a.spellcheck = true;
  return a;
}

async function sendPhotos(did, files, out) {
  let k = 0;
  for (const f of files) {
    out.textContent = t("des.photo_up", { n: ++k, of: files.length });
    await call(`/v1/aurora/designs3d/${enc(did)}/photos`, { method: "POST", quiet: true, headers: { "Content-Type": "application/octet-stream" }, body: f });
  }
}

function newForm(o, open) {
  const f = el("form", "import des-new");
  const name = el("input"); name.type = "text"; name.required = true; name.placeholder = t("des.name_ph"); name.maxLength = 80;
  const measures = area(t("des.measures_ph"));
  const photos = el("input"); photos.type = "file"; photos.accept = "image/jpeg,image/png,image/webp"; photos.multiple = true;
  const go = el("button", "", `📐 ${t("des.go")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(el("p", "muted", t("des.hint")), field(t("des.name"), name), field(t("des.measures"), measures),
    field(t("des.photos", { n: o.most_photos }), photos), go, out);
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const files = [...photos.files].slice(0, o.most_photos);
    if (files.some((x) => x.size > o.photo_mb * 2 ** 20)) { out.textContent = t("des.too_big", { mb: o.photo_mb }); out.className = "result error"; return; }
    go.disabled = true; out.className = "result";
    try {
      const { design } = await call("/v1/aurora/designs3d", { method: "POST", quiet: true, body: JSON.stringify({ name: name.value, measures: measures.value }) });
      await sendPhotos(design.id, files, out);
      await call(`/v1/aurora/designs3d/${enc(design.id)}/generate`, { method: "POST", quiet: true, body: "{}" });
      f.reset(); out.textContent = "";
      await open(design.id);
    } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
    go.disabled = false;
  });
  return f;
}

function paramsForm(d, v, refresh) {
  const f = el("form", "des-params");
  const inputs = {};
  const table = el("div", "des-param-list");
  for (const p of v.params || []) {
    const i = el("input"); i.type = "number"; i.step = "any"; i.value = p.value; inputs[p.name] = [i, p.value];
    const assumed = /ASSUMED/i.test(p.note);
    table.append(field(`${assumed ? "⚠️ " : ""}${p.name}${p.note ? ` — ${p.note}` : ""}`, i));
  }
  if (!v.params?.length) { f.append(el("p", "muted", t("des.no_params"))); return f; }
  const go = el("button", "", `🔁 ${t("des.rebuild")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(el("p", "muted", t("des.params_hint")), table, go, out);
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const values = {};
    for (const [k, [i, was]] of Object.entries(inputs)) if (i.value !== "" && Number(i.value) !== was) values[k] = Number(i.value);
    if (!Object.keys(values).length) { out.textContent = t("des.nothing_changed"); out.className = "result"; return; }
    go.disabled = true; out.textContent = t("des.building"); out.className = "result";
    try { await call(`/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/params`, { method: "POST", quiet: true, body: JSON.stringify({ values }) }); await refresh(); }
    catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; go.disabled = false; }
  });
  return f;
}

async function act(btn, out, busy, path, body = {}, refresh) {
  btn.disabled = true; out.textContent = busy; out.className = "result";
  try { await call(path, { method: "POST", quiet: true, body: JSON.stringify(body) }); await refresh(); }
  catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; btn.disabled = false; }
}

// F2: the reviewer's second opinion (advisory) — its points can become the next correction
function reviewBlock(d, v, refresh, fill) {
  const box = el("div", "des-review");
  const r = v.review;
  const out = el("p", "result");
  if (r) {
    const words = r.verdict === "matches" ? (r.looked ? t("des.review_ok") : t("des.review_ok_words"))
      : r.verdict === "differs" ? t("des.review_differs") : t("des.review_unknown");
    const icon = { matches: "🔎✅", differs: "🔎⚠️" }[r.verdict] || "🔎❔";
    box.append(el("p", r.verdict === "differs" ? "error" : "", `${icon} ${words}`));
    for (const pt of r.points || []) box.append(el("div", "muted", `• ${pt}`));
    if (r.points?.length && fill) {
      const use = el("button", "", `✏️ ${t("des.review_apply")}`); use.type = "button";
      use.addEventListener("click", () => fill(r.points.map((x) => `- ${x}`).join("\n")));
      box.append(use);
    }
    box.append(el("p", "muted", t("des.review_hint")));
  }
  const again = el("button", "", `🔎 ${t("des.review_run")}`); again.type = "button";
  again.addEventListener("click", () => act(again, out, t("des.reviewing"), `/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/review`, {}, refresh));
  box.append(again, out);
  return box;
}

function fmtTime(s) {
  const m = Math.round((s || 0) / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`;
}

// F3: the slicer's grams and time; a lighter version from them; a fit-test slice
function weightBlock(d, v, refresh, byN, canLighten) {
  const box = el("div", "des-weight");
  const out = el("p", "result");
  const w = v.weight;
  if (w) {
    box.append(el("p", "", `⚖️ ${t("des.weight", { g: w.weight_g, time: fmtTime(w.time_s), process: w.process, filament: w.filament })}`));
    const from = v.lighter && byN[v.lighter.from]?.weight;
    if (from?.weight_g) {
      const pct = Math.round((w.weight_g / from.weight_g - 1) * 100);
      box.append(el("p", "muted", t("des.weight_vs", { pct: `${pct > 0 ? "+" : ""}${pct} %`, n: v.lighter.from })));
    }
  } else {
    const go = el("button", "", `⚖️ ${t("des.weigh")}`); go.type = "button";
    go.addEventListener("click", () => act(go, out, t("des.weighing"), `/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/weigh`, {}, refresh));
    box.append(go);
  }
  if (v.weight_error) box.append(el("p", "error", `⚖️ ${v.weight_error}`));
  if (canLighten) {
    const f = el("form", "row des-lighten");
    const pct = el("input"); Object.assign(pct, { type: "number", min: 5, max: 70, step: 5, value: 30 });
    const go = el("button", "", `🪶 ${t("des.lighten")}`); go.type = "submit";
    f.append(field(t("des.lighten_pct"), pct), go);
    f.addEventListener("submit", (ev) => { ev.preventDefault(); act(go, out, t("des.weighing"), `/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/lighten`, { pct: Number(pct.value) }, refresh); });
    box.append(el("p", "muted", t("des.lighten_hint")), f);
  }
  box.append(out);
  return box;
}

function sliceForm(d, v, refresh) {
  const det = el("details", "des-slice");
  det.append(el("summary", "", `✂️ ${t("des.slice")}`), el("p", "muted", t("des.slice_hint")));
  const f = el("form", "row");
  const axis = el("select");
  for (const a of ["z", "x", "y"]) axis.append(Object.assign(el("option", "", a), { value: a }));
  const start = el("input"); Object.assign(start, { type: "number", min: 0, step: "any", value: 0 });
  const thick = el("input"); Object.assign(thick, { type: "number", min: 0.4, max: 50, step: "any", value: 3 });
  const go = el("button", "", `✂️ ${t("des.slice_go")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(field(t("des.slice_axis"), axis), field(t("des.slice_start"), start), field(t("des.slice_thick"), thick), go);
  f.addEventListener("submit", (ev) => { ev.preventDefault(); act(go, out, t("des.building"), `/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/slice`, { axis: axis.value, start: Number(start.value), thick: Number(thick.value) }, refresh); });
  det.append(f, out);
  return det;
}

function versionCard(d, v, refresh, last, fill, byN) {
  const card = el("div", "card des-version");
  const by = v.by === "hand" ? t("des.by_hand") : v.by === "slice" ? t("des.by_slice", { n: v.from }) : t("des.by_designer");
  const head = el("h4", "", `v${v.n} · ${by}` + (v.size_mm ? ` · ${v.size_mm.join(" × ")} mm` : ""));
  const pic = el("img", "prt-model-pic des-preview");
  Object.assign(pic, { alt: `v${v.n}`, loading: "lazy", src: `/v1/aurora/designs3d/${enc(d.id)}/preview/${v.n}` });
  card.append(head, pic);
  if (v.lighter) card.append(el("p", "muted", `🪶 ${t("des.lighter", { pct: v.lighter.pct, n: v.lighter.from })}`));
  else if (v.request) card.append(el("p", "muted", `${v.by === "slice" ? "✂️" : "✏️"} ${v.request}`));
  if (v.notes) { const n = el("details"); n.append(el("summary", "", t("des.assumptions")), el("pre", "des-notes", v.notes)); card.append(n); }
  if (v.reading) { const r = el("details"); r.append(el("summary", "", t("des.reading")), el("pre", "des-notes", v.reading)); card.append(r); }
  if (v.repaired) card.append(el("p", "muted", `🔧 ${t("des.repaired")}`));
  // C1149: what Aurora checked on the printed geometry (the designer's CHECK lines), which model, how many tries
  if (v.checks) {
    const ok = v.verified;
    card.append(el("p", ok ? "" : "error", ok ? `✅ ${t("des.verified", { n: v.tries || 1 })}` : `⚠️ ${t("des.not_verified", { n: v.tries || 1 })}`));
    if (String(v.designer || "").startsWith("cloud")) card.append(el("p", "muted", `☁️ ${t("des.cloud")}`));
    const list = el("details"); list.open = !ok;
    list.append(el("summary", "", t("des.checks")), ...v.checks.map((c) => el("div", c.ok ? "muted" : "error", `${c.ok ? "✅" : "❌"} ${c.what}: ${c.said}`)));
    card.append(list);
  } else if (v.by === "hand") card.append(el("p", "muted", `ℹ️ ${t("des.hand_unchecked")}`));
  for (const w of v.warnings || []) card.append(el("p", "muted", `⚠️ ${w}`));
  if (v.by !== "slice" && v.by !== "hand") card.append(reviewBlock(d, v, refresh, last ? fill : null));
  card.append(weightBlock(d, v, refresh, byN, last && d.state !== "working"));
  const links = el("div", "row");
  for (const [what, label] of [["stl", "⬇️ STL"], ["scad", "⬇️ OpenSCAD"]]) {
    const a = el("a", "btn", label); a.href = `/v1/aurora/designs3d/${enc(d.id)}/${what}/${v.n}`; a.download = ""; links.append(a);
  }
  const lib = el("button", "", `📥 ${t("des.to_library")}`); lib.type = "button";
  const out = el("p", "result");
  lib.addEventListener("click", async () => {
    lib.disabled = true;
    try { const r = await call(`/v1/aurora/designs3d/${enc(d.id)}/versions/${v.n}/library`, { method: "POST", quiet: true }); out.textContent = t("des.in_library", { name: r.model.name }); out.className = "result"; }
    catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; lib.disabled = false; }
  });
  links.append(lib);
  card.append(links, out);
  if (v.by !== "slice") card.append(sliceForm(d, v, refresh));
  if (last) card.append(paramsForm(d, v, refresh));
  return card;
}

function correction(d, refresh) {
  const f = el("form", "des-fix");
  const words = area(t("des.fix_ph"));
  const go = el("button", "", `✏️ ${t("des.fix")}`); go.type = "submit";
  const out = el("p", "result");
  f.append(field(t("des.fix_label"), words), go, out);
  f.fill = (text) => { words.value = text; words.focus(); f.scrollIntoView({ behavior: "smooth", block: "center" }); };
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (!words.value.trim()) return;
    go.disabled = true;
    try { await call(`/v1/aurora/designs3d/${enc(d.id)}/generate`, { method: "POST", quiet: true, body: JSON.stringify({ request: words.value }) }); await refresh(); }
    catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; go.disabled = false; }
  });
  return f;
}

async function detail(box, did, back) {
  clearTimeout(timer);
  const { design: d } = await call(`/v1/aurora/designs3d/${enc(did)}`);
  const refresh = () => detail(box, did, back);
  const top = el("div", "row");
  const ret = el("button", "", `← ${t("des.back")}`); ret.type = "button"; ret.addEventListener("click", back);
  top.append(ret, el("h3", "", `📐 ${d.name}`));
  if (d.state !== "working") {                          // 🗑️ to the models' trash (prt_trash), back from «Cestino»
    const bin = el("button", "", `🗑️ ${t("trash.move")}`); bin.type = "button";
    bin.addEventListener("click", async () => {
      bin.disabled = true;
      try { await call(`/v1/aurora/designs3d/${enc(d.id)}`, { method: "DELETE", quiet: true }); back(); }
      catch (e) { bin.disabled = false; bin.textContent = t("ev.error", { m: e.message }); }
    });
    top.append(bin);
  }
  const photos = el("div", "des-photos");
  for (const p of d.photos) {
    const im = el("img", "des-photo"); Object.assign(im, { alt: `${p.n}`, loading: "lazy", src: `/v1/aurora/designs3d/${enc(d.id)}/photo/${p.n}` });
    photos.append(im);
  }
  const parts = [top, photos];
  if (d.measures) parts.push(el("pre", "des-notes", d.measures));
  if (d.state === "working") parts.push(el("p", "muted", `⏳ ${t("des.working")}`));
  if (d.state === "failed") parts.push(el("p", "error", `❌ ${d.error || t("des.failed")}`));
  if (d.state === "failed" && !d.versions.length) {
    const again = el("button", "", `🔁 ${t("des.again")}`); again.type = "button";
    again.addEventListener("click", async () => { again.disabled = true; try { await call(`/v1/aurora/designs3d/${enc(d.id)}/generate`, { method: "POST", quiet: true, body: "{}" }); } catch { /* shown on refresh */ } refresh(); });
    parts.push(again);
  }
  let fill = null;
  if (d.versions.length && d.state !== "working") { const fix = correction(d, refresh); fill = fix.fill; parts.push(fix); }
  const byN = Object.fromEntries(d.versions.map((v) => [v.n, v]));
  const whole = d.versions.filter((v) => v.by !== "slice");
  const lastWhole = whole.length ? whole[whole.length - 1].n : null;     // corrections and params build on it (F3)
  [...d.versions].reverse().forEach((v) => parts.push(versionCard(d, v, refresh, v.n === lastWhole, fill, byN)));
  box.replaceChildren(...parts);
  if (d.state === "working") timer = setTimeout(() => { if (box.isConnected && !box.closest("[hidden]")) refresh().catch(() => {}); }, POLL_MS);
}

export async function renderDesign(box) {
  clearTimeout(timer);
  const o = await call("/v1/aurora/designs3d");
  const list = el("div", "prt-scroll des-list");
  const open = (did) => detail(box, did, () => renderDesign(box)).catch((e) => box.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))));
  for (const d of o.designs) {
    const b = el("button", "card des-item"); b.type = "button";
    const state = { working: "⏳", failed: "❌", ready: "✅", new: "🆕" }[d.state] || "";
    b.append(el("strong", "", `${state} ${d.name}`), el("span", "muted", ` · ${t("des.versions", { n: d.versions })}`));
    b.addEventListener("click", () => open(d.id));
    list.append(b);
  }
  if (!o.designs.length) list.append(el("p", "muted", t("des.none")));
  const parts = [];
  if (!o.openscad) parts.push(el("p", "error", `⚠️ ${t("des.no_openscad")}`));
  const bin = el("div", "");
  parts.push(newForm(o, open), el("h3", "", t("des.mine")), list, bin);
  box.replaceChildren(...parts);
  renderTrash(bin, () => renderDesign(box)).catch(() => bin.replaceChildren());
}
