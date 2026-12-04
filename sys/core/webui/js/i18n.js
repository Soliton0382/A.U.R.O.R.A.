// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// Interface language: it_IT and en_US written by hand, every other made from en_US by script/i18n_align.py (N181),
// English underneath it for a key not translated yet. Code and comments stay in English.
const STORE = "aurora.lang";
let table = {};
const extra = {};                    // the strings of this installation's own pages (js/local), by language
export let lang = "it_IT";

// the languages present (languages.json, written from the files by i18n_align.py): [{code, name, share}]
export let known = [{ code: "it_IT", name: "Italiano", share: 1 }, { code: "en_US", name: "English", share: 1 }];

export async function languages() {
  try {
    const list = await (await fetch("/static/i18n/languages.json")).json();
    if (Array.isArray(list) && list.length) known = list;
  } catch { /* the two by hand */ }
  return known;
}

// the picker's options: a language not yet complete says how much of it is
export function fill(select, list = known) {
  select.replaceChildren(...list.map((l) => {
    const o = document.createElement("option");
    o.value = l.code;
    o.textContent = l.share < 0.98 ? `${l.name} (${Math.round(l.share * 100)} %)` : l.name;
    return o;
  }));
}

async function table_of(code) {
  try { return await (await fetch(`/static/i18n/${code}.json`)).json(); } catch { return {}; }
}

export async function load(code) {
  lang = code;
  // N181: a language made from English shows English for what it has not translated yet
  const base = code === "it_IT" || code === "en_US" ? {} : { ...(await table_of("en_US")), ...(extra.en_US || {}) };
  table = { ...base, ...(await table_of(code)), ...(extra[code] || {}) };
  learn();
  try { localStorage.setItem(STORE, code); } catch { /* ignore */ }
  document.documentElement.lang = code.slice(0, 2);
  apply(document);
}

// Static labels: data-i18n (text), data-i18n-placeholder, data-i18n-title, data-i18n-aria.
export function apply(root) {
  root.querySelectorAll("[data-i18n]").forEach((e) => { e.textContent = t(e.dataset.i18n); });
  root.querySelectorAll("[data-i18n-placeholder]").forEach((e) => { e.placeholder = t(e.dataset.i18nPlaceholder); });
  root.querySelectorAll("[data-i18n-title]").forEach((e) => { e.title = t(e.dataset.i18nTitle); });
  // C984 (C958): a label only a screen reader says, in the reader's language too
  root.querySelectorAll("[data-i18n-aria]").forEach((e) => { e.setAttribute("aria-label", t(e.dataset.i18nAria)); });
}

export function extend(strings) {
  for (const [code, s] of Object.entries(strings)) extra[code] = { ...(extra[code] || {}), ...s };
  Object.assign(table, extra[lang] || {});
}

// this browser's copy; never chosen here: the browser's own language when it is among `list` (N181), Italian for an
// Italian browser, English for any other — after the login the person's choice on the server wins (style.adopt)
export function saved(list = known) {
  const nav = (navigator.language || "").slice(0, 2).toLowerCase();
  const hit = list.find((l) => l.code.slice(0, 2) === nav);
  const guess = hit ? hit.code : nav === "it" ? "it_IT" : "en_US";
  try { return localStorage.getItem(STORE) || guess; } catch { return guess; }
}

// An error the server said in English (an HTTP error's detail: its sentence is its code, "err.<sentence>" here):
// in the reader's language when the table knows it, as it came otherwise (C526).
// A sentence built with values has its places named in the table ("err.{key}: one of {allowed}"): the values are read
// out of what the server said and put into the reader's sentence.
let shapes = [];
function learn() {
  shapes = Object.keys(table).filter((k) => k.startsWith("err.") && k.includes("{")).map((k) => {
    const names = [...k.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
    const rx = k.slice(4).replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{\w+\}/g, "(.+?)");
    return { rx: new RegExp(`^${rx}$`, "s"), names, to: table[k] };
  });
}

export function said(detail) {
  if (typeof detail !== "string") return detail;
  if (table[`err.${detail}`] !== undefined) return table[`err.${detail}`];
  for (const s of shapes) {
    const m = s.rx.exec(detail);
    if (m) return s.names.reduce((out, n, i) => out.replaceAll(`{${n}}`, m[i + 1]), s.to);
  }
  return detail;
}

export function t(k, vars = {}) {
  let s = table[k] ?? k;
  for (const [name, value] of Object.entries(vars)) s = s.replaceAll(`{${name}}`, value);
  return s;
}
