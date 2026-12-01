# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's Android app (sys/app, README.md), its APK built without Gradle: aapt2 (resources and manifest), javac, d8,
zipalign, apksigner, all from tools/ (the JDK and the Android SDK, ignored by git).

    sudo aurora-root app build [--to DIR | --dist]   (C822: root's signed copy of this file, as the owner; the plain
                                                     commands below only where aurora-root is not installed)
    python sys/app/build.py            -> out/aurora-app-<version>.apk, signed with keys/aurora-app.jks
    python sys/app/build.py --to DIR   -> and a copy in DIR: Aurora's <AURORA_STATUS_DIR>/app, offered by the WebUI's
                                          📱 page (the newest version there is the one downloaded)
    python sys/app/build.py --dist     -> and the only APK in dist/: the one published with the code and attached to
                                          the GitHub release (.github/workflows/release.yml)

The signing key is made on the first build (keys/, 0600, ignored by git): an update installs over the app only when it
is signed with the same key, so keys/ is kept and backed up, never made again.
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

VERSION, CODE = "0.5.6", 14                 # versionName and versionCode (the code grows by one at every release)
MIN_SDK, TARGET_SDK, BUILD_TOOLS = 29, 36, "36.0.0"
PACKAGE = "org.aurora.app"

ROOT = Path(__file__).resolve().parent
# C822: `sudo aurora-root app build` runs root's signed copy of this file, as the owner, with --home the repository's
# sys/app: the sources (android/) are root's copy, the tools, the key and the output the owner's
HOME = Path(sys.argv[sys.argv.index("--home") + 1]).resolve() if "--home" in sys.argv[:-1] else ROOT
APP, TOOLS, KEYS, OUT, DIST = ROOT / "android", HOME / "tools", HOME / "keys", HOME / "out", HOME / "dist"
LIB = Path("/usr/local/lib/aurora")
SHIM = Path("/usr/local/sbin/aurora-root")
JDK, SDK = TOOLS / "jdk", TOOLS / "sdk"
BT = SDK / "build-tools" / BUILD_TOOLS
JAR = SDK / "platforms" / f"android-{TARGET_SDK}" / "android.jar"


def run(*args, **kw) -> subprocess.CompletedProcess:
    env = {**os.environ, "JAVA_HOME": str(JDK), "PATH": f"{JDK / 'bin'}:{os.environ.get('PATH', '')}"}
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, env=env, **kw)
    if r.returncode:
        raise RuntimeError(f"{Path(str(args[0])).name} failed:\n{(r.stderr or r.stdout)[-3000:]}")
    return r


def missing() -> list[str]:
    """The tools a build needs that are not in tools/ (empty: ready)."""
    need = [JDK / "bin" / "javac", BT / "aapt2", BT / "d8", BT / "zipalign", BT / "apksigner", JAR]
    return [str(p.relative_to(ROOT)) for p in need if not p.exists()]


def key() -> tuple[Path, str]:
    """The signing key and its password, made once."""
    jks, pw = KEYS / "aurora-app.jks", KEYS / "password"
    if not jks.exists():
        KEYS.mkdir(mode=0o700, exist_ok=True)
        secret = secrets.token_urlsafe(24)
        pw.write_text(secret)
        pw.chmod(0o600)
        run(JDK / "bin" / "keytool", "-genkeypair", "-keystore", jks, "-storepass:file", pw, "-keypass:file", pw,
            "-alias", "aurora", "-keyalg", "RSA", "-keysize", "4096", "-validity", "36500", "-dname", "CN=Aurora app")
        jks.chmod(0o600)
    return jks, pw.read_text().strip()


def copy(apk: Path, dest: Path, alone: bool = False) -> Path:
    """The APK copied into `dest` whole (the page never offers a half-copied file); `alone`: older ones removed."""
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / (apk.name + ".part")
    shutil.copyfile(apk, tmp)
    tmp.replace(dest / apk.name)
    for old in dest.glob("aurora-app-*.apk") if alone else []:
        if old.name != apk.name:
            old.unlink()
    return dest / apk.name


BRAIN = ROOT.parent / "core" / "webui" / "js" / "modules" / "brain_gray.js"
# the lobes' tint, as the brain widget's areas (brain.js AREAS)
TINT = {"frontal": "7AA2FF", "parietal": "78E6C8", "occipital": "FF78AA", "temporal": "82D2FF", "cerebellum": "FAD76E",
        "stem": "A0FF8C"}


