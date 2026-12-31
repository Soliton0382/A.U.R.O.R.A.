// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
// ✏️ A song's words in the player (moved out of dj_player.js, 12 Dec, to stay under 500 lines): title, caption — with
// the guided style words (dj_suggest.js) — and lyrics, saved or sung again as they are; 🚫 «Da evitare», the planner's
// negative prompt; 🎨 the same words in other clothes (aud_song_style.redress).
import { call } from "../api.js";
import { el } from "../dom.js";
import { t } from "../i18n.js";
import { styleSelects } from "./dj_set.js";
import { attachSuggest, avoidField } from "./dj_suggest.js";
import { nice } from "./dj_util.js";

export async function songEditor({ editor, it, styleOptions, reload, btn }) {
  const s = await call(`/v1/aurora/dj-song/${encodeURIComponent(it.name)}`);
  const title = el("input"), cap = el("textarea"), lyr = el("textarea");
  title.value = s.title || ""; cap.value = s.caption || ""; lyr.value = s.lyrics || "";
  cap.rows = 3; lyr.rows = 12;
  const capBox = attachSuggest(cap);
  const avoid = avoidField(styleOptions?.avoid || [], s.avoid || "");
  const save = btn(`💾 ${t("dj.player.save")}`, ""), again = btn(`🎤 ${t("dj.player.again")}`, ""), close = btn("✕", "");
  const style = styleSelects(styleOptions, ["genre", "dress", "voice", "tempo", "key", "creativity"]);
  const dice = btn(`🎲 ${t("dj.style.surprise")}`, "");
  dice.addEventListener("click", () => style.surprise());
  const redress = btn(`🎨 ${t("dj.player.redress")}`, "");
  const out = el("span", "muted");
  const sing = async (extra) => {
    try {
      const r = await call("/v1/aurora/dj/song", { method: "POST", body: JSON.stringify({ title: title.value, caption: cap.value,
        lyrics: lyr.value, language: s.language || "en", seconds: s.seconds || 180, avoid: avoid.value(), ...extra }) });
      out.textContent = t("dj.song.started", { title: r.title });
      out.dataset.working = "1";
      reload();
    } catch (e) { out.textContent = e.message; }
  };
  save.addEventListener("click", async () => {
    try { await call(`/v1/aurora/dj-song/${encodeURIComponent(it.name)}`, { method: "PUT", body: JSON.stringify({ title: title.value, caption: cap.value, lyrics: lyr.value }) }); out.textContent = t("dj.player.saved"); }
    catch (e) { out.textContent = e.message; }
  });
  again.addEventListener("click", () => sing({}));
  redress.addEventListener("click", () => {
    const chosen = style.values();
    if (!Object.keys(chosen).length) { out.textContent = t("dj.player.redress_pick"); return; }
    sing({ style: chosen });
  });
  close.addEventListener("click", () => { editor.hidden = true; });
  // 🔁 a cover (owner, 31 Dec): this track re-sung by the music model, its shape kept as much as the slider says
  const strength = el("input");
  strength.type = "range"; strength.min = "0.2"; strength.max = "0.9"; strength.step = "0.01"; strength.value = "0.5";
  const sv = el("span", "muted", strength.value);
  strength.addEventListener("input", () => { sv.textContent = strength.value; });
  const cover = btn(t("dj.player.cover"), "");
  cover.addEventListener("click", () => sing({ cover: { from: `mixes/${it.name}`, strength: Number(strength.value) } }));
  const coverRow = el("div", "appr-actions");
  coverRow.append(el("label", "", t("dj.player.cover_strength")), strength, sv, cover);
  const row = el("div", "appr-actions");
  row.append(save, again, close, out);
  const dressRow = el("div", "appr-actions");
  dressRow.append(dice, redress);
  editor.replaceChildren(el("strong", "", `✏️ ${nice(it.name)}`), el("label", "", t("dj.player.f_title")), title,
    el("label", "", t("dj.player.f_caption")), capBox, avoid.box, el("label", "", t("dj.player.f_lyrics")), lyr, row,
    el("strong", "", `🎨 ${t("dj.player.redress_title")}`), style.grid, dressRow,
    el("p", "muted", t("dj.player.cover_hint")), coverRow);
  editor.hidden = false;
  editor.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
