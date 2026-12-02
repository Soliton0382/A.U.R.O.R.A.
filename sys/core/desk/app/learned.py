# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""«Cosa ho imparato» (C747; the owner, 26 Nov: «non vedo niente di quello che ha imparato… così non si può trustare
niente»): every procedure Aurora Desktop knows, readable before anyone says it was learned.

- two tabs (owner, 2 Dec: «una divisione a livello grafico tipo tab generali e personali»): «Generali», the general
  library (signed with the code, one place on this computer, read only for every user) and «Personali», the person's
  drafts; each with its steps in plain words, its values, the day it was saved and every bench trial with its outcome;
- «Rinomina» gives a draft another name; «Esporta» saves a copy where the person chooses; «Togli» moves a draft into
  «tolte» (it can be put back), never a general procedure, never a deletion;
- «Approva…» makes a draft a general procedure and «Rendi fidata…» / «Togli fiducia» keep the owner's trust list
  (PRED_N157_TRUST 24b74cba): root does it (aurora-root desk …), asked through pkexec — the system's own
  authentication popup, never the terminal (owner, 2 Dec); what will happen is shown before;
- the files stay on this computer (~/.local/state/aurora-desk): nothing is sent anywhere."""
from __future__ import annotations

import html
import json
import shutil
from pathlib import Path

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QListWidget, QListWidgetItem,
                             QMessageBox, QPushButton, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout)

from desk.app import explain, store

GENERIC_TITLE = "Bozza da una dimostrazione"           # what draft.py writes: the list shows the name given instead
KIND_IT = {"generale": "libreria generale (firmata col codice, uguale per tutti)", "bozza": "tua bozza (non approvata)",
           "approvata": "tua, approvata (la tiene root: nessuno la cambia)"}
PKEXEC, AURORA_ROOT = "/usr/bin/pkexec", "/usr/local/sbin/aurora-root"
# C833: this window runs with NoNewPrivileges (it records the screen's controls: it must never become root), so pkexec
# started from here cannot be setuid. The session's own manager starts it in a unit of its own instead, waits for it
# and passes its words back; the system's password popup stays the only gate, and the app keeps its protection.
OUTSIDE = ["/usr/bin/systemd-run", "--user", "--quiet", "--collect", "--wait", "--pipe"]
TRUST_PUBLIC = Path("/var/lib/aurora-desk-public/trust.json")      # ids and caps, written by root, no signature
APPROVED = Path("/var/lib/aurora-desk-public/users")                # each person's approved ones, root's folder


def trusted(path: Path | None = None) -> dict:
    """{id: per_day} of the owner's trust list, as root shows it; {} when there is none (or it does not read)."""
    try:
        text = (path or TRUST_PUBLIC).read_text(encoding="utf-8")
        return {e["id"]: int(e["per_day"]) for e in json.loads(text).get("entries", [])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def approved(top: Path | None = None) -> list:
    """The person's approved procedures, as root keeps them (aurora-root desk approve)."""
    import json as _json
    import os
    import time
    root = (top or APPROVED) / str(os.getuid())
    out = []
    for f in sorted(root.rglob("*.json")) if root.is_dir() else []:
        try:
            proc = _json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"kind": "approvata", "path": f, "id": proc.get("id", ""), "os": proc.get("os", ""),
                    "program": (proc.get("program") or {}).get("name", ""),
                    "title": (proc.get("title") or {}).get("it") or proc.get("id", f.stem),
                    "steps": proc.get("steps", []), "params": proc.get("params", {}),
                    "saved": time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)), "trials": []})
    return out


def badge(e: dict, trust: dict) -> str:
    if e["kind"] == "bozza":
        return "📝 bozza" + (" (diversa da quella approvata)" if e.get("differs") else "")
    return f"⭐ fidata ({trust[e['id']]} al giorno)" if e["id"] in trust else "✅ approvata"


def summary(e: dict) -> str:
    t = e["trials"]
    if e["kind"] == "generale":
        return "provata dai test di Aurora"
    if e["kind"] == "approvata":
        return "approvata da te"
    if not t:
        return "mai provata sul banco"
    ok = sum(1 for x in t if x["ok"])
    return f"prove sul banco: {ok} riuscite su {len(t)}"


