# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Every interface language aligned to English, by itself (N181).

    python sys/core/script/i18n_align.py                 # translate what is missing or changed, every language
    python sys/core/script/i18n_align.py --add fr_FR     # a new language (its native name from NATIVE)
    python sys/core/script/i18n_align.py --check         # counts only, nothing written (exit 0)
    python sys/core/script/i18n_align.py --only de_DE --limit 200
    python sys/core/script/i18n_align.py --web-only           # not the Android app's strings (i18n_android.py)

it_IT.json and en_US.json are written by hand; every other <ll_CC>.json in webui/i18n is made from en_US.json by the
local model. Next to each one, _src/<code>.json keeps, per key, the hash of the English it was translated from: a key
whose English changed, or that is new, is translated again at the next run; a key gone from English goes from every
language. A translation is kept only if it carries the same {placeholders} and the same HTML tags as its English;
otherwise the key stays out and the interface shows English for it (i18n.js loads English underneath every
language). languages.json — the list the interface and the installer read — is written from the files present, so a
language is added by its file, never by a list kept by hand. publish.sh runs it before publishing (N181: nobody has
to remember); without the local model it says so and publishes what is there.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]           # the code imported: this script's own tree
# the languages written: the installation's (INSTALL_ROOT when publish.sh runs this from the verified copy, C1116)
CORE = Path(os.environ["INSTALL_ROOT"]) / "sys" / "core" if os.environ.get("INSTALL_ROOT") else HERE
I18N = CORE / "webui" / "i18n"
HAND = ("it_IT", "en_US")                     # written by hand, never by this script
CODE = re.compile(r"^[a-z]{2,3}_[A-Z]{2}$")
NATIVE = {"it_IT": "Italiano", "en_US": "English", "fr_FR": "Français", "es_ES": "Español", "de_DE": "Deutsch",
          "pt_BR": "Português (Brasil)", "zh_CN": "简体中文", "ja_JP": "日本語", "ru_RU": "Русский", "nl_NL": "Nederlands",
          "pl_PL": "Polski", "ko_KR": "한국어", "tr_TR": "Türkçe", "uk_UA": "Українська"}
ENGLISH_NAME = {"fr_FR": "French", "es_ES": "Spanish (Spain)", "de_DE": "German", "pt_BR": "Brazilian Portuguese",
                "zh_CN": "Simplified Chinese", "ja_JP": "Japanese", "ru_RU": "Russian", "nl_NL": "Dutch",
                "pl_PL": "Polish", "ko_KR": "Korean", "tr_TR": "Turkish", "uk_UA": "Ukrainian"}
NAME_KEY = "lang.name"                        # each file's own name for its language, shown in the picker
BATCH_CHARS = 2500                            # English characters per request (a batch the local model answers whole)
PH = re.compile(r"\{\w+\}|%\d+\$[-0-9]*[sd]")           # the web's {n}, Android's %1$s
TAG = re.compile(r"</?[a-zA-Z][^>]*>")

SYSTEM = ("You translate the interface strings of Aurora, a personal AI assistant that runs on the user's own "
          "computer, from English to {lang}. You receive a JSON object of key → English text and answer with a JSON "
          "object of the same keys → the translation, nothing else. Keep exactly as they are: every {{placeholder}} "
          "in braces, HTML tags, emoji, Markdown, URLs, file paths, commands, code, environment variables (AURORA_…), "
          "keyboard keys, and product names (Aurora, Evidentia, Home Assistant, GitHub…). Short, natural interface "
          "language, the formal register a good program uses in {lang}; the same term for the same thing. Aurora is "
          "feminine: where {lang} marks gender, she speaks of herself in the feminine (never «he/she» forms).")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path: Path, data: dict) -> None:
    """C1137: the owner runs this (publish.sh) in folders the services' account writes too — never through a link."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from aurora import sys_owner_write
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    inside = sys_owner_write.ROOT in path.parents
    sys_owner_write.write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                               root=None if inside else path.parent)


def codes(root: Path = I18N) -> list[str]:
    """The languages present: every <ll_CC>.json, the two by hand first."""
    found = sorted(p.stem for p in root.glob("*.json") if CODE.match(p.stem))
    return [c for c in HAND if c in found] + [c for c in found if c not in HAND]


def same_shape(en: str, out: str) -> bool:
    """The translation keeps the English's placeholders and tags (as multisets) — else English is shown."""
    return (isinstance(out, str) and (out.strip() != "" or en.strip() == "")    # an empty English stays empty (C1047)
            and sorted(PH.findall(en)) == sorted(PH.findall(out))
            and sorted(TAG.findall(en)) == sorted(TAG.findall(out)))


