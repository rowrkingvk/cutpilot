"""Vocal isolation: remove music / effects under speech before transcription.

Runs the Kim_Vocal_2 MDX-Net model (ONNX, downloaded to %LOCALAPPDATA%\\CutPilot\\models) with onnxruntime and a
numpy STFT, so no PyTorch is needed. Speech recognition on music-heavy edits (reels, vlogs) goes from guesswork to
usable once the music bed is gone.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from . import audio, cache
from .config import APP_DIR

MODEL = APP_DIR / "models" / "Kim_Vocal_2.onnx"
SR = 44100
N_FFT, HOP, DIM_F, DIM_T = 7680, 1024, 3072, 256
N_BINS = N_FFT // 2 + 1
CHUNK = HOP * (DIM_T - 1)
TRIM = N_FFT // 2
GEN = CHUNK - 2 * TRIM
_WIN = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)  # periodic hann
_session = None


def available() -> bool:
    return MODEL.exists()


def _sess():
    global _session
    if _session is None:
        import onnxruntime as ort
        provs = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in ort.get_available_providers()]
        _session = ort.InferenceSession(str(MODEL), providers=provs + ["CPUExecutionProvider"])
    return _session


def _stft(x: np.ndarray) -> np.ndarray:
    """x: (ch, n) -> (ch, N_BINS, frames) complex, torch.stft(center=True, reflect) equivalent."""
    pad = N_FFT // 2
    x = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
    frames = 1 + (x.shape[1] - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    seg = x[:, idx] * _WIN  # (ch, frames, N_FFT)
    return np.fft.rfft(seg, axis=-1).transpose(0, 2, 1)


def _istft(spec: np.ndarray, length: int) -> np.ndarray:
    """spec: (ch, N_BINS, frames) -> (ch, length); overlap-add with window-square normalisation."""
    frames = spec.shape[2]
    seg = np.fft.irfft(spec.transpose(0, 2, 1), n=N_FFT, axis=-1) * _WIN  # (ch, frames, N_FFT)
    n = N_FFT + HOP * (frames - 1)
    out = np.zeros((spec.shape[0], n), dtype=np.float32)
    norm = np.zeros(n, dtype=np.float32)
    for f in range(frames):
        out[:, f * HOP:f * HOP + N_FFT] += seg[:, f]
        norm[f * HOP:f * HOP + N_FFT] += _WIN ** 2
    out /= np.maximum(norm, 1e-8)
    pad = N_FFT // 2
    return out[:, pad:pad + length]


def separate(mix: np.ndarray, progress=None) -> np.ndarray:
    """mix: (2, n) float32 at 44.1 kHz -> vocals (2, n)."""
    n = mix.shape[1]
    pad = GEN - n % GEN
    mp = np.concatenate([np.zeros((2, TRIM), np.float32), mix, np.zeros((2, pad + TRIM), np.float32)], axis=1)
    out = []
    steps = list(range(0, n + pad, GEN))
    sess = _sess()
    for k, i in enumerate(steps):
        wave = mp[:, i:i + CHUNK]
        spec = _stft(wave)  # (2, N_BINS, DIM_T)
        x = np.stack([spec[0].real, spec[0].imag, spec[1].real, spec[1].imag])[:, :DIM_F][None].astype(np.float32)
        y = sess.run(None, {"input": x})[0][0]  # (4, DIM_F, DIM_T)
        full = np.zeros((2, N_BINS, DIM_T), dtype=np.complex64)
        full[0, :DIM_F] = y[0] + 1j * y[1]
        full[1, :DIM_F] = y[2] + 1j * y[3]
        out.append(_istft(full, CHUNK)[:, TRIM:CHUNK - TRIM])
        if progress:
            progress((k + 1) / len(steps))
    return np.concatenate(out, axis=1)[:, :n]


def _load_stereo(path: str) -> np.ndarray:
    cmd = [audio.FFMPEG, "-nostdin", "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True, creationflags=audio.NOWINDOW).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T.copy()


def vocals_pcm16k(path: str, progress=None) -> np.ndarray:
    """The file's voice only, mono 16 kHz float32 (what Whisper takes). Cached per file."""
    out = cache.cache_path(cache.key("vocals", path, {"model": MODEL.name, "v": 1}), "npy")
    if out.exists():
        try:
            return np.load(out)
        except Exception:
            pass
    mix = _load_stereo(path)
    voc = separate(mix, progress).mean(axis=0)
    # 44.1k -> 16k by linear interpolation is fine for ASR input
    n16 = int(len(voc) * 16000 / SR)
    pcm = np.interp(np.linspace(0, len(voc) - 1, n16), np.arange(len(voc)), voc).astype(np.float32)
    tmp = out.with_name(out.stem + ".tmp.npy")
    np.save(tmp, pcm)
    tmp.replace(out)
    return pcm
