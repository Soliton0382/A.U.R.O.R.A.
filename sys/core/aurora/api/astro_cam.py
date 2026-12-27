# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📡 The telescope PC's camera relayed (ast_camrelay; owner, 19 Oct: «un server da installare nel mini PC in modo che
invii in streaming quello che vede la camera che si sceglie»). Two sides:
  the PC (its script, astro_camera.ps1) — with the camera key in X-Aurora-Camera, never a login: tells its cameras and
    hears which one is wanted (/pc), sends that one's frames (/push);
  the person's pages — logged in: make the key and download the script, choose the camera, see the last frame or the
    stream (the live collimation)."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from .core import BASE, auth, log, me

router = APIRouter()
PLUGIN = Path(__file__).resolve().parents[3] / "plugins" / "astro"            # sys/plugins/astro
SCRIPT, AGENT = PLUGIN / "astro_camera.ps1", PLUGIN / "astro_camera.py"
README = {"LEGGIMI.txt": """Aurora - la camera del PC del telescopio

Si fa UNA VOLTA SOLA. Poi parte da solo a ogni accesso a Windows, senza finestre, e manda i fotogrammi
ad Aurora solo quando la camera (OCAL) e' attaccata.

PRIMA VOLTA
1. In Aurora: Astro > Collimazione > Collimazione dal vivo > Collega il PC. La pagina mostra il comando
   (contiene la tua chiave: tienila per te) e il pulsante per scaricare questo zip.
2. Estrai lo zip sul PC del telescopio (tasto destro > Estrai tutto).
3. Chiudi il programma dell'OCAL: finche' e' aperto tiene occupata la camera.
4. Apri la cartella estratta (aurora_camera), clicca sulla barra dell'indirizzo in alto, scrivi powershell
   e premi Invio: si apre PowerShell gia' in questa cartella.
5. Incolla il comando della pagina (tasto destro) e premi Invio. La prima volta installa da solo, solo per il
   tuo utente, Python (con winget, se manca), OpenCV e pygrabber in una cartella sua (.aurora-camera):
   servono internet e qualche minuto. Ha finito quando scrive "Done".
6. Attacca l'OCAL. Nella pagina, quando compare "PC collegato", scegli la camera e premi Mostra (una volta:
   la ricorda). Gain, esposizione, fuoco, zoom e risoluzione si regolano da li', da qualsiasi dispositivo.

DOPO
Niente da fare: accendi il PC, entra in Windows, attacca la camera. Se il PC si accende senza che nessuno
entri in Windows, imposta l'accesso automatico: lo script parte all'accesso.

COSA DICE LA PAGINA -> COSA FARE
- "non collegato": manca la chiave. Collega il PC e rifai il passo 5 con il comando nuovo.
- "il PC non manda niente": il PC e' spento o nessuno e' entrato in Windows; oppure la chiave e' cambiata
  (rifai il passo 5). Guarda aurora-camera.log in questa cartella.
- "la camera ... non e' collegata": attaccala; riparte da sola. Se resta cosi', il programma dell'OCAL e'
  aperto: chiudilo.
- "PC collegato": scegli la camera e premi Mostra.

ALTRO
Lo script non apre porte: manda soltanto. La chiave puo' solo mandare immagini, non legge niente di Aurora.
Se Aurora ha un certificato che il PC non riconosce, aggiungi -Insecure al comando. Solo l'elenco delle
camere: -List. Per provarlo a mano senza installarlo: lo stesso comando senza -Install.
Per toglierlo: in questa cartella .\\astro_camera.ps1 -Uninstall, poi cancella la cartella (e Python, se
l'aveva installato lo script, da Impostazioni > App).
""", "README.txt": """Aurora - the telescope PC's camera

It is done ONCE. Then it starts by itself at every Windows logon, without a window, and sends frames to
Aurora only while the camera (the collimator's) is plugged in.

THE FIRST TIME
1. In Aurora: Astro > Collimation > Live collimation > Link the PC. The page shows the command (it holds
   your key: keep it to yourself) and the button that downloads this zip.
2. Unzip it on the telescope PC (right click > Extract all).
3. Close the collimator's own program: while it is open it holds the camera.
4. Open the unzipped folder (aurora_camera), click the address bar at the top, type powershell and press
   Enter: PowerShell opens already in this folder.
5. Paste the page's command (right click) and press Enter. The first time it installs, for your user only,
   Python (with winget, if missing), OpenCV and pygrabber in a folder of its own (.aurora-camera): it needs
   the internet and a few minutes. It is finished when it writes "Done".
6. Plug the camera in. In the page, when "PC linked" shows, choose the camera and press Show (once: it
   remembers). Gain, exposure, focus, zoom and resolution are set from there, from any device.

AFTERWARDS
Nothing to do: switch the PC on, sign in to Windows, plug the camera in. If the PC starts with nobody
signing in, set up automatic sign-in: the script starts at logon.

WHAT THE PAGE SAYS -> WHAT TO DO
- "not linked": there is no key. Link the PC and run step 5 again with the new command.
- "the PC sends nothing": the PC is off or nobody signed in to Windows; or the key changed (run step 5
  again). See aurora-camera.log in this folder.
- "the camera ... is not connected": plug it in; it starts by itself. If it stays so, the collimator's
  program is open: close it.
- "PC linked": choose the camera and press Show.

MORE
The script opens no port: it only sends. The key can only send pictures; it reads nothing of Aurora.
If Aurora's certificate is not trusted by the PC, add -Insecure to the command. Only the cameras' list:
-List. To try it by hand without installing: the same command without -Install.
To remove it: in this folder .\\astro_camera.ps1 -Uninstall, then delete the folder (and Python, if the
script installed it, from Settings > Apps).
"""}
STREAM_S = 1800                      # a page's stream ends after this; the page opens it again
_relay = None


