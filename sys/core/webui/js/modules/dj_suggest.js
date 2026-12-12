// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🧭 The style field that guides (owner, 2026-12-12: like an XDR console's query builder, two letters and the matching
// words offered, «ma intelligente»): under a caption or an idea, while typing, the tags that complete the word (the
// genre's own first: aud_song_vocab on the server, no model asked); after a comma, chips for the next facet still
// missing («Ora scegli: atmosfera → dark, melancholic, hypnotic…»). Arrows, Enter, Tab or a click put the tag in, with
// «, » after it. And 🚫 «Da evitare»: the words the music model's planner must stay away from (its negative prompt).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

let seq = 0;                                         // each field's listbox its own id (aria-controls)

// the field wrapped with its dropdown and chips: append the returned box where the field would have gone
export function attachSuggest(field) {
  const id = `dj-sg-${++seq}`;
  const box = el("div", "dj-sg");
  const list = el("div", "dj-sg-list");
  list.id = id;
  list.setAttribute("role", "listbox");
  list.hidden = true;
  const next = el("div", "dj-sg-next");
  next.hidden = true;
  field.setAttribute("role", "combobox");
  field.setAttribute("aria-autocomplete", "list");
  field.setAttribute("aria-expanded", "false");
  field.setAttribute("aria-controls", id);
  field.autocomplete = "off";
  field.spellcheck = false;
  box.append(field, list, next);
  let items = [], active = -1, fragment = "", timer = 0, asked = 0;

  const close = () => {
    list.hidden = true; items = []; active = -1;
    field.setAttribute("aria-expanded", "false");
    field.removeAttribute("aria-activedescendant");
  };
  // the tag in place of what was being typed (up to the caret), then «, », the caret after it
  const insert = (tag, typed) => {
    const at = field.selectionStart ?? field.value.length;
    const head = field.value.slice(0, at), tail = field.value.slice(at);
    const cut = typed && head.toLowerCase().endsWith(typed.toLowerCase()) ? head.length - typed.length : head.length;
    let before = head.slice(0, cut);
    if (!typed) before = before.trim() ? `${before.replace(/[,\s]+$/, "")}, ` : "";   // a chip: after the last tag
    const put = `${before}${tag}, `;
    field.value = put + tail.replace(/^\s*,?\s*/, "");
    field.setSelectionRange(put.length, put.length);
    field.focus();
    close();
    ask();
  };
  const mark = (i) => {
    active = i;
    [...list.children].forEach((o, k) => o.setAttribute("aria-selected", String(k === i)));
    if (i >= 0) { field.setAttribute("aria-activedescendant", list.children[i].id); list.children[i].scrollIntoView({ block: "nearest" }); }
  };
  const show = (r) => {
    items = r.completions || [];
    fragment = r.fragment || "";
    list.replaceChildren(...items.map((c, i) => {
      const o = el("div", "dj-sg-opt", c.tag, el("small", "muted", ` · ${c.via ? `${c.via} → ` : ""}${c.label}`));
      o.id = `${id}-${i}`;
      o.setAttribute("role", "option");
      o.setAttribute("aria-selected", "false");
      o.addEventListener("mousedown", (e) => { e.preventDefault(); insert(c.tag, fragment); });   // before the blur
      return o;
    }));
    list.hidden = !items.length;
    field.setAttribute("aria-expanded", String(Boolean(items.length)));
    active = -1;
    // nothing being typed: the next facet still missing, as chips
    const n = r.next;
    next.replaceChildren();
    next.hidden = !(n && !fragment);
    if (next.hidden) return;
    const head = el("span", "dj-sg-head", t("dj.suggest.next", { facet: n.label }));
    if (r.genre) head.append(el("small", "muted", ` (${t("dj.suggest.genre", { genre: r.genre.label })})`));
    next.append(head);
    for (const tag of n.tags) {
      const b = el("button", "dj-sg-chip", tag);
      b.type = "button";
      b.addEventListener("click", () => insert(tag, ""));
      next.append(b);
    }
  };
  async function ask() {
    const mine = ++asked;
    const q = field.value.slice(0, field.selectionStart ?? field.value.length);
    try {
      const r = await call(`/v1/aurora/dj/style-suggest?q=${encodeURIComponent(q)}`);
      if (mine === asked) show(r);                   // an older answer arriving late is dropped
    } catch { close(); next.hidden = true; }
  }
  field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(ask, 120); });
  field.addEventListener("focus", () => ask());
  field.addEventListener("blur", () => setTimeout(close, 150));
  field.addEventListener("keydown", (e) => {
    if (list.hidden || !items.length) { if (e.key === "Escape") next.hidden = true; return; }
    if (e.key === "ArrowDown") { e.preventDefault(); mark((active + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); mark((active - 1 + items.length) % items.length); }
    else if (e.key === "Enter" || e.key === "Tab") {
      if (e.key === "Enter" && active < 0) return;   // Enter without a choice: a new line, as always
      e.preventDefault();
      insert(items[Math.max(0, active)].tag, fragment);
    } else if (e.key === "Escape") { e.preventDefault(); close(); }
  });
  return box;
}

// 🚫 «Da evitare»: a text field and the suggested chips (a click adds the word, a second click takes it away)
export function avoidField(defaults = [], value = "") {
  const box = el("div", "dj-style-field dj-avoid");
  const input = el("input", "dj-avoid-input");
  input.maxLength = 400;
  input.name = "dj-avoid";
  input.id = `dj-avoid-${++seq}`;
  input.autocomplete = "off";
  input.placeholder = t("dj.avoid.ph");
  input.value = value || "";
  const words = () => input.value.split(",").map((w) => w.trim()).filter(Boolean);
  const chips = el("div", "dj-avoid-chips");
  const paint = () => {
    const on = new Set(words().map((w) => w.toLowerCase()));
    for (const b of chips.children) b.setAttribute("aria-pressed", String(on.has(b.textContent.toLowerCase())));
  };
  for (const tag of defaults) {
    const b = el("button", "dj-sg-chip", tag);
    b.type = "button";
    b.addEventListener("click", () => {
      const have = words();
      const i = have.findIndex((w) => w.toLowerCase() === tag.toLowerCase());
      if (i >= 0) have.splice(i, 1); else have.push(tag);
      input.value = have.join(", ");
      paint();
    });
    chips.append(b);
  }
  input.addEventListener("input", paint);
  paint();
  const lab = el("label", "", `🚫 ${t("dj.avoid.title")}`);
  lab.htmlFor = input.id;
  box.append(lab, input, el("small", "muted", t("dj.avoid.hint")), chips);
  return { box, input, value: () => words().join(", ") };
}
