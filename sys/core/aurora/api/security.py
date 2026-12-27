# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Security, configurable (owner, 2026-10-04): what the firewall sends, the checks Aurora proposes from its
documentation (switched on by the owner), and the defence on the firewall through its API — on the owner's click."""
from __future__ import annotations

import asyncio
import time

from aurora import sys_log
from fastapi import APIRouter, Depends, HTTPException, Request

from .core import cfg, log, note, pipeline
from .users import admin_only

router = APIRouter()


def _say(it: str, en: str) -> str:
    """The reader's language (C526, C955): background rounds read the admin's choice."""
    from aurora import sys_lang
    return sys_lang.say(it, en, cfg.now())


_traffic: dict = {"at": 0.0, "hours": 0.0, "groups": []}


@router.get("/v1/aurora/security/profile", dependencies=[Depends(admin_only)])
def profile(hours: float = 24, traffic: bool = True) -> dict:
    """The checks, and (traffic=1) the last hours' traffic in groups — 4.5 s to read, so asked apart and kept 5 min."""
    from aurora import sec_profile, sec_rules, sec_fwapi
    groups = []
    if traffic:
        h = max(1.0, min(hours, 168.0))
        if time.time() - _traffic["at"] > 300 or _traffic["hours"] != h:
            _traffic.update(at=time.time(), hours=h, groups=sec_profile.observe(cfg, h))
        groups = _traffic["groups"]
    return {"groups": groups, "rules": sec_rules.load(cfg),
            "doc": cfg["AURORA_SECURITY_SYSLOG_DOC"], "firewall_api": sec_fwapi.configured(cfg), "group": cfg["AURORA_FIREWALL_BLOCK_GROUP"]}


@router.post("/v1/aurora/security/learn", dependencies=[Depends(admin_only)])
async def learn() -> dict:
    """Read the documentation and the last day's traffic; propose checks (off until the owner turns them on)."""
    from aurora import sec_profile
    try:
        out = await asyncio.to_thread(sec_profile.learn, cfg, pipeline()._for("agent"))
    except Exception as e:  # noqa: BLE001 — the documentation unreachable, the model failing: said in the page
        raise HTTPException(status_code=502, detail=f"{type(e).__name__}: {str(e)[:300]}") from None
    log.info("audit: security checks proposed: %d (%d groups, %d lines)", out["proposed"], out["groups"], out["lines"])
    return out


@router.put("/v1/aurora/security/rules", dependencies=[Depends(admin_only)])
async def rules_set(request: Request) -> dict:
    """{"on": {id: true/false}} switches checks; {"remove": [ids]} drops proposals. aurora-sentinel follows in 1 min."""
    from aurora import sec_rules
    body = await request.json()
    on, gone = body.get("on") or {}, set(body.get("remove") or [])
    rules = [{**r, "on": bool(on.get(r["id"], r["on"]))} for r in sec_rules.load(cfg) if r["id"] not in gone]
    rules = sec_rules.save(cfg, rules)
    log.info("audit: security checks on: %s", ", ".join(r["id"] for r in rules if r["on"]) or "-")
    return {"rules": rules}


@router.get("/v1/aurora/security/host", dependencies=[Depends(admin_only)])
def security_host() -> dict:
    """Aurora's own firewall, the threat lists, the devices' baseline, the decoys: their state for the Security page."""
    import json as _json
    from aurora import sec_hostfw, sec_intel
    base = {}
    try:
        st = _json.loads((cfg.path("AURORA_STATUS_DIR") / "security" / "baseline.json").read_text())
        left = max(0.0, float(cfg["AURORA_BASELINE_DAYS"]) - (time.time() - st["since"]) / 86400)
        base = {"devices": len(st.get("devices", {})), "learning_days_left": round(left, 1), "told": len(st.get("told", []))}
    except (OSError, ValueError, KeyError):
        pass
    return {"hostfw": {"on": bool(cfg["AURORA_HOSTFW"]), "installed": sec_hostfw.available(), "active": sec_hostfw.active(cfg)},
            "intel": sec_intel.summary(cfg), "baseline": base,
            "decoys": [p for p in str(cfg["AURORA_HONEYPOT_PORTS"] or "").split(",") if p.strip()]}


@router.post("/v1/aurora/security/host/unblock", dependencies=[Depends(admin_only)])
async def security_host_unblock(request: Request) -> dict:
    from aurora import sec_hostfw
    ip = str((await request.json()).get("ip", ""))
    log.info("audit: owner lifted %s from Aurora's own firewall", ip)
    return await asyncio.to_thread(sec_hostfw.unblock, cfg, ip)


@router.get("/v1/aurora/security/weekly", dependencies=[Depends(admin_only)])
def security_weekly() -> dict:
    from aurora import sec_report
    r = sec_report.week(cfg)
    return {**r, "text": sec_report.text(r)}


