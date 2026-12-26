// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 👪 Family (ROADMAP N197 F5a, docs/AGE_PROFILES.md): the parent's page — the risk alerts, the actions that wait for
// the parent, and for each person who is not an admin their birth date, the younger band kept, the PIN, who decides
// each kind of action (decision 7, never above the band's ceiling); the family devices. Admin only (the API decides).
// A risk record that names a parent as the one who hurts shows only its category and when (decision 9).
import { call } from "../api.js";
import { el, useCss } from "../dom.js";
import { apply, lang, t } from "../i18n.js";

const BANDS = ["kids", "preteen", "teen", "adult"];
const when = (ts) => new Date((ts || 0) * 1000).toLocaleString(lang.replace("_", "-"), { dateStyle: "medium", timeStyle: "short" });

function section(title, ...kids) {
  const s = el("section", "family-sec");
  s.append(el("h3", "setting-cat", title), ...kids);
  return s;
}

function risks(list) {
  if (!list.length) return el("p", "muted", t("family.risks_none"));
  const tb = el("table", "table family-risks");
  const head = el("tr");
  for (const k of ["family.when", "family.who", "family.category", "family.message", "family.alerted"]) head.append(el("th", "", t(k)));
  tb.append(head);
  for (const r of list) {
    const tr = el("tr", r.family_named ? "family-named" : "");
    tr.append(el("td", "", when(r.ts)), el("td", "", r.user || "—"), el("td", "", t(`family.cat_${r.category}`)),
      el("td", "", r.family_named ? t("family.named_hidden") : r.message || ""),
      el("td", "", r.alerted.length ? r.alerted.join(", ") : t("family.nobody")));
    tb.append(tr);
  }
  return tb;
}

function waiting(page, list) {
  if (!list.length) return el("p", "muted", t("family.waiting_none"));
  const box = el("div", "family-waiting");
  for (const a of list) {
    const card = el("div", "card family-card");
    card.append(el("div", "family-name", `👪 ${a.user}`), el("div", "", a.title || a.kind));
    // C1140 (audit 27 Dec): what will really run — the arguments — and the reason marked as the model's words
    const args = (a.action || {}).arguments || (a.preview || {}).arguments || {};
    const list = el("ul", "family-args");
    for (const [k, v] of Object.entries(args)) {
      if (k === "_purpose") continue;
      const text = typeof v === "string" ? v : JSON.stringify(v);
      list.append(el("li", "", `${k}: ${text.length > 400 ? text.slice(0, 400) + "…" : text}`));
    }
    if (list.childNodes.length) card.append(el("div", "family-sub", t("family.args")), list);
    if (a.reason) card.append(el("div", "muted", `${t("family.reason_model")} ${a.reason}`));
    const row = el("div", "family-actions");
    for (const [d, label] of [["approve", "family.approve"], ["reject", "family.reject"]]) {
      const b = el("button", d === "approve" ? "primary" : "", t(label));
      b.addEventListener("click", async () => {
        b.disabled = true;
        await call(`/v1/aurora/family/approvals/${encodeURIComponent(a.user)}/${encodeURIComponent(a.id)}/${d}`, { method: "POST" });
        page.enter();
      });
      row.append(b);
    }
    card.append(row);
    box.append(card);
  }
  return box;
}

function levelSelect(kind, value, ceiling) {
  const s = el("select", "family-level");
  s.dataset.kind = kind;
  for (let v = 0; v <= ceiling; v++) {
    const o = el("option", "", t(kind === "cloud" ? `family.cloud_${v}` : `family.level_${v}`));
    o.value = v;
    s.append(o);
  }
  s.value = Math.min(value, ceiling);
  s.disabled = ceiling === 0;
  return s;
}

// F5b: the quiet hours, the school nights' earlier ones, the minutes per day; today's minutes and whether time is up
function windowInputs(value) {
  const [a, b] = (value || "-").split("-");
  const from = el("input"), to = el("input");
  from.type = to.type = "time";
  from.value = a || "";
  to.value = b || "";
  return [from, to, () => (from.value && to.value ? `${from.value}-${to.value}` : "")];
}

