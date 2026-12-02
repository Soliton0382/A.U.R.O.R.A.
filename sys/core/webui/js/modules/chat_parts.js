// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 💬 Small parts of the chat page (moved out of chat.js: the module size rule): a file's chip, the row of deeper
// questions (or what she offered to do), and the button that searches outside — an external action, started only
// from the owner's click.
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { viewLink } from "../viewer.js";
import { follow } from "./trace.js";

// A file of a message: one just chosen (a File) or one kept by Aurora ({name, mime, url}, from the history).
export function chip(file) {
  const type = file.type || file.mime || "";
  const kept = !(file instanceof Blob);
  const c = el(kept ? "a" : "span", "chip");
  if (kept) viewLink(c, file.url, file.name, type);         // inside the page: the PWA has no cookie in a new window
  if (type.startsWith("image/") && (!kept || file.inline)) {
    const img = el("img");
    img.src = kept ? file.url : URL.createObjectURL(file);
    img.loading = "lazy";
    c.append(img);
  } else c.append(el("span", "", type.startsWith("video/") ? "🎬" : type.startsWith("audio/") ? "🎧" : "📄"));
  c.append(el("span", "", file.name));
  return c;
}

// The suggestions under an answer: a click asks it (`go`), unless a question is already on its way (`busy`).
export function deeperRow(b, items, busy, go) {
  const row = el("div", "deeper");
  const offered = items.every((it) => it.offer);     // what she offered to do (kno_followup.offers), not a question
  row.append(el("div", "meta", t(offered ? "chat.offered" : "chat.deeper")));
  for (const it of items) {
    const q = el("button", "deeper-q", `${it.offer ? "👉" : "🔎"} ${it.question}`);
    q.type = "button";
    q.addEventListener("click", () => {
      if (busy()) return;
      row.remove();
      go(it);
    });
    row.append(q);
  }
  b.body.append(row);
}

// Searching outside is an external action: it starts only from the owner's click.
export function acquireButton(b, question, { send, messages, started, counting }) {
  const go = el("button", "", `🛰️ ${t("chat.acquire")}`);
  go.addEventListener("click", async () => {
    go.remove();
    send.disabled = true;
    b.steps.append(el("hr"));
    try {
      counting(1);
      const { run_id } = await call("/v1/aurora/acquire", { method: "POST", body: JSON.stringify({ question }) }).finally(() => counting(-1));
      started(run_id);
      await follow(run_id, b, messages);
    } catch (e) {
      b.body.append(el("p", "error", t("ev.error", { m: e.message })));
    } finally { send.disabled = false; }
  });
  b.body.append(go);
}
