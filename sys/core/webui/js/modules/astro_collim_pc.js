// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📡 The telescope PC's camera in the live collimation (owner, 2026-10-19: «un server da installare nel mini PC… che
// invii in streaming»; «fai in modo che aurora possa procedere come se usasse l'interfaccia ocal… zoom, gain etc»): the
// PC linked once (a key, the zip with the script that installs what it needs, the command), its cameras listed, the
// one chosen shown; and what the collimator's own program sets — resolution, gain, exposure (auto or by hand),
// brightness, contrast, focus (auto or by hand), zoom… — asked from here, each with what the camera says it took.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const FPS = [5, 10, 15, 20];
const SEND = [1280, 1920, 0];                  // the stream's width; 0: as the camera takes it
// the sliders' first span, as UVC cameras usually give them through DirectShow (OpenCV does not tell a camera's own
// range): widened by itself, and remembered, when the camera says it took a value outside (owner, 28 Dec: «meglio
// avere gli slider così si riescono ad impostare i parametri meglio»); the box beside it takes any value
const SPAN = { brightness: [-64, 64, 1], contrast: [0, 100, 1], saturation: [0, 100, 1], sharpness: [0, 10, 1],
  gamma: [72, 500, 1], gain: [0, 100, 1], exposure: [-13, 0, 1], focus: [0, 1023, 1], zoom: [0, 100, 1] };
const SPANS = "aurora.collim.pc.spans";
const MANUAL = { exposure: "auto_exposure", focus: "autofocus" };     // by hand only with the automatic off