function hours(page, p) {
  const box = el("div", "family-levels");
  const r = p.time.rules;
  const [qf, qt, quiet] = windowInputs(r.quiet), [sf, st, school] = windowInputs(r.school);
  const mins = el("input");
  mins.type = "number";
  mins.min = 0;
  mins.max = 1440;
  mins.value = r.minutes || 0;
  const row = (label, ...xs) => { const d = el("div", "family-row"); d.append(el("label", "", t(label)), ...xs); return d; };
  const state = p.time.up ? t(`family.up_${p.time.up}`) : t("family.used", { n: p.time.used }) +
    (p.time.left === null ? "" : ` · ${t("family.left", { n: p.time.left })}`);
  const save = el("button", "", t("family.save_hours"));
  const msg = el("span", "muted");
  save.addEventListener("click", async () => {
    await call(`/v1/aurora/users/${encodeURIComponent(p.user)}/age/time`, { method: "PUT", body: JSON.stringify({ quiet: quiet(), school: school(), minutes: Number(mins.value) || 0 }) });
    msg.textContent = t("family.saved");
  });
  box.append(row("family.quiet", qf, "–", qt), row("family.school", sf, "–", st), row("family.minutes", mins),
    el("div", "muted", state), el("div", "family-row", save, msg));
  return box;
}

// F5c, decision 2: the parental control — 🛟 assistance without an end, on by default; the parent enters from here
function parental(page, p) {
  const box = el("div", "family-levels");
  const on = el("input");
  on.type = "checkbox";
  on.checked = !!p.parental;
  const msg = el("span", "muted");
  on.addEventListener("change", async () => {
    try {
      await call(`/v1/aurora/users/${encodeURIComponent(p.user)}/parental`, { method: "PUT", body: JSON.stringify({ on: on.checked }) });
      page.enter();
    } catch (e) { msg.textContent = e.message; on.checked = !on.checked; }
  });
  const sw = el("label", "family-row");
  sw.append(on, el("span", "", t("family.parental_on")));
  box.append(sw, el("div", "muted", t("family.parental_note")));
  if (p.parental) {
    const go = el("button", "approve", t(p.inside ? "family.parental_inside" : "family.parental_enter"));
    go.disabled = !!p.inside;
    go.addEventListener("click", async () => {
      try { await call("/v1/aurora/assist/enter", { method: "POST", body: JSON.stringify({ user: p.user }) }); location.reload(); }
      catch (e) { msg.textContent = e.message; }
    });
    box.append(el("div", "family-row", go));
  }
  box.append(msg);
  return box;
}

// F5c: the last days as 📊 Usage counts them
function usage(p) {
  const u = p.usage;
  const box = el("div", "family-levels");
  box.append(el("div", "muted", t("family.usage_total", { q: u.questions, a: u.agent_runs })));
  const row = el("div", "family-usage");
  for (const d of u.days) {
    const day = `${d.day.slice(6, 8)}/${d.day.slice(4, 6)}`;
    const c = el("span", d.questions || d.agent_runs ? "" : "muted", `${day}: ${d.questions}${d.agent_runs ? ` + ${d.agent_runs}🤖` : ""}`);
    row.append(c);
  }
  box.append(row);
  return box;
}

