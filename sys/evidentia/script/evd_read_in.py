# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A folder read in from the WebUI (evidentia/sources): the inventory, the OCR of the scanned pages still without text
(C1176: a new folder's scans, a damaged PDF MuPDF rebuilt — CPU only), then 💰 follow the money again over the whole
archive (owner, 27 Nov: «una cosa automatica che caccia, trova e correla»), then 🧭 the vectors of the new passages
for the search by meaning (evd_vectors, on the processor). The same arguments as evd_inventory.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    rc = subprocess.run([sys.executable, "-I", "-B", str(HERE / "evd_inventory.py"), *sys.argv[1:]]).returncode
    args = sys.argv[1:]
    workers = args[args.index("--workers") + 1:args.index("--workers") + 2] if "--workers" in args else []
    print("🔎 the scanned pages without text, by OCR…", flush=True)
    rc_ocr = subprocess.run([sys.executable, "-I", "-B", str(HERE / "evd_ocr_scans.py"),
                             *(["--workers", workers[0]] if workers else [])]).returncode
    print("💰 following the money again…", flush=True)
    rc2 = subprocess.run([sys.executable, "-I", "-B", str(HERE / "evd_money.py")]).returncode
    print("🧭 the vectors of the new passages…", flush=True)
    rc3 = subprocess.run([sys.executable, "-I", "-B", str(HERE / "evd_vectors.py")]).returncode
    return rc or rc_ocr or rc2 or rc3


if __name__ == "__main__":
    sys.exit(main())
