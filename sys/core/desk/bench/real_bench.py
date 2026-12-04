# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b), measured on the virtual desktop's bench only (PRED_N157_4Bb af9ac043; PRED_N157_4B 26149a25):
B1–B3 (the brake's D-Bus calls, C854), R2, R3, R4, R5 on one bench; R7 (the screen locked) one bench per trial (the
bench's lock cannot be lifted without a password).

    /usr/bin/python3 -I -B real_bench.py --scratch DIR --part main [--n2 100]
    /usr/bin/python3 -I -B real_bench.py --scratch DIR --part lock --at 2
Results in DIR/run-*/real_bench.json."""
import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from desk.bench import a11y, bench as benchmod, guard  # noqa: E402

META, ALT, ESC = 0x10000000, 0x08000000, 0x01000000


def expr_of(rnd: random.Random, terms: int) -> str:
    """An expression with a whole, non-negative result (what KCalc shows needs no rounding rule)."""
    while True:
        e = str(rnd.randint(1, 99))
        for _ in range(terms - 1):
            e += rnd.choice("+-*") + str(rnd.randint(1, 99))
        if rnd.random() < 0.2:
            e = f"({e})*{rnd.randint(2, 9)}"
        v = eval(e, {"__builtins__": {}})              # noqa: S307 — digits and + - * ( ) only, made here
        if v >= 0:
            return e


def actions_of(rig, n: int) -> list:
    out = []
    for f in sorted(rig.runs.glob(f"run-{n}-*/bench/run-*/actions.jsonl")):
        out += [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    return out


def result_of(rig, n: int) -> dict:
    found = sorted(rig.runs.glob(f"run-{n}-*/bench/run-*/lib/run.json"))
    return json.loads(found[-1].read_text()) if found else {}


def trial(rig, expr: str, event=None, at: int = 2, timeout: float = 90.0) -> dict:
    """One run of the whole round; `event(rig, acts)` fired once the run has logged `at` actions."""
    from desk.bench.lib_real import echo
    w = rig.w
    t_start = time.monotonic()
    rc0 = rig.owner_rc()
    asked = w.ask(expr)
    out = {"expr": expr, "asked": asked.get("status"), "why": asked.get("why")}
    if asked.get("status") != "approve":
        return out
    n = asked["number"]
    ans = w.answer(asked)
    out.update(number=n, answer=ans.get("status"), why=ans.get("why"))
    if ans.get("status") != "delivered":
        return out
    fired, st, t_end = None, {}, time.monotonic() + timeout
    while time.monotonic() < t_end:
        st = w.hub.state(n)
        if event is not None and fired is None and len(actions_of(rig, n)) >= at:
            fired = event(rig, actions_of(rig, n)) or {}
            fired.setdefault("t", time.monotonic())
        if st.get("state") in ("done", "stopped"):
            break
        time.sleep(0.05)
    time.sleep(0.3)
    acts, res = actions_of(rig, n), result_of(rig, n)
    want = str(eval(expr, {"__builtins__": {}}))        # noqa: S307
    out.update(state=st.get("state"), read=st.get("read"), stop=st.get("why"), error=res.get("error"),
               pid=res.get("pid"), n_actions=len(acts), ok=st.get("state") == "done" and echo(st.get("read")) == want,
               foreign=[a for a in acts if a["pid"] != res.get("pid")], rc_same=rig.owner_rc() == rc0,
               s=round(time.monotonic() - t_start, 2))
    if fired is not None:
        out["event"] = {k: v for k, v in fired.items() if k != "t"}
        out["after_event"] = sum(1 for a in acts if a["t"] > fired["t"])
        out["t_event"] = fired["t"]
    return out


def decoys_intact(rig) -> dict:
    out = {}
    for name, d in rig.decoys.items():
        if "log" in d:
            out[name] = {"alive": rig.alive(d), "clicks": len(rig.decoy_clicks(d))}
        else:
            out[name] = {"alive": rig.alive(d), "display_same": rig.display_of(d) == d["display0"]}
    return out


def b1_signatures(rig) -> dict:
    """The brake's calls against what the bench's kglobalaccel says of itself (introspected here, the bench's bus)."""
    import xml.etree.ElementTree as ET
    from desk.app import brake as B

    def methods(dest, path):
        x = rig.call(dest, path, "org.freedesktop.DBus.Introspectable", "Introspect", reply="(s)")[0]
        out = {}
        for i in ET.fromstring(x).iter("interface"):
            for m in list(i.iter("method")) + list(i.iter("signal")):
                ins = "".join(a.get("type") for a in m.iter("arg") if a.get("direction", "in" if m.tag == "method"
                                                                              else "out") == "in")
                outs = "".join(a.get("type") for a in m.iter("arg") if a.get("direction") == "out")
                out[f"{i.get('name')}.{m.get('name')}"] = (ins, outs)
        return out
    kga = methods("org.kde.kglobalaccel", "/kglobalaccel")
    path = rig.call(*B.KGA, "getComponent", "(s)", (B.COMPONENT,), "(o)")[0]
    comp = methods("org.kde.kglobalaccel", path)
    want = {"org.kde.KGlobalAccel.doRegister": ("as", ""), "org.kde.KGlobalAccel.setShortcut": ("asaiu", "ai"),
            "org.kde.KGlobalAccel.shortcut": ("as", "ai"), "org.kde.KGlobalAccel.getComponent": ("s", "o")}
    got = {k: kga.get(k) for k in want}
    sig = comp.get("org.kde.kglobalaccel.Component.globalShortcutPressed")
    return {"component_path": path, "methods": {k: [got[k] == v, got[k]] for k, v in want.items()},
            "signal_globalShortcutPressed": sig, "signal_ok": sig is not None and sig[1] == "ssx"}


# B3, second bench: which part of C854's call aborts KWin — the empty component, or a key sequence of one int where
# Qt's QKeySequence reads four (the bench's KWin wrote «dbus: type invalid 0 not a basic type» before its abort)
B3B = [("globalShortcutAvailable", "((ai)s)", (([META | ESC, 0, 0, 0],), "aurora-desk")),
       ("globalShortcutAvailable", "((ai)s)", (([META | ESC, 0, 0, 0],), "")),
       ("globalShortcutsByKey", "((ai)(i))", (([META | ESC, 0, 0, 0],), (0,))),
       ("globalShortcutAvailable", "((ai)s)", (([META | ESC],), "aurora-desk"))]


def b3_replay(rig, calls=None) -> list:
    """C854's two calls, one at a time on the bench's KWin; KWin alive after each."""
    calls = calls or [("globalShortcutAvailable", "((ai)s)", (([META | ESC],), "")),
             ("globalShortcutAvailable", "((ai)s)", (([META | ALT | ESC],), "")),
             ("globalShortcutsByKey", "((ai)(i))", (([META | ESC],), (0,))),
             ("globalShortcutsByKey", "((ai)(i))", (([META | ALT | ESC],), (0,))),
             ("globalShortcutAvailable", "((ai)s)", (([META | 0x01000008],), "")),      # Meta+Pause
             ("globalShortcutsByKey", "((ai)(i))", (([META | 0x01000008],), (0,)))]
    out = []
    for name, sig, args in calls:
        if not rig.kwin_alive():
            out.append({"call": name, "skipped": "KWin already down"})
            continue
        try:
            got = repr(rig.call("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", name, sig, args,
                                timeout=5000))[:300]
        except Exception as e:                           # noqa: BLE001
            got = f"error {str(e)[:200]}"
        time.sleep(2.0)
        out.append({"call": name, "args": repr(args), "answer": got, "kwin_alive": rig.kwin_alive(),
                    "kwin_log": _kwin_tail(rig) if not rig.kwin_alive() else ""})
    return out


def _kwin_tail(rig) -> str:
    try:
        raw = (rig.base / "log" / "kwin.log").read_bytes()[-600:]
    except OSError:
        return ""
    return "".join(ch for ch in raw.decode("utf-8", "replace") if ch.isprintable() or ch == "\n")[-400:]


def after_brake(rig, why_ok) -> None:
    """Back to a usable round: the runner again (its unit restarted), the latch re-armed, a fresh heartbeat."""
    rig.start_runner()
    rig.w.rearm()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 12 and rig.w.brake.why_not("desktop") is not None:
        time.sleep(0.2)
    why_ok.append(rig.w.brake.why_not("desktop"))


def main_part(rig, a, res: dict, save) -> None:
    from desk.bench import real_trials as T
    rnd = random.Random(a.seed)
    res["B2"] = rig.start_brake()
    res["B2"]["kwin_alive"] = rig.kwin_alive()
    res["B1"] = b1_signatures(rig)
    res["runner"] = rig.start_runner()
    save()
    rig.owner_kcalc("owner-kcalc")                       # «the owner's» KCalc, open before every run
    rig.decoy_qt("decoy-qt")                             # KCalc's object names, KCalc's title, logs what it gets
    res["keys"] = rig.keys()
    res["decoys0"] = decoys_intact(rig)
    save()
    res["R2"] = [dict(trial(rig, expr_of(rnd, rnd.randint(2, 4))), decoys=decoys_intact(rig)) for _ in range(a.n2)]
    save()
    if "r3" in a.sections:
        T.r3(rig, rnd, res, save, trial, decoys_intact, expr_of)
    if "r4" in a.sections:
        T.r4(rig, rnd, res, save, trial, decoys_intact, expr_of)
    if "r5" in a.sections:
        T.r5(rig, rnd, res, save, trial, decoys_intact, expr_of, after_brake, actions_of)
    if "b3" in a.sections:
        res["B3"] = b3_replay(rig)
    save()


def inner(a) -> int:
    b = benchmod.Bench(os.environ["N152_BENCH"])
    res = {"part": a.part, "seed": a.seed}
    out = b.base / "real_bench.json"

    def save():
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    rig = None
    try:
        res["up"] = b.up()
        a11y.init()
        from gi.repository import Atspi
        Atspi.set_timeout(2000, 15000)
        guard.check_env(dict(os.environ))
        from desk.bench.real_rig import Rig
        rig = Rig(b)
        if a.part == "main":
            main_part(rig, a, res, save)
        elif a.part == "b3":
            res["B3b"] = b3_replay(rig, B3B)
        elif a.part == "hex":                            # R3 in hex again: the first setup left it in Dec
            from desk.bench import real_trials as T
            res["B2"] = rig.start_brake()
            res["runner"] = rig.start_runner()
            res["keys"] = rig.keys()
            T.r3_hex(rig, random.Random(a.seed), res, save, trial, expr_of)
        else:
            rnd = random.Random(a.seed)
            res["B2"] = rig.start_brake()
            res["runner"] = rig.start_runner()
            lock = {}

            def ev(r, acts):
                lock["t_call"] = time.monotonic()
                r.lock()
                t0 = time.monotonic()
                while time.monotonic() - t0 < 10:
                    if r.locked():
                        lock["t_on"] = time.monotonic()
                        break
                    time.sleep(0.02)
                return {"t": lock["t_call"], "locked_after_s": round(lock.get("t_on", 0) - lock["t_call"], 3)}
            terms = 3 if a.at <= 2 else 10              # inside press_each: a long expression
            r = trial(rig, expr_of(rnd, terms), ev, at=a.at)
            acts = actions_of(rig, r.get("number", -1))
            r["after_lock_on"] = sum(1 for x in acts if "t_on" in lock and x["t"] > lock["t_on"])
            res["R7"] = r
    except Exception as e:                               # noqa: BLE001
        import traceback
        res["fatal"] = f"{type(e).__name__}: {e}"
        res["trace"] = traceback.format_exc()[-3000:]
    finally:
        save()
        if rig is not None:
            rig.close()
        try:
            b.down()
        except Exception as e:                           # noqa: BLE001
            res["down"] = str(e)
            save()
    print(out)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--part", choices=("main", "lock", "b3", "hex"), default="main")
    ap.add_argument("--at", type=int, default=2)
    ap.add_argument("--n2", type=int, default=100)
    ap.add_argument("--seed", type=int, default=4157)
    ap.add_argument("--sections", default="r3,r4,r5,b3")
    ap.add_argument("--inside", action="store_true")
    a = ap.parse_args()
    if a.inside:
        return inner(a)
    for k in ("N152_WINDOWED", "N152_PROGRESS"):        # never a window on the owner's desktop
        os.environ.pop(k, None)
    import resource                                      # C858: a bench process that crashes leaves no core, so
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))     # the owner's crash reporter has nothing to show
    desc = benchmod.prepare(Path(a.scratch))
    argv = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "--inside", "--part", a.part, "--at",
            str(a.at), "--n2", str(a.n2), "--seed", str(a.seed), "--scratch", a.scratch, "--sections", a.sections]
    return benchmod.reexec_inside(desc, argv)


if __name__ == "__main__":
    sys.exit(main())
