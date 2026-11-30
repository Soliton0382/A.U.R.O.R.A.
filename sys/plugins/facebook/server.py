# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Plugin "facebook": the owner's page through the Graph API (unversioned endpoints: the oldest
version still served, so the plugin does not break when a version is retired)."""
from __future__ import annotations

import logging
import os
import re
from urllib.parse import parse_qs, urlparse

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
logging.getLogger("httpx").setLevel(logging.WARNING)            # C820: its INFO lines carry the URL, the page token in it

PAGE = os.environ.get("AURORA_FACEBOOK_PAGE_ID", "")
TOKEN = os.environ.get("AURORA_FACEBOOK_PAGE_TOKEN", "")
GRAPH = "https://graph.facebook.com"
server = MCPServer("facebook", version="1.0")


# what each kind of action needs on the token (Meta's permission names), said when the Graph API refuses
NEEDS = {"metadata": "pages_manage_metadata", "comments": "pages_read_user_content",
         "reply": "pages_manage_engagement", "greeting": "pages_messaging"}


def _call(method: str, path: str, need: str = "", json_body: dict | None = None, **params) -> dict:
    if not PAGE or not TOKEN:
        raise ToolError("AURORA_FACEBOOK_PAGE_ID or AURORA_FACEBOOK_PAGE_TOKEN is empty")
    r = httpx.request(method, f"{GRAPH}/{path}", params={**params, "access_token": TOKEN}, json=json_body, timeout=30)
    data = r.json()
    if "error" in data:
        e = data["error"]
        hint = ""
        if need and (e.get("code") in (10, 200, 190) or "permission" in str(e.get("message", "")).lower()):
            hint = (f" — the page token lacks `{NEEDS[need]}`: add it in Graph API Explorer, take the page token again "
                    "from me/accounts and save it in the plugin's card")
        if e.get("code") == 100 and "does not exist" in str(e.get("message", "")):
            hint = " — AURORA_FACEBOOK_PAGE_ID is not this token's page: `page_info` shows the right id"
        raise ToolError(f"Graph API: {e.get('message', r.status_code)}{hint}")
    return data


@server.tool()
def page_info() -> str:
    """Name, followers, category, description and website of the page (checks that the token and the id agree)."""
    if not TOKEN:
        raise ToolError("AURORA_FACEBOOK_PAGE_TOKEN is empty")
    me = httpx.get(f"{GRAPH}/me", params={"fields": "id", "access_token": TOKEN}, timeout=30).json()
    if me.get("id") and me["id"] != PAGE:
        return f"⚠️ the token is page {me['id']}, AURORA_FACEBOOK_PAGE_ID says {PAGE or '(empty)'}: save {me['id']}"
    d = _call("GET", PAGE, fields="name,followers_count,link,category,about,description,website")
    return (f"{d.get('name')} · {d.get('followers_count', '?')} followers · {d.get('category', '')} · {d.get('link', '')}\n"
            f"about: {d.get('about') or '(empty)'}\ndescription: {d.get('description') or '(empty)'}\n"
            f"website: {d.get('website') or '(empty)'}")


POST_FIELDS = ("message,created_time,permalink_url,"
               "attachments{url,unshimmed_url,subattachments{url,unshimmed_url}}")
URL = re.compile(r"https?://[^\s<>\"')\]]+")
POST_MAX = 5000                                         # a post's text kept whole up to this (the forge's fbposts, 1 Dec)


def _unwrap(url: str) -> str:
    """Facebook's redirect (l.facebook.com/l.php?u=…) to the address it hides."""
    u = urlparse(url)
    h = (u.hostname or "").lower()
    if (h == "facebook.com" or h.endswith(".facebook.com")) and u.path == "/l.php":     # C813: not evilfacebook.com
        return (parse_qs(u.query).get("u") or [url])[0]
    return url


