"""Caption translation: group words into caption-sized lines, translate the lines with the AI (local Ollama, or
Gemini when chosen in Settings), then time the translated words across each original line."""
from __future__ import annotations

from . import llm, text

NAMES = {
    "en": "English", "te": "Telugu", "te-Latn": "Telugu written in English letters (Tenglish)", "hi": "Hindi",
    "hi-Latn": "Hindi written in English letters (Hinglish)", "ta": "Tamil", "kn": "Kannada", "ml": "Malayalam",
    "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi", "ur": "Urdu", "es": "Spanish",
    "fr": "French", "de": "German", "pt": "Portuguese", "it": "Italian", "ar": "Arabic", "ru": "Russian",
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese (Simplified)",
}
BATCH = 25


def lines_of(words: list[dict]) -> list[dict]:
    """Caption-sized lines (sentence ends, pauses, SRT line breaks, ~5 s max)."""
    out, cur = [], []
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > 0.6 or w["end"] - cur[0]["start"] > 5.0):
            out.append(cur); cur = []
        cur.append(w)
        if w.get("cueEnd") or text.END_PUNCT.search(w["text"]):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return [{"start": l[0]["start"], "end": l[-1]["end"], "text": " ".join(w["text"] for w in l)} for l in out]


HINTS = {  # tiny examples help small local models read romanized speech
    "te-Latn": " e.g. 'naa peru' = 'my name is', 'chestunnanu' = 'I am doing / working', 'baaga undi' = 'it is good'",
    "hi-Latn": " e.g. 'mera naam' = 'my name is', 'kya haal hai' = 'how are you'",
}


def translate_lines(texts: list[str], target: str, source: str | None = None) -> list[str]:
    name = NAMES.get(target, target)
    src = NAMES.get(source or "", source or "the spoken language")
    if source and source.endswith("-Latn"):
        src += " (typed in English letters" + HINTS.get(source, "") + ")"
    sys = (f"Translate each line from {src} into natural spoken {name}. Keep names, brands, dishes and numbers. "
           'Reply JSON {"lines": [...]}: one translated line per input line, same order, same count.')
    out: list[str] = []
    for i in range(0, len(texts), BATCH):
        part = texts[i:i + BATCH]
        user = "\n".join(f"{k + 1}. {t}" for k, t in enumerate(part))
        got: list[str] = []
        for _ in range(2):  # one retry when the count doesn't match
            res = llm.chat_json(sys, user, temperature=0.2, schema={
                "type": "object", "required": ["lines"], "properties": {"lines": {"type": "array", "items": {"type": "string"}}}})
            got = [str(x).strip() for x in (res.get("lines", []) if isinstance(res, dict) else res)]
            if len(got) == len(part):
                break
        if len(got) != len(part):  # still off: keep what lines up, originals for the rest
            got = (got + part[len(got):])[:len(part)]
        out += [g.lstrip("0123456789. ").strip() or p for g, p in zip(got, part)]
    return out


def translate_words(words: list[dict], target: str, source: str | None = None) -> list[dict]:
    if not words or not target:
        return words
    lines = lines_of(words)
    tr = translate_lines([l["text"] for l in lines], target, source)
    cues = [{"start": l["start"], "end": l["end"], "text": t} for l, t in zip(lines, tr)]
    return text.srt_to_words(cues)