def pending(en: dict, have: dict, src: dict) -> list[str]:
    """The keys to translate: missing, or translated from an English that has changed since."""
    return [k for k, v in en.items() if k != NAME_KEY and (k not in have or src.get(k) != digest(v))]


def batches(keys: list[str], en: dict, size: int = BATCH_CHARS) -> list[list[str]]:
    out, cur, n = [], [], 0
    for k in keys:
        if cur and n + len(en[k]) > size:
            out.append(cur)
            cur, n = [], 0
        cur.append(k)
        n += len(en[k])
    return out + ([cur] if cur else [])


def parse(answer: str) -> dict:
    """The JSON object in the model's answer (a fence or a sentence around it tolerated)."""
    a, b = answer.find("{"), answer.rfind("}")
    if a < 0 or b <= a:
        return {}
    try:
        data = json.loads(answer[a:b + 1])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def local_model():
    """translate(system, user, max_tokens) -> str, on aurora-llm; None when it does not answer."""
    sys.path.insert(0, str(HERE))
    from aurora import mdl_llm, sys_config
    llm = mdl_llm.LLM(sys_config.get())
    if not llm.health():
        return None
    return lambda system, user, max_tokens: llm.complete(system, user, max_tokens, think=False).answer


def request(ask, system: str, chunk: dict, log=print) -> dict:
    """One batch; an answer that does not read as JSON (M456: the model looping on one key, «{h}時間以内に…» to the end
    of its tokens, spoiled the whole batch) is asked again in halves, down to one key: one bad key stays in English
    alone."""
    body = json.dumps(chunk, ensure_ascii=False, indent=0)
    try:
        got = parse(ask(system, body, max(512, len(body) * 2)) or "")
    except Exception as e:  # noqa: BLE001 — a failed request leaves its keys in English, the next run retries
        log(f"  request failed ({e})")
        got = {}
    if got or len(chunk) < 2:
        return got
    keys = list(chunk)
    half = len(keys) // 2
    return {**request(ask, system, {k: chunk[k] for k in keys[:half]}, log),
            **request(ask, system, {k: chunk[k] for k in keys[half:]}, log)}


def align(code: str, ask, en: dict, root: Path = I18N, limit: int = 0, log=print, path: Path | None = None,
          srcp: Path | None = None, load=read, save=write, named: bool = True) -> dict:
    """Bring one language to English: drop what English dropped, translate what is pending. {"done", "left", ...}.
    path/srcp/load/save/named: another store of the same keys (i18n_android: the app's strings.xml, no name key)."""
    path = path or root / f"{code}.json"
    srcp = srcp or root / "_src" / f"{code}.json"
    have, src = load(path), read(srcp)
    gone = [k for k in have if k not in en and k != NAME_KEY]
    for k in gone:
        have.pop(k, None)
        src.pop(k, None)
    if named:
        have[NAME_KEY] = NATIVE.get(code, have.get(NAME_KEY) or code)
    todo = pending(en, have, src)
    for k in [k for k in todo if not en[k].strip()]:    # C1047: an empty English (a placeholder left blank on purpose,
        have[k], src[k] = en[k], digest(en[k])          # ppl.f.birth_ph) has nothing to translate: kept as it is
    todo = [k for k in todo if en[k].strip()]
    if limit:
        todo = todo[:limit]
    done = rejected = 0
    lang = ENGLISH_NAME.get(code, code)
    for i, keys in enumerate(batches(todo, en)):
        got = request(ask, SYSTEM.format(lang=lang), {k: en[k] for k in keys}, log) if ask else {}
        for k in keys:
            if same_shape(en[k], got.get(k)):
                have[k], src[k] = got[k], digest(en[k])
                done += 1
            else:
                rejected += 1
        if (i + 1) % 10 == 0:                      # saved as it goes: an interrupted run keeps what it made
            save(path, _ordered(have, en))
            write(srcp, src)
            log(f"  {code}: {done} translated, {rejected} left in English so far")
    save(path, _ordered(have, en))
    write(srcp, src)
    left = len(pending(en, have, src))
    return {"code": code, "done": done, "rejected": rejected, "gone": len(gone), "left": left}


