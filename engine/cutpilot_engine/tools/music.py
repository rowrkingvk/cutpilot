"""Free music and sound effects to search from the Library: Creative Commons audio via Openverse (no key).
Only licences that allow use in published (also monetised) videos with credit: CC0, public domain, BY, BY-SA."""
from __future__ import annotations

import re

import httpx

from ..config import media_dir
from ..jobs import Ctx
from .broll import FREE_LICENSES, UA, download


def search(params: dict, ctx: Ctx) -> dict:
    q = str(params.get("q") or "").strip()
    if not q:
        raise ValueError("Type what you're looking for, e.g. \"lofi\", \"epic\", \"applause\".")
    cat = "sound_effect" if params.get("category") == "sound" else "music"
    def query(extra: dict) -> list[dict]:
        try:
            r = httpx.get("https://api.openverse.org/v1/audio/", headers=UA, timeout=25, params={
                "q": q, "license": FREE_LICENSES, "page_size": 20, **extra})
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ValueError(f"Couldn't reach Openverse: {e}") from e
        return r.json().get("results", [])
    items = query({"category": cat})
    if not items and cat == "sound_effect":  # many sounds aren't categorised: search everything, keep short ones
        items = [it for it in query({}) if (it.get("duration") or 0) <= 30000]
    out = []
    for it in items:
        if not it.get("url"):
            continue
        code = str(it.get("license", "")).upper()
        lic = ((code if code in ("CC0", "PDM") else f"CC {code}") + f" {it.get('license_version') or ''}").strip()
        out.append({"id": str(it.get("id")), "title": it.get("title") or "Untitled", "creator": it.get("creator") or "Unknown",
                    "license": lic, "duration": round((it.get("duration") or 0) / 1000, 1), "url": it["url"],
                    "page": it.get("foreign_landing_url") or "", "source": it.get("source") or ""})
    return {"results": out}


def get(params: dict, ctx: Ctx) -> dict:
    """Download one search result into CutPilot Media\\music and note its credit."""
    url, rid = str(params.get("url") or ""), str(params.get("id") or "")
    if not url or not rid:
        raise ValueError("Nothing selected.")
    title = re.sub(r"[^\w\- ]+", "", str(params.get("title") or "track")).strip()[:40] or "track"
    base = media_dir(params)
    ctx.message("Downloading…")
    raw = download(url, f"{title}-{rid[:8]}", base=base, ext="audio")
    # normalise to a WAV Premiere always imports (sources are mp3/ogg/flac/...)
    from .. import audio
    music_dir = base / "music"
    music_dir.mkdir(exist_ok=True)
    out = music_dir / f"{title}-{rid[:8]}.wav"
    if not out.exists():
        audio.run([audio.FFMPEG, "-nostdin", "-y", "-i", raw, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)])
    credit = f"{params.get('title')} by {params.get('creator')} ({params.get('license')}) {params.get('page') or ''}".strip()
    with (base / "music-credits.txt").open("a", encoding="utf-8") as f:
        f.write(credit + "\n")
    return {"path": str(out), "credit": credit}
