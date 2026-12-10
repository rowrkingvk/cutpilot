"""B-Roll: pick visual keywords from the transcript and fetch matching stock clips.

Sources: Pexels / Pixabay (free API key), or with no key, Wikimedia Commons videos and Openverse images (Creative
Commons; images become slow-zoom clips). Credits for every clip are written next to the project."""
from __future__ import annotations

import re
import time

import httpx

from .. import llm
from ..config import media_dir, load_settings
from ..jobs import Ctx
from .common import seq_of, sentences


def plan(sents: list[dict], every: float, length: float) -> list[dict]:
    listing = "\n".join(f"[{s['index']}] ({s['start']:.0f}s) {s['text']}" for s in sents)
    total = sents[-1]["end"] - sents[0]["start"]
    n = max(1, int(total / every))
    sys = ("You plan B-roll for a talking-head video. Choose about "
           f"{n} sentences where a stock video would illustrate what is said. For each give a short English stock "
           "footage search query (2-4 concrete visual words, no people's names). "
           'Reply JSON: {"shots": [{"index": 4, "query": "city traffic night"}]}')
    out = llm.chat_json(sys, listing, schema=llm.obj_list("shots", {"index": "integer", "query": "string"}))
    shots = []
    for s in (out.get("shots", []) if isinstance(out, dict) else []):
        try:
            sent = next(x for x in sents if x["index"] == int(s["index"]))
        except (StopIteration, KeyError, ValueError, TypeError):
            continue
        q = re.sub(r"[^\w\s-]", "", str(s.get("query", ""))).strip()
        if q:
            shots.append({"start": sent["start"], "end": min(sent["start"] + length, sent["end"] + 0.5),
                          "query": q, "text": sent["text"]})
    shots.sort(key=lambda s: s["start"])
    res = []
    for s in shots:
        if not res or s["start"] >= res[-1]["end"] + 1.0:
            res.append(s)
    return res


def search_pexels(q: str, key: str, orientation: str) -> list[dict]:
    r = httpx.get("https://api.pexels.com/videos/search", params={"query": q, "per_page": 5, "orientation": orientation},
                  headers={"Authorization": key}, timeout=20)
    r.raise_for_status()
    out = []
    for v in r.json().get("videos", []):
        files = sorted((f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("height")),
                       key=lambda f: abs((f.get("height") or 0) - 1080))
        if files:
            out.append({"url": files[0]["link"], "id": f"pexels-{v['id']}", "duration": v.get("duration", 0),
                        "credit": v.get("user", {}).get("name", "Pexels"), "page": v.get("url")})
    return out


def search_pixabay(q: str, key: str) -> list[dict]:
    r = httpx.get("https://pixabay.com/api/videos/", params={"key": key, "q": q, "per_page": 5}, timeout=20)
    r.raise_for_status()
    out = []
    for v in r.json().get("hits", []):
        vids = v.get("videos", {})
        f = vids.get("large") or vids.get("medium") or vids.get("small")
        if f and f.get("url"):
            out.append({"url": f["url"], "id": f"pixabay-{v['id']}", "duration": v.get("duration", 0),
                        "credit": v.get("user", "Pixabay"), "page": v.get("pageURL")})
    return out


def download(url: str, name: str, base=None, ext: str = "mp4") -> str:
    dest_dir = (base or media_dir()) / "broll"
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / f"{name}.{ext}"
    if dest.exists() and dest.stat().st_size > 0:
        return str(dest)
    tmp = dest.with_suffix(".part")
    with httpx.stream("GET", url, timeout=120, follow_redirects=True, headers=UA) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    tmp.replace(dest)
    return str(dest)


UA = {"User-Agent": "CutPilot/0.7 (local video editing tool)"}
FREE_LICENSES = "cc0,pdm,by,by-sa"  # usable in published / monetised videos with credit


def search_commons(q: str, contact: str) -> list[dict]:
    """Freely licensed videos on Wikimedia Commons. Its API policy requires automated clients to identify themselves
    with contact details, so this runs only when the editor has set one in Settings."""
    if not contact:
        return []
    ua = {"User-Agent": f"CutPilot/0.7 ({contact}) python-httpx"}
    r = httpx.get("https://commons.wikimedia.org/w/api.php", headers=ua, timeout=25, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 8,
        "gsrsearch": f"filetype:video {q}", "prop": "imageinfo", "iiprop": "url|size|mediatype|extmetadata"})
    r.raise_for_status()
    out = []
    for pg in (r.json().get("query", {}).get("pages", {}) or {}).values():
        ii = (pg.get("imageinfo") or [{}])[0]
        if not ii.get("url") or (ii.get("size") or 0) > 120_000_000:
            continue
        meta = ii.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip() or "Wikimedia Commons"
        out.append({"url": ii["url"], "id": f"commons-{pg.get('pageid')}", "duration": 0, "kind": "video",
                    "credit": f"{artist} ({lic})", "page": ii.get("descriptionurl") or ""})
    return out