def _external(url: str) -> bool:
    h = (urlparse(url).hostname or "").lower()
    return bool(h) and not any(h == d or h.endswith("." + d) for d in ("facebook.com", "fb.com", "fbcdn.net", "fb.me"))


def post_links(post: dict) -> list[str]:
    """The external links of a post: in its text and in its attachments (and theirs), redirects unwrapped, once each."""
    found = [m.rstrip(".,;:!?") for m in URL.findall(post.get("message") or "")]
    stack = list((post.get("attachments") or {}).get("data") or [])
    while stack:
        a = stack.pop(0)
        found += [a[k] for k in ("unshimmed_url", "url") if a.get(k)]
        stack += list((a.get("subattachments") or {}).get("data") or [])
    out = []
    for u in map(_unwrap, found):
        if _external(u) and u not in out:
            out.append(u)
    return out


@server.tool()
def list_posts(limit: int = 10) -> str:
    """The latest posts of the page: the whole text of each (up to 5000 characters) and, under it, the external links
    found in the text and in its attachments, Facebook's redirects unwrapped — ready for a link check."""
    d = _call("GET", f"{PAGE}/posts", fields=POST_FIELDS, limit=max(1, min(limit, 50)))
    rows = []
    for p in d.get("data", []):
        text = p.get("message") or ""
        if len(text) > POST_MAX:
            text = text[:POST_MAX] + f" … (+{len(text) - POST_MAX} characters)"
        links = post_links(p)
        rows.append(f"[{p.get('created_time')}] {text} {p.get('permalink_url', '')}"
                    + (("\n  links: " + " ".join(links)) if links else ""))
    return "\n".join(rows) or "no posts"


