# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3a (PRED_N157_APP 42ba1b8c, P2): the phone's pairing and approval screens, read from their sources.
Native and not exported, never drawn over, the bridge to the page unchanged, the approval key unlocked per use and
signing only after the prompt. The crypto's agreement with desk/verifier.py was measured with a plain JVM (P3, M383)."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app" / "android"
JAVA = APP / "java" / "org" / "aurora" / "app"
NS = "{http://schemas.android.com/apk/res/android}"


def _src(name: str) -> str:
    return (JAVA / name).read_text(encoding="utf-8")


def test_the_two_screens_are_not_exported_and_out_of_the_recents():
    app = ET.parse(APP / "AndroidManifest.xml").getroot().find("application")
    acts = {a.get(NS + "name"): a for a in app.findall("activity")}
    for name in (".DeskPairActivity", ".DeskApproveActivity"):
        a = acts[name]
        assert a.get(NS + "exported") == "false" and a.get(NS + "excludeFromRecents") == "true", name
        assert a.find("intent-filter") is None, name           # nothing outside the app can address them
    perms = {p.get(NS + "name") for p in ET.parse(APP / "AndroidManifest.xml").getroot().findall("uses-permission")}
    assert "android.permission.USE_BIOMETRIC" in perms


def test_never_captured_never_pressed_through_an_overlay():
    for name in ("DeskPairActivity.java", "DeskApproveActivity.java"):
        s = _src(name)
        assert "FLAG_SECURE" in s and "setFilterTouchesWhenObscured(true)" in s, name
        assert "android.webkit" not in s and "JavascriptInterface" not in s, name


def test_the_page_s_bridge_is_the_same_closed_list():
    s = _src("MainActivity.java")
    names = re.findall(r"@JavascriptInterface\s+public\s+\S+\s+(\w+)\(", s)
    assert names == ["act", "notifications", "settings", "callAurora"]
    for f in JAVA.glob("Desk*.java"):
        assert "@JavascriptInterface" not in f.read_text(encoding="utf-8"), f.name


def test_the_key_needs_the_owner_at_every_use_and_dies_with_a_new_fingerprint():
    s = _src("DeskKeys.java")
    assert "setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG | KeyProperties.AUTH_DEVICE_CREDENTIAL)" in s
    assert "setInvalidatedByBiometricEnrollment(true)" in s and "setAttestationChallenge(challenge)" in s
    assert "ValidityDuration" not in s and "PURPOSE_SIGN" in s and "AndroidKeyStore" in s


def test_r_is_signed_only_after_the_prompt_and_checked_before_it_is_shown():
    s = _src("DeskApproveActivity.java")
    assert s.count(".sign()") == 1 and s.count("send(") == 2          # its definition and one call
    i = s.index("onAuthenticationSucceeded")
    assert "send(result.getCryptoObject().getSignature(), decline)" in s[i:i + 200]
    # N178: a refused plan is signed on «decline:» + R, never on R alone (root reads it as a no)
    assert s.index('if (decline) unlocked.update("decline:') < s.index("unlocked.update(r);")
    assert "new BiometricPrompt.CryptoObject(s)" in s
    show = s.index("show(d);")
    assert s.index("d = check();") < show                              # dropped unless the verifier's signature holds
    body = s[s.index("private JSONObject check()"):s.index("private void show(")]
    assert body.index("signedByVerifier") < body.index("new JSONObject(new String(r")
    assert body.index("DeskCrypto.fresh(") < body.index("putLong(DeskKeys.LAST, number)")


def test_the_line_opens_them_only_by_an_explicit_intent():
    s = _src("LineService.java")
    assert "new Intent(this, DeskPairActivity.class)" in s and "new Intent(this, DeskApproveActivity.class)" in s
    assert "PendingIntent.FLAG_IMMUTABLE" in s[s.index("private void desk("):]