def brain(res: Path) -> None:
    """The assistant's watermark (AssistView): the WebUI's brain (brain_gray.js, Gray's Fig. 728, public domain) as an
    Android vector drawable, written at each build so the two never part: the lobes dark with their area's tint, the
    outline, the gyri, the fissures."""
    src = BRAIN.read_text(encoding="utf-8")
    view = re.search(r"VIEW = \[(\d+), (\d+)\]", src).groups()
    lobes = re.findall(r'"(\w+)": "([^"]+)"', src.split("export const LOBES", 1)[1].split("};", 1)[0])
    one = lambda name: re.search(name + r' = "([^"]+)"', src).group(1)
    many = lambda name: re.findall(r'"([^"]+)"', src.split(f"export const {name}", 1)[1].split("];", 1)[0])
    out = [f'<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="{view[0]}dp" '
           f'android:height="{view[1]}dp" android:viewportWidth="{view[0]}" android:viewportHeight="{view[1]}">']
    out += [f'<path android:fillColor="#FF0D1430" android:pathData="{d}"/>'
            f'<path android:fillColor="#30{TINT.get(k, "BE8CFF")}" android:pathData="{d}"/>' for k, d in lobes]
    out += [f'<path android:strokeColor="#99AABEFF" android:strokeWidth="3" android:pathData="{one("OUTLINE")}"/>']
    out += [f'<path android:strokeColor="#55AABEFF" android:strokeWidth="2" android:strokeLineCap="round" '
            f'android:pathData="{d}"/>' for d in many("GYRI")]
    out += [f'<path android:fillColor="#66AABEFF" android:pathData="{d}"/>' for d in many("FISSURES")]
    (res / "drawable").mkdir(parents=True, exist_ok=True)
    (res / "drawable" / "brain.xml").write_text("\n".join(out + ["</vector>"]) + "\n", encoding="utf-8")


def trusted() -> list[str]:
    """C749: what must hold before the app is built and signed with the real key, or the build stops saying it —
    an Aurora misled could otherwise change the app or its tools and wait for the owner's next build:
      - every source of the app (this file, android/**) is the owner's signed one (sys/core/ethics/MANIFEST.json);
      - the tools (the JDK, the SDK) and the key are the builder's own, and nobody else may write them or their folders
        (Aurora's group could replace a program the build runs)."""
    problems = []
    sys.path.insert(0, str(ROOT.parent / "core"))
    try:
        from aurora import sys_ethics
        import json as _json
        repo = ROOT.parents[1]
        m = _json.loads((repo / sys_ethics.MANIFEST).read_text(encoding="utf-8"))
        code = m.get("code") or {}
        pub, _ = sys_ethics.owner_public_key()
        if not pub or not sys_ethics._verify(sys_ethics._canonical(code), m.get("code_signature", ""), pub):
            problems.append("the code's signature does not verify: sudo aurora-root sign")
        for f in [ROOT / "build.py", *sorted(p for p in APP.rglob("*") if p.is_file())]:
            rel = f.relative_to(repo).as_posix()
            if code.get(rel) != sys_ethics._sha(f):
                problems.append(f"{rel} is not the signed one: look at it, then sudo aurora-root sign")
    except (OSError, ValueError, ImportError) as e:
        problems.append(f"the code's signature cannot be read ({type(e).__name__}): sudo aurora-root sign")
    me = os.getuid()
    for top in (TOOLS / "jdk", TOOLS / "sdk", KEYS):
        if not top.exists():
            continue
        inside = top.resolve()
        if top.is_symlink():
            problems.append(f"{top} is a link: the tools and the key must be real folders of yours")
            continue
        for d, dirs, files in os.walk(top):
            here = [Path(d), *(Path(d) / f for f in files), *(Path(d) / x for x in dirs if (Path(d) / x).is_symlink())]
            for p in here:
                st = p.lstat()
                if p.is_symlink():
                    # a link's own mode is always 777 and means nothing (the JDK has 205 of them): it must be yours and
                    # point inside the same folder, whose files are checked themselves
                    target = p.resolve()
                    bad = st.st_uid != me or not (target == inside or inside in target.parents)
                else:
                    bad = st.st_uid != me or st.st_mode & 0o022 or (top == KEYS and st.st_mode & 0o077 and p.is_file())
                if bad:
                    problems.append(f"{p} is writable by others, not yours, or a link out of {top.name}/: "
                                    f"chmod -R go-w {TOOLS} && chmod 700 {KEYS} && chmod 600 {KEYS}/*")
                    break
            else:
                continue
            break
    return problems


