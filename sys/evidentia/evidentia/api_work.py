# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The work on a case served by the API: its leads (opened, listed, claimed by a worker, reported with their
evidence), the money followed, the folders read in (moved out of api.py: the module size rule). api's own
helpers are read through the module at each call (A.…), as they are then."""
from __future__ import annotations

import json

from starlette.requests import Request

from . import agents, config, leads, protect
from . import api as A
from . import sources as _src


async def lead_open(request: Request):
    """A lead opened in a case: chased once by its agent; the same work already done comes back with its evidence."""
    body = await A._json(request)
    try:
        parent = body.get("parent")
        ks = A._protected()
        out = leads.open_lead(A._cases(), request.path_params["cid"], protect.names(str(body.get("what", "")), ks),
                              str(body.get("agent", "")), set(A._known()), protect.names(str(body.get("why", "")), ks), A._list(body.get("docs"), "docs"),
                              A._int(parent, None, "parent"))
        return A.JSONResponse(out)
    except KeyError:
        return A._err(404, "no such case or lead")
    except (ValueError, TypeError) as e:
        return A._err(422, str(e))


async def lead_list(request: Request):
    q = request.query_params
    return A.JSONResponse({"leads": leads.listing(A._cases(), q.get("status", ""), q.get("case", ""))})


async def lead_one(request: Request):
    try:
        lid = int(request.path_params["lid"])
        if request.method == "DELETE":
            return A.JSONResponse(leads.drop(A._cases(), lid, (await A._json(request)).get("why", "")))
        return A.JSONResponse(leads.get(A._cases(), lid))
    except KeyError:
        return A._err(404, "no such lead")
    except ValueError as e:
        return A._err(422, str(e))


async def lead_reopen(request: Request):
    """↩️ The owner's page opens a cold or dropped lead again (B20); not a tool of the MCP server."""
    try:
        return A.JSONResponse(leads.reopen(A._cases(), int(request.path_params["lid"]), (await A._json(request)).get("why", "")))
    except KeyError:
        return A._err(404, "no such lead")
    except ValueError as e:
        return A._err(422, str(e))


async def lead_claim(request: Request):
    """The next lead for a worker (Aurora's routine, or any client), with its agent's prompt ready to run."""
    body = await A._json(request)
    try:
        lead = leads.claim(A._cases(), str(body.get("worker", "")), str(body.get("agent", "")))
    except ValueError as e:
        return A._err(422, str(e))
    if lead is None:
        return A.JSONResponse({"lead": None})
    card = A._known().get(lead["agent"])
    goal = f"{lead['what']}\n\nWhy: {lead['why']}" + (f"\nStart from: {', '.join(lead['docs'])}" if lead["docs"] else "")
    return A.JSONResponse({"lead": lead, "prompt": agents.prompt(card, goal) + leads.REPORT if card else None})


async def lead_report(request: Request):
    body = await A._json(request)
    from starlette.concurrency import run_in_threadpool

    def work():                                       # C775: the pages' checks off the event loop (one report of 30
        return leads.report(A._cases(), A._ro("corpus.db"), int(request.path_params["lid"]),   # lines held every request)
                            str(body.get("token", "")), str(body.get("status", "")),
                            protect.answer(str(body.get("summary", "")), A._protected()),
                            body.get("evidence") or [], mask=lambda t: protect.names(t, A._protected()))
    try:
        out = await run_in_threadpool(work)
        return A.JSONResponse(out)
    except KeyError:
        return A._err(404, "no such lead")
    except PermissionError as e:
        return A._err(409, str(e))
    except LookupError as e:
        return A.JSONResponse(json.loads(str(e.args[0])), status_code=422)
    except ValueError as e:
        return A._err(422, str(e))


# ---- 💰 follow the money (evidentia/money): the report of this request's archive, and a run asked from the page ----
_money_proc: list = []


def money_report(_: Request):
    f = A._data() / "money_report.json"
    try:
        rep = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rep = {}
    running = any(p.poll() is None for p in _money_proc)
    return A.JSONResponse({**rep, "at": f.stat().st_mtime if f.exists() else None, "running": running})


async def money_run(_: Request):
    import subprocess
    import sys as _sys
    if any(p.poll() is None for p in _money_proc):
        return A._err(409, "the money is being followed already")
    script = config.ROOT / "sys" / "evidentia" / "script" / "evd_money.py"
    import os as _os
    _money_proc[:] = [subprocess.Popen([_sys.executable, "-I", "-B", str(script)], stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, env={**_os.environ, "EVD_DATA_OVERRIDE": str(A._data())},
                                       start_new_session=True)]
    return A.JSONResponse({"running": True})


# ---- R22: the folders to read in, chosen from the WebUI (evidentia/sources) ---------------------------------------


def source_roots(_: Request):
    return A.JSONResponse({"roots": _src.roots(A.CFG), "ingest": _src.status()})


def source_browse(request: Request):            # sync: a folder of 500,000 files on the NAS is listed in a thread
    try:
        return A.JSONResponse(_src.browse(A.CFG, A._int(request.query_params.get("root"), 0, "root"),
                                        str(request.query_params.get("path", ""))[:1000]))
    except (ValueError, OSError) as e:
        return A._err(422, f"{type(e).__name__}: {e}"[:300])


async def source_ingest(request: Request):
    if request.method == "GET":
        return A.JSONResponse(_src.status())
    body = await A._json(request)
    if body.get("stop"):
        return A.JSONResponse(_src.stop())
    try:
        _vectors_let_go()                                # 🧭 the index out of memory before the OCR's workers
        return A.JSONResponse(_src.start(A.CFG, A._int(body.get("root"), -1, "root"), str(body.get("path", ""))[:1000],
                                       bool(body.get("images")), str(body.get("by", ""))))
    except (ValueError, RuntimeError, OSError) as e:
        return A._err(409 if isinstance(e, RuntimeError) else 422, str(e)[:300])


def _vectors_let_go() -> None:
    from . import api_vectors                           # imported here: api_vectors imports api, which imports this
    api_vectors._index.clear()
    api_vectors._used.clear()
