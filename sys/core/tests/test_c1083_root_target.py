# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1083 (audit 26 Dec): «aurora-root revoke | exempt | private-cloud» found the file through cfg.path(), which
resolves links the services can plant and accepts an absolute path — root then unlinked or overwrote any file."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import sys_ethics_sign as S  # noqa: E402



class _C:
    def __init__(self, root, raw):
        self.root, self._raw = root, raw

    def __getitem__(self, k):
        assert k == "AURORA_ETHICS_EXEMPTION"
        return self._raw


def test_c1083_the_file_as_written_inside_the_installation(tmp_path):
    (tmp_path / "sys" / "core" / "ethics").mkdir(parents=True)
    assert S._root_target(_C(tmp_path, "sys/core/ethics/exemption.sig")) == tmp_path / "sys/core/ethics/exemption.sig"
    assert S._root_target(_C(tmp_path, "sys/core/ethics/exemption.sig"), "private_to_cloud.sig").name == "private_to_cloud.sig"


@pytest.mark.parametrize("raw", ["/etc/shadow", "../../etc/shadow", "sys/../../x"])
def test_c1083_outside_the_installation_is_refused(tmp_path, raw):
    with pytest.raises(SystemExit):
        S._root_target(_C(tmp_path, raw))


def test_c1083_a_link_on_the_way_is_refused(tmp_path):
    out = tmp_path / "outside"
    out.mkdir()
    (tmp_path / "sys").mkdir()
    (tmp_path / "sys" / "l").symlink_to(out, target_is_directory=True)
    with pytest.raises(SystemExit, match="symbolic link"):
        S._root_target(_C(tmp_path, "sys/l/shadow"))
