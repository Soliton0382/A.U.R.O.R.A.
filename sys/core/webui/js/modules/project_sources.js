// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🔎 The source integrity audit of a project (kno_sources_audit, N206), next to its method box: the last report's
// counts and its weak sources, a button that runs it again, and — for a research project — whether the publication
// package may be made (it needs an audit of the current references; kno_sources_gate).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const ICONS = { red: "🔴", orange: "🟠", yellow: "🟡", green: "🟢", not_checked: "⚪" };

function draw(box, data) {
  const s = data?.last || data?.summary || null;
  const gate = data?.gate;
  const nodes = [];
  if (gate?.required) {
    nodes.push(el("p", gate.ok ? "muted" : "mm-warn", gate.ok ? t("prj.audit_gate_ok") : t("prj.audit_gate_no", { why: gate.why || "" })));
  } else {
    nodes.push(el("p", "muted", t("prj.audit_optional")));
  }
  if (!s) {
    nodes.push(el("p", "muted", t("prj.audit_none")));
  } else {
    const c = s.counts || {};
    nodes.push(el("p", "", t("prj.audit_summary", { date: s.date || "", n: s.total ?? 0 })
      + " " + Object.keys(ICONS).map((k) => `${ICONS[k]} ${c[k] ?? 0}`).join(" · ")));
    if (s.reserved) nodes.push(el("p", "muted", t("prj.audit_reserved")));
    if (s.yellow_bricks) nodes.push(el("p", "muted", t("prj.audit_bricks", { n: s.yellow_bricks })));
    for (const w of s.weak || []) {
      const row = el("div", "ev");
      row.append(el("span", "", `${w.icon} ${w.key}${w.role === "brick" ? " 🧱" : ""}`), el("span", "muted", w.ids || ""),
        el("span", "", (w.reasons || []).join("; ")));
      nodes.push(row);
    }
    if (s.roles) nodes.push(el("p", "muted", s.roles));
    if (s.report) nodes.push(el("p", "muted", t("prj.audit_report", { path: s.report })));
  }
  box.replaceChildren(...nodes);
}

export async function sourcesBox(name) {
  const holder = el("details", "prj-method-page prj-sources", null, el("summary", "", t("prj.audit_sources")));
  holder.title = t("prj.audit_hint");
  const out = el("div", "prj-sources-out");
  const run = el("button", "", t("prj.audit_run"));
  let gate = null;
  const load = async () => {
    try {
      const d = await call(`/v1/aurora/projects/${name}/audit-sources`);
      gate = d.gate;
      draw(out, d);
    } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
  };
  run.addEventListener("click", async () => {
    run.disabled = true;
    out.replaceChildren(el("p", "muted", t("prj.audit_running")));
    try {
      const d = await call(`/v1/aurora/projects/${name}/audit-sources`, { method: "POST", body: "{}" });
      draw(out, { summary: d.summary, gate });
      load();                                              // the gate read again: the new report counts
    } catch (e) { out.replaceChildren(el("p", "error", t("ev.error", { m: e.message }))); }
    run.disabled = false;
  });
  holder.append(run, out);
  holder.addEventListener("toggle", () => { if (holder.open && !out.childElementCount) load(); });
  return holder;
}