function person(page, p, kinds) {
  const card = el("div", "card family-card");
  const band = `${t(`family.band_${p.band}`)}${p.kept_younger ? ` · ${t("family.kept_younger")}` : ""}`;
  card.append(el("div", "family-name", `${p.minor ? "🧒" : "🧑"} ${p.user}`), el("div", "muted", band));
  const msg = el("div", "muted family-msg");
  const said = (key) => { msg.textContent = t(key); };

  // the age: the birth date and the younger band kept
  const birth = el("input");
  birth.type = "date";
  birth.value = p.birth || "";
  const floor = el("select");
  for (const b of ["", ...BANDS.slice(0, 3)]) {
    const o = el("option", "", b ? t(`family.band_${b}`) : t("family.floor_none"));
    o.value = b;
    floor.append(o);
  }
  floor.value = p.band_floor || "";
  const saveAge = el("button", "", t("family.save"));
  saveAge.addEventListener("click", async () => {
    await call(`/v1/aurora/users/${encodeURIComponent(p.user)}/age`, { method: "PUT", body: JSON.stringify({ birth: birth.value, band_floor: floor.value }) });
    page.enter();
  });
  const age = el("div", "family-row");
  age.append(el("label", "", t("family.birth")), birth, el("label", "", t("family.floor")), floor, saveAge);
  card.append(age);

  if (p.minor) {
    // who decides each kind of action: never above the band's ceiling
    const lv = el("div", "family-levels");
    for (const k of kinds) {
      const row = el("div", "family-row");
      row.append(el("label", "", t(`family.kind_${k}`)), levelSelect(k, p.levels[k] ?? 0, p.ceiling[k] ?? 0));
      lv.append(row);
    }
    const saveLv = el("button", "", t("family.save_levels"));
    saveLv.addEventListener("click", async () => {
      const body = {};
      for (const s of lv.querySelectorAll("select")) if (!s.disabled) body[s.dataset.kind] = Number(s.value);
      await call(`/v1/aurora/users/${encodeURIComponent(p.user)}/age/levels`, { method: "PUT", body: JSON.stringify(body) });
      said("family.saved");
    });
    card.append(el("div", "family-sub", t("family.levels")), lv, saveLv);

    if (p.time) card.append(el("div", "family-sub", t("family.hours")), hours(page, p));   // F5b
    if (p.parental !== null && p.parental !== undefined) card.append(el("div", "family-sub", `🛟 ${t("family.parental")}`), parental(page, p));
    if (p.usage) card.append(el("div", "family-sub", `📊 ${t("family.usage")}`), usage(p));
    if (p.band === "kids" || p.band === "preteen") {      // the PIN on a family device (F2)
      const pin = el("input");
      pin.type = "password";
      pin.inputMode = "numeric";
      pin.autocomplete = "new-password";
      pin.placeholder = t(p.has_pin ? "family.pin_set" : "family.pin_none");
      const setPin = el("button", "", t("family.pin_save"));
      setPin.addEventListener("click", async () => {
        await call(`/v1/aurora/users/${encodeURIComponent(p.user)}/pin`, { method: "PUT", body: JSON.stringify({ pin: pin.value }) });
        pin.value = "";
        page.enter();
      });
      const row = el("div", "family-row");
      row.append(el("label", "", t("family.pin")), pin, setPin);
      card.append(row);
    }
  }
  const counts = [];
  if (p.waiting) counts.push(t("family.n_waiting", { n: p.waiting }));
  if (p.risks) counts.push(t("family.n_risks", { n: p.risks }));
  if (counts.length) card.append(el("div", "family-counts", counts.join(" · ")));
  card.append(msg);
  return card;
}

function devices(page, d) {
  const box = el("div", "family-devices");
  for (const x of d.devices || []) {
    const row = el("div", "family-row");
    const b = el("button", "", t("family.device_revoke"));
    b.addEventListener("click", async () => { await call(`/v1/aurora/family/devices/${encodeURIComponent(x.id)}`, { method: "DELETE" }); page.enter(); });
    row.append(el("span", "", `📱 ${x.name}`), b);
    box.append(row);
  }
  if (!(d.devices || []).length) box.append(el("p", "muted", t("family.devices_none")));
  const name = el("input");
  name.placeholder = t("family.device_name");
  const add = el("button", "", t("family.device_add"));
  add.addEventListener("click", async () => {
    if (!name.value.trim()) return;
    await call("/v1/aurora/family/devices", { method: "POST", body: JSON.stringify({ name: name.value.trim() }) });
    page.enter();
  });
  const row = el("div", "family-row");
  row.append(name, add);
  box.append(row, el("p", "muted", t("family.devices_lead")));
  return box;
}

export default {
  id: "family",
  icon: "👪",
  title: "nav.family",
  adminOnly: true,

  mount(root) {
    useCss("/static/css/family.css");
    root.classList.add("page");
    root.innerHTML = `<h2 data-i18n="family.title"></h2><p class="muted" data-i18n="family.lead"></p><div class="family-body"></div>`;
    apply(root);
    this.body = root.querySelector(".family-body");
  },

  async enter() {
    const [ov, rk, ap, dv] = await Promise.all([call("/v1/aurora/family/overview"), call("/v1/aurora/family/risks"),
      call("/v1/aurora/family/approvals"), call("/v1/aurora/family/devices").catch(() => ({ devices: [] }))]);
    const people = el("div", "family-people");
    for (const p of ov.people) people.append(person(this, p, ov.kinds));
    if (!ov.people.length) people.append(el("p", "muted", t("family.people_none")));
    this.body.replaceChildren(
      section(t("family.risks"), risks(rk)),
      section(t("family.waiting"), waiting(this, ap)),
      section(t("family.people"), people),
      section(t("family.devices"), devices(this, dv)),
      el("p", "muted", t("family.privacy")));
  },
};
