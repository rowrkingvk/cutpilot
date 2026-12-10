"""Optional Google Gemini backend (the user's own API key, opt-in in Settings).

- transcribe_words(): sequence audio -> SRT from Gemini (5-minute pieces so timing stays tight) -> timed words.
- generate_json(): the AI tools' structured answers (Chapters, Viral, B-roll plans) instead of local Ollama.
Nothing is sent unless the user picked Gemini in Settings and saved a key. Results are cached by audio content,
so the same audio is never sent (or paid for) twice.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

import httpx

from .config import CACHE_DIR, load_settings

API = "https://generativelanguage.googleapis.com/v1beta"
PIECE = 300.0  # seconds of audio per request

LANG_NAMES = {
    "en": "English", "te": "Telugu", "hi": "Hindi", "ta": "Tamil", "kn": "Kannada", "ml": "Malayalam", "mr": "Marathi",
    "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi", "ur": "Urdu", "es": "Spanish", "fr": "French", "de": "German",
    "pt": "Portuguese", "it": "Italian", "ar": "Arabic", "ru": "Russian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese",
}


class GeminiError(RuntimeError):
    pass


def configured() -> bool:
    return bool(load_settings().get("gemini_key"))


def _model() -> str:
    return load_settings().get("gemini_model") or "gemini-2.5-flash"


def _post(body: dict, timeout: float = 300) -> dict:
    key = load_settings().get("gemini_key")
    if not key:
        raise GeminiError("Add your Gemini API key in Settings first.")
    try:
        r = httpx.post(f"{API}/models/{_model()}:generateContent", json=body, timeout=timeout,
                       headers={"x-goog-api-key": key, "content-type": "application/json"})
    except httpx.HTTPError as e:
        raise GeminiError(f"Couldn't reach Gemini: {e}") from e
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:
            msg = r.text
        raise GeminiError(f"Gemini error {r.status_code}: {msg[:300]}")
    return r.json()


def _text(resp: dict) -> str:
    parts = ((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    out = "".join(p.get("text", "") for p in parts)
    if not out.strip():
        reason = (resp.get("candidates") or [{}])[0].get("finishReason") or resp.get("promptFeedback")
        raise GeminiError(f"Gemini returned no text ({reason}).")
    return out


def generate_json(system: str, user: str, schema: dict | None = None, temperature: float = 0.2) -> dict | list:
    cfg: dict = {"temperature": temperature, "responseMimeType": "application/json"}
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {**cfg, **({"responseJsonSchema": schema} if schema else {})}}
    try:
        resp = _post(body)
    except GeminiError as e:
        if not schema or "400" not in str(e):
            raise
        body["generationConfig"] = cfg  # older models: JSON mode without the schema
        resp = _post(body)
    t = _text(resp)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise GeminiError("Gemini did not return JSON.")


def srt_prompt(language: str | None) -> str:
    from . import translit
    base, latin = translit.split_lang(language)
    if base and latin:
        lang = (f"{LANG_NAMES.get(base, base)} words written in English letters the way people type them on "
                f"WhatsApp (e.g. Tenglish for Telugu), English words in normal English spelling")
    elif base:
        lang = f"{LANG_NAMES.get(base, base)}, in its own script, exactly as spoken"
    else:
        lang = "the language that is spoken, in its own script, exactly as spoken"
    return (f"Transcribe this audio as an SRT subtitle file: {lang}. Do not translate. Timestamps must match the "
            "audio exactly, starting from 00:00:00,000 at the start of this file. Short cues: at most about 3 seconds "
            "or 7 words each. Skip music-only and silent parts. Reply with only the SRT.")


def transcribe_srt(audio: Path, language: str | None) -> str:
    data = audio.read_bytes()
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": "audio/mpeg", "data": base64.b64encode(data).decode()}},
        {"text": srt_prompt(language)}]}],
        "generationConfig": {"temperature": 0}}
    return _text(_post(body, timeout=600))


def transcribe_words(mp3: Path, duration: float, language: str | None, progress=None) -> list[dict]:
    """Words (sequence time) for a mixed sequence-audio MP3, via Gemini in PIECE-second pieces. Cached."""
    from . import audio, text
    digest = hashlib.sha1(mp3.read_bytes()).hexdigest()[:16]
    cache = CACHE_DIR / "gemini" / f"{digest}-{_model()}-{language or 'auto'}.json"
    if cache.exists():
        return json.loads(cache.read_text("utf-8"))
    cache.parent.mkdir(parents=True, exist_ok=True)
    words: list[dict] = []
    n = max(1, int(-(-duration // PIECE)))
    for i in range(n):
        t0 = i * PIECE
        piece = cache.with_name(f"{digest}-{i}.mp3")
        audio.run([audio.FFMPEG, "-nostdin", "-y", "-ss", f"{t0:.3f}", "-t", f"{PIECE:.3f}", "-i", str(mp3),
                   "-c:a", "libmp3lame", "-b:a", "64k", str(piece)])
        try:
            srt = transcribe_srt(piece, language)
        finally:
            piece.unlink(missing_ok=True)
        cues = [c for c in text.parse_srt(srt) if c["start"] < PIECE + 1]
        words += text.srt_to_words(cues, offset=t0)
        if progress:
            progress((i + 1) / n)
    cache.write_text(json.dumps(words), "utf-8")
    return words