@router.get("/v1/aurora/security/netmap", dependencies=[Depends(admin_only)])
def netmap(fw: str = "main") -> dict:
    """The network seen from one firewall (sec_netmap; «main» the settings' one): counts, what the last look changed,
    address -> name (from every firewall's map), and the firewalls that can be read."""
    from aurora import sec_firewalls, sec_fwapi, sec_netmap
    try:
        m = sec_netmap.load(cfg, "netmap", fw)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e)) from None
    firewalls = [{"id": x["id"], "name": x.get("name") or x["id"], "kind": x.get("kind")} for x in sec_firewalls.items(cfg)
                 if x.get("confirmed") or x["id"] == "main"]
    return {**sec_netmap.summary(m), "changes": (m or {}).get("changes"), "names": sec_netmap.names(cfg),
            "configured": sec_fwapi.configured(cfg) or len(firewalls) > 0, "fw": fw, "firewalls": firewalls,
            "seen": len((m or {}).get("seen") or [])}


@router.post("/v1/aurora/security/netmap/refresh", dependencies=[Depends(admin_only)])
async def netmap_refresh(fw: str = "main") -> dict:
    from aurora import sec_fwapi, sec_netmap
    try:
        r = await asyncio.to_thread(sec_netmap.refresh, cfg, fw)
    except sec_fwapi.FirewallAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    log.info("audit: network map refreshed (%d hosts, %d new, %d gone)", r["hosts"], len(r["changes"]["new"]),
             len(r["changes"]["gone"]))
    return r


@router.get("/v1/aurora/security/netmap/graph", dependencies=[Depends(admin_only)])
def netmap_graph(fw: str = "main") -> dict:
    from aurora import sec_netmap
    return sec_netmap.graph(sec_netmap.load(cfg, "netmap", fw))


@router.get("/v1/aurora/security/netmap/find", dependencies=[Depends(admin_only)])
def netmap_find(q: str, fw: str = "main") -> dict:
    from aurora import sec_netmap
    m = sec_netmap.load(cfg, "netmap", fw)
    return {"lines": sec_netmap.find(m, q) if m and q.strip() else []}


@router.post("/v1/aurora/security/firewall/test", dependencies=[Depends(admin_only)])
async def firewall_test() -> dict:
    from aurora import sec_fwapi
    try:
        return await asyncio.to_thread(sec_fwapi.test, cfg)
    except sec_fwapi.FirewallAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None


@router.get("/v1/aurora/security/outbound", dependencies=[Depends(admin_only)])
async def outbound(days: float = 1) -> dict:
    """What left this machine in the last days: cloud calls and what was masked, posts, pushes, firewall actions."""
    from aurora import sec_outbound
    from aurora.sys_approvals import Approvals, auto_tools
    return await asyncio.to_thread(sec_outbound.summary, cfg, Approvals(cfg)._load(), auto_tools(cfg), max(1.0, min(days, 30)))


@router.get("/v1/aurora/security/defence", dependencies=[Depends(admin_only)])
def defence_state() -> dict:
    from aurora import sec_defence
    return sec_defence.summary(cfg)


@router.post("/v1/aurora/security/defence/release", dependencies=[Depends(admin_only)])
async def defence_release(request: Request) -> dict:
    """{"ip"}: the owner lifts an automatic block before its time."""
    from aurora import sec_defence, sec_fwapi
    ip = str((await request.json()).get("ip", ""))
    try:
        out = await asyncio.to_thread(sec_defence.release, cfg, ip, "owner")
    except sec_fwapi.FirewallAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    log.info("audit: owner lifted Aurora's block of %s", ip)
    return out


