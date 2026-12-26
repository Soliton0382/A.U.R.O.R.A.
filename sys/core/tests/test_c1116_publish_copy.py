# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1116 (owner, 27 Dec): the publication runs from a verified copy and publishes only the code the owner signed;
C1145: the plugins Aurora forged and .gitignore are part of it."""
import json
import os
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

CORE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CORE / "script"))
import dev_publish_signed as P  # noqa: E402
from aurora import sys_ethics, sys_rootcmd  # noqa: E402


def _mirror(tmp_path):
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    mirror = tmp_path / "mirror"
    for rel in ("sys/core/aurora/a.py", "sys/plugins/forged/server.py", ".gitignore", "README.md",
                "Aurora_mac/sys/core/aurora/a.py"):
        (mirror / rel).parent.mkdir(parents=True, exist_ok=True)
        (mirror / rel).write_text(f"# {rel}\n")
    (mirror / "sys/plugins/forged/plugin.json").write_text(json.dumps({"name": "forged", "forged": {"request": "r"}}))
    code = {rel: sys_ethics._sha(mirror / rel) for rel in sys_ethics.code_files(mirror)}
    manifest = tmp_path / "MANIFEST.json"
    manifest.write_text(json.dumps({"code": code, "code_signature": key.sign(sys_ethics._canonical(code)).hex()}))
    return mirror, manifest, pub, key


def test_the_published_code_is_the_signed_code(tmp_path):
    mirror, manifest, pub, _ = _mirror(tmp_path)
    files = sys_ethics.code_files(mirror)
    assert "sys/plugins/forged/server.py" in files and ".gitignore" in files          # C1145: signed too
    assert "README.md" not in files and not any(f.startswith("Aurora_mac/") for f in files)
    assert P.problems(mirror, manifest, pub) == []
    (mirror / "sys/plugins/forged/server.py").write_text("# changed by the forge after the signature\n")
    (mirror / "sys/core/aurora/new.py").write_text("# never signed\n")
    assert sorted(P.problems(mirror, manifest, pub)) == ["changed after the signature: sys/plugins/forged/server.py",
                                                          "not signed: sys/core/aurora/new.py"]


def test_a_list_not_signed_by_the_owner_publishes_nothing(tmp_path):
    mirror, manifest, pub, _ = _mirror(tmp_path)
    other = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,
                                                                    serialization.PublicFormat.Raw).hex()
    assert P.problems(mirror, manifest, other) == [f"{manifest}: the code list is not signed by the owner"]
    assert P.problems(mirror, tmp_path / "none.json", pub)[0].endswith("missing or unreadable")
    assert P.problems(mirror, manifest, "") != []


def test_the_scripts_run_from_the_copy_write_into_the_installation(tmp_path):
    """INSTALL_ROOT: the code imported from the copy, the data (languages, version, the owner's safe writes) the
    installation's."""
    env = {**os.environ, "INSTALL_ROOT": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"}
    code = ("import sys; sys.path.insert(0, 'script'); sys.path.insert(0, '.');"
            "import i18n_align as A, dev_changelog as C; from aurora import sys_owner_write as W;"
            "print(A.I18N, A.HERE, C.ROOT, W.ROOT, sep='|')")
    out = subprocess.run([sys.executable, "-I", "-c", code], cwd=CORE, env=env, capture_output=True, text=True,
                         check=True).stdout.strip().split("|")
    assert out == [str(tmp_path / "sys/core/webui/i18n"), str(CORE), str(tmp_path), str(tmp_path)]


def test_the_publication_s_files_are_the_owner_s_only():
    """C1116: what the publication runs and reads, never written by the services' account (tree_mode drops g+w,
    Aurora's changes refuse them)."""
    for rel in ("sys/core/script/dev_publish.sh", ".gitignore", "sys/core/script/publish.sh"):
        assert sys_rootcmd.owner_only(rel)
    text = (CORE / "script/dev_publish.sh").read_text(encoding="utf-8")
    assert text.index("dev_publish_signed.py") < text.index("== code\"") < text.index("pytest")
    assert "--exclude-standard" not in text and '--exclude-from="$CODE/.gitignore"' in text
    pub = (CORE / "script/publish.sh").read_text(encoding="utf-8")
    assert pub.count('"$ROOTCMD" verify --export') == 1 and 'bash "$SRC/sys/core/script/dev_publish.sh"' not in pub
