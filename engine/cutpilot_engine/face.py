"""Face tracking (OpenCV Haar cascade, bundled with OpenCV): normalized face centers over time."""
from __future__ import annotations

import subprocess

import numpy as np

from . import cache
from .audio import FFMPEG, NOWINDOW, probe

SAMPLE_W = 480


def _video_size(path: str) -> tuple[int, int, float]:
    info = probe(path)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    if not v:
        raise ValueError(f"No video stream in {path}")
    w, h = int(v["width"]), int(v["height"])
    rot = int((v.get("tags") or {}).get("rotate", 0) or 0)
    for sd in v.get("side_data_list", []) or []:
        rot = int(sd.get("rotation", rot) or rot)
    if abs(rot) in (90, 270):
        w, h = h, w
    dur = float(info["format"].get("duration") or v.get("duration") or 0)
    return w, h, dur


def track(path: str, fps: float = 2.0) -> dict:
    """Return {"fps", "width", "height", "centers": [[t, x, y, size] or [t, None...]]} with x,y,size in 0..1."""
    def run():
        import cv2
        w, h, dur = _video_size(path)
        sh = int(round(SAMPLE_W * h / w / 2) * 2)
        args = [FFMPEG, "-nostdin", "-loglevel", "error", "-i", path, "-vf", f"fps={fps},scale={SAMPLE_W}:{sh},format=gray",
                "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, creationflags=NOWINDOW)
        det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        size = SAMPLE_W * sh
        centers, i = [], 0
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            img = np.frombuffer(buf, np.uint8).reshape(sh, SAMPLE_W)
            faces = det.detectMultiScale(img, scaleFactor=1.15, minNeighbors=5, minSize=(SAMPLE_W // 16, SAMPLE_W // 16))
            t = round(i / fps, 3)
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                centers.append([t, round((x + fw / 2) / SAMPLE_W, 4), round((y + fh / 2) / sh, 4), round(fh / sh, 4)])
            else:
                centers.append([t, None, None, None])
            i += 1
        proc.wait()
        return {"fps": fps, "width": w, "height": h, "duration": dur, "centers": centers}

    return cache.memo("faces", path, {"fps": fps, "v": 1}, run)


def smooth_path(centers: list, default=(0.5, 0.4), alpha: float = 0.15, deadzone: float = 0.04) -> list[tuple[float, float, float]]:
    """Fill gaps and smooth face centers; small movements inside the deadzone are ignored (steady camera)."""
    out = []
    cx, cy = default
    have = False
    for t, x, y, _ in centers:
        if x is not None:
            if not have:
                cx, cy, have = x, y, True
            elif abs(x - cx) > deadzone or abs(y - cy) > deadzone:
                cx += alpha * (x - cx) * 2
                cy += alpha * (y - cy) * 2
        out.append((t, cx, cy))
    return out


def median_center(path: str) -> tuple[float, float]:
    tr = track(path)
    xs = [c[1] for c in tr["centers"] if c[1] is not None]
    ys = [c[2] for c in tr["centers"] if c[2] is not None]
    if not xs:
        return 0.5, 0.4
    return float(np.median(xs)), float(np.median(ys))
