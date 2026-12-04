// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 📖 N179: the programs' manuals (Administration). The handbooks on this computer, how Aurora reads them (local or
// cloud, the admin's choice), each program's card, and a search of the actions' memory to try it.
import { call } from "../api.js";
import { el } from "../dom.js";
import { apply, t } from "../i18n.js";

export default {
  id: "manuals",
  icon: "📘",
  title: "nav.manuals",
  adminOnly: true,

  mount(root) {
    root.classList.add("page");
    root.innerHTML = `
      <h2 data-i18n="manuals.title"></h2>
      <p class="muted" data-i18n="manuals.hint"></p>
      <div class="manuals-job muted"></div>
      <form class="manuals-search">
        <input type="search" data-i18n-placeholder="manuals.try" maxlength="300">
        <button type="submit" data-i18n="manuals.search"></button>
      </form>
      <div class="manuals-hits"></div>
      <table class="manuals-list"><thead><tr><th data-i18n="manuals.program"></th><th data-i18n="manuals.sources"></th>
        <th data-i18n="manuals.card"></th><th></th></tr></thead><tbody></tbody></table>
      <pre class="manuals-card"></pre>`;
    apply(root);
    this.root = root;
    root.querySelector(".manuals-search").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const q = root.querySelector(".manuals-search input").value.trim();
      const out = root.querySelector(".manuals-hits");
      if (!q) return;
      out.textContent = "…";
      try {
        const r = await call("/v1/aurora/manuals/search", { method: "POST", body: JSON.stringify({ query: q }) });
        out.replaceChildren(...(r.hits.length ? r.hits : [null]).map((h) => h
          ? el("div", "ev", `${h.level === "procedura" ? "✅" : "📖"} ${h.score.toFixed(2)} · ${h.text}${h.section ? ` — «${h.section}»` : ""}`)
          : el("div", "ev", t("manuals.none"))));
      } catch (e) { out.textContent = `⛔ ${e.message}`; }
    });
  },

  async enter() { await this.load(); },

  async load() {
    clearTimeout(this.timer);
    let r;
    try { r = await call("/v1/aurora/manuals"); } catch (e) {
      this.root.querySelector(".manuals-job").textContent = `⛔ ${e.message}`;
      return;
    }
    const job = r.job || {};
    this.root.querySelector(".manuals-job").textContent = job.state === "running"
      ? t("manuals.running", { program: job.program, done: job.done || 0, of: job.of || 0, where: job.where })
      : job.state === "failed" ? `⛔ ${job.program}: ${job.why}`
      : t("manuals.actions", { n: r.actions });
    const rows = r.programs.map((p) => {
      const tr = el("tr");
      const src = p.sources.map((s) => `${s.kind} ${s.lang} ${Math.round(s.size / 1024)} kB`).join(", ");
      const card = p.card ? (p.card.broken ? "⚠️" : t("manuals.cardinfo", { tasks: p.card.tasks, dropped: p.card.dropped, where: p.card.where || "?" })) : "—";
      const menu = p.menu && !p.menu.broken ? " · " + t("manuals.menuinfo", { items: p.menu.items, keys: p.menu.shortcuts }) : "";
      const cell = el("td");
      for (const where of ["cloud", "local"]) {
        const b = el("button", "", t(`manuals.${where}`));
        b.disabled = job.state === "running";
        b.onclick = async () => {
          try { await call("/v1/aurora/manuals/extract", { method: "POST", body: JSON.stringify({ program: p.program, where }) }); }
          catch (e) { alert(e.message); }
          this.load();
        };
        cell.append(b);
      }
      if (p.card && !p.card.broken) {
        const v = el("button", "", t("manuals.view"));
        v.onclick = async () => {
          const c = await call(`/v1/aurora/manuals/${encodeURIComponent(p.program)}`);
          this.root.querySelector(".manuals-card").textContent = c.sections.map((s) =>
            `■ ${s.section}\n` + s.tasks.map((x) => `  • ${x.task}: ${x.how.join(" → ")}`).join("\n")).join("\n\n");
        };
        cell.append(v);
      }
      tr.append(el("td", "", `${p.desk ? "🖥️ " : ""}${p.program}${p.installed ? "" : " " + t("manuals.absent")}`),
        el("td", "muted", src), el("td", "", card + menu), cell);
      return tr;
    });
    this.root.querySelector(".manuals-list tbody").replaceChildren(...rows);
    // while it reads, every 3 s, only while this page is on screen (no leave hook: the page hidden stops it)
    if (job.state === "running") this.timer = setTimeout(() => { if (this.root.offsetParent !== null && !document.hidden) this.load(); }, 3000);
  },
};
