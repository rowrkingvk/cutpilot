"""Audio extraction (ffmpeg) and loudness envelopes."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import cache
from .config import WORK_DIR

SR = 16000
HOP = 0.01  # seconds per envelope frame (10 ms)

def _find_tool(name: str) -> str:
    """ffmpeg/ffprobe on PATH, else where winget puts them (PATH changes only reach new log-ins)."""
    hit = shutil.which(name)
    if hit:
        return hit
    import os
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    for cand in [local / "Microsoft" / "WinGet" / "Links" / f"{name}.exe",
                 *sorted((local / "Microsoft" / "WinGet" / "Packages").glob(f"Gyan.FFmpeg*/*/bin/{name}.exe"))]:
        if cand.exists():
            return str(cand)
    return name


FFMPEG = _find_tool("ffmpeg")
FFPROBE = _find_tool("ffprobe")
NOWINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(args: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, check=True, creationflags=NOWINDOW, **kw)


def probe(path: str) -> dict:
    import json
    out = run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", path]).stdout
    return json.loads(out)


def extract_wav(path: str) -> Path:
    """16 kHz mono PCM wav of the whole file, cached in the work dir."""
    k = cache.key("wav", path)
    out = WORK_DIR / f"{k}.wav"
    if not out.exists():
        tmp = out.with_suffix(".tmp.wav")
        run([FFMPEG, "-nostdin", "-y", "-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(tmp)])
        tmp.replace(out)
    return out


def load_pcm(path: str) -> np.ndarray:
    import soundfile as sf
    data, sr = sf.read(str(extract_wav(path)), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    assert sr == SR
    return data


def rms_db(samples: np.ndarray, hop: float = HOP, sr: int = SR) -> np.ndarray:
    """Loudness per frame in dBFS (window = 2 hops, centered)."""
    n = int(round(hop * sr))
    frames = len(samples) // n
    if frames == 0:
        return np.full(1, -120.0, dtype=np.float32)
    x = samples[: frames * n].reshape(frames, n).astype(np.float64)
    p = (x * x).mean(axis=1)
    # smooth with neighbour to get a 20 ms window
    p = np.convolve(p, [0.25, 0.5, 0.25], mode="same")
    return (10 * np.log10(p + 1e-12)).astype(np.float32)


def envelope(path: str) -> np.ndarray:
    """Cached 10 ms dBFS envelope of a media file."""
    k = cache.key("env", path, {"hop": HOP})
    p = cache.cache_path(k, "npy")
    if p.exists():
        return np.load(p)
    env = rms_db(load_pcm(path))
    np.save(p, env)
    return env


def timeline_envelope(clips: list[dict], duration: float) -> np.ndarray:
    """Combine audio clips (sequence placement) into one sequence-time envelope (max across tracks).

    Each clip: {mediaPath, start, end, inPoint, speed}. Frames with no audio are -120 dB.
    """
    frames = int(np.ceil(duration / HOP)) + 1
    out = np.full(frames, -120.0, dtype=np.float32)
    for c in clips:
        if not c.get("mediaPath"):
            continue
        env = envelope(c["mediaPath"])
        speed = float(c.get("speed") or 1.0) or 1.0
        f0 = int(round(c["start"] / HOP))
        f1 = min(frames, int(round(c["end"] / HOP)))
        if f1 <= f0:
            continue
        idx = np.arange(f0, f1)
        src = c["inPoint"] + (idx * HOP - c["start"]) * speed
        si = np.clip(np.round(src / HOP).astype(int), 0, len(env) - 1)
        out[f0:f1] = np.maximum(out[f0:f1], env[si])
    return out


def waveform_peaks(env: np.ndarray, buckets: int = 600) -> list[float]:
    """Down-sampled 0..1 loudness for drawing in the panel."""
    if len(env) == 0:
        return []
    edges = np.linspace(0, len(env), buckets + 1).astype(int)
    vals = [float(env[a:b].max()) if b > a else -120.0 for a, b in zip(edges[:-1], edges[1:])]
    return [round(min(1.0, max(0.0, (v + 60) / 60)), 3) for v in vals]


def mix_sequence(seq: dict, out: Path, progress=None) -> float:
    """Mix the sequence's audio clips at their timeline positions (0:00 to the end) into a mono MP3.
    Returns the length in seconds."""
    import soundfile as sf
    from .timeline import audio_clips
    clips = [c for c in audio_clips(seq["clips"]) if c["end"] > c["start"]]
    if not clips:
        raise ValueError("No audio on the timeline.")
    total = max(float(seq.get("duration") or 0), max(c["end"] for c in clips))
    mix = np.zeros(int(np.ceil(total * SR)) + 1, dtype=np.float32)
    for i, c in enumerate(clips):
        if progress:
            progress(i / len(clips) * 0.9, f"Mixing audio {i + 1}/{len(clips)}…")
        pcm = load_pcm(c["mediaPath"])
        speed = float(c.get("speed") or 1) or 1
        a, b = int(round(c["start"] * SR)), min(len(mix), int(round(c["end"] * SR)))
        if b <= a:
            continue
        src = (float(c["inPoint"]) * SR + (np.arange(b - a) * speed)).astype(np.int64)
        ok = (src >= 0) & (src < len(pcm))
        mix[a:b][ok] += pcm[src[ok]]
    peak = float(np.abs(mix).max() or 1)
    if peak > 0.98:
        mix *= 0.98 / peak
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out.with_suffix(".tmp.wav")
    sf.write(str(wav), mix, SR)
    if progress:
        progress(0.95, "Encoding MP3…")
    run([FFMPEG, "-nostdin", "-y", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "64k", str(out)])
    wav.unlink(missing_ok=True)
    return total
