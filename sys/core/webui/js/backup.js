// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// The backup's row (Status page and the backup plugin's card): last copy, next one, 💾 Run now, 🔌 Mount the NAS.
// While a backup runs the row follows it until it ends. The admin's only (the API answers 403 to others).
import { call } from "./api.js";
import { clock, el } from "./dom.js";
import { t } from "./i18n.js";

export async function backupRow() {
  const b = await call("/v1/aurora/backup").catch(() => null);
  if (!b) return null;
  const row = el("div", "ev backup-row");
  const fill = (b) => {
    row.replaceChildren();
    if (!b.configured) {
      row.append(el("span", "ic", "⚠️"), el("span", "error", t("status.backup.off", { why: b.problem })));
      if (String(b.problem).includes("NAS")) {           // a NAS folder not mounted: mount it from here
        const m = el("button", "", t("status.backup.mount"));
        m.addEventListener("click", async () => {
          m.disabled = true;
          try { await call("/v1/aurora/backup/mount", { method: "POST" }); fill(await call("/v1/aurora/backup")); }
          catch (e) { m.textContent = t("ev.error", { m: e.message }); }
        });
        row.append(m);
      }
      return;
    }
    const l = b.last, f = b.failure;                     // owner, 4 Dec: which backup failed, and why
    row.append(el("span", "ic", b.running ? "⏳" : f ? "⚠️" : l ? "✅" : "⏳"),
      el("span", "", b.running ? t("status.backup.running") : l ? t("status.backup.last", { at: clock(l.at), files: l.files,
        gb: (l.bytes / 1e9).toFixed(1), n: b.snapshots.length }) : t("status.backup.never")),
      el("span", "muted", b.installed ? t("status.backup.next", { at: b.next || b.time }) : t("status.backup.unit")),
      el("span", "muted", `· ${t("bk.full")}`));
    if (f && !b.running) {
      row.append(el("span", "error", t("status.backup.failed", { at: f.at ? ` ${clock(f.at)}` : "", why: f.why })));
    }
    const go = el("button", "", t("status.backup.run"));
    go.disabled = b.running;
    go.addEventListener("click", async () => {
      go.disabled = true;
      try { await call("/v1/aurora/backup/run", { method: "POST" }); go.textContent = t("status.backup.started"); follow(); }
      catch (e) { go.textContent = t("ev.error", { m: e.message }); go.disabled = false; }
    });
    row.append(go);
  };
  const follow = async () => {                           // every 5 s while it runs, then the result
    for (let i = 0; i < 720; i++) {
      await new Promise((ok) => setTimeout(ok, 5000));
      if (!row.isConnected) return;
      const now = await call("/v1/aurora/backup").catch(() => null);
      if (!now) return;
      fill(now);
      if (!now.running && i > 0) return;
    }
  };
  fill(b);
  if (b.running) follow();
  const box = el("div", "");
  box.append(row);
  const evd = el("div", "ev backup-row");
  const show = (e) => {                                // Evidentia's own backup, its own timer: said apart (C850, C853)
    evd.replaceChildren();
    const l = e.last;
    evd.append(el("span", "ic", e.running ? "⏳" : !l ? "⏳" : l.ok ? "✅" : "⚠️"),
      el("span", l && !l.ok && !e.running ? "error" : "", e.running ? t("status.backup.evd_running") : !l ? t("status.backup.never")
        : l.ok ? t("status.backup.evd", { at: clock(l.at), files: l.files, gb: ((l.bytes || 0) / 1e9).toFixed(1) })
        : t("status.backup.evd_failed", { at: clock(l.at), why: l.error || "?" })),
      el("span", "muted", t("status.backup.evd_own")));
    const go = el("button", "", t("status.backup.evd_run"));
    go.disabled = e.running;
    go.addEventListener("click", async () => {
      go.disabled = true;
      try { await call("/v1/aurora/backup/evidentia/run", { method: "POST" }); go.textContent = t("status.backup.started"); track(); }
      catch (err) { go.textContent = t("ev.error", { m: err.message }); go.disabled = false; }
    });
    evd.append(go);
  };
  const track = async () => {                          // every 5 s while it runs, then its result
    for (let i = 0; i < 720; i++) {
      await new Promise((ok) => setTimeout(ok, 5000));
      if (!evd.isConnected) return;
      const now = await call("/v1/aurora/backup/evidentia").catch(() => null);
      if (!now) return;
      show(now);
      if (!now.running && i > 0) return;
    }
  };
  const e = await call("/v1/aurora/backup/evidentia").catch(() => null);
  if (e && e.installed) {
    show(e);
    box.append(evd);
    if (e.running) track();
  }
  return box;
}

// ♻️ restore: its own module (restore.js), re-exported for the pages that import it from here
export { restoreBox } from "./restore.js";
