# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 §14: the Android app sends a 3D model to the user's models folder on Aurora — a download pressed inside its
window (the community models site's frame) or a file shared to it — with the same limits as Aurora's folder."""
import re
from pathlib import Path

from aurora import prt_library

APP = Path(__file__).resolve().parents[2] / "app" / "android"
JAVA = APP / "java" / "org" / "aurora" / "app"
MANIFEST = (APP / "AndroidManifest.xml").read_text()
UP = (JAVA / "ModelUpload.java").read_text()
MAIN = (JAVA / "MainActivity.java").read_text()
SHARE = (JAVA / "ShareActivity.java").read_text()


def test_the_same_files_and_cap_as_aurora_s_models_folder():
    exts = re.search(r"String\[\] MODELS = \{([^}]*)\}", UP).group(1)
    assert tuple(re.findall(r'"([^"]+)"', exts)) == prt_library.MODELS
    assert "LIMIT = 300L * 1024 * 1024" in UP and prt_library.LIMIT == 300 * 1024 * 1024
    desk = (Path(__file__).resolve().parents[1] / "desk" / "app" / "downloads.py").read_text()
    assert f"MOST_MEMBERS = {re.search(r'MOST_MEMBERS = (\d+);', UP).group(1)}" in desk


def test_the_model_goes_only_to_aurora_s_endpoint_with_the_device_s_login():
    post = UP.split("private static void post(")[1]
    assert '"/v1/aurora/models3d?name="' in post and "&kind=unknown" in post
    assert "CookieManager.getInstance().getCookie(base)" in post and "setFixedLengthStreamingMode" in post
    fetch = UP.split("private static long fetch(")[1].split("\n    }\n")[0]
    assert '"https".equalsIgnoreCase(h.getURL().getProtocol())' in fetch and "> LIMIT" in fetch
    assert 'url.startsWith("https://")' in UP.split("static boolean download(")[1]


def test_the_window_hands_models_over_and_keeps_other_downloads_as_before():
    dl = MAIN.split("private void download(")[1].split("\n    }\n")[0]
    # C1076 (audit 26 Dec): a model found by the window is sent only after the person says yes in a dialog
    assert "askModel(url, agent, disposition)" in dl and "outside(Uri.parse(url))" in dl
    ask = MAIN.split("private boolean askModel(")[1].split("\n    }\n")[0]
    assert "ModelUpload.plan(url, disposition)" in ask and "ModelUpload.start(this, p[0], p[1], agent)" in ask
    assert "setNegativeButton" in ask                                     # «no» sends nothing
    assert "DownloadManager.Request" in dl                                # Aurora's own files: the system's downloader
    nav = MAIN.split("public boolean shouldOverrideUrlLoading(")[1].split("\n            }\n")[0]
    assert "r.hasGesture()" in nav                                        # a preview navigating by itself sends nothing
    hook = MAIN.split("shouldInterceptRequest(WebView v, WebResourceRequest r)")[1].split("\n            }\n")[0]
    assert "ModelUpload.saw(url)" in hook and "return null;" in hook      # noted only, never answered


def test_sharing_asks_on_the_phone_and_takes_content_addresses_only():
    tag = MANIFEST.split('".ShareActivity"')[1].split("</activity>")[0]
    assert 'android:exported="true"' in tag and "android.intent.action.SEND" in tag
    assert "android:permission" not in tag                                # any app may offer a file: the user says yes
    assert '"content".equals(u.getScheme())' in SHARE
    assert "setPositiveButton(R.string.share_send" in SHARE and "ModelUpload.share(" in SHARE.split("setPositiveButton")[1]