def watch_defence() -> None:
    """Every 5 minutes: the blocks whose time is over are lifted — automatic, address+port, Cloudflare (a thread of
    the API); every 30, the scanners behind Cloudflare blocked there when AURORA_CLOUDFLARE_AUTOBLOCK is on."""
    import time as _t
    from aurora import sec_defence
    rounds = 0
    while True:
        _t.sleep(300)
        rounds += 1
        try:
            from aurora import sec_autopilot
            # 🚀 (C406): a block lifted on time, a scanner blocked at Cloudflare are her routine — in the feed and the
            # digest, never a push (24 of the 31 security pushes of 8 Nov); a block that fails is still told
            quiet = sec_autopilot.on(cfg)
            for ip in sec_defence.release_due(cfg):
                note("security", "defence.release", {"title": _say(f"🛡️ {ip}: blocco scaduto, tolto", f"🛡️ {ip}: block expired, lifted"), "text": ""}, quiet=quiet)
            from aurora import net_cfwaf, sec_fwport                  # ROADMAP 103: address+port, and at Cloudflare
            for title in sec_fwport.due(cfg):
                note("security", "defence.release", {"title": _say(f"🛡️ scaduto e tolto: {title}", f"🛡️ expired and lifted: {title}"), "text": ""}, quiet=quiet)
            for ip in net_cfwaf.release_due(cfg):
                note("security", "defence.release", {"title": _say(f"☁️ {ip}: blocco su Cloudflare scaduto, tolto", f"☁️ {ip}: Cloudflare block expired, lifted"), "text": ""},
                     quiet=quiet)
            for b in (net_cfwaf.autoblock(cfg) if rounds % 6 == 0 else []):
                until = _t.strftime("%d/%m %H:%M", _t.localtime(b["until"]))
                # C606 (owner, 15 Nov): «voglio ricevere quando succede, non un resoconto giornaliero» — a push each
                # time, at 🚀 too (C406 had made it quiet); the digest still counts them
                note("security", "defence.block", {"title": _say(f"☁️ {b['ip']} bloccato su Cloudflare fino al {until}", f"☁️ {b['ip']} blocked at Cloudflare until {until}"),
                                                   "text": b["reason"]})
        except Exception as e:                        # noqa: BLE001 — a bad round never stops the next
            log.warning("defence: release round failed: %s", e)


@router.get("/v1/aurora/security/egress", dependencies=[Depends(admin_only)])
def egress_report() -> dict:
    """Every way out of Aurora's services as learnt (sec_egress_watch): learning or watching, per service."""
    from aurora import sec_egress_watch
    from aurora.sec_incidents import Incidents
    return sec_egress_watch.report(cfg, incidents=Incidents(cfg).list())


@router.post("/v1/aurora/security/egress-legit", dependencies=[Depends(admin_only)])
async def egress_legit(request: Request) -> dict:
    """The owner's «it is legitimate» on a way out: learnt, never told again."""
    from aurora import sec_egress_watch
    body = await request.json()
    svc, key = str(body.get("service", "")), str(body.get("key", ""))
    if not svc.startswith("aurora-") or not key:
        raise HTTPException(status_code=422, detail="service and key")
    sec_egress_watch.decide(cfg, svc, key, "legit")
    log.info("audit: way out %s → %s judged legitimate by the owner", svc, key)
    return {"service": svc, "key": key, "state": "legit"}


@router.post("/v1/aurora/security/egress-deny", dependencies=[Depends(admin_only)])
async def egress_deny(request: Request) -> dict:
    """A network added to the deny list (sec_egress), from an incident's button: the sentinel watches it at once; the
    services' units take it at their next install (the owner's sudo), which the answer says."""
    from aurora import sec_egress, sys_config
    body = await request.json()
    try:
        asn = int(str(body.get("asn", "")).upper().removeprefix("AS"))
    except ValueError:
        raise HTTPException(status_code=422, detail="asn: a number, e.g. 45102") from None
    listed = sec_egress.add_deny(cfg, asn)
    if body.get("service") and body.get("key"):         # from a way out of a service: answered too
        from aurora import sec_egress_watch
        sec_egress_watch.decide(cfg, str(body["service"]), str(body["key"]), "denied")
    sys_config.write_env(sys_config.env_file_path(), {"AURORA_EGRESS_DENY_ASNS": ",".join(listed)})
    cfg.values["AURORA_EGRESS_DENY_ASNS"] = listed
    got = await asyncio.to_thread(sec_egress.refresh, cfg, None, True)
    log.info("audit: network AS%d added to the deny list by the owner (%d prefixes now)", asn, len(got["prefixes"]))
    return {"asns": listed, "prefixes": len(got["prefixes"]),
            "install": f"python sys/core/script/sys_install_services.py && sudo aurora-root install systemd"}


@router.post("/v1/aurora/security/egress-allow", dependencies=[Depends(admin_only)])
async def egress_allow(request: Request) -> dict:
    """{"asn"}: a network taken off the deny list by the owner (C512), its ways out judged legitimate; the services'
    units drop it at their next install (the owner's sudo), which the answer says."""
    from aurora import sec_egress, sec_egress_watch, sys_config
    body = await request.json()
    try:
        asn = int(str(body.get("asn", "")).upper().removeprefix("AS"))
    except ValueError:
        raise HTTPException(status_code=422, detail="asn: a number, e.g. 45102") from None
    if asn not in sec_egress.asns(cfg):
        raise HTTPException(status_code=404, detail=f"AS{asn} is not on the deny list")
    listed = sec_egress.remove_deny(cfg, asn)
    sys_config.write_env(sys_config.env_file_path(), {"AURORA_EGRESS_DENY_ASNS": ",".join(listed)})
    cfg.values["AURORA_EGRESS_DENY_ASNS"] = listed
    for svc, keys in sec_egress_watch.decisions(cfg).items():
        if keys.get(f"AS{asn}") == "denied":
            sec_egress_watch.decide(cfg, svc, f"AS{asn}", "legit")
    got = await asyncio.to_thread(sec_egress.refresh, cfg, None, True)
    log.info("audit: network AS%d taken off the deny list by the owner (%d prefixes now)", asn, len(got["prefixes"]))
    return {"asns": listed, "prefixes": len(got["prefixes"]),
            "install": f"python sys/core/script/sys_install_services.py && sudo aurora-root install systemd"}


