"""Resize: plan a reframe to a new aspect ratio, following the speaker's face.

Returns per clip: scale (percent of native size) and position keyframes, normalized to the NEW frame
(0..1, Premiere's Motion > Position convention in UXP).
"""
from __future__ import annotations

from .. import face
from ..jobs import Ctx
from .common import seq_of

ASPECTS = {"9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5), "16:9": (16, 9), "4:3": (4, 3)}


def target_size(seq: dict, aspect: str) -> tuple[int, int]:
    aw, ah = ASPECTS.get(aspect, (9, 16))
    h = int(seq["height"])
    w = int(round(h * aw / ah / 2) * 2)
    if aw > ah:  # going wider: keep width
        w = int(seq["width"])
        h = int(round(w * ah / aw / 2) * 2)
    return w, h


def run(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    aspect = params.get("aspect", "9:16")
    W, H = target_size(seq, aspect)
    follow = params.get("follow", True)
    vids = [c for c in seq["clips"] if c["kind"] == "video" and c.get("mediaPath") and not c.get("disabled")]
    out = []
    for i, c in enumerate(vids):
        ctx.progress(i / max(1, len(vids)), f"Tracking faces {i + 1}/{len(vids)}…")
        try:
            tr = face.track(c["mediaPath"]) if follow else None
            sw, sh = (tr["width"], tr["height"]) if tr else face._video_size(c["mediaPath"])[:2]
        except Exception:
            continue
        s = max(W / sw, H / sh) * float(params.get("extraZoom", 1.0))
        scaled_w, scaled_h = sw * s, sh * s
        max_dx = max(0.0, (scaled_w - W) / 2 / W)
        max_dy = max(0.0, (scaled_h - H) / 2 / H)
        keys = []
        path = face.smooth_path(tr["centers"]) if tr else [(c["inPoint"], 0.5, 0.42)]
        speed = float(c.get("speed") or 1) or 1
        for t, fx, fy in path:
            if t < c["inPoint"] - 0.5 or t > c["outPoint"] + 0.5:
                continue
            seq_t = c["start"] + (t - c["inPoint"]) / speed
            px = 0.5 + max(-max_dx, min(max_dx, (0.5 - fx) * scaled_w / W))
            py = 0.5 + max(-max_dy, min(max_dy, (0.42 - fy) * scaled_h / H)) if params.get("followVertical") else 0.5
            if keys and abs(keys[-1]["x"] - px) < 0.004 and abs(keys[-1]["y"] - py) < 0.004:
                continue
            keys.append({"t": round(max(c["start"], min(c["end"], seq_t)), 3), "x": round(px, 4), "y": round(py, 4)})
        if not keys:
            keys = [{"t": c["start"], "x": 0.5, "y": 0.5}]
        out.append({"track": c["track"], "index": c["index"], "start": c["start"], "end": c["end"],
                    "scale": round(s * 100, 2), "keys": keys, "srcW": int(sw), "srcH": int(sh)})
    return {"width": W, "height": H, "aspect": aspect, "clips": out}
