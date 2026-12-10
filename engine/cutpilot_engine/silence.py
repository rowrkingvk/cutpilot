"""Silence detection on a dB envelope."""
from __future__ import annotations

import numpy as np

from .audio import HOP
from . import ranges as R


def auto_threshold(env: np.ndarray) -> float:
    """Estimate a threshold between the noise floor and speech level."""
    v = env[env > -119]
    if len(v) < 10:
        return -40.0
    floor = float(np.percentile(v, 10))
    speech = float(np.percentile(v, 80))
    if speech - floor < 6:
        return floor + 3
    return floor + 0.35 * (speech - floor)


def detect(
    env: np.ndarray,
    threshold_db: float | None = None,
    min_silence: float = 0.5,
    pad_before: float = 0.12,
    pad_after: float = 0.18,
    min_speech: float = 0.15,
    start: float = 0.0,
    end: float | None = None,
) -> dict:
    """Return silent ranges to cut (seconds, timeline time) plus stats.

    pad_before: speech kept before each phrase starts (cut ends this early).
    pad_after: speech tail kept after each phrase ends (cut starts this late).
    min_speech: loud blips shorter than this are treated as silence.
    """
    thr = auto_threshold(env) if threshold_db is None else float(threshold_db)
    loud = env > thr
    # runs of loud frames
    speech: list[R.Range] = []
    n = len(loud)
    i = 0
    while i < n:
        if loud[i]:
            j = i
            while j < n and loud[j]:
                j += 1
            speech.append((i * HOP, j * HOP))
            i = j
        else:
            i += 1
    # bridge tiny gaps inside words (< 80 ms), then drop blips
    speech = R.normalize(speech, gap=0.08)
    speech = [(a, b) for a, b in speech if b - a >= min_speech]
    total_end = n * HOP if end is None else end
    silent = R.invert(speech, start, total_end)
    cuts: list[R.Range] = []
    for a, b in silent:
        # leave padding next to speech; the very start/end of the timeline needs no padding
        a2 = a if a <= start + 1e-6 else a + pad_after
        b2 = b if b >= total_end - 1e-6 else b - pad_before
        if b2 - a2 >= min_silence - (pad_after + pad_before) and b - a >= min_silence:
            cuts.append((a2, b2))
    cuts = R.normalize(cuts)
    return {
        "threshold": round(thr, 1),
        "cuts": [[round(a, 3), round(b, 3)] for a, b in cuts],
        "removed": round(R.total(cuts), 3),
        "duration": round(total_end - start, 3),
    }
