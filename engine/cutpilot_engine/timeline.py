"""Map per-file analysis onto sequence time using the clip list sent by the panel.

A clip (from the panel) looks like:
  {kind: "audio"|"video", track, name, start, end, inPoint, outPoint, speed, mediaPath, disabled}
All times are seconds. Sequence time = start + (source time - inPoint) / speed.
"""
from __future__ import annotations

from typing import Callable

from .transcribe import transcribe_file


def audio_clips(clips: list[dict], tracks: list[int] | None = None) -> list[dict]:
    a = [c for c in clips if c.get("kind") == "audio" and c.get("mediaPath") and not c.get("disabled")]
    if tracks is not None:
        a = [c for c in a if c["track"] in tracks]
    if not a:  # fall back to video clips that carry audio
        a = [c for c in clips if c.get("kind") == "video" and c.get("mediaPath") and not c.get("disabled")]
    # drop exact duplicates (e.g. L/R channels of one file on two tracks) unless tracks were chosen explicitly
    if tracks is None:
        seen, out = set(), []
        for c in a:
            k = (c["mediaPath"].lower(), round(c["start"], 2), round(c["inPoint"], 2))
            if k not in seen:
                seen.add(k)
                out.append(c)
        a = out
    return a


def to_seq(c: dict, t: float) -> float:
    return c["start"] + (t - c["inPoint"]) / (float(c.get("speed") or 1) or 1)


def timeline_words(clips: list[dict], progress: Callable[[float], None] | None = None,
                   tracks: list[int] | None = None, language: str | None = None,
                   clean: bool | None = None) -> list[dict]:
    """Words in sequence time, sorted, each tagged with its audio track."""
    ac = audio_clips(clips, tracks)
    files = sorted({c["mediaPath"] for c in ac})
    per_file: dict[str, dict] = {}
    for i, f in enumerate(files):
        def p(x, i=i):
            if progress:
                progress((i + x) / max(1, len(files)))
        per_file[f] = transcribe_file(f, language=language, progress=p, clean=clean)
    words: list[dict] = []
    for c in ac:
        tr = per_file[c["mediaPath"]]
        lo, hi = c["inPoint"], c.get("outPoint", c["inPoint"] + (c["end"] - c["start"]))
        for w in tr["words"]:
            mid = (w["start"] + w["end"]) / 2
            if lo <= mid <= hi:
                words.append({
                    "text": w["text"], "prob": w["prob"], "track": c["track"],
                    "start": round(max(c["start"], to_seq(c, w["start"])), 3),
                    "end": round(min(c["end"], to_seq(c, w["end"])), 3),
                })
    words.sort(key=lambda w: (w["start"], w["track"]))
    return words


def language_of(clips: list[dict]) -> str | None:
    ac = audio_clips(clips)
    if not ac:
        return None
    try:
        return transcribe_file(ac[0]["mediaPath"]).get("language")
    except Exception:
        return None
