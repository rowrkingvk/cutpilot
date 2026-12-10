"""Profanity filter: find swear words and produce bleep/mute ranges plus a bleep audio track."""
from __future__ import annotations

import time

import numpy as np

from ..config import media_dir, load_settings
from ..jobs import Ctx
from ..text import norm
from .common import words as get_words

# Common English profanity stems. Matching is on the normalized word, prefix-based for stems.
STEMS = [
    "fuck", "shit", "bitch", "bastard", "asshole", "dick", "cunt", "motherfuck", "bullshit", "piss",
    "crap", "damn", "goddamn", "prick", "twat", "wanker", "slut", "whore", "douche", "fag", "retard",
    "nigg", "jackass", "dumbass", "badass", "arsehole", "bollock",
]
EXACT = {"ass", "arse", "hell", "tits", "cock", "cocks", "wtf", "stfu"}


def is_profane(word: str, extra: set[str] | None = None) -> bool:
    n = norm(word)
    if not n:
        return False
    extra = {norm(e) for e in (extra or set())}
    return n in EXACT or n in extra or any(n.startswith(s) for s in STEMS)


def mask(word: str) -> str:
    chars = list(word)
    letters = [i for i, c in enumerate(chars) if c.isalpha()]
    for i in letters[1:]:
        chars[i] = "*"
    return "".join(chars)


def bleep_wav(ranges: list[tuple[float, float]], duration: float, freq: float = 1000.0, sr: int = 48000, out_dir=None) -> str:
    import soundfile as sf
    n = max(1, int(duration * sr))
    out = np.zeros(n, dtype=np.float32)
    for a, b in ranges:
        i0, i1 = int(a * sr), min(n, int(b * sr))
        if i1 <= i0:
            continue
        t = np.arange(i1 - i0) / sr
        tone = 0.35 * np.sin(2 * np.pi * freq * t)
        fade = min(len(tone) // 4, int(0.005 * sr))
        if fade:
            ramp = np.linspace(0, 1, fade)
            tone[:fade] *= ramp
            tone[-fade:] *= ramp[::-1]
        out[i0:i1] = tone
    out_dir = out_dir or media_dir()
    path = out_dir / f"bleeps-{int(time.time())}.wav"
    sf.write(str(path), out, sr, subtype="PCM_16")
    return str(path)


def run(params: dict, ctx: Ctx) -> dict:
    ws = get_words(params, ctx.step(0, 0.9))
    extra = set(load_settings().get("profanity_extra") or []) | set(params.get("extraWords") or [])
    pad = float(params.get("padding", 0.03))
    hits = [{"start": round(max(0, w["start"] - pad), 3), "end": round(w["end"] + pad, 3), "text": w["text"],
             "track": w["track"]} for w in ws if is_profane(w["text"], extra)]
    ranges = [(h["start"], h["end"]) for h in hits]
    res = {"hits": hits, "ranges": [list(r) for r in ranges], "count": len(hits), "mode": params.get("mode", "bleep")}
    if hits and res["mode"] == "bleep":
        res["bleepWav"] = bleep_wav(ranges, float(params["seq"]["duration"]), float(params.get("freq", 1000)),
                                    out_dir=media_dir(params))
    return res
