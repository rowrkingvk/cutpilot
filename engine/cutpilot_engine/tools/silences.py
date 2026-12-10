"""Silences: find quiet parts of the timeline to remove."""
from __future__ import annotations

from .. import audio, silence
from .. import ranges as R
from ..jobs import Ctx
from .common import bounds, seq_of


def run(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    tracks = params.get("tracks")  # list of audio track indexes, or None for all
    clips = [c for c in seq["clips"] if c["kind"] == "audio" and c.get("mediaPath") and not c.get("disabled")
             and (tracks is None or c["track"] in tracks)]
    if not clips:
        clips = [c for c in seq["clips"] if c["kind"] == "video" and c.get("mediaPath")]
    if not clips:
        raise ValueError("No audio found on the selected tracks.")
    files = sorted({c["mediaPath"] for c in clips})
    for i, f in enumerate(files):
        ctx.progress(0.8 * i / len(files), f"Analyzing audio {i + 1}/{len(files)}…")
        audio.envelope(f)
    ctx.progress(0.85, "Finding silences…")
    env = audio.timeline_envelope(clips, float(seq["duration"]))
    lo, hi = bounds(params)
    thr = params.get("threshold")
    res = silence.detect(
        env,
        threshold_db=None if thr in (None, "auto") else float(thr),
        min_silence=float(params.get("minSilence", 0.5)),
        pad_before=float(params.get("padBefore", 0.12)),
        pad_after=float(params.get("padAfter", 0.18)),
        min_speech=float(params.get("minSpeech", 0.15)),
        start=lo, end=hi,
    )
    # keep everything outside the analysed bounds
    res["cuts"] = [list(r) for r in R.clamp(res["cuts"], lo, hi)]
    res["peaks"] = audio.waveform_peaks(env[int(lo / audio.HOP): int(hi / audio.HOP) + 1], 200)
    res["bounds"] = [lo, hi]
    res["count"] = len(res["cuts"])
    return res
