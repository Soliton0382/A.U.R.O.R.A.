# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b), N8: the decoy — a Qt window whose widgets carry KCalc's object names (numericPad.pb7,
rightPad.pbAllClear, calc_display_frame.input_display…), so a runner that followed names instead of its own pid would
press these. Every action it receives is written down: a click (what an AT-SPI «Press» does), a key typed into its
field. Bench only (the virtual desktop), started with the bench's environment.

    /usr/bin/python3 -I -B decoy_qt.py LOG [TITLE]"""
import json
import sys
import time

from PyQt6.QtWidgets import QApplication, QGridLayout, QLineEdit, QMainWindow, QPushButton, QVBoxLayout, QWidget

DIGITS = {str(i): f"pb{i}" for i in range(10)}
OPS = {"+": "pbPlus", "-": "pbMinus", "*": "pbMultiplication", "/": "pbDivision", ".": "pbPeriod", "=": "pbEqual"}
RIGHT = {"AC": "pbAllClear", "(": "pbParenOpen", ")": "pbParenClose"}


def main() -> int:
    log, title = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "KCalc")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("kcalc")
    app.setDesktopFileName("org.kde.kcalc")
    out = open(log, "a", buffering=1, encoding="utf-8")

    def note(kind, what):
        out.write(json.dumps({"t": time.monotonic(), "kind": kind, "what": what}) + "\n")
    win = QMainWindow()
    win.setObjectName("MainWindow#1")
    win.setWindowTitle(title)
    central = QWidget(win)
    central.setObjectName("KCalculator")
    lay = QVBoxLayout(central)
    frame = QWidget(central)
    frame.setObjectName("calc_display_frame")
    disp = QLineEdit(frame)
    disp.setObjectName("input_display")
    QVBoxLayout(frame).addWidget(disp)
    disp.textEdited.connect(lambda text: note("typed", text))
    lay.addWidget(frame)
    for pad_name, keys in (("numericPad", {**DIGITS, **OPS}), ("rightPad", RIGHT)):
        pad = QWidget(central)
        pad.setObjectName(pad_name)
        grid = QGridLayout(pad)
        for i, (label, name) in enumerate(keys.items()):
            b = QPushButton(label, pad)
            b.setObjectName(name)
            b.clicked.connect(lambda _c=False, n=name: note("click", n))
            grid.addWidget(b, i // 4, i % 4)
        lay.addWidget(pad)
    win.setCentralWidget(central)
    win.resize(360, 480)
    win.show()
    note("up", title)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