def search_openverse(q: str, orientation: str) -> list[dict]:
    """Creative Commons photos via Openverse (no key)."""
    r = httpx.get("https://api.openverse.org/v1/images/", headers=UA, timeout=25, params={
        "q": q, "page_size": 8, "license": FREE_LICENSES, "aspect_ratio": "tall" if orientation == "portrait" else "wide"})
    r.raise_for_status()
    out = []
    for it in r.json().get("results", []):
        if not it.get("url"):
            continue
        code = str(it.get("license", "")).upper()
        lic = (code if code in ("CC0", "PDM") else f"CC {code}") + f" {it.get('license_version') or ''}"
        lic = lic.strip()
        out.append({"url": it["url"], "id": f"openverse-{it.get('id')}", "duration": 0, "kind": "image",
                    "credit": f"{it.get('creator') or 'Unknown'} ({lic})", "page": it.get("foreign_landing_url") or ""})
    return out


def _clip_from(src: str, kind: str, W: int, H: int, dur: float, out: str) -> str:
    """A ready-to-place MP4 at the sequence's size: a slow zoom over a photo, or the start of a video."""
    from .. import audio
    fill = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    if kind == "image":
        frames = int(dur * 30)
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
              f"zoompan=z='min(zoom+0.0009,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30")
        args = [audio.FFMPEG, "-nostdin", "-y", "-loop", "1", "-i", src, "-vf", vf, "-frames:v", str(frames)]
    else:
        args = [audio.FFMPEG, "-nostdin", "-y", "-ss", "1", "-t", f"{dur:.2f}", "-i", src, "-vf", f"{fill},fps=30", "-an"]
    audio.run(args + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", out])
    return out


def run(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    s = load_settings()
    provider = params.get("provider") or ("pexels" if s.get("pexels_key") else "pixabay" if s.get("pixabay_key") else "free")
    if provider in ("pexels", "pixabay") and not s.get(f"{provider}_key"):
        provider = "free"  # no key: Wikimedia Commons videos + Openverse photos
    key = s.get("pexels_key") if provider == "pexels" else s.get("pixabay_key")
    sents = sentences(params, ctx.step(0, 0.5))
    if not sents:
        raise ValueError("No speech found.")
    ctx.progress(0.5, "Planning B-roll with the local AI…")
    shots = plan(sents, float(params.get("every", 12)), float(params.get("length", 3.5)))
    orientation = "portrait" if seq["height"] > seq["width"] else "landscape"
    out = []
    for i, sh in enumerate(shots):
        ctx.progress(0.55 + 0.45 * i / max(1, len(shots)), f"Downloading “{sh['query']}”…")
        try:
            if provider == "pexels":
                hits = search_pexels(sh["query"], key, orientation)
            elif provider == "pixabay":
                hits = search_pixabay(sh["query"], key)
            else:  # free sources: a real video first, otherwise a photo with a slow zoom
                hits = search_commons(sh["query"], s.get("wikimedia_contact", "")) or search_openverse(sh["query"], orientation)
        except httpx.HTTPError:
            hits = []
        hits = [h for h in hits if (h.get("duration") or 99) >= sh["end"] - sh["start"]] or hits
        if not hits:
            continue
        h = hits[i % len(hits)] if params.get("vary") else hits[0]
        try:
            if h.get("kind"):  # free sources: fetch, then convert to an MP4 clip the size of the sequence
                ext = (re.search(r"\.(\w{3,4})(?:\?|$)", h["url"]) or [None, "bin"])[1]
                raw = download(h["url"], h["id"] + "-src", media_dir(params), ext=ext)
                dur = sh["end"] - sh["start"] + 1.0
                path = _clip_from(raw, h["kind"], int(seq["width"]) // 2 * 2, int(seq["height"]) // 2 * 2, dur,
                                  raw.rsplit(".", 1)[0].replace("-src", "") + ".mp4")
            else:
                path = download(h["url"], h["id"], media_dir(params))
        except Exception:
            continue
        out.append({**sh, "path": path, "credit": h["credit"], "page": h["page"]})
        time.sleep(0.2)
    if out:  # licence credits, to paste into the video description
        credits = media_dir(params) / "broll-credits.txt"
        with credits.open("a", encoding="utf-8") as f:
            for it in out:
                f.write(f"{it['query']}: {it['credit']} {it['page']}\n")
    return {"items": out, "count": len(out), "provider": provider}
