# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's window in the system tray on a computer without Aurora (owner, 31 Dec, the laptop with Linux Mint:
«ora è collegato ma non vedo niente nella systemtray»). Only the computer package turns it on (its launcher sets
DESK_WEB_TRAY=1): on Aurora's own machine the tray is Aurora Desktop's (desk/app/tray.py), never two icons.

- an icon beside the clock; a click shows or hides the window; the menu: «Apri Aurora», «Esci»;
- closing the window hides it in the tray, so Aurora's notifications keep arriving; «Esci» really quits;
- started at login with --background (the autostart entry written by install.sh): only the icon, no window;
- a desktop without a tray (QSystemTrayIcon.isSystemTrayAvailable() false): nothing changes, the window behaves
  as before and closing it quits."""
from __future__ import annotations

import os

from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


def wanted() -> bool:
    return os.environ.get("DESK_WEB_TRAY") == "1" and QSystemTrayIcon.isSystemTrayAvailable()


def bring(w) -> None:
    w.showNormal()
    w.raise_()
    w.activateWindow()


def attach(app: QApplication, w, icon: QIcon) -> QSystemTrayIcon:
    """The tray icon for window w; from now on closing w hides it (w.keep_in_tray)."""
    app.setQuitOnLastWindowClosed(False)
    w.keep_in_tray = True
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("Aurora")
    menu = QMenu()
    open_ = QAction("Apri Aurora", menu)
    open_.triggered.connect(lambda: bring(w))
    quit_ = QAction("Esci", menu)

    def really_quit():
        w.keep_in_tray = False
        tray.hide()
        app.quit()
    quit_.triggered.connect(really_quit)
    menu.addAction(open_)
    menu.addSeparator()
    menu.addAction(quit_)
    tray.setContextMenu(menu)

    def clicked(reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            w.hide() if w.isVisible() and w.isActiveWindow() else bring(w)
    tray.activated.connect(clicked)
    tray._menu = menu                                       # kept alive with the icon
    tray.show()
    return tray
