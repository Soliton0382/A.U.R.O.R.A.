// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🖨️ 3D printers (N180 phase A): each user's own printers — add, change, remove, «reachable from this server?», the
// state, the files, start (an approval card), pause, resume, stop — and their filament spools (printers_spools.js).
// The admin sees, below, who has which printer (never a code) and how many spools. Hook for phase B/C: `hasPrinter()`
// tells the chat whether to show the camera button beside the brain.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { bus } from "../bus.js";
import { renderSpools } from "./printers_spools.js";

let count = null;
// the chat's camera button (phase B/C) asks here: shown only when the user has a printer
export async function hasPrinter() {
  if (count === null) {
    try { count = (await call("/v1/aurora/printers")).printers.length; } catch { count = 0; }
  }
  return count > 0;
}

function field(label, input) {
  const row = el("label", "plug-field");
  row.append(el("span", "", label), input);
  return row;
}

function input(name, value = "", type = "text") {
  const i = el("input");
  i.name = name; i.type = type; i.value = value ?? "";
  i.autocomplete = "off"; i.spellcheck = false;
  return i;
}

export default {
  id: "printers",
  icon: "🖨️",
  title: "nav.printers",

  mount(root) {
    root.classList.add("page");
    this.root = root;
  },

  async enter() {
    let r, me;
    try {
      [r, me] = await Promise.all([call("/v1/aurora/printers"), call("/v1/aurora/me")]);
    } catch (e) { this.root.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); return; }
    count = r.printers.length;
    const list = el("div", "prt-list");
    for (const p of r.printers) list.append(this.card(p));
    if (!r.printers.length) list.append(el("p", "muted", t("prt.none")));
    const spools = el("div", "prt-spools");
    const slicer = el("p", "muted prt-slicer", `⏳ ${t("prt.slicer.wait")}`);
    this.root.replaceChildren(el("h2", "", t("prt.title")), el("p", "muted", t("prt.hint")),
      el("p", "muted", `🔓 ${t("prt.plain")}`), slicer, list, this.form(r.drivers), spools);
    this.slicerLine(slicer).catch(() => slicer.replaceChildren());
    renderSpools(spools, r.printers).catch((e) => spools.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))));
    if (me.admin) this.everyone();
  },

  // N180 C: which slicer version prints for the services' account, or the command to install it; the admin also sees
  // a newer version and its trial
  async slicerLine(box) {
    const s = await call("/v1/aurora/printers/slicer");
    const line = s.ok
      ? `✅ ${t(s.active ? "prt.slicer.on" : "prt.slicer.own", { v: s.active, a: s.account })}`
      : `⚠️ ${t(s.active ? "prt.slicer.broken" : "prt.slicer.off", { v: s.active, a: s.account })} — ${s.install}`;
    box.replaceChildren(document.createTextNode(line));
    const c = s.candidate || {};
    if (c.version) {
      const why = (c.why || []).join("; ");
      const say = { agree: () => t("prt.slicer.trial.agree", { v: c.version }),
        disagree: () => t("prt.slicer.trial.disagree", { v: c.version, why }),
        failed: () => t("prt.slicer.trial.failed", { v: c.version, why }),
        by_hand: () => t("prt.slicer.trial.by_hand", { v: c.version, why }) }[c.verdict]
        || (() => t("prt.slicer.trial.none", { v: c.version }));
      box.append(el("br"), document.createTextNode(`🆕 ${say()}`));
    }
    const last = (s.latest || {}).version;
    if (last && !c.version && last !== s.active) box.append(el("br"), document.createTextNode(`🆕 ${t("prt.slicer.latest", { v: last })}`));
    const notes = (c.notes || (last && !c.version && last !== s.active ? s.latest.notes : "") || s.notes || "");
    if (notes.startsWith("https://github.com/")) {
      const a = el("a", "", ` ${t("prt.slicer.notes")}`); a.href = notes; a.target = "_blank"; a.rel = "noopener";
      box.append(" ", a);
    }
    if (s.known_good) box.append(el("br"), document.createTextNode(`${t("prt.slicer.known")}: ${s.known_good.join(", ")}`));
  },

  reachLine(p) {
    const r = p.reach;
    if (!r) return `⏳ ${t("prt.reach.never")}`;
    if (!r.ok) return `⚠️ ${t("prt.reach.no")} — ${t("prt.reach.relay")}`;
    if (r.auth === "wrong") return `❌ ${t("prt.reach.code")}`;
    const lan = r.lan_only === false ? ` · ⚠️ ${t("prt.reach.lan")}` : "";
    return `✅ ${t("prt.reach.ok", { ms: r.ms })}${lan}`;
  },

  card(p) {
    const box = el("details", "report");
    box.append(el("summary", "", `🖨️ ${p.name} · ${p.address}${p.host ? ` (${p.host})` : ""}`));
    const reach = el("p", "muted", this.reachLine(p));
    const warn = p.code === "set" ? null : el("p", "error", `⚠️ ${t(p.code === "default" ? "prt.code.default" : "prt.code.empty")}`);
    const state = el("div", "prt-state muted");
    const out = el("p", "result");
    const say = (txt, bad) => { out.textContent = txt; out.className = bad ? "result error" : "result"; };
    const btn = (label, fn, cls = "") => {
      const b = el("button", cls, label); b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true;
        try { await fn(); } catch (e) { say(t("ev.error", { m: e.message }), true); }
        b.disabled = false;
      });
      return b;
    };
    const base = `/v1/aurora/printers/${encodeURIComponent(p.id)}`;
    const showState = async () => {
      const s = (await call(`${base}/status`)).status;
      const tp = s.temps || {};
      state.textContent = t("prt.state", { st: t(`prt.st.${s.state}`), pr: s.progress ?? "—", file: s.file || "—",
        noz: tp.nozzle ?? "—", bed: tp.bed ?? "—" });
    };
    const files = el("div", "prt-files");
    const listFiles = async () => {
      const fs = (await call(`${base}/files`)).files;
      files.replaceChildren(...(fs.length ? fs.map((f) => {
        const row = el("div", "keys-btns");
        row.append(el("span", "", `📄 ${f.name}`), btn(`▶️ ${t("prt.start")}`, async () => {
          const r = await call(`${base}/start`, { method: "POST", body: JSON.stringify({ file: f.name }) });
          say(`📬 ${t("prt.start.asked", { id: r.approval })}`);
          bus.emit("approvals-changed");
        }, "approve"));
        return row;
      }) : [el("p", "muted", t("prt.files.none"))]));
    };
    const cmd = (what) => async () => { await call(`${base}/${what}`, { method: "POST", body: "{}" }); say(`✅ ${t(`prt.${what}`)}`); await showState(); };
    const actions = el("div", "keys-btns");
    actions.append(
      btn(`📡 ${t("prt.check")}`, async () => { p.reach = (await call(`${base}/check`, { method: "POST", body: "{}" })).reach; reach.textContent = this.reachLine(p); }),
      btn(`📊 ${t("prt.status")}`, showState), btn(`📁 ${t("prt.files")}`, listFiles),
      btn(`⏸️ ${t("prt.pause")}`, cmd("pause")), btn(`⏯️ ${t("prt.resume")}`, cmd("resume")), btn(`⏹️ ${t("prt.stop")}`, cmd("stop")),
      btn(`🗑️ ${t("prt.remove")}`, async () => {
        if (!confirm(t("prt.remove.q", { name: p.name }))) return;
        await call(base, { method: "DELETE" }); await this.enter();
      }));
    const code = input("code", "", "password");
    code.placeholder = t("prt.code.keep");
    const saveCode = btn(`💾 ${t("prt.code.save")}`, async () => {
      if (!code.value) return;
      await call(base, { method: "PUT", body: JSON.stringify({ code: code.value }) });
      code.value = "";                                  // never left on the page
      await this.enter();
    });
    box.append(reach, ...(warn ? [warn] : []), actions, state, files, field(t("prt.code"), code), saveCode, out);
    return box;
  },

  form(drivers) {
    const f = el("form", "import");
    const name = input("name"); name.required = true; name.placeholder = t("prt.name");
    const addr = input("address"); addr.required = true; addr.placeholder = "192.168.1.50";
    const serial = input("serial"); serial.placeholder = t("prt.serial");
    const code = input("code", "", "password"); code.placeholder = t("prt.code");
    const drv = el("select");
    for (const d of drivers) { const o = el("option", "", t(`prt.drv.${d.id}`).startsWith("prt.drv.") ? d.label : t(`prt.drv.${d.id}`)); o.value = d.id; drv.append(o); }
    const go = el("button", "", `➕ ${t("prt.add")}`); go.type = "submit";
    const out = el("p", "result");
    f.append(el("h3", "setting-cat", t("prt.new")), field(t("prt.name"), name), field(t("prt.driver"), drv),
      field(t("prt.address"), addr), field(t("prt.serial"), serial), field(t("prt.code"), code),
      el("p", "muted", t("prt.code.hint")), go, out);
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      go.disabled = true;
      out.textContent = t("prt.checking");
      try {
        await call("/v1/aurora/printers", { method: "POST", body: JSON.stringify({ name: name.value.trim(), driver: drv.value,
          address: addr.value.trim(), serial: serial.value.trim(), code: code.value }) });
        code.value = "";
        await this.enter();
      } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
      go.disabled = false;
    });
    return f;
  },

  async everyone() {
    const box = el("div", "prt-all");
    this.root.append(box);
    let r;
    try { r = await call("/v1/aurora/printers/all"); } catch (e) { box.append(el("p", "error", t("ev.error", { m: e.message }))); return; }
    box.append(el("h3", "setting-cat", `🗝️ ${t("prt.all")}`), el("p", "muted", t("prt.all.hint")));
    if (!r.printers.length) box.append(el("p", "muted", t("prt.none")));
    for (const p of r.printers) {
      box.append(el("p", "", p.error ? `👤 ${p.user || "—"}: ⚠️ ${t("prt.all.unreadable")}`
        : `👤 ${p.user || "—"} · 🖨️ ${p.name} · ${p.address} · ${this.reachLine(p)}`));
    }
    const sp = Object.entries(r.spools || {}).map(([u, n]) => `${u || "—"}: ${n ?? "?"}`).join(" · ");
    box.append(el("p", "muted", `🧵 ${t("spl.count")}: ${sp || "—"}`));
    await this.allowList(box);
  },

  // C898 (N176 L5): the LAN addresses the admin approves for the other users' printers
  async allowList(box) {
    let r;
    try { r = await call("/v1/aurora/printers/allowed"); } catch (e) { box.append(el("p", "error", t("ev.error", { m: e.message }))); return; }
    const list = el("textarea", "");
    list.rows = 3;
    list.value = (r.addresses || []).join("\n");
    const go = el("button", "", t("prt.allowed.save"));
    const out = el("p", "muted", "");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const a = list.value.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
        const got = await call("/v1/aurora/printers/allowed", { method: "PUT", body: JSON.stringify({ addresses: a }) });
        list.value = got.addresses.join("\n");
        out.textContent = t("prt.allowed.saved");
        out.className = "muted";
      } catch (e) { out.textContent = t("ev.error", { m: e.message }); out.className = "result error"; }
      go.disabled = false;
    });
    box.append(el("h4", "", `🔐 ${t("prt.allowed")}`), el("p", "muted", t("prt.allowed.hint")), list, go, out);
  },
};
