"""Word-level transcription with faster-whisper, cached per media file."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Callable

from . import cache
from .audio import load_pcm
from .config import load_settings

_model = None
_model_name = None
_device = None
_lock = threading.Lock()


def _add_cuda_dll_dirs() -> None:
    if sys.platform != "win32":
        return
    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime"):
        d = base / sub / "bin"
        if d.is_dir():
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


_add_cuda_dll_dirs()


def cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def model_cached(name: str) -> bool:
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    return any(hub.glob(f"models--*faster-whisper-{name}*")) or any(hub.glob(f"models--*{name}*"))


# language-specific models, converted for faster-whisper into %LOCALAPPDATA%\CutPilot\models (used when present)
from .config import APP_DIR  # noqa: E402

# Telugu: IISc Vaani whisper-large-v3 fine-tune (in-the-wild speech); scored best on a real Telugu reel
LANG_MODELS = {"te": APP_DIR / "models" / "whisper-large-v3-vaani-telugu-ct2"}


def model_for(language: str | None) -> str:
    d = LANG_MODELS.get(language or "")
    if d is not None and (d / "model.bin").exists():
        return str(d)
    return load_settings()["whisper_model"]


def get_model(name: str | None = None):
    global _model, _model_name, _device
    s = load_settings()
    name = name or s["whisper_model"]
    want = s["whisper_device"]
    device = "cuda" if (want == "cuda" or (want == "auto" and cuda_available())) else "cpu"
    with _lock:
        if _model is None or _model_name != name or _device != device:
            from faster_whisper import WhisperModel
            compute = "float16" if device == "cuda" else "int8"
            _model = WhisperModel(name, device=device, compute_type=compute)
            _model_name, _device = name, device
        return _model


def status() -> dict:
    s = load_settings()
    return {"model": s["whisper_model"], "loaded": _model is not None, "device": _device,
            "downloaded": model_cached(s["whisper_model"]), "cuda": cuda_available()}


def transcribe_file(path: str, language: str | None = None,
                    progress: Callable[[float], None] | None = None, clean: bool | None = None) -> dict:
    """Return {"language", "duration", "words": [{text,start,end,prob}], "segments": [...]}, source-time.

    clean: transcribe the isolated voice (music / effects removed) when the vocal model is installed; defaults to
    the "isolate_voice" setting (on)."""
    from . import vocals
    s = load_settings()
    from .translit import split_lang
    lang = language or split_lang(s.get("language"))[0] or None
    name = model_for(lang)
    if clean is None:
        clean = bool(s.get("isolate_voice", True))
    clean = clean and vocals.available()
    params = {"model": Path(name).name, "lang": lang, "clean": clean, "v": 4}

    def run():
        model = get_model(name)
        # decode with our own ffmpeg path and pass samples: avoids faster-whisper's PyAV decoder
        pcm = vocals.vocals_pcm16k(path) if clean else load_pcm(path)
        if name != s["whisper_model"]:
            # language fine-tunes (e.g. Telugu) are trained without timestamp tokens: on long 30 s windows they stop
            # early and drop speech, so feed them short speech chunks (VAD-split, about 8 s) instead
            from faster_whisper import BatchedInferencePipeline
            segs, info = BatchedInferencePipeline(model).transcribe(
                pcm, language=lang, batch_size=8, chunk_length=8, beam_size=5, word_timestamps=True,
                without_timestamps=True,
            )
        else:
            segs, info = model.transcribe(
                pcm, language=lang, word_timestamps=True, vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300}, condition_on_previous_text=False,
            )
        words, segments = [], []
        for seg in segs:
            segments.append({"start": round(seg.start, 3), "end": round(seg.end, 3),
                             "text": seg.text.replace("\ufffd", "").strip()})
            for w in seg.words or []:
                t = w.word.replace("\ufffd", "").strip()  # a chunk can end mid-character
                if t:
                    words.append({"text": t, "start": round(w.start, 3), "end": round(w.end, 3),
                                  "prob": round(w.probability, 3)})
            if progress and info.duration:
                progress(min(0.99, seg.end / info.duration))
        return {"language": info.language, "duration": info.duration, "words": words, "segments": segments}

    return cache.memo("transcript", path, params, run)
