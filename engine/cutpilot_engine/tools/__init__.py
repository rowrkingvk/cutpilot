"""Tool registry: tool name -> fn(params, ctx) -> result dict."""
from __future__ import annotations

from ..jobs import Ctx
from . import angles, broll, captions, music, podcast, profanity, reframe, repeats, silences, story, styled
from .common import sentences


def transcript(params: dict, ctx: Ctx) -> dict:
    sents = sentences(params, ctx)
    return {"sentences": [{k: s[k] for k in ("index", "start", "end", "text")} for s in sents]}


def words(params: dict, ctx: Ctx) -> dict:
    """The transcript as editable words (sequence time), for the caption text editor."""
    from .common import words as get_words
    return {"words": [{k: w[k] for k in ("text", "start", "end", "track", "cueEnd") if k in w} for w in get_words(params, ctx)]}


def caption_project(params: dict, ctx: Ctx) -> dict:
    """What a rendered caption overlay was made from (saved next to it), so it can be edited and re-rendered."""
    import json
    from pathlib import Path
    p = Path(str(params.get("path", ""))).with_suffix(".captions.json")
    if not p.exists():
        raise ValueError("This clip wasn't made by CutPilot Animated Captions (no caption project next to it).")
    return json.loads(p.read_text("utf-8"))


def graphic(params: dict, ctx: Ctx) -> dict:
    """Render an animated graphic template at the sequence's size."""
    from .. import graphics
    from ..config import media_dir
    seq = params.get("seq") or {}
    W, H = int(seq.get("width") or 1920), int(seq.get("height") or 1080)
    out = graphics.render(str(params.get("template")), params.get("fields") or {}, W, H, float(seq.get("fps") or 30),
                          params.get("duration"), media_dir(params))
    return {"overlay": str(out)}


def export_audio(params: dict, ctx: Ctx) -> dict:
    """Mix the sequence's audio (0:00 to the end, as placed on the timeline) into one MP3, e.g. to transcribe
    with Gemini. Times in the result match the sequence, so an SRT made from it lines up."""
    import re
    from .. import audio
    from ..config import media_dir
    from .common import seq_of
    seq = seq_of(params)
    name = re.sub(r"[^\w\- ]+", "", str(seq.get("name") or "sequence")).strip() or "sequence"
    mp3 = media_dir(params) / f"{name} - audio.mp3"
    total = audio.mix_sequence(seq, mp3, progress=lambda f, m: (ctx.progress(f), ctx.message(m)))
    return {"path": str(mp3), "duration": round(total, 2)}


def ping(params: dict, ctx: Ctx) -> dict:
    return {"echo": params}


REGISTRY = {
    "silences": silences.run,
    "repeats": repeats.run,
    "captions": captions.run,
    "styled_captions": styled.run,
    "caption_chunks": styled.count_chunks,
    "profanity": profanity.run,
    "podcast": podcast.run,
    "angles": angles.run_angles,
    "zoom": angles.run_zoom,
    "chapters": story.run_chapters,
    "viral": story.run_viral,
    "broll": broll.run,
    "reframe": reframe.run,
    "transcript": transcript,
    "words": words,
    "export_audio": export_audio,
    "music_search": music.search,
    "music_get": music.get,
    "caption_project": caption_project,
    "graphic": graphic,
    "ping": ping,
}