def detail_html(e: dict, trust: dict | None = None) -> str:
    rows = "".join(f"<li>{html.escape(explain.describe(s))}</li>" for s in e["steps"])
    params = ", ".join(f"{html.escape(k)} ({html.escape(v.get('kind', ''))})" for k, v in e["params"].items()) or "nessuno"
    trials = "".join(f"<li>{x['date']}: {'riuscita' if x['ok'] else 'non riuscita'} ({x['steps_ok']}/{x['steps']} passi)</li>"
                     for x in e["trials"]) or "<li>nessuna</li>"
    return (f"<h3>{html.escape(e['title'])}</h3>"
            f"<p><b>Stato:</b> {badge(e, trust or {})}<br>"
            f"<b>Programma:</b> {html.escape(e['program'])} ({html.escape(e['os'])})<br>"
            f"<b>Da dove:</b> {KIND_IT[e['kind']]}<br><b>Salvata il:</b> {e['saved']}<br>"
            f"<b>Valori da dare:</b> {params}<br><b>Identificativo:</b> {html.escape(e['id'])}</p>"
            f"<p><b>Passi</b></p><ol>{rows}</ol><p><b>Prove sul banco</b></p><ul>{trials}</ul>")


def draft_rel(e: dict) -> str:
    """os/program/name of a draft, as root's `desk approve` takes it."""
    p = e["path"]
    return f"{p.parent.parent.name}/{p.parent.name}/{p.stem}"


