# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 C: the slicer's release page read strictly (one bundle for this machine, its SHA-256), the bundle checked
before anything uses it, the profile sources checked file by file against the tag's git tree. Stand-in network only."""
import hashlib
import json
from pathlib import Path

import pytest

from aurora import prt_release as R
from slicer_fakes import Net, release_json, site, tree_json, vendor_files


def test_the_latest_release_gives_the_bundle_and_its_digest():
    rel = R.parse(release_json("2.6.0", b"abc"), machine="x86_64")
    assert rel["version"] == "2.6.0" and rel["tag"] == "v2.6.0"
    assert rel["asset"]["name"] == "OrcaSlicer-Linux-flatpak_V2.6.0_x86_64.flatpak"
    assert rel["asset"]["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert rel["notes"].startswith("https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/")


@pytest.mark.parametrize("raw,why", [
    (release_json("2.6.0", b"abc", digest=""), "no sha256"),
    (release_json("2.6.0", b"abc", names=("a_V2.6.0_x86_64.flatpak", "b_V2.6.0_x86_64.flatpak")), "2 assets"),
    (release_json("2.6.0", b"abc", names=("OrcaSlicer_V2.6.0_aarch64.flatpak",)), "0 assets"),
    (b"<html>", "not JSON"),
    (json.dumps({"tag_name": "nightly", "assets": []}).encode(), "not a release version"),
    (json.dumps({"tag_name": "v2.6.0", "prerelease": True, "assets": []}).encode(), "pre-release"),
])
def test_a_page_that_is_not_as_expected_is_refused(raw, why):
    with pytest.raises(R.ReleaseError, match=why):
        R.parse(raw, machine="x86_64")


def test_an_odd_download_address_is_refused():
    d = json.loads(release_json("2.6.0", b"abc"))
    d["assets"][0]["browser_download_url"] = "https://example.org/x.flatpak"
    with pytest.raises(R.ReleaseError, match="unexpected download address"):
        R.parse(json.dumps(d).encode(), machine="x86_64")


def test_a_named_version_must_be_the_page_s_and_well_formed():
    net = Net(site("2.6.0"))
    with pytest.raises(R.ReleaseError, match="x.y.z"):
        R.release("2.6", net)
    with pytest.raises(R.ReleaseError, match="asked 2.6.1"):
        R.parse(release_json("2.6.0", b"x"), "2.6.1", machine="x86_64")
    assert R.newer("2.10.0", "2.9.9") and not R.newer("2.5.3", "2.5.3")


def test_the_bundle_is_kept_only_when_its_sha256_is_the_page_s(tmp_path):
    asset = R.parse(release_json("2.6.0", b"the vendor's bytes"), machine="x86_64")["asset"]
    good = Net({asset["url"]: b"the vendor's bytes"})
    f = R.download(asset, tmp_path, good)
    assert f.read_bytes() == b"the vendor's bytes" and oct(f.stat().st_mode & 0o777) == "0o600"
    f.unlink()
    with pytest.raises(R.ReleaseError, match="sha256"):
        R.download(asset, tmp_path, Net({asset["url"]: b"something else"}))
    assert not list(tmp_path.iterdir())                       # the wrong file is not left behind


def test_the_sources_are_checked_file_by_file_and_a_good_local_copy_is_reused(tmp_path):
    files = vendor_files()
    pages = site("2.6.0", files=files)
    net = Net(pages)
    out = R.sources("v2.6.0", tmp_path / "a", net)
    assert out["files"] == len(files) == out["fetched"] and out["reused"] == 0
    assert {str(p.relative_to(tmp_path / "a")) for p in (tmp_path / "a").rglob("*.json")} == set(files) | {"tree.json"}
    # a second time from the first copy: nothing fetched but the tree; one file changed there is fetched again
    rel = next(iter(files))
    (tmp_path / "a" / rel).write_text("planted")
    net2 = Net(pages)
    out = R.sources("v2.6.0", tmp_path / "b", net2, local=tmp_path / "a")
    assert out["reused"] == len(files) - 1 and out["fetched"] == 1
    assert (tmp_path / "b" / rel).read_bytes() == files[rel]


def test_a_file_that_is_not_the_tree_s_stops_everything(tmp_path):
    files = vendor_files()
    pages = site("2.6.0", files=files)
    pages[f"{R.RAW}/v2.6.0/resources/profiles/{next(iter(files))}"] = b"{}"
    with pytest.raises(R.ReleaseError, match="not the file"):
        R.sources("v2.6.0", tmp_path / "a", Net(pages))
    with pytest.raises(R.ReleaseError, match="truncated"):
        R.profile_files(tree_json(files, truncated=True))
    bad = json.dumps({"tree": [{"path": "resources/profiles/Elegoo/../../x.json", "type": "blob", "sha": "0"}]})
    with pytest.raises(R.ReleaseError, match="odd path"):
        R.profile_files(bad.encode())


def test_the_published_sources_kept_here_match_their_tree():
    """The copy of 2.5.3's sources fetched on 4 Dec (M416), when it is on this computer: every file's git id is the
    tree's (the check root and the weekly check make)."""
    src = Path(__file__).resolve().parents[2] / "runtime" / "orcaslicer" / "profiles-src" / "v2.5.3"
    if not (src / "tree.json").is_file():
        pytest.skip("the 2.5.3 sources are not on this computer")
    want = R.profile_files((src / "tree.json").read_bytes())
    bad = [rel for rel, sha in want.items() if R.blob_sha((src / rel).read_bytes()) != sha]
    assert len(want) == 633 and bad == []


def test_c1023_a_preset_name_with_spaces_is_fetched_quoted(tmp_path):
    files = {**vendor_files(), "Elegoo/filament/Elegoo ABS @base.json": b'{"name": "Elegoo ABS @base"}'}
    net = Net(site("2.6.0", files=files))
    out = R.sources("v2.6.0", tmp_path / "a", net)
    assert out["fetched"] == len(files)
    assert f"{R.RAW}/v2.6.0/resources/profiles/Elegoo/filament/Elegoo%20ABS%20%40base.json" in net.asked
    assert (tmp_path / "a" / "Elegoo/filament/Elegoo ABS @base.json").is_file()
