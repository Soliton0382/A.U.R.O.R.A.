# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1060 (owner, 22 Dec): the installers offered only it_IT / en_US while the WebUI has nine languages, and never asked
the owner's sex (AURORA_OWNER_GENDER: how she addresses him — his name is masked towards a cloud model). Now the
language is any of webui/i18n/languages.json (a number, «de» or de_DE) and the question «Sei un uomo o una donna?
(m/f)» has two answers; «unspecified» is only what nobody answered (--yes without the variable). install.sh's block
is run as written, its ask() as the script has it."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "sys" / "core" / "script"))
import sys_install_lang as L  # noqa: E402

INSTALL = (REPO / "install.sh").read_text(encoding="utf-8")


def test_every_language_of_the_interface_is_offered_and_allowed():
    rows = json.loads((REPO / "sys/core/webui/i18n/languages.json").read_text(encoding="utf-8"))
    codes = [r["code"] for r in rows]
    assert [c for c, _ in L.codes()] == codes and len(codes) >= 9
    schema = json.loads((REPO / "sys/core/config/settings_schema.json").read_text(encoding="utf-8"))
    choices = next(s["choices"] for s in schema["settings"] if s["key"] == "AURORA_LANG_DEFAULT")
    assert set(choices) == set(codes)                     # whatever the installer writes, the schema accepts


@pytest.mark.parametrize("answer,code", [("3", "de_DE"), ("de", "de_DE"), ("DE-de", "de_DE"), ("it", "it_IT"),
                                         ("pt", "pt_BR"), ("zh_CN", "zh_CN"), ("0", None), ("xx", None)])
def test_an_answer_becomes_a_code(answer, code):
    assert L.pick(answer) == code


@pytest.mark.parametrize("locale,code", [("it_IT.UTF-8", "it_IT"), ("fr-FR", "fr_FR"), ("pt_PT.UTF-8", "pt_BR"),
                                         ("C", "en_US"), ("", "en_US")])
def test_the_system_locale_is_the_default(locale, code):
    assert L.default(locale) == code


def _block(env: dict) -> list[str]:
    ask = INSTALL[INSTALL.index("ask() {"):INSTALL.index("yesno() {")]
    a = INSTALL.index("OGENDER=unspecified")
    b = INSTALL.index('|| die "$(t \'lingua\' \'language\') ($ULANG)"', a)
    b = INSTALL.index("\n", b) + 1
    script = (f'set -euo pipefail\ncd "{REPO}"\nYES=1\nt() {{ echo "$2"; }}\ndie() {{ echo "DIE $*"; exit 3; }}\n'
              f'{ask}\n{INSTALL[a:b]}\necho "RESULT $OGENDER $ULANG"\n')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60,
                       env={"PATH": "/usr/bin:/bin", "LANG": "it_IT.UTF-8", **env})
    return [r.returncode, r.stdout.strip().splitlines()[-1]]


def test_unattended_the_variables_answer():
    assert _block({"AURORA_INSTALL_OWNER_GENDER": "m", "AURORA_INSTALL_LANG": "de"}) == [0, "RESULT male de_DE"]
    assert _block({"AURORA_INSTALL_OWNER_GENDER": "f", "AURORA_INSTALL_LANG": "9"}) == [0, "RESULT female zh_CN"]


def test_nobody_asked_unspecified_and_the_locale_s_language():
    assert _block({}) == [0, "RESULT unspecified it_IT"]


def test_a_wrong_answer_stops_with_its_reason():
    assert _block({"AURORA_INSTALL_OWNER_GENDER": "x"})[1].startswith("DIE AURORA_INSTALL_OWNER_GENDER")
    assert _block({"AURORA_INSTALL_LANG": "klingon"})[1].startswith("DIE language")


def test_the_three_installers_write_it():
    gitp = REPO if (REPO / "Aurora_mac").is_dir() else REPO.parent / "Aurora_git"   # the repository, or beside it
    assert '--set "AURORA_OWNER_GENDER=$OGENDER"' in INSTALL
    for f, text in (("Aurora_mac/install.sh", '--set "AURORA_OWNER_GENDER=$OGENDER"'),
                    ("Aurora_windows/install.ps1", '"AURORA_OWNER_GENDER=$OGender"')):
        if (gitp / f).is_file():                          # the ports live in the mirror only
            src = (gitp / f).read_text(encoding="utf-8-sig")
            assert text in src and "sys_install_lang.py" in src and "uomo o una donna" in src
