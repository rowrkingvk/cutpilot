"""Podcast: switch camera tracks to whoever is speaking.

params.speakers: [{audioTrack, videoTrack}], params.wideTrack: video track index shown when nobody or
several people talk (optional). Output shots are per video track keep ranges (no ripple).
"""
from __future__ import annotations

import numpy as np

from .. import audio
from .. import ranges as R
from ..jobs import Ctx
from .common import bounds, seq_of

FRAME = 0.1  # decision granularity (s)


def run(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    speakers = params.get("speakers") or []
    if len(speakers) < 2:
        raise ValueError("Map at least two speakers (audio track → camera track).")
    wide = params.get("wideTrack")
    min_shot = float(params.get("minShot", 2.0))
    max_shot = float(params.get("maxShot", 0))  # 0 = unlimited; >0 cuts to wide if one shot runs too long
    lo, hi = bounds(params)
    dur = float(seq["duration"])
    hop_ratio = int(round(FRAME / audio.HOP))
    levels = []
    for i, sp in enumerate(speakers):
        ctx.progress(0.7 * i / len(speakers), f"Analyzing speaker {i + 1}…")
        clips = [c for c in seq["clips"] if c["kind"] == "audio" and c["track"] == int(sp["audioTrack"]) and c.get("mediaPath")]
        env = audio.timeline_envelope(clips, dur)
        n = len(env) // hop_ratio
        e = env[: n * hop_ratio].reshape(n, hop_ratio).max(axis=1)
        # Talking = within `speech_range` dB of this mic's own loud speech and clearly above its noise floor.
        # Silence counts towards the floor (gated mics record digital zero between phrases), clipped at -80 dB,
        # so the floor stays below speech even when one person talks most of the time.
        clipped = np.maximum(e, -80.0)
        floor = float(np.percentile(clipped, 10))
        v = e[e > -79]
        speech = float(np.percentile(v, 90)) if len(v) else floor + 30
        thr = max(floor + float(params.get("activeDb", 12)), speech - float(params.get("speechRange", 18)))
        levels.append(e - thr)  # > 0: talking; larger = louder relative to this mic's own speech
    ctx.progress(0.75, "Choosing shots…")
    L = np.vstack(levels)
    n = L.shape[1]
    talking = L > 0
    # who leads: loudest (relative) mic that is talking; -1 = none, -2 = several (overlap)
    choice = np.full(n, -1)
    for f in range(n):
        idx = np.where(talking[:, f])[0]
        if len(idx) == 1:
            choice[f] = idx[0]
        elif len(idx) > 1:
            top = np.sort(L[idx, f])[::-1]
            choice[f] = idx[np.argmax(L[idx, f])] if top[0] - top[1] > 6 else -2
    # smooth: a shot must last min_shot; short blips keep the previous shot
    min_frames = max(1, int(min_shot / FRAME))
    shots, cur, start = [], None, 0
    for f in range(n + 1):
        c = choice[f] if f < n else None
        if f < n and (c == -1 or (c == cur)):
            continue
        if f < n:
            # look ahead: is c sustained for min_frames?
            seg = choice[f:f + min_frames]
            if (seg == c).mean() < 0.6:
                continue
        if cur is not None:
            shots.append([start * FRAME, f * FRAME, cur])
        cur, start = c, f
    if not shots:
        raise ValueError("Couldn't tell speakers apart: check the audio track mapping.")
    # map choices to video tracks
    out = []
    for a, b, c in shots:
        if c == -2:
            track = wide if wide is not None else out[-1]["videoTrack"] if out else int(speakers[0]["videoTrack"])
        else:
            track = int(speakers[int(c)]["videoTrack"])
        a, b = max(a, lo), min(b, hi)
        if b - a <= 0:
            continue
        if out and out[-1]["videoTrack"] == track and abs(out[-1]["end"] - a) < 1e-6:
            out[-1]["end"] = b
        else:
            out.append({"start": round(a, 3), "end": round(b, 3), "videoTrack": track})
    if out:
        out[0]["start"], out[-1]["end"] = lo, hi
    if max_shot > 0 and wide is not None:
        extra = []
        for s in out:
            if s["videoTrack"] != wide and s["end"] - s["start"] > max_shot * 1.5:
                mid = s["start"] + max_shot
                extra.append({"start": mid, "end": min(s["end"], mid + min_shot), "videoTrack": wide})
        out = _overlay(out, extra)
    cam_tracks = sorted({int(s["videoTrack"]) for s in speakers} | ({int(wide)} if wide is not None else set()))
    keep = {t: [[s["start"], s["end"]] for s in out if s["videoTrack"] == t] for t in cam_tracks}
    keep = {t: [list(r) for r in R.normalize(v)] for t, v in keep.items()}
    return {"shots": out, "keep": keep, "cameraTracks": cam_tracks, "count": len(out), "bounds": [lo, hi]}


def _overlay(shots: list[dict], extra: list[dict]) -> list[dict]:
    res = []
    for s in shots:
        pieces = [(s["start"], s["end"])]
        for e in extra:
            pieces = R.subtract(pieces, [(e["start"], e["end"])])
        res += [{"start": a, "end": b, "videoTrack": s["videoTrack"]} for a, b in pieces]
    return sorted(res + extra, key=lambda s: s["start"])