export function pcPanel(card, { show, stop }) {
  const cams = el("select");
  const go = el("button", "approve", `📡 ${t("col.pc_use")}`);
  const halt = el("button", "btn", `⏹ ${t("col.live_stop")}`);
  const link = el("button", "btn", `🔑 ${t("col.pc_link")}`);
  const said = el("small", "muted");
  const how = el("div", "col-pc-how");
  const row = el("div", "col-row");
  // the package always in sight (owner, 20 Oct: «non vedo dove scaricare il ps1»): it holds no key, the key comes
  // with «Collega il PC»
  const bundle = () => {
    const a = el("a", "btn", `⬇️ ${t("col.pc_script")}`);
    a.href = "/v1/aurora/astro/camera/bundle";
    a.download = "aurora_camera.zip";
    return a;
  };
  // the everyday row only (owner, 28 Dec: «troppo incasinata»): the camera, show, stop and how it is; the linking —
  // the zip, the key, the steps — folded below, open by itself only while the PC is not linked
  row.append(cams, go, halt, said);
  const setup = el("details", "col-group");
  const setupRow = el("div", "col-row");
  setupRow.append(bundle(), link);
  setup.append(el("summary", "", `🔗 ${t("col.pc_setup")}`), setupRow, how);
  let opened = false;
  const controls = el("details", "col-group col-pc-controls");
  controls.hidden = true;
  const put = (body) => call("/v1/aurora/astro/camera", { method: "PUT", body: JSON.stringify(body) });
  let built = false;
  const read = {};
  const slider = {};
  let widenTo = () => {};

  function build(s) {
    built = true;
    const box = el("div", "col-row");
    const opt = (sel, items, label, value) => {
      sel.replaceChildren(...items.map((v) => { const o = el("option", "", label(v)); o.value = JSON.stringify(v); return o; }));
      if (value !== undefined) sel.value = JSON.stringify(value);
      return sel;
    };
    const size = opt(el("select"), s.sizes, (v) => `${v[0]}×${v[1]}`, s.settings.size || [1920, 1080]);
    const fps = opt(el("select"), FPS, (v) => `${v} fps`, s.settings.fps || 10);
    const send = opt(el("select"), SEND, (v) => (v ? `${v} px` : t("col.pc_full")), s.settings.send_width ?? 1280);
    for (const [sel, key] of [[size, "size"], [fps, "fps"], [send, "send_width"]]) {
      sel.addEventListener("change", () => put({ settings: { [key]: JSON.parse(sel.value) } }));
    }
    const lab = (text, ...x) => { const l = el("label", "", text); l.append(...x); return l; };
    box.append(lab(t("col.pc_size"), size), lab(t("col.pc_fps"), fps), lab(t("col.pc_send"), send));
    for (const k of s.switches) {
      const cb = el("input");
      cb.type = "checkbox";
      cb.checked = !!s.settings[k];
      cb.addEventListener("change", () => put({ settings: { [k]: cb.checked } }));
      box.append(lab(t(`col.pc_${k}`), cb));
    }
    const nums = el("div", "col-sliders");
    let kept = {};
    try { kept = JSON.parse(localStorage.getItem(SPANS) || "{}"); } catch { kept = {}; }
    for (const k of s.controls) {
      const [lo, hi, step] = kept[k] || SPAN[k] || [0, 255, 1];
      const r = el("input", "col-slide");
      Object.assign(r, { type: "range", min: lo, max: hi, step });
      const i = el("input", "col-num");
      Object.assign(i, { type: "number", step: "any", value: s.settings[k] ?? "" });
      i.placeholder = "—";
      if (s.settings[k] != null) r.value = s.settings[k];
      const back = el("button", "btn col-back", "↺");
      back.title = t("col.pc_back");
      let timer = 0;
      const send = (v) => { clearTimeout(timer); timer = setTimeout(() => put({ settings: { [k]: v } }), 250); };
      r.addEventListener("input", () => { i.value = r.value; send(Number(r.value)); });
      i.addEventListener("input", () => {
        if (i.value !== "") { widen(k, Number(i.value)); r.value = i.value; }
        send(i.value === "" ? null : Number(i.value));
      });
      back.addEventListener("click", () => { i.value = ""; send(null); });
      read[k] = el("small", "muted");
      slider[k] = { r, i };
      const head = el("div", "col-slide-head");
      head.append(el("span", "", t(`col.pc_${k}`)), read[k]);
      const line = el("div", "col-slide-line");
      line.append(r, i, back);
      const one = el("div", "col-slide-one");
      one.append(head, line);
      nums.append(one);
    }
    // a value outside the span: the span stretched to hold it, kept for the next visit
    function widen(k, v) {
      const { r } = slider[k];
      const lo = Number(r.min), hi = Number(r.max);
      if (v >= lo && v <= hi) return;
      const nice = (x) => { const p = 10 ** Math.floor(Math.log10(Math.max(1, Math.abs(x)))); return Math.ceil(Math.abs(x) / p) * p; };
      if (v > hi) r.max = nice(v * 1.25);
      if (v < lo) r.min = -nice(v * 1.25);
      kept[k] = [Number(r.min), Number(r.max), Number(r.step)];
      try { localStorage.setItem(SPANS, JSON.stringify(kept)); } catch { /* private mode: not kept */ }
    }
    widenTo = widen;
    const dialog = el("button", "btn", `🪟 ${t("col.pc_dialog")}`);
    dialog.addEventListener("click", () => put({ settings: { dialog: true } }));
    controls.replaceChildren(el("summary", "", `🎛️ ${t("col.pc_controls")}`), el("p", "muted", t("col.pc_controls_hint")), box, nums, dialog);
  }

  async function state() {
    try {
      const s = await call("/v1/aurora/astro/camera");
      const keep = cams.value || s.wanted;
      cams.replaceChildren(...s.devices.map((d) => { const o = el("option", "", d); o.value = d; return o; }));
      if (keep) cams.value = keep;
      said.textContent = !s.key ? t("col.pc_none") : s.pc_seen_s === null || s.pc_seen_s > 15 ? t("col.pc_off")
        : s.wanted && !s.devices.includes(s.wanted) ? t("col.pc_absent", { cam: s.wanted })   // unplugged: nothing comes
        : s.camera?.error ? `⚠️ ${s.camera.error}` : s.live ? t("col.pc_live", { fps: s.fps }) : t("col.pc_on");
      controls.hidden = !s.key;
      if (!opened) { opened = true; setup.open = !s.key; }
      if (s.key && !built) build(s);
      const v = s.camera?.values || {};
      for (const k of Object.keys(read)) {
        read[k].textContent = v[k] !== undefined ? t("col.pc_took", { v: v[k] }) : "";
        const one = slider[k];
        if (!one) continue;
        if (typeof v[k] === "number") widenTo(k, v[k]);
        // left to the camera: the slider shows what it took, sending nothing
        if (one.i.value === "" && typeof v[k] === "number" && document.activeElement !== one.r) one.r.value = v[k];
        const auto = MANUAL[k] && s.settings?.[MANUAL[k]];
        one.r.disabled = one.i.disabled = !!auto;
      }
      return s;
    } catch { said.textContent = ""; return null; }
  }

  go.addEventListener("click", async () => {
    if (!cams.value) return;
    await put({ wanted: cams.value });
    show();
    state();
  });
  halt.addEventListener("click", async () => {
    stop();
    await put({ wanted: "" });
    state();
  });
  link.addEventListener("click", async () => {
    if (!confirm(t("col.pc_link_q"))) return;
    const k = await call("/v1/aurora/astro/camera/key", { method: "POST" });
    const dl = bundle();
    // the steps in the order they are done (owner, 28 Dec: «non si capisce cosa bisogna fare»): the command sits
    // under step 4, the one that pastes it
    const list = (from, to) => {
      const ol = el("ol", "col-steps");
      ol.start = from;
      for (let n = from; n <= to; n++) ol.append(el("li", "", t(`col.pc_step${n}`)));
      return ol;
    };
    // the command in sight, with its copy (owner, 20 Oct: «il comando powershell nella pagina non c'è»: it was a
    // small grey box under the steps); shown once, as the key
    const cmd = el("pre", "col-text col-pc-cmd", k.command);
    const copy = el("button", "approve", `📋 ${t("col.pc_copy")}`);
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(k.command); copy.textContent = `✅ ${t("col.pc_copied")}`; }
      catch { getSelection().selectAllChildren(cmd); }
    });
    how.replaceChildren(el("strong", "", `🖥️ ${t("col.pc_how")}`), dl, list(1, 4),
      el("strong", "", t("col.pc_cmd")), cmd, copy, el("p", "muted", t("col.pc_cmd_once")), list(5, 6));
    setup.open = true;
    how.scrollIntoView({ behavior: "smooth", block: "start" });
    state();
  });
  // what it is and what to do, in sight before anything is pressed; «Collega il PC» puts the steps in its place
  const help = el("details", "col-pc-help");
  help.append(el("summary", "", t("col.pc_help_t")), el("p", "muted", t("col.pc_help")));
  how.append(help);
  const timer = setInterval(() => { if (!document.body.contains(card)) clearInterval(timer); else state(); }, 4000);
  state();
  return { row, setup, controls };
}
