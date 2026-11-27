// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 💬 The chat's tabs (owner, 27 Nov, N165 F3: «chat, chat anonima e interprete sotto una sola voce, come schede»): one
// entry in the menu, the three pages a tab each; their ids stay (links, pins, the search open them as before). A tab
// of a feature the admin keeps from this person is not drawn.
import { bus } from "../bus.js";
import { isHidden } from "../access.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";

const TABS = [["chat", "💬", "nav.chat"], ["anonchat", "🕶️", "nav.anonchat"], ["interpret", "🌍", "nav.interpret"]];

const KEY = "aurora.chatTabs.open";
const isOpen = () => { try { return localStorage.getItem(KEY) !== "0"; } catch { return true; } };

// C772 (owner, 28 Nov: «chat, chat anonima e interprete le farei stile menu a scomparsa sotto la barra alta, con una
// linguetta stile cassetto»): the tabs slide away under the top bar; a small tab with the page's icon opens them
// again. One choice for the three pages, kept in this browser.
export function chatTabs(current) {
  const box = el("div", "chat-tabs");
  const row = el("div", "prj-tabs chat-tabs-row");
  const handle = el("button", "chat-tabs-handle");
  handle.type = "button";
  const icon = (TABS.find(([id]) => id === current) || TABS[0])[1];
  const set = (open) => {
    box.classList.toggle("closed", !open);
    handle.textContent = `${icon} ${open ? "▴" : "▾"}`;
    handle.title = t(open ? "chat.tabs.hide" : "chat.tabs.show");
    handle.setAttribute("aria-expanded", open ? "true" : "false");
    row.inert = !open;
  };
  handle.addEventListener("click", () => {
    const open = box.classList.contains("closed");
    try { localStorage.setItem(KEY, open ? "1" : "0"); } catch { /* private window: only for this page */ }
    set(open);
    bus.emit("chat-tabs", { open });
  });
  bus.on("chat-tabs", ({ open }) => set(open));      // the other two pages follow
  const draw = () => {
    row.replaceChildren(...TABS.filter(([id]) => id === current || !isHidden(id)).map(([id, ic, title]) => {
      const b = el("button", `cat-chip${id === current ? " on" : ""}`, `${ic} ${t(title)}`);
      b.type = "button";
      b.addEventListener("click", () => { if (id !== current) bus.emit("show", { id }); });
      return b;
    }));
    box.hidden = row.children.length < 2;             // alone: no tabs at all
  };
  box.append(row, handle);
  draw();
  set(isOpen());
  bus.on("access", draw);
  return box;
}
