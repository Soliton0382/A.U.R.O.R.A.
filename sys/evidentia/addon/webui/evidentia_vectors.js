// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🧭 The vectors of the search by meaning (owner, 29 Dec 2026: «verificarne lo stato o con possibilità di gestione
// tramite la webui… non voglio niente da lanciare a mano»): how many passages have one, how many wait, the making's
// progress read again while it runs; ▶️ made now, ⏸️ stopped (the admin's). They are made by themselves at the end of
// every folder read in; the button is for what is left (a read-in stopped, the first passages of an archive).
import { call } from "/static/js/api.js";
import { el } from "/static/js/dom.js";
import { t } from "/static/js/i18n.js";

const API = "/v1/aurora/evidentia/vectors";
const n = (x) => Number(x || 0).toLocaleString();
const gb = (b) => `${(Number(b || 0) / 1e9).toLocaleString(undefined, { maximumFractionDigits: 1 })} GB`;

export function vectorsCard(blocks) {
  const card = el("div", "evd-card");
  const head = el("h3", "", `🧭 ${t("evd.vectors")}`);
  const big = el("div", "evd-num", "…");
  const what = el("div", "muted", t("evd.vec_of"));
  const facts = el("div");
  const act = el("div", "ev");
  const out = el("p", "muted");
  card.append(head, big, what, facts, act, out);
  let timer = null;

  const line = (k, v) => { const r = el("div", "ev"); r.append(el("span", "muted", k), el("span", "", v)); return r; };

  const draw = async () => {
    let s;
    try { s = await call(API, { quiet: true }); } catch (e) { out.textContent = `⚠️ ${e.message}`; return; }
    const m = s.making || {};
    card.classList.toggle("bad", s.pending > 0 && !m.running);
    big.textContent = `${n(s.vectors)} / ${n(s.passages)}`;
    facts.replaceChildren(
      line(t("evd.vec_pending"), s.pending > 0 ? `⏳ ${n(s.pending)}` : `✅ ${t("evd.vec_none_pending")}`),
      line(t("evd.model"), s.model || "—"),
      line(t("evd.size"), blocks ? gb(blocks.bytes) : "—"),
      line(t("evd.vec_index"), s.index.loaded ? `✅ ${t("evd.vec_in_memory", { n: n(s.index.vectors) })}`
        : s.index.loading ? `⏳ ${t("evd.vec_loading")}` : t("evd.vec_at_first")));
    out.textContent = "";
    if (m.running) {
      const left = m.rate > 0 ? Math.round((m.total - m.done) / m.rate / 60) : null;
      out.textContent = t("evd.vec_running", { d: n(m.done), t: n(m.total), r: Number(m.rate || 0).toLocaleString(), m: left ?? "…" });
    } else if (m.error) out.textContent = `⚠️ ${m.error}`;
    const me = await call("/v1/aurora/me").catch(() => ({ admin: false }));
    act.replaceChildren();
    if (me.admin) {
      const b = m.running ? el("button", "", `⏸️ ${t("evd.vec_stop")}`) : el("button", "approve", `▶️ ${t("evd.vec_run")}`);
      b.disabled = !m.running && !s.pending;
      b.addEventListener("click", async () => {
        b.disabled = true;
        try { await call(`${API}/${m.running ? "stop" : "run"}`, { method: "POST", quiet: true }); }
        catch (e) { out.textContent = `⚠️ ${e.message}`; }
        setTimeout(draw, 1500);
      });
      act.append(b);
    }
    clearTimeout(timer);
    if ((m.running || s.index.loading) && card.isConnected !== false) timer = setTimeout(draw, 5000);
  };
  draw();
  return card;
}