def build() -> Path:
    if missing():
        raise RuntimeError(f"tools missing: {', '.join(missing())}")
    bad = trusted()
    if bad:
        raise RuntimeError("C749, not built:\n  " + "\n  ".join(dict.fromkeys(bad)))
    # C822: the work folder was sys/app/out/work, writable by Aurora's group — a classes.dex swapped between two steps
    # would have been signed with the real key. Now a folder of the builder's own (0700), outside the repository
    import tempfile
    work = Path(tempfile.mkdtemp(prefix="aurora-app-"))
    try:
        return _build_in(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _build_in(work: Path) -> Path:
    (work / "gen").mkdir(parents=True)
    (work / "classes").mkdir()
    # resources and manifest; R.java for the code
    run(BT / "aapt2", "compile", "--dir", APP / "res", "-o", work / "res.zip")
    brain(work / "res")
    run(BT / "aapt2", "compile", "--dir", work / "res", "-o", work / "brain.zip")
    run(BT / "aapt2", "link", "-o", work / "base.apk", "-I", JAR, "--manifest", APP / "AndroidManifest.xml",
        "--min-sdk-version", MIN_SDK, "--target-sdk-version", TARGET_SDK, "--version-code", CODE,
        "--version-name", VERSION, "--java", work / "gen", work / "res.zip", work / "brain.zip")
    conf = work / "gen" / PACKAGE.replace(".", "/") / "BuildConfig.java"
    conf.write_text(f'package {PACKAGE};\n\n/** Written by sys/app/build.py. */\nfinal class BuildConfig {{\n'
                    f'    static final String VERSION = "{VERSION}";\n    private BuildConfig() {{}}\n}}\n')
    sources = sorted(str(p) for p in (APP / "java").rglob("*.java")) + sorted(str(p) for p in (work / "gen").rglob("*.java"))
    run(JDK / "bin" / "javac", "-source", "17", "-target", "17", "-encoding", "UTF-8", "-Xlint:-options",
        "-classpath", JAR, "-d", work / "classes", *sources)
    classes = sorted(str(p) for p in (work / "classes").rglob("*.class"))
    run(BT / "d8", "--release", "--min-api", MIN_SDK, "--lib", JAR, "--output", work, *classes)
    with zipfile.ZipFile(work / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(work / "classes.dex", "classes.dex")
    run(BT / "zipalign", "-f", "-p", "4", work / "base.apk", work / "aligned.apk")
    jks, _ = key()
    signed = work / f"aurora-app-{VERSION}.apk"
    # C822: the password from its file, never on the command line (every account reads a process's arguments)
    run(BT / "apksigner", "sign", "--ks", jks, "--ks-pass", f"file:{KEYS / 'password'}", "--ks-key-alias", "aurora",
        "--out", signed, work / "aligned.apk")
    v = run(BT / "apksigner", "verify", "--print-certs", signed)
    # N157 3b: the signer read inside the private folder, for root (the phone's key is trusted for this app only)
    m = re.search(r"certificate SHA-256 digest: ([0-9a-f]{64})", getattr(v, "stdout", "") or "")
    if m:
        print(f"APK signer SHA-256: {m.group(1)}", flush=True)
    return copy(signed, OUT)                            # signed and checked in the private folder, then copied out


def from_root_copy() -> str:
    """C822: once aurora-root is installed, the real key signs only from root's signed copy (this file's bytes checked
    before it runs), never from the folder Aurora's group writes. Empty when allowed."""
    if SHIM.exists() and not ROOT.is_relative_to(LIB):
        return "C822: build the app with  sudo aurora-root app build [--to DIR | --dist]  (root's signed copy, as you)"
    return ""


if __name__ == "__main__":
    try:
        if why := from_root_copy():
            raise RuntimeError(why)
        out = build()
        if "--to" in sys.argv:
            print(copy(out, Path(sys.argv[sys.argv.index("--to") + 1])))
        if "--dist" in sys.argv:
            print(copy(out, DIST, alone=True))
        print(out)
    except RuntimeError as e:
        sys.exit(str(e))
