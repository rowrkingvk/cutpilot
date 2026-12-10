"""Helpers shared by tools. Every job's params include the sequence snapshot from the panel:
  seq: {name, width, height, fps, duration, inPoint, outPoint, clips: [...]}
  scope: "all" | "inout" | "range"  (limit analysis to the in/out range, or to params.range = [lo, hi])
  tracks: optional list of audio track indexes to analyse
"""
from __future__ import annotations

from ..jobs import Ctx
from .. import text, timeline, translit


def seq_of(params: dict) -> dict:
    seq = params.get("seq")
    if not seq or not seq.get("clips"):
        raise ValueError("The sequence is empty: add clips to the timeline first.")
    return seq


def bounds(params: dict) -> tuple[float, float]:
    seq = seq_of(params)
    lo, hi = 0.0, float(seq["duration"])
    if params.get("scope") == "inout" and seq.get("outPoint", 0) > seq.get("inPoint", 0):
        lo, hi = float(seq["inPoint"]), float(seq["outPoint"])
    elif params.get("scope") == "range" and params.get("range"):
        a, b = (float(x) for x in params["range"])
        if b > a:
            lo, hi = max(lo, a), min(hi, b)
    return lo, hi


def edited_words(params: dict) -> list[dict] | None:
    """Words the editor already corrected in the panel (sequence time), if the job carries them."""
    ws = params.get("words")
    if not ws:
        return None
    out = [{"text": str(w["text"]), "start": float(w["start"]), "end": float(w["end"]), "track": int(w.get("track", 0)),
            "prob": 1.0, **({"cueEnd": True} if w.get("cueEnd") else {})} for w in ws if str(w.get("text", "")).strip()]
    return sorted(out, key=lambda w: w["start"])


def words(params: dict, ctx: Ctx, tracks: list[int] | None = None) -> list[dict]:
    ws = _source_words(params, ctx, tracks)
    target = params.get("translateTo")
    if target and not params.get("words"):  # words from the editor are already final
        from .. import llm, translate
        ctx.message("Translating captions…")
        try:
            from ..config import load_settings
            ws = translate.translate_words(ws, str(target), params.get("language") or load_settings().get("language"))
        except llm.LLMError as e:
            raise ValueError(f"Translation needs the AI: {e}") from e
    return ws


def _source_words(params: dict, ctx: Ctx, tracks: list[int] | None = None) -> list[dict]:
    ed = edited_words(params)
    if ed is not None:
        return ed
    if str(params.get("srtText") or "").strip():  # an SRT the editor brought (e.g. from Gemini)
        cues = text.parse_srt(str(params["srtText"]))
        if not cues:
            raise ValueError("That SRT file has no captions in it (no 00:00:01,000 --> 00:00:02,000 lines found).")
        ws = text.srt_to_words(cues, float(params.get("srtOffset") or 0))
        vocab = params.get("customWords") or []
        if isinstance(vocab, str):
            vocab = vocab.split(",")
        if vocab:
            ws = translit.apply_custom_words(ws, vocab)
        lo, hi = bounds(params) if params.get("seq") else (0.0, float("inf"))
        return [w for w in ws if lo <= w["start"] < hi]
    seq = seq_of(params)
    if tracks is None and params.get("tracks"):
        tracks = [int(t) for t in params["tracks"]]
    from ..config import load_settings
    settings = load_settings()
    if (params.get("transcriber") or settings.get("transcribe_provider")) == "gemini":
        return _gemini_words(params, ctx, settings)
    ctx.message("Transcribing audio (first run per file takes a while)…")
    # "te-Latn" (Tenglish): transcribe as Telugu, then write the words in English letters
    base, latin = translit.split_lang(params.get("language") or settings.get("language"))
    clean = params.get("isolateVoice")
    ws = timeline.timeline_words(seq["clips"], progress=lambda f: ctx.progress(f), tracks=tracks, language=base,
                                 clean=None if clean is None else bool(clean))
    if latin and base:
        ws = translit.romanize_words(ws, base)
    # names / brands / dishes the editor typed: words that sound like them are corrected
    vocab = params.get("customWords") or settings.get("custom_words") or []
    if isinstance(vocab, str):
        vocab = [v for v in vocab.split(",")]
    if vocab:
        ws = translit.apply_custom_words(ws, vocab)
    lo, hi = bounds(params)
    return [w for w in ws if lo <= w["start"] < hi]


def _gemini_words(params: dict, ctx: Ctx, settings: dict) -> list[dict]:
    """Speech to text with the user's Gemini key: mix the sequence audio, send it in 5-minute pieces, cache."""
    from .. import audio, gemini
    from ..config import WORK_DIR
    seq = seq_of(params)
    ctx.message("Preparing audio for Gemini…")
    mp3 = WORK_DIR / f"gemini-{abs(hash(str(seq.get('name'))))}.mp3"
    total = audio.mix_sequence(seq, mp3)
    ctx.message("Transcribing with Gemini…")
    try:
        ws = gemini.transcribe_words(mp3, total, params.get("language") or settings.get("language"),
                                     progress=lambda f: ctx.progress(f))
    except gemini.GeminiError as e:
        raise ValueError(str(e)) from e
    vocab = params.get("customWords") or settings.get("custom_words") or []
    if isinstance(vocab, str):
        vocab = vocab.split(",")
    if vocab:
        ws = translit.apply_custom_words(ws, vocab)
    lo, hi = bounds(params)
    return [w for w in ws if lo <= w["start"] < hi]


def sentences(params: dict, ctx: Ctx, tracks: list[int] | None = None) -> list[dict]:
    return text.sentences(words(params, ctx, tracks))
