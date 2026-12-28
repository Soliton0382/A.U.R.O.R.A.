// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🦠 The machine's antivirus, a page of the security area (N200; owner, 28 Dec: «la scheda antivirus… completa, un
// resoconto delle esclusioni presenti, dei rilevamenti fatti e risolti o attivi, eventuali scansioni fatte da Aurora,
// AV rilevato… gestione con schede»). Whatever the product (a driver per product in root's helper): five tabs —
// overview (product, health, Aurora's check, a file to try), detections (incidents of kind «antivirus», closed here
// or in Incidents and defence), Aurora's scans, the product's exclusions and own scans, the news of its logs.
import { call } from "../api.js";
import { el, toBase64, useCss } from "../dom.js";
import { apply, t } from "../i18n.js";

const TABS = ["overview", "detections", "scans", "exclusions", "log"];
const VERDICT = { clean: "✅", threat: "🦠", encrypted: "🔒", error: "⚠️", off: "⏸️", absent: "—" };
const HEALTH = { good: "ok", suspicious: "warn", bad: "bad" };
const when = (s) => (s ? new Date(s * 1000).toLocaleString() : "—");

export default {
  id: "secav",
  icon: "🦠",
  title: "nav.sec.av",

  mount(root, ctx) {
    this.ctx = ctx;
    useCss("/static/css/projects.css");
    useCss("/static/css/antivirus.css");
    root.classList.add("page");
    root.innerHTML = `<h2 data-i18n="nav.sec.av"></h2><p class="muted" data-i18n="av.hint"></p>
      <div class="prj-tabs">${TABS.map((x, i) => `<button type="button" class="cat-chip${i ? "" : " on"}" data-tab="${x}" data-i18n="av.tab.${x}"></button>`).join("")}
        <button type="button" class="av-refresh" data-i18n="av.refresh"></button></div>
      ${TABS.map((x, i) => `<div class="av-tab" data-tab="${x}"${i ? " hidden" : ""}></div>`).join("")}`;
    apply(root);
    this.root = root;
    this.tab = "overview";
    root.querySelectorAll(".prj-tabs .cat-chip").forEach((b) => b.addEventListener("click", () => {
      root.querySelectorAll(".prj-tabs .cat-chip").forEach((x) => x.classList.toggle("on", x === b));
      root.querySelectorAll(".av-tab").forEach((p) => { p.hidden = p.dataset.tab !== b.dataset.tab; });
      this.tab = b.dataset.tab;
    }));
    root.querySelector(".av-refresh").addEventListener("click", async (e) => {
      e.target.disabled = true;
      try { await call("/v1/aurora/security/antivirus/events", { method: "POST", quiet: true }); } catch { /* shown below */ }
      e.target.disabled = false;
      this.enter();
    });
  },

  pane(name) { return this.root.querySelector(`.av-tab[data-tab="${name}"]`); },

  async enter() {
    let r;
    try { r = await call("/v1/aurora/security/antivirus"); }
    catch (e) { this.pane("overview").replaceChildren(el("p", "warn", e.message)); return; }
    this.r = r;
    this.overview(r);
    this.detections(r);
    this.scans(r);
    this.exclusions(r);
    this.log(r);
  },

  stat(big, label, cls = "") { const b = el("div", `td-stat ${cls}`); b.append(el("strong", "", big), el("small", "muted", label)); return b; },

  overview(r) {
    const p = this.pane("overview");
    const name = r.engine?.driver && r.engine.driver !== "none" ? r.engine.name || r.engine.driver : t("av.none");
    const stats = el("div", "td-stats av-stats");
    const product = this.stat(r.engine?.icon ? name : `🛡️ ${name}`, t(r.installed ? "av.found" : "av.not_installed"), r.installed ? "" : "warn");
    if (r.engine?.icon) {                       // the vendor's own icon, fetched again by Aurora every week
      const img = el("img", "av-logo");
      img.alt = "";
      img.src = `/v1/aurora/security/antivirus/icon/${encodeURIComponent(r.engine.driver)}?v=${r.engine.icon}`;
      product.querySelector("strong").prepend(img);
    }
    stats.append(product,
      this.stat(`${{ good: "💚", suspicious: "🟠", bad: "🔴" }[r.health.state] || "❔"} ${t(`av.health.${r.health.state}`) || r.health.state}`,
        r.health.since ? t("av.health_since", { at: r.health.since.replace("T", " ").slice(0, 19) }) : t("av.health_label"), HEALTH[r.health.state] || ""),
      this.stat(`⚙️ ${t(`av.mode.${r.mode}`)}`, t("av.mode_label")),
      this.stat(`${r.counts.scans}`, t("av.n_scans", { clean: r.counts.clean, threats: r.counts.threats })),
      this.stat(`${r.counts.open}`, t("av.n_open", { closed: r.counts.closed }), r.counts.open ? "bad" : "ok"),
      this.stat(`${r.counts.exclusions}`, t("av.n_exclusions")));
    const how = el("div", "card av-how");
    how.append(el("h3", "", t("av.how_title")), el("p", "muted", t("av.how")));
    const tryIt = el("div", "card av-try");
    const file = el("input");
    file.type = "file";
    const out = el("p", "muted");
    const go = el("button", "", `🔍 ${t("av.try")}`);
    go.addEventListener("click", async () => {
      const f = file.files?.[0];
      if (!f) return;
      go.disabled = true;
      out.className = "muted";
      out.textContent = t("av.scanning");
      try {
        const v = await call("/v1/aurora/security/antivirus/scan", { method: "POST", body: JSON.stringify({ name: f.name, data: await toBase64(f) }) });
        out.className = v.verdict === "clean" ? "ok" : v.verdict === "threat" ? "bad" : "warn";
        out.textContent = `${VERDICT[v.verdict] || "⚠️"} ${t(`av.verdict.${v.verdict}`)}${v.said ? ` — ${v.said}` : ""}`;
        this.enter();
      } catch (e) { out.className = "warn"; out.textContent = e.message; }
      go.disabled = false;
    });
    tryIt.append(el("h3", "", t("av.try_title")), el("p", "muted", t("av.try_hint")), file, go, out);
    p.replaceChildren(stats, how, tryIt);
  },

  detections(r) {
    const p = this.pane("detections");
    if (!r.detections.length) { p.replaceChildren(el("p", "ok", `✅ ${t("av.no_detections")}`)); return; }
    p.replaceChildren(...r.detections.map((i) => {
      const c = el("div", `card av-det ${i.status === "open" ? "open" : "closed"}`);
      const head = el("div", "av-det-head");
      head.append(el("span", `pill ${i.status === "open" ? "bad" : "ok"}`, t(i.status === "open" ? "av.active" : "av.resolved")),
        el("strong", "", ` ${i.detail?.title || i.source}`), el("span", "muted", ` · ${i.source} · ${new Date(i.received_ts * 1000).toLocaleString()}`
          + (i.repeats ? ` · ${t(i.repeats === 1 ? "sec.repeats_one" : "sec.repeats", { n: i.repeats })}` : "")));
      c.append(head);
      if (i.detail?.what) c.append(el("p", "av-what", `🦠 ${i.detail.what}`));
      if (i.samples?.length > 1) {
        const d = el("details");
        d.append(el("summary", "", t("sec.samples")), el("pre", "sec-samples", i.samples.join("\n")));
        c.append(d);
      }
      if (i.status === "open") {
        const close = el("button", "", `✔️ ${t("av.resolve")}`);
        close.addEventListener("click", async () => {
          close.disabled = true;
          try { await call(`/v1/aurora/incidents/${encodeURIComponent(i.id)}/close`, { method: "POST", body: JSON.stringify({}) }); this.enter(); }
          catch (e) { close.disabled = false; c.append(el("p", "warn", e.message)); }
        });
        c.append(close);
      } else if (i.closed) c.append(el("p", "muted", t("av.closed_at", { at: String(i.closed).replace("T", " ").slice(0, 16) })));
      return c;
    }));
  },

  scans(r) {
    const p = this.pane("scans");
    if (!r.scans.length) { p.replaceChildren(el("p", "muted", t("av.no_scans"))); return; }
    const table = el("table", "av-table");
    const head = el("tr");
    for (const k of ["when", "file", "verdict", "time"]) head.append(el("th", "", t(`av.col.${k}`)));
    table.append(head);
    for (const s of r.scans) {
      const row = el("tr", s.verdict === "threat" ? "bad" : "");
      row.append(el("td", "", when(s.at)), el("td", "", s.file), el("td", "", `${VERDICT[s.verdict] || "⚠️"} ${t(`av.verdict.${s.verdict}`)}${s.verdict !== "clean" && s.said ? ` — ${s.said}` : ""}`),
        el("td", "", `${Math.round(s.ms)} ms`));
      table.append(row);
    }
    p.replaceChildren(el("p", "muted", t("av.scans_hint")), table);
  },

  exclusions(r) {
    const p = this.pane("exclusions");
    const parts = [el("h3", "setting-cat", t("av.excl_title")), el("p", "muted", t("av.excl_hint"))];
    if (r.exclusions.length) {
      const table = el("table", "av-table");
      const head = el("tr");
      head.append(el("th", "", t("av.col.what")), el("th", "", t("av.col.where")));
      table.append(head);
      for (const x of r.exclusions) { const row = el("tr"); row.append(el("td", "av-mono", x.what), el("td", "muted", x.where)); table.append(row); }
      parts.push(table);
    } else parts.push(el("p", "muted", t(r.installed ? "av.no_exclusions" : "av.not_installed")));
    parts.push(el("h3", "setting-cat", t("av.own_scans")));
    if (r.engine_scans.length) {
      const table = el("table", "av-table");
      const head = el("tr");
      for (const k of ["when", "name", "result"]) head.append(el("th", "", t(`av.col.${k}`)));
      table.append(head);
      for (const s of r.engine_scans) { const row = el("tr"); row.append(el("td", "", when(s.at)), el("td", "", s.name), el("td", "av-mono", s.last || "—")); table.append(row); }
      parts.push(table);
    } else parts.push(el("p", "muted", t("av.no_own_scans")));
    p.replaceChildren(...parts);
  },

  log(r) {
    const p = this.pane("log");
    if (!r.news.length) { p.replaceChildren(el("p", "muted", t("av.no_news"))); return; }
    p.replaceChildren(el("p", "muted", t("av.log_hint")), ...r.news.map((n) => {
      const row = el("div", `av-news${n.detection ? " hit" : ""}`);
      row.append(el("span", "pill", t(`av.log.${n.log}`)), el("span", "muted", ` ${when(n.at)} `), el("code", "av-mono", n.line));
      return row;
    }));
  },
};
