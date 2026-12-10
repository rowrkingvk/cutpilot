"""Angles (one camera): fake a second camera by alternating framing on sentence boundaries.
Zoom: punch-in on emphasized moments.

Both return "moves": [{start, end, scale, x, y, ease}] in sequence time; the panel turns them into
Motion keyframes on the main video clips. scale is a factor (1.0 = clip's current scale), x,y are the
normalized point to zoom toward (face center).
"""
from __future__ import annotations

import numpy as np

from .. import audio, face, llm
from ..jobs import Ctx
from ..text import norm
from .common import seq_of, sentences


def main_video(seq: dict, track: int | None) -> list[dict]:
    vids = [c for c in seq["clips"] if c["kind"] == "video" and c.get("mediaPath") and not c.get("disabled")]
    if track is not None:
        vids = [c for c in vids if c["track"] == track]
    if not vids:
        raise ValueError("No video clips found on the chosen track.")
    return vids


def face_at(seq: dict, t: float, vids: list[dict], use_face: bool) -> tuple[float, float]:
    if not use_face:
        return 0.5, 0.42
    for c in vids:
        if c["start"] <= t < c["end"]:
            try:
                return face.median_center(c["mediaPath"])
            except Exception:
                break
    return 0.5, 0.42


def run_angles(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    vids = main_video(seq, params.get("videoTrack"))
    sents = sentences(params, ctx.step(0, 0.8))
    if params.get("faceTrack", True):
        for i, c in enumerate({c["mediaPath"] for c in vids}):
            ctx.progress(0.8 + 0.15 * i / max(1, len(vids)), "Finding faces…")
            face.track(c)
    zoom = float(params.get("zoom", 1.25))
    min_len = float(params.get("minLength", 3.0))
    moves, state, last_change = [], 0, -1e9
    for s in sents:
        if s["start"] - last_change >= min_len:
            state = 1 - state
            last_change = s["start"]
            x, y = face_at(seq, s["start"], vids, params.get("faceTrack", True))
            moves.append({"start": round(s["start"], 3), "scale": zoom if state else 1.0, "x": x, "y": y, "ease": "cut"})
    for a, b in zip(moves, moves[1:]):
        a["end"] = b["start"]
    if moves:
        moves[-1]["end"] = sents[-1]["end"]
    moves = [m for m in moves if m["scale"] != 1.0]
    return {"moves": moves, "count": len(moves), "videoTrack": vids[0]["track"]}


def emphasis_peaks(seq: dict, sents: list[dict], every: float) -> list[float]:
    """Loudest moments, roughly one per `every` seconds."""
    clips = [c for c in seq["clips"] if c["kind"] == "audio" and c.get("mediaPath")]
    env = audio.timeline_envelope(clips, float(seq["duration"]))
    picks, last = [], -1e9
    for s in sents:
        if s["start"] - last < every:
            continue
        a, b = int(s["start"] / audio.HOP), int(s["end"] / audio.HOP)
        if b <= a:
            continue
        i = a + int(np.argmax(env[a:b]))
        picks.append(i * audio.HOP)
        last = s["start"]
    return picks


def llm_peaks(sents: list[dict], every: float) -> list[float]:
    total = sents[-1]["end"] - sents[0]["start"] if sents else 0
    n = max(1, int(total / every))
    listing = "\n".join(f"[{s['index']}] {s['text']}" for s in sents)
    sys = ("You are a video editor. Pick the sentences with the strongest emphasis, punchlines or key claims "
           f"for a zoom-in. Pick about {n}. For each, give the single most important word in it. "
           'Reply JSON: {"picks": [{"index": 3, "word": "never"}]}')
    out = llm.chat_json(sys, listing)
    times = []
    for p in (out.get("picks", []) if isinstance(out, dict) else []):
        try:
            s = sents[int(p["index"])]
        except (KeyError, IndexError, ValueError, TypeError):
            continue
        key = norm(str(p.get("word", "")))
        w = next((w for w in s["words"] if norm(w["text"]) == key), s["words"][0])
        times.append(w["start"])
    return sorted(times)


def run_zoom(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    vids = main_video(seq, params.get("videoTrack"))
    sents = sentences(params, ctx.step(0, 0.75))
    every = float(params.get("every", 8.0))
    ctx.progress(0.8, "Picking zoom moments…")
    if params.get("source", "audio") == "ai":
        try:
            times = llm_peaks(sents, every)
        except llm.LLMError:
            times = emphasis_peaks(seq, sents, every)
    else:
        times = emphasis_peaks(seq, sents, every)
    zoom = float(params.get("zoom", 1.2))
    hold = float(params.get("hold", 1.6))
    style = params.get("style", "smooth")  # smooth | punch
    moves = []
    for t in times:
        x, y = face_at(seq, t, vids, params.get("faceTrack", True))
        moves.append({"start": round(max(0, t - (0.25 if style == "smooth" else 0)), 3), "end": round(t + hold, 3),
                      "scale": zoom, "x": x, "y": y, "ease": "smooth" if style == "smooth" else "cut"})
    # no overlaps
    moves = [m for i, m in enumerate(moves) if i == 0 or m["start"] >= moves[i - 1]["end"] + 0.3]
    return {"moves": moves, "count": len(moves), "videoTrack": vids[0]["track"]}
