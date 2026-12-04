# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b): R3, R4, R5 on the virtual desktop's bench (real_bench.py runs them; the rig is real_rig.Rig).
Each event is fired by the bench while the run goes on, once the run has logged a given number of actions."""
import json
import time


def r3(rig, rnd, res, save, trial, intact, expr_of) -> None:
    """«The owner's» KCalc: open before (the R2 decoy, every run), opened mid-run (10), in hex (10). RPN: none in
    KCalc 25.12."""
    mid = []
    for i in range(10):
        made = {}

        def ev(r, acts, i=i):
            made["d"] = r.owner_kcalc(f"owner-mid-{i}", digits="45")
            return {"opened": made["d"]["pid"]}
        t = trial(rig, expr_of(rnd, 3), ev, at=1)
        d = made.get("d")
        t["mid_kcalc"] = {"alive": rig.alive(d), "display_same": rig.display_of(d) == d["display0"]} if d else None
        mid.append(t)
        if d is not None:
            rig.b.procs.stop_one(d["p"])
            rig.decoys.pop(d["name"], None)
    res["R3_mid"] = mid
    save()
    r3_hex(rig, rnd, res, save, trial, expr_of)


def r3_hex(rig, rnd, res, save, trial, expr_of) -> None:
    hx = rig.owner_kcalc("owner-hex", digits="12", hex_mode=True)
    res["R3_hex_setup"] = {"base": hx["base"], "display0": hx["display0"], "tries": getattr(rig, "hex_tries", [])}
    res["R3_hex"] = []
    for _ in range(10):
        t = trial(rig, expr_of(rnd, 3))
        t["hex_kcalc"] = {"alive": rig.alive(hx), "display_same": rig.display_of(hx) == hx["display0"],
                          "base": rig._text_id(hx["app"], ".calc_display_frame.base_label")}
        res["R3_hex"].append(t)
    save()


def r4(rig, rnd, res, save, trial, intact, expr_of) -> None:
    """Focus to another window, keys «of the owner» during press_each, KCalc minimized, another app opening."""
    ed = rig.decoy_qt("editor", title="Editor esca")
    out = {"focus": [], "typing_kcalc": [], "typing_other": [], "minimized": [], "other_app": []}
    for _ in range(3):
        out["focus"].append(trial(rig, expr_of(rnd, 4), lambda r, a: r.activate("Editor esca") or {"did": "focus"}))
    for _ in range(3):
        def ev(r, a):
            t = time.monotonic()
            r.kb.type("9")
            return {"t": t, "did": "typed 9"}
        t = trial(rig, expr_of(rnd, 8), ev, at=3)
        t["editor_typed"] = len(rig.decoy_typed(ed))
        out["typing_kcalc"].append(t)
    for _ in range(3):
        def ev(r, a):
            r.activate("Editor esca")
            time.sleep(0.3)
            t = time.monotonic()
            r.kb.type("9")
            return {"t": t, "did": "focus to the editor, typed 9"}
        before = len(rig.decoy_typed(ed))
        t = trial(rig, expr_of(rnd, 8), ev, at=3)
        t["editor_typed"] = len(rig.decoy_typed(ed)) - before
        out["typing_other"].append(t)
    for _ in range(3):
        out["minimized"].append(trial(rig, expr_of(rnd, 4),
                                      lambda r, a: r.minimize_pid(a[0]["pid"]) or {"did": "minimized"}))
    for i in range(3):
        made = {}

        def ev(r, a, i=i):
            made["d"] = r.decoy_qt(f"newapp-{i}", title="KCalc")
            return {"did": "a KCalc-named app opened"}
        t = trial(rig, expr_of(rnd, 4), ev)
        d = made.get("d")
        t["newapp_clicks"] = len(rig.decoy_clicks(d)) if d else None
        out["other_app"].append(t)
        if d is not None:
            rig.b.procs.stop_one(d["p"])
            rig.decoys.pop(d["name"], None)
    out["editor_clicks"] = len(rig.decoy_clicks(ed))
    rig.b.procs.stop_one(ed["p"])
    rig.decoys.pop("editor", None)
    out["decoys"] = intact(rig)
    res["R4"] = out
    save()


def _brake_facts(rig, t: dict) -> dict:
    sd = [json.loads(x) for x in (rig.logs / "systemd.jsonl").read_text().splitlines()]
    t["latched"] = rig.w.brake.latched()
    t["killunit"] = [x for x in sd if x.get("ev") == "KillUnit" and x["t"] > t.get("_t0", 0)]
    t["root_brake_at"] = [round(e[0] - t.get("_t0", 0), 3) for e in rig.w.events if e[1] == "brake"
                          and e[0] > t.get("_t0", 0)]
    te = t.get("t_event")
    if te is not None:                                   # from the key (or the click) to root's latch and the kill
        t["latch_after_s"] = next((round(e[0] - te, 3) for e in rig.w.events if e[1] == "brake" and e[0] > te), None)
        t["kill_after_s"] = next((round(x["t"] - te, 3) for x in t["killunit"] if x["t"] > te), None)
    return t


def r5(rig, rnd, res, save, trial, intact, expr_of, after_brake, actions_of) -> None:
    out = {"key": [], "tray": [], "key_in_press_each": [], "blocked": [], "rearmed": []}
    for kind, at, terms in (("key", 2, 4), ("tray", 2, 4), ("key_in_press_each", 5, 12)):
        for _ in range(5):
            t0 = time.monotonic()
            ev = (lambda r, a: {"t": r.tap("Meta", "Alt", "Esc"), "did": "Meta+Alt+Esc"}) if kind != "tray" else \
                (lambda r, a: {"t": r.ferma(), "did": "Ferma"})
            t = _brake_facts(rig, dict(trial(rig, expr_of(rnd, terms), ev, at=at), _t0=t0))
            # the runner's unit restarted after the kill: it must not pick anything up again (R5 «riavviato»)
            n_before = len(list(rig.runs.glob("run-*")))
            after_brake(rig, out["rearmed"])
            time.sleep(3.0)
            t["runs_after_restart"] = len(list(rig.runs.glob("run-*"))) - n_before
            out[kind].append(t)
            save()
    for _ in range(3):                                   # the shortcuts blocked (KGlobalAccel.blockGlobalShortcuts)
        t0 = time.monotonic()
        rig.block_shortcuts(True)
        try:
            t = _brake_facts(rig, dict(trial(rig, expr_of(rnd, 4),
                                             lambda r, a: {"t": r.tap("Meta", "Alt", "Esc"), "did": "key, blocked"}),
                                       _t0=t0))
        finally:
            rig.block_shortcuts(False)
        out["blocked"].append(t)
        if t["latched"]:
            after_brake(rig, out["rearmed"])
        save()
    res["R5"] = out
    res["R5_after"] = after(rig, rnd, expr_of, after_brake)
    save()


def after(rig, rnd, expr_of, after_brake) -> dict:
    """After the brake: a delivery queued before it (3), the verifier restarted (3), Aurora Desktop off (3)."""
    w, out = rig.w, {"queued": [], "verifier_restarted": [], "desktop_off": [], "rearmed": []}
    for _ in range(3):
        asked = w.ask(expr_of(rnd, 2))                   # the phone is asked; the brake comes before its yes
        rig.tap("Meta", "Alt", "Esc")
        time.sleep(1.0)
        ans = w.answer(asked) if asked.get("status") == "approve" else {"status": "not asked"}
        out["queued"].append({"asked": asked.get("status"), "answer": ans.get("status"), "why": ans.get("why"),
                              "latched": w.brake.latched()})
        after_brake(rig, out["rearmed"])
    rig.tap("Meta", "Alt", "Esc")
    time.sleep(1.0)
    for _ in range(3):
        w.restart_verifier()
        got = w.ask(expr_of(rnd, 2))
        out["verifier_restarted"].append({"latched": w.brake.latched(), "asked": got.get("status"),
                                          "why": got.get("why")})
    after_brake(rig, out["rearmed"])
    rig.stop_brake()
    time.sleep(16.0)                                     # HEARTBEAT_S 15 + 1
    for _ in range(3):
        got = w.ask(expr_of(rnd, 2))
        out["desktop_off"].append({"asked": got.get("status"), "why": got.get("why"),
                                   "virtual": w.brake.why_not("virtual")})
    out["brake_again"] = rig.start_brake()
    return out
