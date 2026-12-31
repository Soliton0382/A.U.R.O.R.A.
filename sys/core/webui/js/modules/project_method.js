// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🧪 A project's profile and verification method (prj_method, N203): chosen in the creation form, shown and changed on
// the project's page. A profile fills its preset (the rules ticked), the owner ticks rules off or on and adds words of
// their own; «track it in the atlas» is ticked by default for research (prj_atlas).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

let catalog = null;
async function methods() {
  if (!catalog) catalog = await call("/v1/aurora/project-methods");
  return catalog;
}

// the fields, filled with `cur` ({profile, method: {rules, extra}, atlas}) or the default profile's preset;
// onChange(): called after any change (the project's page saves there)
export async function methodFields(cur = null, onChange = null) {
  const box = el("div", "prj-method");
  let c;
  try { c = await methods(); } catch { return { box, value: () => ({}) }; }   // an older API: nothing sent
  const profile = el("select");
  profile.title = t("prj.profile_hint");
  for (const k of c.profiles) profile.append(new Option(t(`prj.profile_${k}`), k));
  profile.value = cur?.profile || c.default;
  const rules = el("div", "prj-method-rules");
  const ticks = {};
  for (const r of Object.keys(c.rules)) {
    const i = el("input");
    i.type = "checkbox";
    const l = el("label", "prj-method-rule", null, i, el("span", "", t(`prj.rule_${r}`)));
    l.title = c.rules[r];                                  // what the agent reads, word for word
    ticks[r] = i;
    rules.append(l);
  }
  const extra = el("textarea");
  extra.rows = 2;
  extra.maxLength = 2000;
  extra.placeholder = t("prj.method_extra");
  const atlas = el("input");
  atlas.type = "checkbox";
  const atlasRow = el("label", "prj-method-atlas", null, atlas, el("span", "", t("prj.atlas_track")));
  atlasRow.title = t("prj.atlas_hint");
  const fill = (rs, words, tracked) => {
    for (const [r, i] of Object.entries(ticks)) i.checked = rs.includes(r);
    extra.value = words || "";
    atlas.checked = !!tracked;
  };
  if (cur) fill(cur.method?.rules || [], cur.method?.extra, cur.atlas);
  else fill(c.presets[profile.value] || [], "", c.atlas_default[profile.value]);
  profile.addEventListener("change", () => {               // a profile chosen: its preset, its atlas default
    fill(c.presets[profile.value] || [], extra.value, c.atlas_default[profile.value]);
    onChange?.();
  });
  for (const x of [...Object.values(ticks), extra, atlas]) x.addEventListener("change", () => onChange?.());
  const details = el("details", "", null, el("summary", "", t("prj.method_rules")), rules, extra);
  // N206: a research project is told from the start that its sources are audited, and before publishing must be
  const auditHint = el("p", "muted prj-audit-hint", t("prj.audit_research_hint"));
  const showHint = () => { auditHint.hidden = profile.value !== "research"; };
  showHint();
  profile.addEventListener("change", showHint);
  box.append(el("span", "", t("prj.f_profile")), profile, details, auditHint, atlasRow);
  const value = () => ({ profile: profile.value, atlas: atlas.checked,
    method: { rules: Object.keys(ticks).filter((r) => ticks[r].checked), extra: extra.value } });
  return { box, value };
}

// on the project's page: the same fields, saved as they change
export async function methodBox(name) {
  let cur = null;
  try { cur = await call(`/v1/aurora/projects/${name}/method`); } catch { /* shown with the default */ }
  const holder = el("details", "prj-method-page", null, el("summary", "", `🧪 ${t("prj.method")}`));
  let fields = null;
  const save = async () => {
    try {
      await call(`/v1/aurora/projects/${name}/method`, { method: "PUT", body: JSON.stringify(fields.value()) });
      holder.title = "";
    } catch (e) { holder.title = t("ev.error", { m: e.message }); }
  };
  fields = await methodFields(cur, save);
  holder.append(fields.box);
  return holder;
}
