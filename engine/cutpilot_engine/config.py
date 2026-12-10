"""Paths and user settings for the CutPilot engine."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HOST = "127.0.0.1"
PORT = 47800

if sys.platform == "darwin":
    APP_DIR = Path.home() / "Library" / "Application Support" / "CutPilot"
else:
    APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CutPilot"
CACHE_DIR = APP_DIR / "cache"
WORK_DIR = APP_DIR / "work"
LOG_DIR = APP_DIR / "logs"
# generated captions, SFX, downloaded B-roll: files Premiere imports, so it can be moved (CUTPILOT_MEDIA)
MEDIA_DIR = Path(os.environ["CUTPILOT_MEDIA"]) if os.environ.get("CUTPILOT_MEDIA") else APP_DIR / "media"
SETTINGS_FILE = APP_DIR / "settings.json"


def media_dir(params: dict | None = None) -> Path:
    """Where files for Premiere to import go: a "CutPilot Media" folder beside the project (like other editing
    tools do), so Premiere can always open them and they travel with the project. Falls back to MEDIA_DIR."""
    proj = (params or {}).get("projectPath") or ""
    if proj and not os.environ.get("CUTPILOT_MEDIA"):
        d = Path(proj).parent / "CutPilot Media"
        try:
            d.mkdir(parents=True, exist_ok=True)
            return d
        except OSError:
            pass
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    return MEDIA_DIR


ASSETS_DIR = Path(__file__).resolve().parent.parent.parent / "assets"

for d in (CACHE_DIR, WORK_DIR, LOG_DIR, MEDIA_DIR):
    d.mkdir(parents=True, exist_ok=True)

DEFAULTS: dict = {
    "whisper_model": "large-v3-turbo",
    "whisper_device": "auto",  # auto | cuda | cpu
    "language": None,  # None = auto-detect; "te-Latn" style codes = that language written in English letters
    "custom_words": [],  # names / brands / dishes: misheard words that sound like these are corrected (all tools)
    "isolate_voice": True,  # remove music / effects before transcribing (needs the vocal model)
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "",  # empty = first installed model
    "ai_provider": "local",  # local (Ollama) | gemini: Chapters, Viral, B-roll plans
    "transcribe_provider": "local",  # local (Whisper) | gemini: speech to text for every tool
    "gemini_key": "",
    "gemini_model": "gemini-2.5-flash",
    "pexels_key": "",
    "pixabay_key": "",
    "wikimedia_contact": "",  # optional email / website: enables Wikimedia Commons videos in keyless B-roll
    "profanity_extra": [],
    "library_folders": [],
    "fav_presets": [],
}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            s.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
        except Exception:
            pass
    return s


def save_settings(patch: dict) -> dict:
    s = load_settings()
    s.update({k: v for k, v in patch.items() if k in DEFAULTS})
    SETTINGS_FILE.write_text(json.dumps(s, indent=2), "utf-8")
    return s


def public_settings() -> dict:
    """Settings safe to send to the panel (keys masked)."""
    s = load_settings()
    for k in ("pexels_key", "pixabay_key", "gemini_key"):
        s[k] = bool(s.get(k))
    return s
