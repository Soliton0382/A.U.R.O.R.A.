// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📷 The print in progress, live (N180 §13 D4-lite): state, progress, layer, time left, temperatures, and the printer's
// camera — live through the server (GET …/stream, one connection to the printer for every viewer), else a frame every
// FRAME_MS (GET …/frame); never the printer's address or stream URL in the page. The state every STATE_MS, only
// while this tab is on screen; nothing when hidden (the live stream's src taken away).
// 🎞️ The printer's own timelapses (prt_timelapse): the list from its history, copied into Aurora once, played here.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const enc = encodeURIComponent;
const FRAME_MS = 1500, STATE_MS = 5000;
const quiet = { method: "POST", body: "{}", quiet: true };       // no whole-page redraw: the player and the view stay
const hm = (s) => { const m = Math.round((s || 0) / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; };
const mb = (n) => `${((n || 0) / 2 ** 20).toFixed(1)} MB`;
const deg = (v, target) => (v == null ? "—" : `${Math.round(v)}${target ? `/${Math.round(target)}` : ""} °C`);
const when = (s) => (s ? new Date(s * 1000).toLocaleString() : "—");

let live = null;                                                  // the running view: { start, stop }

export function stopLive() { live?.stop(); }
export function startLive() { live?.start(); }
document.addEventListener("visibilitychange", () => { if (!document.hidden) startLive(); else stopLive(); });

function pick(printers, onChange, value) {
  const s = el("select");
  for (const p of printers) { const o = el("option", "", p.name); o.value = p.id; s.append(o); }
  if (value) s.value = value;
  s.addEventListener("change", () => onChange(s.value));
  return s;
}

// the first printer printing now, or null (the page opens on the live tab then)
export async function printingNow(printers) {
  for (const p of printers.filter((x) => x.reach?.ok)) {
    try {
      const s = (await call(`/v1/aurora/printers/${enc(p.id)}/status`)).status;
      if (["printing", "paused", "pausing"].includes(s.state)) return p.id;
    } catch { /* away: not this one */ }
  }
  return null;
}

const RING = 2 * Math.PI * 52;                                    // the progress ring's length (r = 52 in a 120 box)
const clock = (ms) => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

function ring() {
  const box = el("div", "prt-ring");
  box.innerHTML = `<svg viewBox="0 0 120 120" aria-hidden="true"><circle class="prt-ring-bg" cx="60" cy="60" r="52"/>`
    + `<circle class="prt-ring-fg" cx="60" cy="60" r="52" stroke-dasharray="${RING}" stroke-dashoffset="${RING}"/></svg>`;
  const pct = el("div", "prt-ring-pct", "—");
  box.append(pct);
  return { box, set(p) { pct.textContent = p == null ? "—" : `${Math.round(p)} %`; box.querySelector(".prt-ring-fg").setAttribute("stroke-dashoffset", String(RING * (1 - Math.min(100, Math.max(0, p || 0)) / 100))); } };
}

function cell(icon, label) {
  const c = el("div", "prt-cell");
  const v = el("b", "", "—");
  c.append(el("span", "prt-cell-icon", icon), v, el("small", "muted", label));
  return { c, set: (x) => { v.textContent = x; } };
}

// the live tab, laid out like a printer's own screen: the camera big, the ring with the %, the numbers, the
// temperatures, the spools loaded, the commands; when nothing prints, «ready» with the last job and its timelapse
export function renderLive(box, printers, first, openTimelapses) {
  stopLive();
  if (!printers.length) { box.replaceChildren(el("p", "muted", t("prt.none"))); live = null; return; }
  let pid = first || printers[0].id, timer = null, n = 0, url = null, busy = false, lastState = null;
  let streaming = null, retry = 0;                                // the live stream's token while it runs
  const base = () => `/v1/aurora/printers/${enc(pid)}`;
  // the camera, or the model's name on a plain card when there is no frame
  const img = el("img", "prt-cam"); img.alt = t("live.cam"); img.hidden = true;
  const noCam = el("div", "prt-cam-none");
  const camSay = el("p", "muted");
  const camOn = el("button", "", `📷 ${t("live.cam_on")}`); camOn.type = "button"; camOn.hidden = true;
  camOn.addEventListener("click", async () => {
    camOn.disabled = true;
    try { await call(`${base()}/camera`, quiet); camSay.textContent = t("live.cam_wait"); retry = 0; }
    catch (e) { camSay.textContent = t("ev.error", { m: e.message }); }
    camOn.disabled = false;
  });
  const cam = el("div", "prt-cam-box");
  cam.append(img, noCam);
  // the ring, the file, the numbers
  const rg = ring();
  const title = el("div", "prt-live-title", "—");
  const stateLine = el("div", "prt-live-state muted", "—");
  const layer = cell("🧱", t("live.c.layer")), took = cell("⏱️", t("live.c.elapsed")), left = cell("⏳", t("live.c.left")),
    ends = cell("🏁", t("live.c.ends"));
  const noz = cell("🔥", t("live.c.nozzle")), bed = cell("🟧", t("live.c.bed")), ch = cell("📦", t("live.c.chamber"));
  const nums = el("div", "prt-cells"); nums.append(layer.c, took.c, left.c, ends.c);
  const temps = el("div", "prt-cells"); temps.append(noz.c, bed.c, ch.c);
  const spools = el("div", "prt-spool-chips");
  const using = el("p", "prt-using"); using.hidden = true;  // owner, 20 Dec: the filament in use now
  let loaded = [];                                          // the user's spools in this printer's slots
  const warn = el("p", "error"); warn.hidden = true;
  const said = el("p", "result");
  // the commands: pause and resume at once, stop after an explicit yes (none of them starts a print: no approval card)
  const cmd = (what, label, cls) => {
    const b = el("button", cls, label); b.type = "button";
    b.addEventListener("click", async () => {
      if (what === "stop" && !confirm(t("live.stop_q"))) return;
      b.disabled = true;
      try { const r = await call(`${base()}/${what}`, quiet); said.textContent = r && r.pending && what === "stop" ? `⏳ ${t("prt.stop_pending")}` : `✅ ${t(`prt.${what}`)}`; said.className = "result"; n = 0; }  // C1067
      catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
      b.disabled = false;
    });
    return b;
  };
  const pause = cmd("pause", `⏸️ ${t("prt.pause")}`, ""), resume = cmd("resume", `▶️ ${t("prt.resume")}`, ""),
    stop = cmd("stop", `⏹️ ${t("prt.stop")}`, "danger");
  const btns = el("div", "keys-btns prt-live-btns"); btns.append(pause, resume, stop);
  // 💡 the printer's light (owner, 20 Dec): by hand, or on only while it prints (the printer's light_auto, prt_tlcap)
  let lightOn = null;
  const lightBtn = el("button", "", ""); lightBtn.type = "button";
  const paintLight = () => { lightBtn.textContent = lightOn ? `💡 ${t("live.light_off")}` : `🔦 ${t("live.light_on")}`; };
  lightBtn.addEventListener("click", async () => {
    lightBtn.disabled = true;
    try { lightOn = (await call(`${base()}/light`, { ...quiet, body: JSON.stringify({ on: !lightOn }) })).on; paintLight(); }
    catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
    lightBtn.disabled = false;
  });
  const auto = el("input"); auto.type = "checkbox";
  const autoBox = el("label", "prt-light-auto"); autoBox.append(auto, ` ${t("live.light_auto")}`);
  const syncAuto = () => { auto.checked = !!printers.find((p) => p.id === pid)?.light_auto; };
  auto.addEventListener("change", async () => {
    try {
      await call(base(), { method: "PUT", body: JSON.stringify({ light_auto: auto.checked }), quiet: true });
      const p = printers.find((x) => x.id === pid); if (p) p.light_auto = auto.checked;
    } catch (e) { auto.checked = !auto.checked; said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
  });
  // 👁️ N194: what the camera watch does when it sees a failing print (off · tell me · tell me and pause)
  const watchSel = el("select", "prt-watch");
  for (const m of ["off", "warn", "pause"]) { const o = el("option", "", t(`live.watch_${m}`)); o.value = m; watchSel.append(o); }
  const watchBox = el("label", "prt-watch-box"); watchBox.append(`👁️ ${t("live.watch")} `, watchSel);
  const syncWatch = () => { watchSel.value = printers.find((p) => p.id === pid)?.watch || "warn"; };
  watchSel.addEventListener("change", async () => {
    const p = printers.find((x) => x.id === pid), was = p?.watch || "warn";
    try { await call(base(), { method: "PUT", body: JSON.stringify({ watch: watchSel.value }), quiet: true }); if (p) p.watch = watchSel.value; }
    catch (e) { watchSel.value = was; said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
  });
  const lights = el("div", "keys-btns prt-light"); lights.append(lightBtn, autoBox, watchBox);
  paintLight(); syncAuto(); syncWatch();
  // nothing printing: «ready», the last job, how it ended, its timelapse
  const ready = el("div", "prt-ready"); ready.hidden = true;
  const panel = el("div", "prt-live-panel");
  const head = el("div", "prt-live-head"); head.append(rg.box, el("div", "", ""));
  head.lastChild.append(title, stateLine);
  panel.append(head, nums, temps, using, spools, warn, btns, lights, said, ready);
  const drawSpools = async () => {
    try {
      const mine = (await call("/v1/aurora/spools")).spools.filter((s) => s.printer === pid && s.slot)
        .sort((a, b) => a.slot - b.slot);
      loaded = mine;
      spools.replaceChildren(...mine.map((s) => {
        const chip = el("span", "prt-spool-chip");
        const dot = el("span", "prt-dot"); if (s.hex) dot.style.background = s.hex;
        chip.append(dot, document.createTextNode(` ${s.slot} · ${s.material} ${s.colour || ""}`.trimEnd()));
        return chip;
      }));
    } catch { spools.replaceChildren(); }
  };
  // the slot in use as the printer reports it (its unit's state, read every 30 s at most), else the job's filaments
  const drawUsing = (going, slots, job) => {
    const on = going ? (slots || []).find((x) => x.active && x.loaded) : null;
    using.hidden = !going || (!on && !job.length);
    if (using.hidden) return;
    if (on) {
      const sp = loaded.find((x) => x.slot === on.slot);
      const dot = el("span", "prt-dot"); dot.style.background = on.hex || sp?.hex || "";
      using.replaceChildren(`🧵 ${t("live.using")}: `, dot, ` ${t("spl.slot")} ${on.slot} · ${on.material}`
        + ` ${sp?.colour || on.name || ""}`.trimEnd());
      return;
    }
    using.replaceChildren(`🧵 ${t("live.using_job")}: ${job.map((x) => `${x.label} ${x.grams} g`).join(" · ")}`,
      el("small", "muted", ` (${t("live.using_unknown")})`));
  };
  const drawReady = async () => {
    ready.replaceChildren(el("h4", "", `✅ ${t("live.ready")}`));
    try {
      const last = (await call(`${base()}/timelapses`)).last;
      if (!last) { ready.append(el("p", "muted", t("live.no_last"))); return; }
      const how = { 1: `✅ ${t("live.r.done")}`, 2: `⏹️ ${t("live.r.stopped")}`, 3: `⏹️ ${t("live.r.stopped")}` }[last.result] || "—";
      ready.append(el("p", "", `${t("live.last")}: ${last.name || "—"} · ${how}`),
        el("p", "muted", `${when(last.begin)} → ${when(last.end)}`));
      if ((last.here || last.ready || last.aurora) && openTimelapses) {
        const b = el("button", "", `🎞️ ${t("live.last_tl")}`); b.type = "button"; b.addEventListener("click", () => openTimelapses(pid));
        ready.append(b);
      }
    } catch (e) { ready.append(el("p", "muted", t("ev.error", { m: e.message }))); }
  };
  const drawState = async () => {
    try {
      const got = await call(`${base()}/status`);
      const s = got.status;
      const tp = s.temps || {};
      const going = ["printing", "paused", "pausing", "stopping"].includes(s.state);
      rg.set(going ? s.progress : null);
      title.textContent = s.file || (going ? "—" : t("live.ready"));
      noCam.textContent = `🖨️ ${s.file || t("live.ready")}`;
      stateLine.textContent = t(`prt.st.${s.state}`);
      layer.set(going ? `${s.layer ?? "—"}/${s.layers ?? "—"}` : "—");
      took.set(going && s.elapsed_s ? hm(s.elapsed_s) : "—");
      left.set(going && s.remaining_s ? hm(s.remaining_s) : "—");
      ends.set(going && s.remaining_s ? clock(Date.now() + s.remaining_s * 1000) : "—");
      noz.set(deg(tp.nozzle, tp.nozzle_target)); bed.set(deg(tp.bed, tp.bed_target)); ch.set(deg(tp.chamber));
      if (s.light != null && s.light !== lightOn) { lightOn = s.light; paintLight(); }
      warn.hidden = !(s.exceptions || []).length;
      warn.textContent = `⚠️ ${t("live.exceptions", { list: (s.exceptions || []).join(", ") })}`;
      pause.hidden = !(s.state === "printing"); resume.hidden = s.state !== "paused"; stop.hidden = !going || s.state === "stopping";
      btns.hidden = !going;
      drawUsing(going, s.slots, got.using || []);
      nums.hidden = !going;
      if (!going && lastState !== s.state) drawReady();
      ready.hidden = going;
      lastState = s.state;
    } catch (e) { stateLine.textContent = t("ev.error", { m: e.message }); }
  };
  const drawFrame = async () => {
    try {
      const r = await fetch(`${base()}/frame`, { credentials: "same-origin", cache: "no-store" });
      if (!r.ok) throw new Error(String(r.status));
      const next = URL.createObjectURL(await r.blob());
      img.src = next; img.hidden = false; noCam.hidden = true;
      if (url) URL.revokeObjectURL(url);
      url = next; camSay.textContent = ""; camOn.hidden = true;
    } catch {
      img.hidden = !url; noCam.hidden = !!url; camSay.textContent = t("live.cam_off"); camOn.hidden = false;
    }
  };
  const shown = () => box.isConnected && box.offsetParent !== null && !document.hidden;
  // 📺 the live view (owner, 20 Dec): the printer's MJPEG through the server, one <img>; only while the tab is on
  // screen (the src taken away when hidden: the server closes the printer's connection); if it drops, /frame again
  const stopStream = () => { if (streaming) { streaming = null; img.removeAttribute("src"); } };
  const startStream = () => {
    if (streaming || Date.now() < retry) return;
    const token = String(Date.now());
    streaming = token;
    img.onerror = () => {
      if (streaming !== token) return;                            // an old stream, or taken away on purpose
      streaming = null; retry = Date.now() + 20000;                // the still frames meanwhile; the live again later
      img.removeAttribute("src");
    };
    img.src = `${base()}/stream?v=${token}`;
    img.hidden = false; noCam.hidden = true;
  };
  const tick = async () => {
    timer = null;
    if (!shown() || busy) return;                                 // hidden: stops; the tab or the page starts it again
    busy = true;
    try {
      if (n++ % Math.round(STATE_MS / FRAME_MS) === 0) await drawState();
      if (!streaming) await drawFrame();
      if (!streaming && url) startStream();                        // a frame came: the camera is on, go live
    } finally { busy = false; }
    if (shown() && !timer) timer = setTimeout(tick, FRAME_MS);
  };
  live = {
    start() { if (!timer && !busy) { n = 0; tick(); } },
    stop() { clearTimeout(timer); timer = null; stopStream(); },
  };
  const choose = printers.length > 1 ? [pick(printers, (v) => {
    stopStream(); retry = 0;
    pid = v; n = 0; lastState = null; lightOn = null; paintLight(); syncAuto(); syncWatch(); if (url) { URL.revokeObjectURL(url); url = null; } drawSpools(); live.start();
  }, pid)] : [];
  const left_ = el("div", "prt-live-cam"); left_.append(cam, camSay, camOn);
  const grid = el("div", "prt-live-grid"); grid.append(left_, panel);
  box.replaceChildren(...choose, grid, el("p", "muted", t("live.hint")));
  drawSpools();
  live.start();
}

export async function renderTimelapses(box, printers, first) {
  if (!printers.length) { box.replaceChildren(el("p", "muted", t("prt.none"))); return; }
  let pid = first || printers[0].id;
  const player = el("video", "prt-video"); player.controls = true; player.preload = "metadata"; player.hidden = true;
  const said = el("p", "result");
  const list = el("div", "prt-scroll");
  const vurl = (task) => `/v1/aurora/printers/${enc(pid)}/timelapses/${enc(task)}/video`;
  const play = (it, own = false) => { player.src = vurl(own ? `${it.task}_aurora` : it.task); player.hidden = false; player.play().catch(() => {}); player.scrollIntoView({ block: "nearest" }); };
  const draw = async () => {
    list.replaceChildren(el("p", "muted", t("tl.loading")));
    let r;
    try { r = await call(`/v1/aurora/printers/${enc(pid)}/timelapses`); }
    catch (e) { list.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); return; }
    const rows = r.items.map((it) => {
      const row = el("div", "prt-tl-row");
      const what = it.aurora ? `✨ ${t("tl.aurora")}` : it.here ? `✅ ${t("tl.here")}` : it.ready ? `📼 ${t("tl.ready")}` : it.raw ? `🧩 ${t("tl.raw")}` : "";
      row.append(el("span", "", `🎞️ ${it.name || it.task} · ${when(it.begin)}${it.duration_s ? ` · ${it.duration_s} s` : ""}`
        + `${it.bytes ? ` · ${mb(it.bytes)}` : ""} · ${what}`));
      const btns = el("span", "keys-btns");
      if (it.aurora) {                                            // C1027: Aurora's own video first
        const mine = el("button", "approve", `▶️ ${t("tl.play")}`); mine.type = "button";
        mine.addEventListener("click", () => play(it, true));
        const a = el("a", "button", `⬇️ ${t("tl.download")}`); a.href = vurl(`${it.task}_aurora`);
        a.download = `${(it.name || it.task).replace(/\.gcode$/, "")}-aurora.mp4`;
        btns.append(mine, a);
      }
      if (it.here || it.ready) {
        const go = el("button", "", `▶️ ${t(it.aurora ? "tl.play_printer" : "tl.play")}`); go.type = "button";
        go.addEventListener("click", async () => {
          go.disabled = true;
          try {
            if (!it.here) {
              said.textContent = t("tl.fetching"); said.className = "result";
              await call(`/v1/aurora/printers/${enc(pid)}/timelapses/${enc(it.task)}/fetch`, quiet);
              it.here = true; said.textContent = "";
            }
            play(it);
          } catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
          go.disabled = false;
        });
        btns.append(go);
      }
      if (it.here) {
        const a = el("a", "button", `⬇️ ${t("tl.download")}`); a.href = vurl(it.task); a.download = `${(it.name || it.task).replace(/\.gcode$/, "")}.mp4`;
        btns.append(a);
      }
      if (it.raw && !it.ready) {
        const mk = el("button", "", `🎞️ ${t("tl.render")}`); mk.type = "button";
        mk.addEventListener("click", async () => {
          mk.disabled = true;
          try { await call(`/v1/aurora/printers/${enc(pid)}/timelapses/${enc(it.task)}/render`, quiet); said.textContent = t("tl.rendering"); said.className = "result"; }
          catch (e) { said.textContent = t("ev.error", { m: e.message }); said.className = "result error"; }
          mk.disabled = false;
        });
        btns.append(mk);
      }
      row.append(btns);
      return row;
    });
    const away = r.away ? [el("p", "muted", `⚠️ ${t("tl.away")}`)] : [];
    list.replaceChildren(...away, ...(rows.length ? rows : [el("p", "muted", t("tl.none"))]));
  };
  const again = el("button", "", `🔄 ${t("tl.refresh")}`); again.type = "button";
  again.addEventListener("click", draw);
  const head = printers.length > 1 ? [pick(printers, (v) => { pid = v; player.hidden = true; player.removeAttribute("src"); draw(); }, pid)] : [];
  box.replaceChildren(el("p", "muted", t("tl.hint")), ...head, again, player, said, list);
  await draw();
}
