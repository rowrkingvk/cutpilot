"""Transcript + local LLM tools: Chapters and Viral clip finder."""
from __future__ import annotations

import json

from .. import llm
from ..jobs import Ctx
from ..text import timecode, transcript_text
from .common import sentences


def _chunks(sents: list[dict], max_chars: int = 12000) -> list[list[dict]]:
    out, cur, n = [], [], 0
    for s in sents:
        if cur and n + len(s["text"]) > max_chars:
            out.append(cur)
            cur, n = [], 0
        cur.append(s)
        n += len(s["text"]) + 12
    if cur:
        out.append(cur)
    return out


def run_chapters(params: dict, ctx: Ctx) -> dict:
    sents = sentences(params, ctx.step(0, 0.6))
    if not sents:
        raise ValueError("No speech found.")
    min_len = float(params.get("minChapter", 30))
    style = params.get("titleStyle", "short")  # short | descriptive
    sys = ("You split a video transcript into chapters for YouTube. Each chapter starts at a sentence index where "
           f"the topic changes. Chapters should be at least {int(min_len)} seconds long. "
           f"Titles: {'2-5 words' if style == 'short' else 'a descriptive phrase under 9 words'}, no numbering, "
           "same language as the transcript. The first chapter starts at index 0. "
           'Reply JSON: {"chapters": [{"index": 0, "title": "Intro"}]}')
    found: list[dict] = []
    chunks = _chunks(sents)
    for i, ch in enumerate(chunks):
        ctx.progress(0.6 + 0.35 * i / len(chunks), "Asking the local AI for chapters…")
        out = llm.chat_json(sys, transcript_text(ch), schema=llm.obj_list("chapters", {"index": "integer", "title": "string"}))
        for c in (out.get("chapters", []) if isinstance(out, dict) else []):
            try:
                idx = int(c["index"])
                s = next(s for s in sents if s["index"] == idx)
            except (StopIteration, KeyError, ValueError, TypeError):
                continue
            found.append({"time": s["start"], "title": str(c.get("title", "")).strip()[:80] or "Chapter"})
    found.sort(key=lambda c: c["time"])
    chapters: list[dict] = []
    for c in found:
        if not chapters or c["time"] - chapters[-1]["time"] >= min_len:
            chapters.append(c)
    if chapters:
        chapters[0]["time"] = 0.0
    youtube = "\n".join(f"{timecode(c['time'])} {c['title']}" for c in chapters)
    return {"chapters": chapters, "youtube": youtube, "count": len(chapters)}


def run_viral(params: dict, ctx: Ctx) -> dict:
    sents = sentences(params, ctx.step(0, 0.55))
    if not sents:
        raise ValueError("No speech found.")
    lo, hi = float(params.get("minLength", 20)), float(params.get("maxLength", 60))
    count = int(params.get("count", 5))
    sys = ("You are a short-form video producer. Find self-contained moments in this transcript that would work as "
           f"viral vertical clips ({int(lo)}-{int(hi)} seconds): a strong hook in the first sentence, a clear payoff, "
           "no missing context. Use the sentence indexes shown in brackets. Score 0-100 for viral potential. "
           "\"hook\" is an on-screen title for the first seconds: 3-7 punchy words that make people stop scrolling, "
           "in the language of the transcript. "
           'Reply JSON: {"clips": [{"start": 12, "end": 20, "title": "...", "hook": "...", "score": 85, '
           '"reason": "..."}]}')
    cands: list[dict] = []
    chunks = _chunks(sents, 10000)
    for i, ch in enumerate(chunks):
        ctx.progress(0.55 + 0.4 * i / len(chunks), "Finding the best moments…")
        out = llm.chat_json(sys, transcript_text(ch), temperature=0.4, schema=llm.obj_list("clips", {
            "start": "integer", "end": "integer", "title": "string", "hook": "string", "score": "integer", "reason": "string"}))
        try:  # what the model said, for when the picks look wrong
            from ..config import LOG_DIR
            (LOG_DIR / "last-viral-llm.json").write_text(json.dumps(out, indent=1), "utf-8")
        except Exception:
            pass
        clips = out.get("clips", []) if isinstance(out, dict) else []
        # small models often answer with timestamps instead of the sentence indexes asked for
        top = max((s["index"] for s in ch), default=0)
        nums = [float(c[k]) for c in clips for k in ("start", "end") if isinstance(c.get(k), (int, float))]
        secs = any(n > top or not float(n).is_integer() for n in nums)
        for c in clips:
            a, b = _sent_at(ch, c.get("start"), True, secs), _sent_at(ch, c.get("end"), False, secs)
            if a is None or b is None or b["index"] < a["index"]:
                continue
            start, end = a["start"], b["end"]
            # stretch or trim to fit the length window, on sentence boundaries
            j = b["index"]
            while end - start < lo and j + 1 < len(sents):
                j += 1
                end = sents[j]["end"]
            while end - start > hi and j > a["index"]:
                j -= 1
                end = sents[j]["end"]
            if end - start < lo * 0.6:
                continue
            cands.append({"start": round(start - 0.1, 3), "end": round(end + 0.25, 3),
                          "title": str(c.get("title", "Clip"))[:80], "hook": str(c.get("hook", ""))[:200],
                          "score": int(c.get("score", 50) or 50), "reason": str(c.get("reason", ""))[:300],
                          "text": " ".join(s["text"] for s in sents[a["index"]: j + 1])[:600]})
    if not cands:  # the model gave nothing usable: fall back to sentence windows that fit the length range
        cands = _fallback_windows(sents, lo, hi)
    cands.sort(key=lambda c: -c["score"])
    picked: list[dict] = []
    for c in cands:
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
        if len(picked) >= count:
            break
    return {"clips": picked, "count": len(picked)}


def _fallback_windows(sents: list[dict], lo: float, hi: float) -> list[dict]:
    """Sentence-aligned windows of lo..hi seconds, scored by how lively they read (questions, exclamations,
    pace). Used when the local model returns no usable clips, so the tool still offers something."""
    out = []
    total = sents[-1]["end"] - sents[0]["start"] if sents else 0
    lo = min(lo, max(5.0, total * 0.6))  # short videos: allow a clip that is most of the video
    for i, a in enumerate(sents):
        j = i
        while j + 1 < len(sents) and sents[j]["end"] - a["start"] < lo:
            j += 1
        start, end = a["start"], sents[j]["end"]
        if end - start < lo * 0.8 or end - start > hi:
            continue
        txt = " ".join(s["text"] for s in sents[i: j + 1])
        words = len(txt.split())
        score = 40 + min(30, int(words / max(1.0, end - start) * 8)) + 10 * min(2, txt.count("?") + txt.count("!"))
        out.append({"start": round(start - 0.1, 3), "end": round(end + 0.25, 3), "title": " ".join(a["text"].split()[:6]),
                    "hook": a["text"][:200], "score": min(score, 90), "reason": "Picked by pace (no AI result)",
                    "text": txt[:600]})
    return out


def _sent_at(sents: list[dict], v, is_start: bool, seconds: bool) -> dict | None:
    """The sentence a model answer points at: a sentence index, or (seconds=True) a time in seconds."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not seconds:
        return next((s for s in sents if s["index"] == int(x)), None)
    inside = [s for s in sents if s["start"] - 0.3 <= x <= s["end"] + 0.3]
    if inside:
        return inside[0] if is_start else inside[-1]
    return min(sents, key=lambda s: abs((s["start"] if is_start else s["end"]) - x)) if sents else None