def relay():
    global _relay
    if _relay is None:
        from aurora.ast_camrelay import Relay
        _relay = Relay((BASE.base or BASE).path("AURORA_STATUS_DIR"))
    return _relay


def _pc(request: Request) -> str:
    """The person whose camera key the PC holds; 401 otherwise."""
    who = relay().who(request.headers.get("x-aurora-camera", "").strip())
    if not who:
        raise HTTPException(status_code=401, detail="camera key missing or unknown")
    return who


@router.post("/v1/aurora/astro/camera/key", dependencies=[Depends(auth)])
def camera_key(request: Request) -> dict:
    """A new camera key for this person (the old one stops working), given once, with the PC's command."""
    key = relay().new_key(me() or "")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    url = f"{proto}://{request.headers.get('host', '')}"
    log.info("audit: %s made a camera key", me())
    return {"key": key, "url": url,
            "command": f"powershell -ExecutionPolicy Bypass -File .\\{SCRIPT.name} -Url {url} -Key {key} -Install"}


@router.get("/v1/aurora/astro/camera/bundle", dependencies=[Depends(auth)])
def camera_bundle():
    """The PC's side zipped: the script that installs and starts, the agent, the instructions."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in (SCRIPT, AGENT):
            z.write(f, f"aurora_camera/{f.name}")
        for name, text in README.items():
            z.writestr(f"aurora_camera/{name}", text.replace("\n", "\r\n"))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="aurora_camera.zip"'})


@router.get("/v1/aurora/astro/camera", dependencies=[Depends(auth)])
def camera_status() -> dict:
    return relay().status(me() or "")


@router.put("/v1/aurora/astro/camera", dependencies=[Depends(auth)])
async def camera_choose(request: Request) -> dict:
    """{wanted?, settings?}: the camera the PC should send ("" stops it), and what to ask of it (gain, exposure…)."""
    body = await request.json()
    if "wanted" in body:
        relay().want(me() or "", str(body.get("wanted") or ""))
    if isinstance(body.get("settings"), dict):
        try:
            relay().settings(me() or "", body["settings"])
        except (TypeError, ValueError) as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    return relay().status(me() or "")


@router.get("/v1/aurora/astro/camera/frame", dependencies=[Depends(auth)])
def camera_frame():
    frame, _ = relay().last(me() or "")
    if frame is None:
        raise HTTPException(status_code=404, detail="no live frame: is the PC's script running with a camera chosen?")
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/v1/aurora/astro/camera/stream", dependencies=[Depends(auth)])
async def camera_stream(request: Request):
    """The frames as they come, multipart/x-mixed-replace (an <img> shows it); ends when the camera stops."""
    user, r = me() or "", relay()

    async def frames():
        seen, start, quiet = -1, time.time(), time.time()
        while time.time() - start < STREAM_S and not await request.is_disconnected():
            n = r.number(user)
            if n != seen:
                frame, _ = r.last(user)
                if frame is not None:
                    seen, quiet = n, time.time()
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode()
                           + b"\r\n\r\n" + frame + b"\r\n")
            elif time.time() - quiet > 30:
                return
            await asyncio.sleep(0.04)

    from .core_guard import live                      # C535: the frames stop when the caller's right is over
    return StreamingResponse(live(request, frames()), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/v1/aurora/astro/camera/pc")
async def camera_pc(request: Request) -> dict:
    """{devices}: the PC's cameras; answered with the one wanted."""
    who = _pc(request)
    body = await request.json()
    names = body.get("devices")
    names = names if isinstance(names, list) else [names] if isinstance(names, str) and names else []   # one: a string
    return relay().pc(who, names, body.get("camera"))


@router.post("/v1/aurora/astro/camera/push")
async def camera_push(request: Request) -> dict:
    """The wanted camera's frames, mpjpeg in one long POST; ends (and the PC's ffmpeg with it) when another is chosen."""
    from aurora.ast_camrelay import Frames
    who = _pc(request)
    r, parser, n = relay(), Frames(), 0
    wanted = r.wanted(who)
    try:
        async for chunk in request.stream():
            for frame in parser.feed(chunk):
                r.put(who, frame)
                n += 1
            if r.wanted(who) != wanted:
                break
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"frames": n}
