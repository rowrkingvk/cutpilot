"""Keyword -> emoji for animated captions, and colour emoji rendering (Windows' Segoe UI Emoji via Pillow).

libass can't draw colour emoji, so emojis are rendered to PNGs here and composited over the caption overlay by
ffmpeg (see captions_fx.render's `stickers`). Words cover English plus common Tenglish / Hinglish spellings.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .config import CACHE_DIR

import sys as _sys

# Windows: Segoe UI Emoji (colour vector, any size). macOS: Apple Color Emoji (bitmap strikes; 160 px renders in colour)
EMOJI_FONT = Path("/System/Library/Fonts/Apple Color Emoji.ttc") if _sys.platform == "darwin" else Path(r"C:\Windows\Fonts\seguiemj.ttf")
EMOJI_SIZE = 160 if _sys.platform == "darwin" else 109

_MAP: dict[str, str] = {}
for emo, words in {
    "🔥": "fire hot lit amazing awesome insane crazy best viral trending",
    "😂": "funny lol haha laugh joke comedy hilarious navvu",
    "😍": "love loved lovely beautiful gorgeous cute prema",
    "❤️": "heart romance",
    "💰": "money cash rich profit earn earning salary paisa dabbulu rupees dollars price cost",
    "🤑": "millionaire billionaire",
    "🚀": "growth grow launch rocket fast faster boost scale",
    "✅": "done yes correct right success solved check",
    "❌": "no wrong mistake fail failed never",
    "⚠️": "warning careful danger risk",
    "💡": "idea tip tips hack trick secret smart",
    "⏰": "time minutes hours today tomorrow deadline early late",
    "📱": "phone mobile app instagram whatsapp",
    "📞": "call number contact",
    "🎬": "video videos movie movies film cinema editing edit",
    "📷": "camera photo photos picture",
    "🎵": "music song songs singing",
    "🏆": "win winner won champion trophy first",
    "⭐": "star stars rating review",
    "😮": "wow omg shocking shocked surprise",
    "😢": "sad cry crying sorry",
    "😡": "angry anger mad",
    "😎": "cool style swag",
    "🤔": "think thinking why how question doubt",
    "👀": "look see watch notice",
    "💪": "strong strength power gym workout fitness",
    "🍗": "chicken kodi wings",
    "🍛": "biryani curry rice annam meals",
    "🌶️": "spicy chilli chili mirchi karam kaaram hot",
    "🧀": "cheese cheesy",
    "🍕": "pizza",
    "🍔": "burger",
    "☕": "coffee tea chai",
    "🍰": "cake dessert sweet sweets",
    "🛵": "delivery deliver",
    "🏠": "home house intlo",
    "🍽️": "restaurant food dish dishes dinner lunch breakfast tiffin",
    "👨‍🍳": "chef cook cooking kitchen",
    "📍": "location address place street",
    "🎁": "free gift offer bonus",
    "💯": "hundred perfect guaranteed",
    "👶": "kids children chinnapillalu baby",
    "👨‍👩‍👧": "family",
    "🎉": "party celebrate celebration congratulations",
    "📈": "sales growth increase",
    "📉": "loss drop decrease",
    "🧠": "brain mind learn learning",
    "📚": "study book books school college",
    "✈️": "travel trip flight",
    "🚗": "car drive",
}.items():
    for w in words.split():
        _MAP.setdefault(w, emo)


def for_word(word: str) -> str | None:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return None
    if w in _MAP:
        return _MAP[w]
    for suf in ("s", "es", "lo", "ki", "ku", "ni", "lu"):  # plurals / Telugu endings ("biryanilo")
        if w.endswith(suf) and w[: -len(suf)] in _MAP:
            return _MAP[w[: -len(suf)]]
    return None


def is_emoji_word(word: str) -> bool:
    return for_word(word) is not None


@lru_cache(maxsize=256)
def png(emo: str, size: int) -> Path:
    """The emoji as a transparent PNG (cached)."""
    from PIL import Image, ImageDraw, ImageFont
    out = CACHE_DIR / "emoji" / f"{'-'.join(f'{ord(c):x}' for c in emo)}-{size}.png"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype(str(EMOJI_FONT), EMOJI_SIZE)
    im = Image.new("RGBA", (EMOJI_SIZE * 2 + 20, EMOJI_SIZE + 60), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), emo, font=font, embedded_color=True)
    bbox = im.getbbox() or (0, 0, 1, 1)
    im = im.crop(bbox)
    s = size / max(im.size)
    im = im.resize((max(1, round(im.size[0] * s)), max(1, round(im.size[1] * s))), Image.LANCZOS)
    im.save(out)
    return out


def available() -> bool:
    return EMOJI_FONT.exists()