class Learned(QDialog):
    def __init__(self, parent, general_root: Path):
        super().__init__(parent)
        self.setWindowTitle("Cosa ho imparato")
        self.resize(900, 540)
        self.general_root = general_root
        lay = QVBoxLayout(self)
        split = QSplitter()
        self.tabs = QTabWidget()
        self.lists = {"generale": QListWidget(), "bozza": QListWidget()}
        self.tabs.addTab(self.lists["generale"], "Generali")
        self.tabs.addTab(self.lists["bozza"], "Personali")
        self.list = self.lists["generale"]
        self.text = QTextBrowser()
        split.addWidget(self.tabs)
        split.addWidget(self.text)
        split.setSizes([340, 560])
        lay.addWidget(split)
        row = QHBoxLayout()
        self.approve_btn, self.trust_btn = QPushButton("Approva per me…"), QPushButton("Rendi fidata…")
        self.rename_btn, self.export_btn = QPushButton("Rinomina…"), QPushButton("Esporta…")
        self.remove_btn, close = QPushButton("Togli"), QPushButton("Chiudi")
        for b in (self.approve_btn, self.trust_btn, self.rename_btn, self.export_btn, self.remove_btn, close):
            row.addWidget(b)
        lay.addLayout(row)
        self.approve_btn.clicked.connect(self.approve)
        self.trust_btn.clicked.connect(self.trust)
        self.export_btn.clicked.connect(self.export)
        self.remove_btn.clicked.connect(self.remove)
        self.rename_btn.clicked.connect(self.rename)
        close.clicked.connect(self.accept)
        for lst in self.lists.values():
            lst.currentItemChanged.connect(self.show_one)
        self.tabs.currentChanged.connect(self._tab)
        self.proc: QProcess | None = None
        self.reload()

    def reload(self) -> None:
        self.trust_now = trusted()
        self.entries = {k: [] for k in self.lists}
        mine = approved()
        same = {e["id"]: e["path"].read_bytes() for e in mine}
        self.entries["bozza"].extend(mine)                     # «Personali»: approved first, then the drafts
        for e in store.learned(self.general_root):
            if e["kind"] == "bozza" and e["id"] in same:
                if e["path"].read_bytes() == same[e["id"]]:
                    continue                                   # approved as it is: listed once
                e["differs"] = True
            self.entries[e["kind"]].append(e)
        for kind, lst in self.lists.items():
            lst.clear()
            for e in self.entries[kind]:
                shown = e["path"].stem if kind == "bozza" and e["title"] == GENERIC_TITLE else e["title"]
                lst.addItem(QListWidgetItem(f"{e['program']} — {shown}\n   {badge(e, self.trust_now)}; {summary(e)}"))
            if self.entries[kind]:
                lst.setCurrentRow(0)
        self._tab(self.tabs.currentIndex())

    def _tab(self, index: int) -> None:
        self.list = self.lists["generale" if index == 0 else "bozza"]
        self.show_one()

    def current(self) -> dict | None:
        kind = "generale" if self.list is self.lists["generale"] else "bozza"
        r = self.list.currentRow()
        return self.entries[kind][r] if 0 <= r < len(self.entries[kind]) else None

    def show_one(self, *_):
        e = self.current()
        draft = bool(e) and e["kind"] == "bozza"
        for b in (self.remove_btn, self.rename_btn, self.approve_btn):
            b.setEnabled(draft and self.proc is None)
        self.export_btn.setEnabled(bool(e))
        self.trust_btn.setEnabled(bool(e) and not draft and self.proc is None)     # general or approved
        self.trust_btn.setText("Togli fiducia" if e and e["id"] in self.trust_now else "Rendi fidata…")
        if e:
            self.text.setHtml(detail_html(e, self.trust_now))
        else:
            self.text.setHtml("<p>Non ho ancora imparato niente qui. Premi «Mostrami» e fammi vedere come si fa.</p>")

    # ---- root's steps, through the system's authentication popup ------------------------------------------------------
    def _root(self, args: list[str], done_text: str) -> None:
        self.proc = QProcess(self)
        self.proc.setProgram(OUTSIDE[0])
        self.proc.setArguments([*OUTSIDE[1:], PKEXEC, AURORA_ROOT, "desk", *args])
        self.proc.finished.connect(lambda code, _status: self._root_done(code, done_text))
        self.show_one()
        self.proc.start()

    def _root_done(self, code: int, done_text: str) -> None:
        out = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace").strip()
        err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace").strip()
        self.proc = None
        if code == 0:
            QMessageBox.information(self, "Fatto", out or done_text)
        elif code in (126, 127):                      # pkexec: the popup closed, not authorised, or no agent (C832)
            QMessageBox.information(self, "Non fatto", "L'autenticazione non è andata: non ho cambiato niente."
                                    + (f"\n\nIl sistema ha risposto: {err[:400]}" if err else f" (codice {code})"))
        else:
            QMessageBox.warning(self, "Non fatto", err or out or f"aurora-root ha risposto {code}")
        self.reload()

    def approve(self) -> None:
        e = self.current()
        if not e or e["kind"] != "bozza" or self.proc is not None:
            return
        rel = draft_rel(e)
        replace = any(a["id"] == e["id"] for a in self.entries["bozza"] if a["kind"] == "approvata")
        steps = "\n".join(f"  {i}. {explain.describe(s)}" for i, s in enumerate(e["steps"], 1))
        warn = "\n\n⚠️ Ne hai già una approvata con questo nome: la sostituisco con questa." if replace else ""
        text = (f"Approvo «{e['title']}» per te ({e['id']})?\n\nPassi:\n{steps}{warn}\n\n"
                "Root la controlla e la tiene in una cartella sua, dove nessuno la può cambiare: resta tra le tue "
                "Personali, la libreria generale non cambia. Da Aurora la potrai chiedere dalla chat; ogni volta "
                "l'approvi sul telefono, finché non la rendi fidata.")
        if QMessageBox.question(self, "Approva", text) == QMessageBox.StandardButton.Yes:
            self._root(["approve", rel, *(["--replace"] if replace else [])], "Approvata.")

    def trust(self) -> None:
        e = self.current()
        if not e or e["kind"] not in ("generale", "approvata") or self.proc is not None:
            return
        if e["id"] in self.trust_now:
            if QMessageBox.question(self, "Togli fiducia", f"Tolgo la fiducia a «{e['title']}»? Dalla prossima volta "
                                    "Aurora chiede di nuovo l'approvazione sul telefono.") == QMessageBox.StandardButton.Yes:
                self._root(["untrust", e["id"]], "Fiducia tolta.")
            return
        n, ok = QInputDialog.getInt(self, "Rendi fidata", f"«{e['title']}» senza chiedere al telefono: al massimo "
                                    "quante volte al giorno?", 3, 1, 50)
        if ok:
            self._root(["trust", e["id"], "--per-day", str(n)], "Resa fidata.")

    # ---- the person's own drafts -----------------------------------------------------------------------------------
    def export(self) -> None:
        e = self.current()
        if not e:
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Esporta la procedura", str(Path.home() / e["path"].name),
                                              "Procedura (*.json)")
        if dest:
            shutil.copyfile(e["path"], dest)

    def remove(self) -> None:
        e = self.current()
        if not e or e["kind"] != "bozza":
            return
        if QMessageBox.question(self, "Togli", f"Tolgo «{e['title']}»? Finisce nella cartella «tolte», "
                                "da dove la puoi rimettere.") == QMessageBox.StandardButton.Yes:
            store.remove_draft(e["path"])
            self.reload()

    def rename(self) -> None:
        e = self.current()
        if not e or e["kind"] != "bozza":
            return
        typed, ok = QInputDialog.getText(self, "Rinomina", "Nuovo nome:", text=e["path"].stem)
        if not ok or not typed.strip():
            return
        res = store.rename_draft(e["path"], typed)
        if res["errors"]:
            QMessageBox.warning(self, "Rinomina", "Non l'ho rinominata: " + "; ".join(res["errors"]))
            return
        self.reload()