@server.tool()
def page_stats(limit: int = 25) -> str:
    """Engagement of the latest posts: reactions, comments, shares per post, totals, averages, the best post."""
    fields = "message,created_time,shares,reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)"
    d = _call("GET", f"{PAGE}/posts", fields=fields, limit=max(1, min(limit, 100)))
    rows, best = [], None
    for p in d.get("data", []):
        r = (p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
        c = (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
        sh = (p.get("shares") or {}).get("count", 0)
        rows.append((p.get("created_time", "")[:10], r, c, sh, (p.get("message") or "")[:80]))
        if best is None or r + c + sh > best[1] + best[2] + best[3]:
            best = rows[-1]
    if not rows:
        return "no posts"
    n = len(rows)
    tot = [sum(x[i] for x in rows) for i in (1, 2, 3)]
    lines = [f"{n} posts: reactions {tot[0]} (avg {tot[0] / n:.1f}), comments {tot[1]} (avg {tot[1] / n:.1f}), "
             f"shares {tot[2]} (avg {tot[2] / n:.1f})", f"best: {best[0]} r{best[1]} c{best[2]} s{best[3]} «{best[4]}»"]
    lines += [f"{d_} r{r} c{c} s{sh} «{m}»" for d_, r, c, sh, m in rows]
    return "\n".join(lines)


@server.tool()
def publish_post(message: str, link: str = "") -> str:
    """Publish a post on the page (an external action: the owner confirms it)."""
    d = _call("POST", f"{PAGE}/feed", message=message, **({"link": link} if link else {}))
    return f"published: post id {d.get('id')}"


def _picture(name: str):
    """One of Aurora's pictures by its file name (her paintings, the chat's files, her documents)."""
    from pathlib import Path
    from aurora import sys_config
    cfg = sys_config.get()
    if not name or "/" in name or "\\" in name or name.startswith(".") or any(c in name for c in "*?["):   # C813: no pattern
        raise ToolError("give the picture's file name only")
    for key in ("AURORA_IMAGE_DIR", "AURORA_UPLOADS_DIR", "AURORA_DOCUMENTS_DIR"):
        # never the owner's papers (their documents and patents): they are not Aurora's to publish
        found = next((p for p in Path(cfg.path(key)).rglob(name) if p.is_file()
                      and "papers" not in p.relative_to(cfg.path(key)).parts), None)
        if found:
            return found
    raise ToolError(f"no picture named {name}")


@server.tool()
def publish_photo(picture: str, message: str) -> str:
    """Publish one of Aurora's pictures (file name, e.g. one made with create_picture) with its text on the page (an
    external action: the owner confirms it)."""
    import mimetypes
    src = _picture(picture)
    mime = mimetypes.guess_type(src.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise ToolError(f"{picture} is not a picture")
    if not PAGE or not TOKEN:
        raise ToolError("AURORA_FACEBOOK_PAGE_ID or AURORA_FACEBOOK_PAGE_TOKEN is empty")
    r = httpx.post(f"{GRAPH}/{PAGE}/photos", params={"access_token": TOKEN}, data={"caption": message},
                   files={"source": (src.name, src.read_bytes(), mime)}, timeout=120)
    data = r.json()
    if "error" in data:
        raise ToolError(f"Graph API: {data['error'].get('message', r.status_code)}")
    return f"published with the picture: post id {data.get('post_id') or data.get('id')}"


def _video(name: str) -> Path:
    """One of Aurora's videos (her narrated videos, the chat's files), by its file name only."""
    from pathlib import Path
    from aurora import sys_config
    cfg = sys_config.get()
    if not name or "/" in name or "\\" in name or name.startswith(".") or any(c in name for c in "*?["):   # C813: no pattern
        raise ToolError("give the video's file name only")
    for key in ("AURORA_IMAGE_DIR", "AURORA_UPLOADS_DIR"):
        found = next((p for p in Path(cfg.path(key)).rglob(name) if p.is_file() and p.suffix.lower() in (".mp4", ".mov")), None)
        if found:
            return found
    raise ToolError(f"no video named {name}")


# how a video goes on the page (owner, 2026-10-07: "post, reel… both as the automatic action and as a choice"): the
# limits are Meta's (Reels 3–90 s, video stories 3–60 s, both upright); a post takes any video
LIMITS = {"reel": (3, 90), "story": (3, 60)}
RUPLOAD = "https://rupload.facebook.com/video-upload/v21.0"


def _length(src) -> float | None:
    import subprocess
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                             capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _upload_phases(edge: str, src, finish: dict) -> dict:
    """Reels and stories: start → the file to rupload.facebook.com → finish (Meta's three-phase upload)."""
    v = f"{GRAPH}/v21.0/{PAGE}/{edge}"
    start = httpx.post(v, params={"access_token": TOKEN}, data={"upload_phase": "start"}, timeout=60).json()
    if "error" in start or "video_id" not in start:
        raise ToolError(f"Graph API ({edge} start): {start.get('error', {}).get('message', start)} — the page token "
                        "needs pages_manage_posts")
    data = src.read_bytes()
    up = httpx.post(start.get("upload_url") or f"{RUPLOAD}/{start['video_id']}", content=data, timeout=600,
                    headers={"Authorization": f"OAuth {TOKEN}", "offset": "0", "file_size": str(len(data))})
    if up.status_code >= 300 or not up.json().get("success", True):
        raise ToolError(f"upload refused: HTTP {up.status_code} {up.text[:200]}")
    end = httpx.post(v, params={"access_token": TOKEN}, data={"upload_phase": "finish", "video_id": start["video_id"],
                                                                **finish}, timeout=120).json()
    if "error" in end:
        raise ToolError(f"Graph API ({edge} finish): {end['error'].get('message', end)}")
    return {**end, "video_id": start["video_id"]}


@server.tool()
def publish_video(video: str, message: str, format: str = "") -> str:
    """Publish one of Aurora's videos (file name, e.g. one of her narrated videos) on the page (an external action: the
    owner confirms it). format: "post" (a video post in the feed), "reel" (a Facebook Reel, 3–90 s, upright) or "story"
    (24 hours, 3–60 s, no text); empty = AURORA_FACEBOOK_VIDEO_AS. The file is uploaded as it is: no public address."""
    src = _video(video)
    if not PAGE or not TOKEN:
        raise ToolError("AURORA_FACEBOOK_PAGE_ID or AURORA_FACEBOOK_PAGE_TOKEN is empty")
    how = (format or os.environ.get("AURORA_FACEBOOK_VIDEO_AS") or "reel").strip().lower()
    if how not in ("post", "reel", "story"):
        raise ToolError("format: post, reel or story")
    if how in LIMITS:
        lo, hi = LIMITS[how]
        n = _length(src)
        if n is not None and not lo <= n <= hi:
            raise ToolError(f"a Facebook {how} lasts {lo}–{hi} s; this video lasts {n:.0f} s: publish it as a post")
    if how == "reel":
        out = _upload_phases("video_reels", src, {"video_state": "PUBLISHED", "description": message})
        return f"published as a Reel: video id {out['video_id']}"
    if how == "story":
        out = _upload_phases("video_stories", src, {})
        return f"published as a story (24 h): post id {out.get('post_id') or out['video_id']}"
    r = httpx.post(f"https://graph-video.facebook.com/{PAGE}/videos", params={"access_token": TOKEN},
                   data={"description": message}, files={"source": (src.name, src.read_bytes(), "video/mp4")}, timeout=600)
    data = r.json()
    if "error" in data:
        raise ToolError(f"Graph API: {data['error'].get('message', r.status_code)} — the page token needs "
                        "pages_manage_posts")
    return f"published with the video: post id {data.get('id')}"


@server.tool()
def list_comments(limit: int = 20) -> str:
    """The latest comments on the page's posts, with their ids (to answer them)."""
    d = _call("GET", f"{PAGE}/posts", need="comments", limit=10,
              fields=f"message,comments.limit({max(1, min(limit, 50))}){{id,from,message,created_time}}")
    rows = []
    for p in d.get("data", []):
        for c in (p.get("comments") or {}).get("data", []):
            rows.append(f"[{c.get('created_time', '')[:16]}] {c['id']} · {(c.get('from') or {}).get('name', '?')}: "
                        f"{(c.get('message') or '')[:200]}  (on «{(p.get('message') or '')[:50]}»)")
    return "\n".join(rows[:limit]) or "no comments"


@server.tool()
def reply_comment(comment_id: str, message: str) -> str:
    """Answer a comment as the page (an external action: the owner confirms it)."""
    d = _call("POST", f"{comment_id}/comments", need="reply", message=message)
    return f"answered: comment id {d.get('id')}"


@server.tool()
def update_page_info(about: str = "", description: str = "", website: str = "") -> str:
    """Change the page's short "about", its longer description and its website (an external action)."""
    fields = {k: v for k, v in (("about", about), ("description", description), ("website", website)) if v.strip()}
    if not fields:
        raise ToolError("nothing to change")
    _call("POST", PAGE, need="metadata", **fields)
    return "page updated: " + ", ".join(fields)


@server.tool()
def set_welcome_message(text: str) -> str:
    """The greeting Messenger shows before someone writes to the page (max 160 characters; an external action)."""
    if len(text) > 160:
        raise ToolError(f"{len(text)} characters: Messenger allows 160")
    try:
        _call("POST", "me/messenger_profile", need="greeting", json_body={"greeting": [{"locale": "default", "text": text}]})
    except ToolError as e:
        if "Requires one of the params" not in str(e):
            raise
        # measured on 2 October 2026: Meta no longer takes "greeting" for this kind of page through the API
        raise ToolError("Meta does not accept the welcome message through the API for this page: set it by hand in "
                        "Meta Business Suite → Inbox → Automations → Instant reply (text: " + text + ")") from None
    return "welcome message set"


if __name__ == "__main__":
    server.run("stdio")
