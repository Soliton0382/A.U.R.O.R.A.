// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// 🌍 «Community» (N180 §13, the owner's choice of 20 Dec): the community models site opened INSIDE Aurora, where the
// user browses, signs in and downloads by hand. Aurora never reads the site nor downloads from it (its terms forbid
// automated access): the frame is the user's own browsing. The page's security policy allows only that site's origin
// as a frame (net_https.frame_origin, from AURORA_PRINT_LIBRARY_URL). Its sign-in may not work inside a frame (the
// browser's third-party cookies): «Apri in una scheda nuova» is always there. A download lands in the device's
// Downloads folder; on the PC where Aurora runs, Aurora Desktop moves it into the models folder (prt_downloads).
import { el } from "../dom.js";
import { t } from "../i18n.js";

const when = (s) => (s ? new Date(s * 1000).toLocaleString() : "—");

// `o`: the answer of GET /v1/aurora/models3d (library_url, downloads)
export function renderCommunity(box, o) {
  if (!o.library_url) { box.replaceChildren(el("p", "muted", t("com.none"))); return; }
  const tab = el("a", "button", `↗️ ${t("com.new_tab")}`);
  tab.href = o.library_url; tab.target = "_blank"; tab.rel = "noopener noreferrer";
  const frame = el("iframe", "prt-community");
  frame.title = t("com.title");
  frame.referrerPolicy = "no-referrer";
  frame.loading = "lazy";
  // the site's own page in a sandbox that still lets the user sign in and download: no access to Aurora's page
  frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads");
  const d = o.downloads || {};
  const watch = d.on
    ? `📥 ${t("com.watch_on", { dir: d.dir, seen: when(d.desk_seen) })}${d.keep ? ` ${t("com.keep")}` : ""}`
    : `📥 ${t("com.watch_off")}`;
  const moved = (d.moved || []).filter((m) => m.to).map((m) => el("li", "", `${m.from} → ${m.to} · ${when(m.at)}`));
  // back/forward: the frame is cross-origin, so its own history is out of reach; the page's history.back() walks the
  // joint session history, which holds the frame's steps. Counted, so «back» never leaves Aurora's own page.
  let steps = 0, ahead = 0;
  const back = el("button", "", `◀️ ${t("com.back")}`), fwd = el("button", "", `▶️ ${t("com.forward")}`);
  const home = el("button", "", `🏠 ${t("com.home")}`);
  const sync = () => { back.disabled = steps < 1; fwd.disabled = ahead < 1; };
  frame.addEventListener("load", () => { if (frame.dataset.nav === "back") { steps--; ahead++; }
    else if (frame.dataset.nav === "fwd") { steps++; ahead--; } else if (frame.dataset.loaded) { steps++; ahead = 0; }
    frame.dataset.loaded = "1"; frame.dataset.nav = ""; sync(); });
  back.onclick = () => { if (steps > 0) { frame.dataset.nav = "back"; history.back(); } };
  fwd.onclick = () => { if (ahead > 0) { frame.dataset.nav = "fwd"; history.forward(); } };
  home.onclick = () => { frame.dataset.nav = ""; frame.src = o.library_url; };
  sync();
  const bar = el("div", "keys-btns");
  bar.append(back, fwd, home, tab);
  const how = el("details", "muted", el("summary", "", `ℹ️ ${t("com.howto")}`),
    el("p", "", t("com.hint")), el("p", "", t("com.login")), el("p", "", t("com.phone")));
  box.replaceChildren(bar, el("p", d.on ? "muted" : "error", watch), ...(moved.length ? [el("ul", "muted", ...moved)] : []),
    how, frame);
  frame.src = o.library_url;                            // last: the frame loads only once the tab is drawn
}
