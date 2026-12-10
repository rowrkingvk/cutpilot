"""Transcript text helpers: sentences, normalization, timecodes."""
from __future__ import annotations

import re

END_PUNCT = re.compile(r"[.!?…。？！]$")
STRIP = re.compile(r"[^\w']+", re.UNICODE)


def norm(word: str) -> str:
    return STRIP.sub("", word.lower())


def sentences(words: list[dict], max_pause: float = 0.7, max_len: float = 14.0) -> list[dict]:
    """Group words into sentences on end punctuation, long pauses or a length cap."""
    out: list[dict] = []
    cur: list[dict] = []

    def flush():
        if cur:
            out.append({
                "start": cur[0]["start"], "end": cur[-1]["end"],
                "text": " ".join(w["text"] for w in cur).strip(),
                "words": list(cur),
            })
            cur.clear()

    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > max_pause or w["end"] - cur[0]["start"] > max_len):
            flush()
        cur.append(w)
        if END_PUNCT.search(w["text"]):
            flush()
    flush()
    for i, s in enumerate(out):
        s["index"] = i
    return out


def timecode(t: float, frames: bool = False, fps: float = 30.0) -> str:
    t = max(0.0, t)
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    if frames:
        f = int(round((t - int(t)) * fps))
        return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def srt_time(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def transcript_text(sents: list[dict], with_times: bool = True) -> str:
    lines = []
    for s in sents:
        lines.append(f"[{s['index']}] ({timecode(s['start'])}) {s['text']}" if with_times else s["text"])
    return "\n".join(lines)


_SRT_TIME = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
_SRT_ARROW = re.compile(r"(\d+:\d{1,2}:\d{1,2}[,.]\d{1,3})\s*-->\s*(\d+:\d{1,2}:\d{1,2}[,.]\d{1,3})")
_TAGS = re.compile(r"<[^>]+>|\{\\[^}]*\}")
_PUNCT_ONLY = re.compile(r"^[^\w]+$", re.UNICODE)


def _srt_sec(s: str) -> float:
    h, m, sec, ms = _SRT_TIME.match(s).groups()
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms.ljust(3, "0")) / 1000


def parse_srt(src: str) -> list[dict]:
    """SRT (or WebVTT-ish) text -> cues [{start, end, text}]. Tolerates a BOM, '.' milliseconds,
    missing index lines, markup like <i>, and a stray code fence around the whole thing (pasted from a chatbot)."""
    src = src.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[dict] = []
    cur: dict | None = None
    for line in src.split("\n"):
        m = _SRT_ARROW.search(line)
        if m:
            if cur and cur["lines"]:
                cues.append(cur)
            cur = {"start": _srt_sec(m.group(1)), "end": _srt_sec(m.group(2)), "lines": []}
            continue
        t = line.strip()
        if cur is None or not t or t.startswith("```") or t.upper() == "WEBVTT":
            continue
        if t.isdigit() and not cur["lines"]:
            continue  # an index line that came before the next timing line
        cur["lines"].append(t)
    if cur and cur["lines"]:
        cues.append(cur)
    out = []
    for c in cues:
        lines = c["lines"]
        while lines and lines[-1].isdigit():  # the next cue's index number
            lines = lines[:-1]
        txt = _TAGS.sub("", " ".join(lines)).strip()
        if txt and c["end"] > c["start"]:
            out.append({"start": c["start"], "end": c["end"], "text": re.sub(r"\s+", " ", txt)})
    out.sort(key=lambda c: c["start"])
    return out


def srt_to_words(cues: list[dict], offset: float = 0.0) -> list[dict]:
    """Split each cue into words timed across the cue in proportion to their length, so word-by-word
    caption styles work from an SRT (e.g. one written by Gemini). `offset` shifts everything (seconds)."""
    out: list[dict] = []
    for c in cues:
        toks: list[str] = []
        for tok in c["text"].split():
            if _PUNCT_ONLY.match(tok) and toks:
                toks[-1] += tok  # "word ," -> "word,"
            else:
                toks.append(tok)
        if not toks:
            continue
        a, b = c["start"] + offset, c["end"] + offset
        weights = [max(len(norm(t)), 2) + 1 for t in toks]
        total = sum(weights)
        t = a
        for tok, w in zip(toks, weights):
            d = (b - a) * w / total
            out.append({"text": tok, "start": round(t, 3), "end": round(t + d, 3), "track": 0, "prob": 1.0})
            t += d
        out[-1]["cueEnd"] = True  # keep the SRT's own line breaks
    return [w for w in out if w["end"] > 0]
