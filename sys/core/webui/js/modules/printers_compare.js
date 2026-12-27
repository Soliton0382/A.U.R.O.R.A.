// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// ⚖️ The variants' table of the 3D models page (prt_library_compare; owner, 26 Dec: «2–3 varianti… ore e grammi»),
// split from printers_library.js (its size ceiling): `sent` is that page's send form, given by the caller.
import { el } from "../dom.js";
import { t } from "../i18n.js";

const hm = (s) => { const m = Math.round((s || 0) / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; };

// ⚖️ the variants' table: each row its time and grams against the first, the fastest and the lightest marked; «use
// this» opens the usual send form of that variant's own job
export function compareTable(r, printers, sent) {
  const wrap = el("div", "prt-compare");
  const base = r.variants.find((v) => !v.error);
  const table = el("table", "prt-compare-table");
  const head = el("tr");
  for (const k of ["variant", "time", "grams", "layers", ""]) head.append(el("th", "", k ? t(`lib.cmp_${k}`) : ""));
  table.append(head);
  const pick = el("div");
  const delta = (v, b, fmt) => (b && v !== b ? ` (${v > b ? "+" : "−"}${fmt(Math.abs(v - b))})` : "");
  for (const v of r.variants) {
    const row = el("tr");
    const name = t(`lib.cmp_v_${v.key}`) !== `lib.cmp_v_${v.key}` ? t(`lib.cmp_v_${v.key}`, { label: v.label }) : v.label;
    if (v.error) { row.append(el("td", "", name), el("td", "error", `⚠️ ${v.error}`)); table.append(row); continue; }
    const marks = `${r.best.fastest === v.key ? " ⚡" : ""}${r.best.lightest === v.key ? " 🪶" : ""}`;
    row.append(el("td", "", `${name}${marks}`), el("td", "", hm(v.time_s) + delta(v.time_s, base.time_s, (x) => hm(x))),
      el("td", "", `${v.weight_g} g` + delta(v.weight_g, base.weight_g, (x) => `${Math.round(x * 10) / 10} g`)),
      el("td", "", String(v.layers)));
    const use = el("button", "", t("lib.cmp_use")); use.type = "button";
    use.addEventListener("click", () => {
      pick.replaceChildren(el("p", "muted", `${name} · ${v.process}`), ...(v.by_hand ? [el("p", "warn", `🔧 ${t("lib.cmp_by_hand", { n: v.nozzle })}`)] : []));
      for (const w of v.job.warnings || []) pick.append(el("p", "error", `⚠️ ${w}`));
      sent(pick, v.job, printers);
    });
    const cell = el("td"); cell.append(use); row.append(cell);
    table.append(row);
  }
  wrap.append(table, el("p", "muted", t("lib.cmp_hint")), pick);
  return wrap;
}