def _ordered(have: dict, en: dict) -> dict:
    """English's order, the language's name first."""
    out = {NAME_KEY: have[NAME_KEY]} if NAME_KEY in have else {}
    out.update((k, have[k]) for k in en if k in have and k != NAME_KEY)
    return out


def index(root: Path = I18N) -> list[dict]:
    """languages.json: [{code, name, share}] from the files present — what the picker and the installer offer."""
    rows = shares(root)
    write(root / "languages.json", rows)
    return rows


def listed(root: Path = I18N) -> list:
    """languages.json as written (a list; read() takes objects only)."""
    try:
        return json.loads((root / "languages.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def shares(root: Path = I18N) -> list[dict]:
    """The rows of languages.json as the files are now, nothing written. C1047: the file was written only by a full
    run, so keys added to English since (137 in v0.3.97) left every language at «share 1.0»; --check and the tests
    compare it with this."""
    en = read(root / "en_US.json")
    rows = []
    for c in codes(root):
        t = read(root / f"{c}.json")
        keys = [k for k in en if k != NAME_KEY]
        if c in HAND:                                  # by hand: no hashes, the English keys it holds (C1047)
            share = 1.0 if c == "en_US" else sum(k in t for k in keys) / max(1, len(keys))
        else:
            src = read(root / "_src" / f"{c}.json")
            share = 1 - len(pending(en, t, src)) / max(1, len(keys))
        share = math.floor(share * 1000) / 1000           # C1047: one key in English is 0.999, never a rounded 1.0
        rows.append({"code": c, "name": t.get(NAME_KEY) or NATIVE.get(c, c), "share": share})
    return rows


def main(argv: list[str]) -> int:
    root = I18N
    en = read(root / "en_US.json")
    if not en:
        print("i18n: en_US.json missing or unreadable")
        return 1
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 0
    if "--add" in argv:
        new = argv[argv.index("--add") + 1]
        if not CODE.match(new) or new in HAND:
            print(f"i18n: «{new}» is not a language code like fr_FR")
            return 1
        if not (root / f"{new}.json").exists():
            write(root / f"{new}.json", {NAME_KEY: NATIVE.get(new, new)})
        only = new
    targets = [c for c in codes(root) if c not in HAND and (not only or c == only)]
    if "--check" in argv:
        if listed(root) != shares(root):
            print("i18n: languages.json is behind the files (a full run rewrites it)")
        for c in targets:
            n = len(pending(en, read(root / f"{c}.json"), read(root / "_src" / f"{c}.json")))
            print(f"i18n: {c} {n} keys in English for now")
            app = CORE.parent / "app" / "android" / "res" / "values-en" / "strings.xml"
            if app.exists() and "--web-only" not in argv:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import i18n_android
                en_app = i18n_android.load(app)
                have = i18n_android.load(i18n_android.RES / i18n_android.folder(c) / "strings.xml")
                print(f"i18n: app {i18n_android.folder(c)} "
                      f"{len(pending(en_app, have, read(root / '_src' / f'{c}.android.json')))} keys in English for now")
        return 0
    ask = local_model() if targets else None
    if targets and ask is None:
        print("i18n: the local model does not answer: the languages keep English where they lag; next run aligns them")
    t0 = time.time()
    for c in targets:
        r = align(c, ask, en, root, limit)
        print(f"i18n: {c} +{r['done']} translated, {r['rejected']} refused (English shown), {r['gone']} removed, "
              f"{r['left']} still in English")
    if "--web-only" not in argv:                     # the Android app's own sentences, the same languages
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import i18n_android
        if (i18n_android.RES / "values-en" / "strings.xml").exists():
            for c in targets:
                r = i18n_android.align(c, ask, limit=limit)
                print(f"i18n: app {i18n_android.folder(c)} +{r['done']} translated, {r['rejected']} refused, "
                      f"{r['left']} still in English")
    rows = index(root)
    print(f"i18n: {len(rows)} languages listed in languages.json ({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
