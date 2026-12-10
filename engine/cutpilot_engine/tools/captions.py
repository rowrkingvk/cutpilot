"""Captions: build readable caption cues from word timings and write an SRT file."""
from __future__ import annotations

import re
import time

from ..config import media_dir
from ..jobs import Ctx
from ..text import END_PUNCT, srt_time
from .common import words as get_words
from .profanity import is_profane, mask

PUNCT = re.compile(r"[^\w\s'’-]", re.UNICODE)


def style_word(t: str, case: str, strip_punct: bool, censor: bool, extra: set[str]) -> str:
    if censor and is_profane(t, extra):
        t = mask(t)
    if strip_punct:
        t = PUNCT.sub("", t)
    if case == "upper":
        t = t.upper()
    elif case == "lower":
        t = t.lower()
    return t


def build_cues(words: list[dict], max_chars: int = 32, max_lines: int = 2, max_dur: float = 4.0,
               max_gap: float = 0.6, case: str = "none", strip_punct: bool = False, censor: bool = False,
               extra: set[str] | None = None) -> list[dict]:
    extra = extra or set()
    cues: list[dict] = []
    cur: list[dict] = []
    lines: list[str] = [""]

    def flush():
        if cur:
            cues.append({"start": cur[0]["start"], "end": cur[-1]["end"],
                         "lines": [l for l in lines if l], "words": list(cur)})
        cur.clear()
        lines[:] = [""]

    for w in words:
        t = style_word(w["text"], case, strip_punct, censor, extra)
        if not t:
            continue
        if cur and (w["start"] - cur[-1]["end"] > max_gap or w["end"] - cur[0]["start"] > max_dur):
            flush()
        candidate = (lines[-1] + " " + t).strip()
        if len(candidate) > max_chars and lines[-1]:
            if len(lines) < max_lines:
                lines.append(t)
            else:
                flush()
                lines[-1] = t
        else:
            lines[-1] = candidate
        cur.append({**w, "display": t})
        if w.get("cueEnd") or (END_PUNCT.search(w["text"]) and len(" ".join(lines)) > max_chars * 0.5):
            flush()
    flush()
    # close tiny gaps so captions don't flicker, never overlap
    for a, b in zip(cues, cues[1:]):
        if 0 < b["start"] - a["end"] < 0.25:
            a["end"] = b["start"]
        a["end"] = min(a["end"], b["start"])
    return cues


def write_srt(cues: list[dict], name: str, out_dir=None) -> str:
    safe = re.sub(r"[^\w-]+", "_", name)[:40] or "captions"
    path = (out_dir or media_dir()) / f"{safe}-{int(time.time())}.srt"
    with path.open("w", encoding="utf-8") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n" + "\n".join(c["lines"]) + "\n\n")
    return str(path)


def cue_params(params: dict) -> dict:
    from ..config import load_settings
    return dict(
        max_chars=int(params.get("maxChars", 32)), max_lines=int(params.get("maxLines", 2)),
        max_dur=float(params.get("maxDuration", 4.0)), case=params.get("case", "none"),
        strip_punct=bool(params.get("stripPunct", False)), censor=bool(params.get("censor", False)),
        extra=set(load_settings().get("profanity_extra") or []),
    )


def run(params: dict, ctx: Ctx) -> dict:
    ws = get_words(params, ctx.step(0, 0.9))
    if not ws:
        raise ValueError("No speech found to caption.")
    cp = cue_params(params)
    if params.get("srtText"):  # the SRT's own lines decide the breaks; only the line length re-flows them
        cp["max_dur"] = max(cp["max_dur"], 12.0)
    cues = build_cues(ws, **cp)
    srt = write_srt(cues, params.get("seq", {}).get("name", "captions"), media_dir(params))
    return {"srt": srt, "count": len(cues),
            "cues": [{"start": c["start"], "end": c["end"], "text": "\n".join(c["lines"])} for c in cues]}
