"""Animated captions: render a preset from the library over the sequence's words as a transparent overlay."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .. import captions_fx as fx
from ..config import media_dir, load_settings, save_settings
from ..jobs import Ctx
from ..presets_lib import BY_ID, PRESETS
from .common import seq_of
from .common import words as get_words
from .profanity import is_profane, mask


# ---------------------------------------------------------------- preset store
def user_presets() -> list[dict]:
    if fx.USER_PRESETS.exists():
        try:
            return json.loads(fx.USER_PRESETS.read_text("utf-8"))
        except Exception:
            return []
    return []


def save_user_preset(preset: dict) -> dict:
    items = [p for p in user_presets() if p.get("id") != preset.get("id")]
    if not preset.get("id"):
        preset["id"] = "my-" + re.sub(r"\W+", "-", preset.get("name", "preset").lower()).strip("-") + f"-{int(time.time()) % 100000}"
    preset["family"] = "Mine"
    items.append(preset)
    fx.USER_PRESETS.write_text(json.dumps(items, indent=2), "utf-8")
    return preset


def delete_user_preset(pid: str) -> bool:
    items = user_presets()
    keep = [p for p in items if p.get("id") != pid]
    fx.USER_PRESETS.write_text(json.dumps(keep, indent=2), "utf-8")
    return len(keep) != len(items)


def all_presets() -> list[dict]:
    favs = set(load_settings().get("fav_presets") or [])
    out = []
    for p in PRESETS:
        out.append({**p, "builtin": True, "favorite": p["id"] in favs})
    for p in user_presets():
        out.append({**p, "builtin": False, "favorite": p["id"] in favs})
    return out


def get_preset(pid_or_dict) -> dict:
    if isinstance(pid_or_dict, dict):
        return pid_or_dict
    if pid_or_dict in BY_ID:
        return BY_ID[pid_or_dict]
    import sys
    srv = sys.modules.get("cutpilot_engine.server")  # drafts live in the server process, if running
    if srv is not None and pid_or_dict in getattr(srv, "_drafts", {}):
        return srv._drafts[pid_or_dict]
    for p in user_presets():
        if p.get("id") == pid_or_dict:
            return p
    return BY_ID["headline"]


def set_favorite(pid: str, on: bool) -> list[str]:
    favs = [f for f in (load_settings().get("fav_presets") or []) if f != pid]
    if on:
        favs.append(pid)
    save_settings({"fav_presets": favs})
    return favs


# ---------------------------------------------------------------- job
def run(params: dict, ctx: Ctx) -> dict:
    seq = seq_of(params)
    preset = dict(get_preset(params.get("preset", "headline")))
    preset.update(params.get("overrides") or {})
    p = fx.resolve(preset)
    if params.get("position"):
        p["y"] = {"top": 0.2, "middle": 0.5, "bottom": 0.75}.get(params["position"], p["y"])
    if params.get("sizeScale"):
        p["size"] *= float(params["sizeScale"])
    ws = get_words(params, ctx.step(0, 0.5))
    if not ws:
        raise ValueError("No speech found to caption.")
    extra = set(load_settings().get("profanity_extra") or [])
    if params.get("censor"):
        ws = [{**w, "text": mask(w["text"])} if is_profane(w["text"], extra) else w for w in ws]
    t0 = max(0.0, ws[0]["start"] - 0.05)
    t1 = ws[-1]["end"] + 0.5
    shifted = [{**w, "start": w["start"] - t0, "end": w["end"] - t0} for w in ws]
    W, H = int(seq["width"]), int(seq["height"])
    ass = fx.build_ass(p, shifted, W, H)
    chunks = len(fx.chunk_words(shifted, int(p["maxWords"])))
    out = media_dir(params) / f"captions-{re.sub(r'[^\w-]', '', str(preset.get('id', 'custom')))}-{int(time.time())}.mov"
    groups = fx.chunk_words(shifted, int(p["maxWords"]))
    stickers = _emoji_stickers(p, groups, W, H, t1 - t0) if params.get("emoji") else []
    ctx.progress(0.5, f"Rendering {chunks} caption chunks…")
    fx.render(ass, out, W, H, float(seq.get("fps") or 30), t1 - t0, progress=lambda f: ctx.progress(0.5 + 0.5 * f),
              stickers=stickers)
    sfx_wav = _sfx_track(str(params["sfx"]), [g[0]["start"] for g in groups], t1 - t0, out) if params.get("sfx") else None
    # everything needed to edit and re-render this overlay later ("Edit selected captions" in the panel)
    proj = {"preset": params.get("preset", "headline"), "overrides": params.get("overrides") or {},
            "position": params.get("position"), "sizeScale": params.get("sizeScale"),
            "words": [{k: w[k] for k in ("text", "start", "end", "cueEnd") if k in w} for w in ws], "start": round(t0, 3),
            "width": W, "height": H}
    out.with_suffix(".captions.json").write_text(json.dumps(proj, ensure_ascii=False, indent=1), "utf-8")
    return {"overlay": str(out), "start": round(t0, 3), "duration": round(t1 - t0, 3), "count": chunks,
            "preset": preset.get("id"), "emojis": len(stickers), "sfxWav": sfx_wav}


def _emoji_stickers(p: dict, groups: list[list[dict]], W: int, H: int, total: float) -> list[dict]:
    """One emoji above each chunk that has an emoji-worthy word (the highlighted word first)."""
    from .. import emoji
    if not emoji.available():
        return []
    size = int(0.11 * min(W, H) * (1.3 if H > W * 1.2 else 1.0))
    out = []
    for k, g in enumerate(groups):
        texts = [fx.clean_word(w["text"], p["stripPunct"]) or w["text"] for w in g]
        order = list(range(len(texts)))
        ei = fx.pick_emphasis(texts, (p.get("emph") or {}).get("pick", "longest")) if p.get("emph") else None
        if ei is not None:
            order.remove(ei)
            order.insert(0, ei)
        emo = next((e for e in (emoji.for_word(texts[i]) for i in order) if e), None)
        if not emo:
            continue
        _, boxes = fx.layout_chunk(p, texts, W, H)
        top = min(b["top"] for b in boxes) if boxes else p["y"] * H
        t0 = g[0]["start"]
        t1 = groups[k + 1][0]["start"] if k + 1 < len(groups) else min(total, g[-1]["end"] + 0.4)
        if t1 - t0 < 0.3:
            continue
        out.append({"png": str(emoji.png(emo, size)), "x": W / 2, "y": max(size * 0.6, top - size * 0.75),
                    "t0": round(t0 + 0.05, 3), "t1": round(t1, 3)})
    return out[:60]


def _sfx_track(name: str, times: list[float], total: float, overlay: Path) -> str | None:
    """A WAV with the chosen library sound at each caption chunk's entrance, aligned with the overlay."""
    import numpy as np
    import soundfile as sf
    from .library import SFX_DIR, ensure_sfx
    ensure_sfx()
    src = SFX_DIR / f"{name}.wav"
    if not src.exists():
        return None
    snd, sr = sf.read(str(src), dtype="float32")
    if snd.ndim == 1:
        snd = np.stack([snd, snd], axis=1)
    mix = np.zeros((int((total + 2) * sr), 2), dtype=np.float32)
    for t in times:
        a = int(max(0.0, t) * sr)
        b = min(len(mix), a + len(snd))
        mix[a:b] += snd[: b - a] * 0.55
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 0.98:
        mix *= 0.98 / peak
    path = overlay.with_name(overlay.stem + f"-sfx-{name}.wav")
    sf.write(str(path), mix, sr, subtype="PCM_16")
    return str(path)


def count_chunks(params: dict, ctx: Ctx) -> dict:
    """How many caption chunks a preset would make (for the 'Apply to N chunks' button)."""
    ws = get_words(params, ctx)
    preset = fx.resolve(dict(get_preset(params.get("preset", "headline"))))
    return {"words": len(ws), "chunks": len(fx.chunk_words(ws, int(preset["maxWords"])))}