@router.post("/v1/aurora/security/block", dependencies=[Depends(admin_only)])
async def firewall_block(request: Request) -> dict:
    """{"ip", "reason", "unblock": bool}: the owner's click on an incident is the consent; recorded and told."""
    from aurora import sec_fwapi
    body = await request.json()
    ip, reason = str(body.get("ip", "")), str(body.get("reason", ""))[:200]
    try:
        from aurora import sec_firewalls                 # every connected firewall that receives blocks
        out = await asyncio.to_thread(sec_firewalls.unblock if body.get("unblock") else sec_firewalls.block, cfg, ip,
                                      *(() if body.get("unblock") else (reason,)))
    except sec_fwapi.FirewallAPIError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    what = "unblocked" if body.get("unblock") else "blocked"
    from aurora import sec_defence                     # kept, so that "undo" finds it (owner, 2026-10-05)
    if body.get("unblock"):
        sec_defence.mark_released(cfg, out["unblocked"], "owner")
    else:
        sec_defence.record_manual(cfg, out["blocked"], reason, str(body.get("incident") or "") or None)
        from aurora.sec_incidents import Incidents       # blocked: its incidents are done (C174: the alert came back)
        inc = Incidents(cfg)
        for i in inc.list("open"):
            if i["source"] == ip:
                inc.update(i["id"], status="closed", closed=time.strftime("%Y-%m-%dT%H:%M:%S%z"), defence="blocked by the owner")
    log.info("audit: owner %s %s on the firewall (%s)", what, ip, reason or "-")
    sys_log.trace("security", f"firewall.{what}", {"ip": ip, "reason": reason})
    note("security", "security.action", {"title": _say(f"🛡️ {ip} {'sbloccato' if what == 'unblocked' else 'bloccato'} sul firewall",
                                                      f"🛡️ {ip} {what} on the firewall"),
                                  "text": reason})
    return out


# ---- 🌍 the visual traceroute (net_trace, net_geo): hops streamed as Server-Sent Events --------------------------------
@router.get("/v1/aurora/security/trace", dependencies=[Depends(admin_only)])
async def trace_stream(request: Request, target: str, incident: str = ""):
    """Each hop as soon as it answers, with its place (offline databases), then the summary. The trace sends packets
    towards the address: the admin's, on purpose (a button, an address typed)."""
    import asyncio
    import json
    import queue
    import threading
    from fastapi.responses import StreamingResponse
    from aurora import net_trace
    from .core import quiet
    try:
        net_trace.target_ip(target)
    except net_trace.TraceError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    q: queue.Queue = queue.Queue()

    def work():
        try:
            net_trace.trace(cfg, target, lambda e, d: q.put((e, d)), incident=incident[:40] or None)
        except net_trace.TraceError as e:
            q.put(("error", {"message": str(e)}))
        except Exception as e:  # noqa: BLE001 — said on the page, never a crash
            q.put(("error", {"message": f"{type(e).__name__}: {e}"[:200]}))
        q.put(None)
    threading.Thread(target=work, daemon=True, name="trace").start()
    log.info("audit: traceroute towards %s%s", target, f" (from incident {incident})" if incident else "")
    from aurora import net_geo
    if net_geo.due(cfg) and not any(t.name == "geo-update" for t in threading.enumerate()):
        threading.Thread(target=lambda: net_geo.update(cfg), daemon=True, name="geo-update").start()  # monthly

    async def gen():
        while True:
            item = await asyncio.to_thread(q.get)
            if item is None:
                return
            yield f"event: {item[0]}\ndata: {json.dumps(item[1], ensure_ascii=False)}\n\n"
    from .core_guard import live                      # C535: ended when the caller's right is over
    return StreamingResponse(quiet(live(request, gen())), media_type="text/event-stream")


@router.get("/v1/aurora/security/geo", dependencies=[Depends(admin_only)])
def geo_status() -> dict:
    from aurora import net_geo
    return {**net_geo.status(cfg), "due": net_geo.due(cfg)}


@router.post("/v1/aurora/security/geo/update", dependencies=[Depends(admin_only)])
def geo_update() -> dict:
    """This month's DB-IP lite databases (city, ASN), downloaded and swapped in."""
    from aurora import net_geo
    out = net_geo.update(cfg)
    log.info("audit: geolocation databases updated: %s", out["updated"])
    return out

