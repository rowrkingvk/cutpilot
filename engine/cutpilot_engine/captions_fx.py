"""Caption effects renderer: lays out every word itself and emits one positioned ASS event per word
(or per letter), so presets can mix fonts and sizes, colour keywords, pop / slide / bounce / zoom words in,
draw paper strips and highlight boxes, fake 3D depth, glow, curve text and animate single letters.

The result is rendered by libass (ffmpeg) into a transparent ProRes 4444 overlay, or PNG preview frames.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageFont

from . import audio
from .config import APP_DIR, ASSETS_DIR, CACHE_DIR

FONT_DIR = ASSETS_DIR / "fonts"
WIN = Path("C:/Windows/Fonts")


def _sys_font(win: str, *mac: str) -> Path:
    """A system font file on Windows, or its closest macOS equivalent."""
    import sys
    if sys.platform == "darwin":
        for m in mac:
            p = Path(m)
            if p.exists():
                return p
        return Path(mac[0]) if mac else WIN / win
    return WIN / win
BS = chr(92)  # backslash, kept out of literals on purpose

# key -> (name libass resolves, file used for measuring)
FONTS: dict[str, tuple[str, Path]] = {
    "anton": ("Anton", FONT_DIR / "Anton-Regular.ttf"),
    "archivo": ("Archivo Black", FONT_DIR / "ArchivoBlack-Regular.ttf"),
    "bangers": ("Bangers", FONT_DIR / "Bangers-Regular.ttf"),
    "bebas": ("Bebas Neue", FONT_DIR / "BebasNeue-Regular.ttf"),
    "caveat": ("Caveat Brush", FONT_DIR / "CaveatBrush-Regular.ttf"),
    "dancing": ("Dancing Script", FONT_DIR / "DancingScript[wght].ttf"),
    "lilita": ("Lilita One", FONT_DIR / "LilitaOne-Regular.ttf"),
    "luckiest": ("Luckiest Guy", FONT_DIR / "LuckiestGuy-Regular.ttf"),
    "oswald": ("Oswald", FONT_DIR / "Oswald[wght].ttf"),
    "pacifico": ("Pacifico", FONT_DIR / "Pacifico-Regular.ttf"),
    "marker": ("Permanent Marker", FONT_DIR / "PermanentMarker-Regular.ttf"),
    "poppins-black": ("Poppins Black", FONT_DIR / "Poppins-Black.ttf"),
    "poppins-xbold": ("Poppins ExtraBold", FONT_DIR / "Poppins-ExtraBold.ttf"),
    "poppins-semi": ("Poppins SemiBold", FONT_DIR / "Poppins-SemiBold.ttf"),
    "poppins-med": ("Poppins Medium", FONT_DIR / "Poppins-Medium.ttf"),
    "consolas": ("Consolas", _sys_font("consola.ttf", "/System/Library/Fonts/Menlo.ttc")),
    "georgia": ("Georgia", _sys_font("georgiab.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf")),
    "arial-black": ("Arial Black", _sys_font("ariblk.ttf", "/System/Library/Fonts/Supplemental/Arial Black.ttf")),
    "impact": ("Impact", _sys_font("impact.ttf", "/System/Library/Fonts/Supplemental/Impact.ttf")),
}
FALLBACK_FONT = "poppins-black"

STOP = set("""a an the and or but if of to in on at by for with from as is are was were be been being it its this that
these those i you he she we they me him her us them my your his our their so do does did not no yes just very really
can will would could should have has had there here what when where who how why all any some""".split())


# ---------------------------------------------------------------- helpers
def ass_color(hex_color: str, alpha: float = 0.0) -> str:
    """'#RRGGBB' -> '&HAABBGGRR&' (alpha 0 = opaque, 1 = invisible)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = max(0, min(255, int(round(alpha * 255))))
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}&"


def ass_alpha(alpha: float) -> str:
    return f"&H{max(0, min(255, int(round(alpha * 255)))):02X}&"


def ass_time(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def esc(t: str) -> str:
    return t.replace(BS, "").replace("{", "(").replace("}", ")")


def font_key(k: str) -> str:
    return k if k in FONTS and FONTS[k][1].exists() else FALLBACK_FONT


@lru_cache(maxsize=512)
def _pil(key: str, em: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS[key][1]), max(4, em))


@lru_cache(maxsize=64)
def font_metrics(key: str) -> dict:
    """Vertical metrics as libass uses them: \\fs N makes usWinAscent + usWinDescent = N px (GDI style).

    Returns fractions: em (em size per fs), asc / desc (of fs), cap / xh (of em)."""
    key = font_key(key)
    upm = asc = desc = cap = xh = 0
    try:
        from fontTools.ttLib import TTFont

        t = TTFont(str(FONTS[key][1]), lazy=True)
        upm = t["head"].unitsPerEm
        os2 = t["OS/2"] if "OS/2" in t else None
        if os2 is not None and os2.usWinAscent + os2.usWinDescent > 0:
            asc, desc = os2.usWinAscent, os2.usWinDescent
        else:
            asc, desc = t["hhea"].ascent, -t["hhea"].descent
        cap = getattr(os2, "sCapHeight", 0) or 0
        xh = getattr(os2, "sxHeight", 0) or 0
        t.close()
    except Exception:  # noqa: BLE001 - fall back to FreeType's numbers
        pass
    f = _pil(key, 1000)
    if not upm:
        a, d = f.getmetrics()
        upm, asc, desc = 1000, a, d
    k = upm / 1000
    if not cap:
        cap = -f.getbbox("H", anchor="ls")[1] * k
    if not xh:
        xh = -f.getbbox("x", anchor="ls")[1] * k
    tot = asc + desc
    ash = -f.getbbox("bdfhklt", anchor="ls")[1] * k  # lowercase ascenders often rise above the caps
    return {"em": upm / tot, "asc": asc / tot, "desc": desc / tot, "cap": cap / upm, "xh": xh / upm,
            "ash": max(cap, ash) / upm}


def _em_ratio(key: str) -> float:
    return font_metrics(key)["em"]


def em_width(key: str, em_px: float, text: str) -> float:
    """Advance width in px of `text` set at an em size of `em_px` (kerning included)."""
    return _pil(font_key(key), 1000).getlength(text) * em_px / 1000


def text_width(key: str, fs: float, text: str) -> float:
    """Width in px of `text` when libass renders it at \\fs`fs`."""
    key = font_key(key)
    return em_width(key, fs * _em_ratio(key), text)


def apply_case(t: str, case: str) -> str:
    return t.upper() if case == "upper" else t.lower() if case == "lower" else t


def clean_word(t: str, strip_punct: bool) -> str:
    return re.sub(r"[^\w'’!?%$&-]", "", t) if strip_punct else t


# ---------------------------------------------------------------- presets
DEFAULT: dict = {
    "layout": "flow",  # flow | stack | one | curve
    "reveal": "all",  # all (whole chunk shows, current word highlighted) | progressive | one
    "maxWords": 5, "case": "none", "stripPunct": True,
    # size = em height as a fraction of the short side of the frame (x1.3 on vertical video)
    "font": "poppins-black", "size": 0.07, "color": "#FFFFFF", "italic": False, "tracking": 0.0,
    "outline": 0.0, "outlineColor": "#000000",
    "shadow": 0.0, "shadowColor": "#000000", "shadowAlpha": 0.45,  # soft drop shadow (distance, of the short side)
    "depth": 0.0, "depthColor": "#000000", "glow": 0.0, "glowColor": "#FFFFFF", "hollow": False,
    "gap": 0.26, "lead": 0.1, "maxWidth": 0.86, "y": 0.72,  # word gap and line gap in em
    "lockup": False, "lockupMax": 1.5,  # lockup: grow the small lines of a stack to the keyword's width
    "emph": None,  # {"pick": "longest"|"last"|"first", "font", "size" (x base), "color", "case", "own_line": bool}
    "active": None,  # {"color", "scale", "box", "boxPad", "boxRadius", "persist"}
    "box": None,  # {"color", "alpha", "pad", "radius", "rotate": [a, b], "torn": bool, "shadow": bool}
    "letters": None,  # {"colors": [...], "jitter": deg, "lift": px}
    "curve": 0,  # degrees of arc for layout=curve
    "anim": "pop", "animMs": 240, "stagger": 0, "exit": "fade", "exitMs": 110,
    "sample": "CutPilot makes every edit shine",
}

ANIMS = ["pop", "slide", "drop", "bounce", "zoom", "blur", "stretch", "spin", "shake", "whip", "rise", "wipe",
         "split", "block", "dance", "glitch", "fade", "none"]


def resolve(preset: dict) -> dict:
    p = json.loads(json.dumps(DEFAULT))
    for k, v in preset.items():
        p[k] = v
    if "lineGap" in preset and "lead" not in preset:  # presets saved before v0.6
        p["lead"] = max(0.0, 0.1 + (float(preset["lineGap"]) - 1.0) * 0.9)
    return p


# ---------------------------------------------------------------- chunking
def chunk_words(words: list[dict], max_words: int, max_gap: float = 0.6, max_dur: float = 3.2) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap or w["end"] - cur[0]["start"] > max_dur):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w.get("cueEnd") or (re.search(r"[.!?]$", w["text"]) and len(cur) >= 2):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def pick_emphasis(texts: list[str], how: str) -> int | None:
    if len(texts) < 2:
        return 0 if how and texts else None
    if how == "last":
        return len(texts) - 1
    if how == "first":
        return 0
    def score(i: int, t: str) -> float:
        core = re.sub(r"\W", "", t)
        sc = len(core)
        if re.search(r"\d", core):
            sc += 6  # numbers, prices, years
        if i and core[:1].isupper() and not core.isupper():
            sc += 4  # names / brands mid-sentence
        try:
            from .emoji import is_emoji_word
            if is_emoji_word(core):
                sc += 5  # concrete, visual words
        except Exception:
            pass
        return sc
    cands = [(score(i, t), i) for i, t in enumerate(texts) if re.sub(r"\W", "", t).lower() not in STOP]
    return max(cands)[1] if cands else len(texts) - 1


# ---------------------------------------------------------------- layout
class Glyph:
    """One placed piece of text (a word or a letter). x is the centre, base the baseline."""

    def __init__(self, text, x, base, em, font, color, wi, emph=False, rot=0.0, line=0):
        m = font_metrics(font)
        self.text, self.x, self.base, self.em, self.font, self.color = text, x, base, em, font, color
        self.fs = em / m["em"]
        self.y = base + self.fs * (m["desc"] - m["asc"]) / 2  # the \an5 anchor that puts the baseline at `base`
        self.cap = m["cap"] * em
        self.wi, self.emph, self.rot, self.line = wi, emph, rot, line


def _w(p: dict, font: str, em: float, text: str) -> float:
    return em_width(font, em, text) + p.get("tracking", 0.0) * em * len(text)


def _line_w(p: dict, line: list[dict]) -> float:
    w = sum(_w(p, it["font"], it["em"], it["t"]) for it in line)
    return w + sum(p["gap"] * (line[k - 1]["em"] + line[k]["em"]) / 2 for k in range(1, len(line)))


def _split(p: dict, items: list[dict], max_w: float, max_lines: int) -> list[list[dict]]:
    """Fewest balanced lines (the widest line as short as possible) that fit max_w."""
    n = len(items)
    if n <= 1 or _line_w(p, items) <= max_w:
        return [items]
    best = None
    for k in range(2, min(max_lines, n) + 1):
        for cuts in itertools.combinations(range(1, n), k - 1):
            parts = [items[a:b] for a, b in zip((0,) + cuts, cuts + (n,))]
            worst = max(_line_w(p, l) for l in parts)
            if best is None or worst < best[0] - 0.5:
                best = (worst, parts)
        if best and best[0] <= max_w:
            break
    return best[1]


def layout_chunk(p: dict, texts: list[str], W: int, H: int) -> tuple[list[Glyph], list[dict]]:
    """Place the words of one chunk. Returns glyphs and one box per line (cx, top, bot, w, em)."""
    ref = min(W, H) * (1.3 if H > W * 1.2 else 1.0)  # vertical video: bigger captions
    base = p["size"] * ref
    emph = p.get("emph") or None
    ei = pick_emphasis(texts, emph.get("pick", "longest")) if emph else None
    items = []
    for i, t in enumerate(texts):
        is_e = ei is not None and i == ei
        e = emph if is_e else {}
        items.append({"t": apply_case(t, e.get("case", p["case"])), "em": base * e.get("size", 1.0),
                      "font": font_key(e.get("font", p["font"])), "color": e.get("color") or p["color"], "wi": i, "e": is_e})

    max_w = p["maxWidth"] * W
    act_scale = float((p.get("active") or {}).get("scale", 1.0))
    if act_scale > 1:  # room for the spoken word to grow without touching its neighbours
        p = dict(p, gap=p["gap"] + (act_scale - 1) * 1.6)
    box_pad = float((p.get("active") or {}).get("boxPad", 0)) if (p.get("active") or {}).get("box") else 0.0
    if box_pad:  # room for the highlight box around the spoken word
        p = dict(p, gap=p["gap"] + box_pad * 1.3)
    if p["layout"] == "stack" and ei is not None:
        groups = [g for g in (items[:ei], [items[ei]], items[ei + 1:]) if g]
        lines = [l for g in groups for l in _split(p, g, max_w, 2)]
    elif p["layout"] == "curve":
        lines = [items]
    else:
        lines = _split(p, items, max_w, 3)
        if emph and emph.get("own_line") and ei is not None and len(items) > 1:
            lines = [l for l in (items[:ei], [items[ei]], items[ei + 1:]) if l]

    nat = [_line_w(p, l) for l in lines]
    scales = [1.0] * len(lines)
    if p.get("lockup") and len(lines) > 1:
        hero = next((i for i, l in enumerate(lines) if any(it["e"] for it in l)), None)
        target = min(max_w, nat[hero] if hero is not None else max(nat))
        for i, l in enumerate(lines):
            if i == hero or (hero is not None and len(l) < 2) or nat[i] >= target:
                continue
            scales[i] = min(float(p["lockupMax"]), target / nat[i])
    for i in range(len(lines)):
        if nat[i] * scales[i] > max_w:
            scales[i] = max_w / nat[i]

    # vertical: baselines from cap heights so lines sit tight like a printed headline
    info = []
    for i, l in enumerate(lines):
        s = scales[i]
        cap = max(font_metrics(it["font"])["ash" if re.search(r"[bdfhklt]", it["t"]) else "cap"] * it["em"] * s
                  for it in l)
        ems = max(it["em"] * s for it in l)
        desc = (0.21 if any(re.search(r"[gjpqy,;]", it["t"]) for it in l) else 0.03) * ems
        info.append((cap, desc, ems))
    bases, y = [], 0.0
    extrude = float(p.get("depth") or 0) * min(W, H)  # 3D depth hangs below each line: keep it off the next one
    for i, (cap, desc, ems) in enumerate(info):
        if i:
            y += info[i - 1][1] + p["lead"] * min(ems, info[i - 1][2]) + extrude
        y += cap
        bases.append(y)
    top = p["y"] * H - (bases[-1] + info[-1][1]) / 2

    glyphs: list[Glyph] = []
    boxes = []
    for i, l in enumerate(lines):
        s = scales[i]
        b = top + bases[i]
        cap, desc, ems = info[i]
        if p["layout"] == "curve" and p.get("curve"):
            gl = _curve_line(p, l, W, b, s, i)
            total = _line_w(p, l) * s
        else:
            widths = [_w(p, it["font"], it["em"] * s, it["t"]) for it in l]
            gaps = [p["gap"] * (l[k - 1]["em"] + l[k]["em"]) / 2 * s for k in range(1, len(l))]
            total = sum(widths) + sum(gaps)
            x = W / 2 - total / 2
            gl = []
            for k, it in enumerate(l):
                gl.append(Glyph(it["t"], x + widths[k] / 2, b, it["em"] * s, it["font"], it["color"], it["wi"], it["e"], line=i))
                x += widths[k] + (gaps[k] if k < len(gaps) else 0)
        glyphs += gl
        boxes.append({"cx": W / 2, "top": b - cap, "bot": b + max(desc, 0.08 * ems), "w": total, "em": ems})
    if (p.get("letters") is not None):
        glyphs = _explode_letters(p, glyphs)
    return glyphs, boxes


def _curve_line(p, line, W, base, s, li) -> list[Glyph]:
    text = " ".join(it["t"] for it in line)
    em, font, color = line[0]["em"] * s, line[0]["font"], line[0]["color"]
    total = _w(p, font, em, text)
    span = math.radians(p["curve"])
    r = total / span if span else 1e9
    lift = r * (1 - math.cos(span / 2)) / 2  # centre the arc vertically
    out, acc = [], 0.0
    wi_of_char = []
    for it in line:
        wi_of_char += [it["wi"]] * (len(it["t"]) + 1)
    for ci, ch in enumerate(text):
        w = _w(p, font, em, ch)
        a = (acc + w / 2 - total / 2) / r
        if ch.strip():
            out.append(Glyph(ch, W / 2 + r * math.sin(a), base + r * (1 - math.cos(a)) - lift, em, font, color,
                             wi_of_char[ci], False, rot=-math.degrees(a), line=li))
        acc += w
    return out


def _explode_letters(p, glyphs: list[Glyph]) -> list[Glyph]:
    cfg = p["letters"]
    colors = cfg.get("colors") or [None]
    rnd = random.Random(7)
    out, n = [], 0
    for g in glyphs:
        x = g.x - _w(p, g.font, g.em, g.text) / 2
        for ch in g.text:
            w = _w(p, g.font, g.em, ch)
            out.append(Glyph(ch, x + w / 2, g.base + rnd.uniform(-1, 1) * cfg.get("lift", 0) * g.em / 40, g.em, g.font,
                             colors[n % len(colors)] or g.color, g.wi, g.emph,
                             rot=g.rot + rnd.uniform(-1, 1) * cfg.get("jitter", 0), line=g.line))
            x += w
            n += 1
    return out


# ---------------------------------------------------------------- animation
def _out(u: float) -> float:
    return 1 - (1 - u) ** 3


def _back(u: float, c: float = 1.70158) -> float:
    u -= 1
    return 1 + (c + 1) * u ** 3 + c * u ** 2


def _lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * u


def anim_state(kind: str, u: float, em: float, ctx: dict | None = None) -> tuple:
    """(dx, dy, scale x, scale y, rotation, opacity, blur) of an entrance at progress u (0..1).

    ctx gives the glyph's place in the block: gx, gy (its anchor), cx, cy (block centre), side (-1 above the
    centre line, +1 below), seed."""
    ctx = ctx or {}
    dx = dy = rot = blur = 0.0
    sx = sy = op = 1.0
    if kind == "whip":  # fast horizontal slide with motion blur, settles with a tiny overshoot
        e = _back(u, 1.2)
        dx = -1.6 * em * (1 - e)
        sx = 1 + 0.45 * (1 - _out(u))
        blur = 0.16 * em * (1 - _out(u))
        op = min(1, u / 0.2)
    elif kind == "rise":  # line rolls up from behind a mask (clip set by _emit)
        dy = 1.05 * em * (1 - _out(u))
    elif kind == "wipe":  # revealed left to right by an animated clip
        pass
    elif kind == "split":  # lines start spread apart and close in on the centre
        dy = ctx.get("side", 1) * 1.1 * em * (1 - _back(u, 1.3))
        op = min(1, u / 0.35)
    elif kind == "block":  # the whole caption grows from its centre as one piece
        s = _lerp(0.5, 1, _back(u, 1.9))
        dx = (ctx.get("gx", 0) - ctx.get("cx", 0)) * (s - 1)
        dy = (ctx.get("gy", 0) - ctx.get("cy", 0)) * (s - 1)
        sx = sy = s
        op = min(1, u / 0.3)
    elif kind == "glitch":  # jittery RGB-split entrance (colour copies added by _glyph_events)
        k = int(u * 9)
        r = random.Random(ctx.get("seed", 0) * 31 + k)
        amp = 0.14 * em * (1 - u)
        dx, dy = r.uniform(-amp, amp), r.uniform(-amp, amp) * 0.4
        sx = 1 + r.uniform(0, 0.12) * (1 - u)
        op = 0 if u < 0.08 else (0.35 if k % 3 == 1 and u < 0.7 else 1)
    elif kind == "dance":  # small hop in; the continuous bob is added to the static part by _emit
        dy = 0.45 * em * (1 - _back(u, 2.2))
        op = min(1, u / 0.3)
    elif kind == "pop":
        sx = sy = _lerp(0.35, 1, _back(u, 1.9))
        op = min(1, u / 0.3)
    elif kind == "zoom":
        sx = sy = _lerp(1.9, 1, _out(u))
        op = min(1, u / 0.2)
    elif kind == "slide":
        dy = 0.55 * em * (1 - _out(u))
        op = _out(min(1, u / 0.7))
    elif kind == "drop":
        dy = -0.6 * em * (1 - _back(u, 1.6))
        op = min(1, u / 0.4)
    elif kind == "bounce":
        dy = 0.7 * em * (1 - _back(u, 3.0))
        q = math.sin(math.pi * min(1, u * 1.3)) * (1 - u)
        sx, sy = 1 + 0.14 * q, 1 - 0.14 * q
        op = min(1, u / 0.3)
    elif kind == "blur":
        blur = 0.25 * em * (1 - _out(u))
        sx = sy = _lerp(1.1, 1, _out(u))
        op = _out(u)
    elif kind == "stretch":
        sx, sy = _lerp(1.7, 1, _back(u, 2.0)), _lerp(0.3, 1, _back(u, 2.0))
        op = min(1, u / 0.3)
    elif kind == "spin":
        rot = -35 * (1 - _back(u, 1.6))
        sx = sy = _lerp(0.3, 1, _back(u, 1.6))
        op = min(1, u / 0.35)
    elif kind == "shake":
        rot = 12 * math.sin(u * 4 * math.pi) * (1 - u)
        sx = sy = 1 + 0.2 * (1 - _out(u))
        op = min(1, u / 0.15)
    elif kind == "fade":
        op = _out(u)
    return dx, dy, sx, sy, rot, op, blur


def _a255(op: float) -> int:
    return max(0, min(255, int(round((1 - op) * 255))))


def _rt(t: float) -> float:
    return round(t * 100) / 100


def _dl(layer: int, t0: float, t1: float, tags: str, text: str) -> str:
    return f"Dialogue: {layer},{ass_time(t0)},{ass_time(t1)},CP,,0,0,0,,{{{tags}}}{text}"


def _clip(r) -> str:
    return f"{BS}clip({r[0]:.0f},{r[1]:.0f},{r[2]:.0f},{r[3]:.0f})"


def _wipe_rect(ctx: dict, u: float):
    x0, y0, x1, y1 = ctx["wipe"]
    return (x0, y0, x0 + (x1 - x0) * _out(u), y1)


def _emit(p, layer, a, b, x, y, style, text, em, rot0=0.0, own_blur=False, static_extra=None, on_tags="",
          ctx=None) -> list[str]:
    """Entrance (sampled into short eased segments, each a \\move + \\t + \\fade), then a static event until b."""
    out = []
    a, b = _rt(a), _rt(b)
    if b <= a:
        return out
    ctx = ctx or {}
    kind, d = p["anim"], int(p["animMs"])
    t = a
    if kind in ANIMS and kind not in ("none",) and d > 0:
        n = max(2, min(10, round(d / 34)))
        st = [anim_state(kind, k / n, em, ctx) for k in range(n + 1)]
        ts = [_rt(a + d / 1000 * k / n) for k in range(n + 1)]
        for k in range(n):
            t0, t1 = ts[k], min(ts[k + 1], b)
            if t1 <= t0:
                continue
            s0, s1 = st[k], st[k + 1]
            ms = int(round((t1 - t0) * 1000))
            bl0 = "" if own_blur else f"{BS}blur{s0[6]:.1f}"
            bl1 = "" if own_blur else f"{BS}blur{s1[6]:.1f}"
            clip = ""
            if kind == "rise" and ctx.get("mask"):
                clip = _clip(ctx["mask"])
            elif kind == "wipe" and ctx.get("wipe"):
                clip = _clip(_wipe_rect(ctx, k / n)) + f"{BS}t(0,{ms},{_clip(_wipe_rect(ctx, (k + 1) / n))})"
            tags = (f"{BS}an5{style}{on_tags}{BS}move({x + s0[0]:.1f},{y + s0[1]:.1f},{x + s1[0]:.1f},{y + s1[1]:.1f})"
                    f"{BS}fscx{100 * s0[2]:.1f}{BS}fscy{100 * s0[3]:.1f}{BS}frz{rot0 + s0[4]:.2f}{bl0}{clip}"
                    f"{BS}t(0,{ms},{BS}fscx{100 * s1[2]:.1f}{BS}fscy{100 * s1[3]:.1f}{BS}frz{rot0 + s1[4]:.2f}{bl1})"
                    f"{BS}fade({_a255(s0[5])},{_a255(s1[5])},{_a255(s1[5])},0,{ms},{ms},{ms})")
            out.append(_dl(layer, t0, t1, tags, text))
            if t1 >= b:
                return out
        t = ts[n]
    if t >= b:
        return out
    ex, exm = p.get("exit", "fade"), int(p.get("exitMs", 110))

    def static(t0, t1, pos, last):
        length = int(round((t1 - t0) * 1000))
        tags = f"{BS}an5{style}{pos}"
        if rot0:
            tags += f"{BS}frz{rot0:.2f}"
        if static_extra:
            tags += static_extra(t0)
        if last and ex in ("fade", "shrink") and length > exm + 30:
            tags += f"{BS}fade(0,0,255,0,0,{length - exm},{length})"
            if ex == "shrink":
                tags += f"{BS}t({length - exm},{length},{BS}fscx60{BS}fscy60)"
        return _dl(layer, t0, t1, tags, text)

    if kind == "dance":  # keep bobbing on a wave that runs across the words
        amp, per, step = 0.07 * em, 0.9, 0.15
        ph = ctx.get("phase", 0.0)
        bob = lambda tt: amp * math.sin(2 * math.pi * (tt - a) / per - ph)  # noqa: E731
        while t < b - 0.01:
            t1 = min(b, _rt(t + step))
            out.append(static(t, t1, f"{BS}move({x:.1f},{y + bob(t):.1f},{x:.1f},{y + bob(t1):.1f})", t1 >= b))
            t = t1
        return out
    out.append(static(t, b, f"{BS}pos({x:.1f},{y:.1f})", True))
    return out


# ---------------------------------------------------------------- shapes
def _rrect(w: float, h: float, r: float) -> str:
    """Rounded rectangle drawing from (0,0) to (w,h)."""
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.5:
        return f"m 0 0 l {w:.1f} 0 {w:.1f} {h:.1f} 0 {h:.1f}"
    k = 0.5523 * r
    return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - r + k:.1f} 0 {w:.1f} {r - k:.1f} {w:.1f} {r:.1f} "
            f"l {w:.1f} {h - r:.1f} b {w:.1f} {h - r + k:.1f} {w - r + k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
            f"l {r:.1f} {h:.1f} b {r - k:.1f} {h:.1f} 0 {h - r + k:.1f} 0 {h - r:.1f} "
            f"l 0 {r:.1f} b 0 {r - k:.1f} {r - k:.1f} 0 {r:.1f} 0")


def _torn(w: float, h: float, rnd: random.Random) -> str:
    """Paper strip with torn top and bottom edges."""
    n = max(6, int(w / max(6.0, h * 0.18)))
    j = h * 0.06
    top = [(w * i / n, rnd.uniform(-j, j)) for i in range(n + 1)]
    bot = [(w * i / n, h + rnd.uniform(-j, j)) for i in range(n, -1, -1)]
    pts = top + bot
    return f"m {pts[0][0]:.1f} {pts[0][1]:.1f} l " + " ".join(f"{x:.1f} {y:.1f}" for x, y in pts[1:])


# ---------------------------------------------------------------- events
def _style(p: dict, g: Glyph, ref: float, color: str | None = None) -> str:
    t = [f"{BS}fn{FONTS[g.font][0]}", f"{BS}fs{g.fs:.1f}", f"{BS}b0", f"{BS}c{ass_color(color or g.color)}"]
    if p["italic"]:
        t.append(f"{BS}i1")
    if p.get("tracking"):
        t.append(f"{BS}fsp{p['tracking'] * g.em:.1f}")
    bord = p["outline"] * ref
    t.append(f"{BS}bord{bord:.1f}" if bord else f"{BS}bord0")
    if bord:
        t.append(f"{BS}3c{ass_color(p['outlineColor'])}")
    t.append(f"{BS}shad0")
    if p["hollow"]:
        t.append(f"{BS}1a&HFF&")
    return "".join(t)


def events_for_chunk(p: dict, chunk: list[dict], W: int, H: int, end_cap: float | None = None) -> list[str]:
    ref = min(W, H)
    texts = [clean_word(w["display"] if "display" in w else w["text"], p["stripPunct"]) or w["text"] for w in chunk]
    c0, c1 = chunk[0]["start"], chunk[-1]["end"]
    if end_cap is not None:
        c1 = max(c1, min(end_cap, c1 + 0.4))
    reveal = p["reveal"]
    out: list[str] = []

    if reveal == "one" or p["layout"] == "one":
        for k, w in enumerate(chunk):
            a = w["start"] if k else c0
            b = chunk[k + 1]["start"] if k + 1 < len(chunk) else c1
            gl, bxs = layout_chunk(p, [texts[k]], W, H)
            bb = bxs[0]
            for gi, g in enumerate(gl):
                ctx = {"cx": W / 2, "cy": (bb["top"] + bb["bot"]) / 2, "side": 1, "seed": int(a * 1000) + gi,
                       "phase": gi * 0.5, "mask": (0, bb["top"] - 0.3 * bb["em"], W, bb["bot"] + 0.12 * bb["em"]),
                       "wipe": (bb["cx"] - bb["w"] / 2 - 9, bb["top"] - bb["em"], bb["cx"] + bb["w"] / 2 + 9,
                                bb["bot"] + bb["em"])}
                # words cut straight to the next one (no fade gap); only the chunk's last word fades out
                pw = p if k + 1 == len(chunk) else dict(p, exit="none")
                out += _glyph_events(pw, g, a, b, ref, None, ctx)
        return out

    glyphs, boxes = layout_chunk(p, texts, W, H)
    line_start = {}
    for g in glyphs:
        line_start[g.line] = min(line_start.get(g.line, 1e9), chunk[g.wi]["start"] if g.wi else c0)
    exm = int(p.get("exitMs", 110))
    if p.get("box"):
        bx = p["box"]
        rnd = random.Random(int(c0 * 1000) + 3)
        for li, b in enumerate(boxes):
            em = b["em"]
            padx, pady = bx.get("pad", 0.3) * em, bx.get("pad", 0.3) * em * 0.55
            w, h = b["w"] + 2 * padx, b["bot"] - b["top"] + 2 * pady
            cy = (b["top"] + b["bot"]) / 2
            left = b["cx"] - w / 2
            rot = rnd.uniform(*bx.get("rotate", [0, 0]))
            start = _rt(c0 if reveal == "all" else line_start.get(li, c0))
            if start >= c1:
                continue
            draw = _torn(w, h, rnd) if bx.get("torn") else _rrect(w, h, bx.get("radius", 0.0) * em)
            fill = f"{BS}c{ass_color(bx['color'])}{BS}alpha{ass_alpha(bx.get('alpha', 0))}"
            shade = f"{BS}c&H000000&{BS}alpha&H90&{BS}blur{em * 0.12:.1f}"
            layers = ([(shade, em * 0.04, em * 0.08)] if bx.get("shadow") else []) + [(fill, 0.0, 0.0)]
            # the strip grows with the words as they are spoken (progressive), else it lands with the line
            steps = [(start, None)]
            if reveal == "progressive":
                ends: dict[int, float] = {}
                for g in glyphs:
                    if g.line == li:
                        ends[g.wi] = max(ends.get(g.wi, 0.0), g.x + _w(p, g.font, g.em, g.text) / 2)
                steps = [(_rt(max(start, chunk[wi]["start"] if wi else c0)), (ends[wi] - left + padx) / w)
                         for wi in sorted(ends)]
            for k, (s0, frac) in enumerate(steps):
                s1 = steps[k + 1][0] if k + 1 < len(steps) else _rt(c1)
                if s1 <= s0:
                    continue
                length = int(round((s1 - s0) * 1000))
                last = k + 1 == len(steps)
                if frac is None:  # whole line at once
                    pos = f"{BS}an5{BS}pos({b['cx']:.1f},{cy:.1f})"
                    if p["anim"] == "wipe":
                        rect = (left - em, cy - h, left + w + em, cy + h)
                        dms = int(p["animMs"])
                        fx = (f"{_clip((rect[0], rect[1], rect[0], rect[3]))}"
                              f"{BS}t(0,{dms},0.5,{_clip(rect)})")
                    else:
                        fx = f"{BS}fscx70{BS}fscy90{BS}t(0,100,{BS}fscx100{BS}fscy100)"
                    fad = f"{BS}fad(90,{min(exm, max(0, length - 100))})"
                else:  # anchored at its left edge, stretching out to the newest word
                    prev = steps[k - 1][1] if k else 0.0
                    # rotate around the full strip's centre (not its left end), like the static strips do
                    pos = f"{BS}an4{BS}pos({left:.1f},{cy:.1f}){BS}org({b['cx']:.1f},{cy:.1f})"
                    fx = (f"{BS}fscx{100 * max(prev, 0.02):.1f}"
                          f"{BS}t(0,120,0.6,{BS}fscx{100 * min(1.0, frac):.1f})")
                    fad = (f"{BS}fad({90 if k == 0 else 0},{min(exm, max(0, length - 100)) if last else 0})")
                for col, ox, oy in layers:
                    tags = (pos.replace(f"({b['cx']:.1f},{cy:.1f})", f"({b['cx'] + ox:.1f},{cy + oy:.1f})")
                            .replace(f"({left:.1f},{cy:.1f})", f"({left + ox:.1f},{cy + oy:.1f})")
                            + f"{BS}p1{BS}bord0{BS}shad0{col}{BS}frz{rot:.1f}{fx}{fad}")
                    out.append(_dl(0, s0, s1, tags, draw))
    # where every glyph sits in the block: drives split / block / rise / wipe / dance
    cy_all = (boxes[0]["top"] + boxes[-1]["bot"]) / 2
    def ctx_for(gi, g):
        b = boxes[g.line]
        lc = (b["top"] + b["bot"]) / 2
        if len(boxes) > 1:
            side = -1 if lc < cy_all else 1
        else:
            side = -1 if g.wi % 2 == 0 else 1
        pad = 0.3 * b["em"]
        return {"cx": W / 2, "cy": cy_all, "side": side, "seed": int(c0 * 1000) + gi, "phase": g.wi * 0.9,
                "mask": (0, b["top"] - 0.3 * b["em"], W, b["bot"] + 0.12 * b["em"]),
                "wipe": (b["cx"] - b["w"] / 2 - pad, b["top"] - b["em"], b["cx"] + b["w"] / 2 + pad,
                         b["bot"] + b["em"])}
    stagger = int(p.get("stagger", 0))
    letter_no: dict[int, int] = {}
    for gi, g in enumerate(glyphs):
        w = chunk[g.wi]
        if reveal == "progressive":
            a = w["start"] if g.wi else c0
            n = letter_no.get(g.wi, 0)
            letter_no[g.wi] = n + 1
            delay = stagger * n if (p.get("letters") is not None) else 0
        else:
            a = c0
            delay = stagger * (gi if (p.get("letters") is not None) else g.wi)
        a2 = a + delay / 1000
        if a2 > c1 - 0.12:
            a2 = max(a, c1 - 0.12)
        act_win = (w["start"], w["end"]) if p.get("active") else None
        out += _glyph_events(p, g, a2, c1, ref, act_win, ctx_for(gi, g))
    return out


def _glyph_events(p, g: Glyph, a: float, b: float, ref: float, act_win=None, ctx=None) -> list[str]:
    ev: list[str] = []
    text = esc(g.text)
    em = g.em
    ctx = dict(ctx or {}, gx=g.x, gy=g.y)
    _e = globals()["_emit"]

    def _emit(*args, **kw):  # every layer of this glyph shares its animation context
        return _e(*args, ctx=ctx, **kw)

    if p["anim"] == "glitch":  # red / cyan copies jitter around the word while it lands
        r = random.Random(ctx.get("seed", 0))
        t, end = _rt(a), _rt(min(b, a + 0.32))
        while t < end:
            t1 = min(end, _rt(t + 0.04))
            for col in ("#FF2E63", "#29F0FF"):
                ox, oy = r.uniform(-0.12, 0.12) * em, r.uniform(-0.05, 0.05) * em
                ev.append(_dl(4, t, t1, f"{BS}an5{_style(p, g, ref, color=col)}{BS}bord0{BS}alpha&H40&"
                                         f"{BS}pos({g.x + ox:.1f},{g.y + oy:.1f}){BS}frz{g.rot:.1f}", text))
            t = t1
    # soft drop shadow
    sh = p["shadow"] * ref
    if sh > 0:
        st = (_style(p, g, ref, color=p["shadowColor"]) + f"{BS}3c{ass_color(p['shadowColor'])}"
              f"{BS}alpha{ass_alpha(p['shadowAlpha'])}{BS}blur{sh * 1.4 + 1:.1f}")
        ev += _emit(p, 1, a, b, g.x + sh * 0.3, g.y + sh, st, text, em, g.rot, own_blur=True)
    # 3D depth: offset copies stacked behind
    if p["depth"]:
        steps, dist = 6, p["depth"] * ref
        for s in range(steps, 0, -1):
            off = dist * s / steps
            st = _style(p, g, ref, color=p["depthColor"]) + (f"{BS}3c{ass_color(p['depthColor'])}" if p["outline"] else "")
            ev += _emit(p, 2, a, b, g.x + off * 0.55, g.y + off, st, text, em, g.rot)
    if p["glow"]:
        gw = p["glow"] * ref
        st = (_style(p, g, ref) + f"{BS}bord{gw:.1f}{BS}3c{ass_color(p['glowColor'])}{BS}blur{gw * 0.9:.1f}"
              f"{BS}1a&HFF&{BS}3a&H50&")
        ev += _emit(p, 3, a, b, g.x, g.y, st, text, em, g.rot, own_blur=True)

    act = p.get("active") or {}
    on = off = ""
    if act and act_win:
        if act.get("color"):
            on += f"{BS}c{ass_color(act['color'])}"
            off += f"{BS}c{ass_color(g.color)}"
        s_act = float(act.get("scale", 1.0))
        if s_act > 1:  # never grow into the neighbours (the layout widened the gaps by (s - 1) * 1.6 em)
            room = (p["gap"] + (s_act - 1) * 1.6 + float(act.get("boxPad", 0)) * 1.3 - 0.18) * em
            s_act = min(s_act, 1 + 2 * max(0.0, room) / max(1.0, _w(p, g.font, em, g.text)))
        sc = int(round(100 * s_act))
        if sc != 100:
            on += f"{BS}fscx{sc}{BS}fscy{sc}"
            off += f"{BS}fscx100{BS}fscy100"
    static_extra = None
    on_tags = ""
    if act and act_win:
        ws, we = act_win
        persist = bool(act.get("persist"))

        def static_extra(t0, ws=ws, we=we):
            if not on or (not persist and t0 >= we):
                return ""
            s = int(round((ws - t0) * 1000))
            e = max(s + 90, int(round((we - t0) * 1000)))
            r = on if s <= 0 else f"{BS}t({s},{s + 80},{on})"
            if not persist:
                r += f"{BS}t({e},{e + 80},{off})"
            return r

        if ws <= a + 0.05 and act.get("color"):
            on_tags = f"{BS}c{ass_color(act['color'])}"
        # highlight box behind the spoken word
        if act.get("box"):
            pad = act.get("boxPad", 0.3) * em
            bw = _w(p, g.font, em, g.text) + 2 * pad
            bh = g.cap + 2 * pad * 0.75
            ws2, we2 = _rt(max(ws, a)), _rt(max(we, ws + 0.15))
            if not persist and we2 > ws2:
                draw = _rrect(bw, bh, act.get("boxRadius", 0.22) * em)
                tags = (f"{BS}an5{BS}pos({g.x:.1f},{g.base - g.cap / 2:.1f}){BS}p1{BS}bord0{BS}shad0"
                        f"{BS}c{ass_color(act['box'])}{BS}frz{g.rot:.1f}{BS}fscx75{BS}fscy75"
                        f"{BS}t(0,90,{BS}fscx104{BS}fscy104){BS}t(90,150,{BS}fscx100{BS}fscy100)")
                ev.append(_dl(4, ws2, min(we2, _rt(b)), tags, draw))
    ev += _emit(p, 5, a, b, g.x, g.y, _style(p, g, ref), text, em, g.rot, static_extra=static_extra, on_tags=on_tags)
    return ev


def build_ass(p: dict, words: list[dict], W: int, H: int, hold_until: float | None = None, scale: float = 1.0) -> str:
    if scale != 1.0:
        p = dict(p)
        for k in ("size", "outline", "shadow", "depth", "glow"):
            p[k] = p[k] * scale
        p["maxWidth"] = min(0.94, p["maxWidth"] * 1.05)
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        "Style: CP,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    chunks = chunk_words(words, int(p["maxWords"]))
    lines = []
    for i, ch in enumerate(chunks):
        nxt = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else hold_until
        if nxt is not None and i + 1 == len(chunks) and hold_until is not None:
            ch = [dict(w) for w in ch]
            ch[-1]["end"] = max(ch[-1]["end"], hold_until)
        lines += events_for_chunk(p, ch, W, H, end_cap=nxt)
    return head + "\n".join(lines) + "\n"

# ---------------------------------------------------------------- rendering
def _fontsdir_arg() -> str:
    d = str(FONT_DIR).replace(BS, "/")
    return d.replace(":", BS + ":", 1)


def render(ass_text: str, out_path: Path, W: int, H: int, fps: float, duration: float, progress=None,
           frames: bool = False, background: Path | None = None, stickers: list[dict] | None = None) -> Path:
    """Render ASS to a transparent overlay (or preview frames). stickers: images composited on top, each
    {"png", "x", "y", "t0", "t1"} (centre position, seconds); they fade in with a small rise and fade out."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ass_file = out_path.with_suffix(".ass") if not frames else out_path / "captions.ass"
    if frames:
        out_path.mkdir(parents=True, exist_ok=True)
    ass_file.write_text(ass_text, "utf-8-sig")
    vf = f"ass={ass_file.name}:fontsdir='{_fontsdir_arg()}':alpha=1"
    if background is not None:
        inp = ["-loop", "1", "-framerate", str(fps), "-t", f"{duration:.3f}", "-i", str(background)]
        vf = f"format=rgba,ass={ass_file.name}:fontsdir='{_fontsdir_arg()}'"
    else:
        inp = ["-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r={fps}:d={duration:.3f},format=yuva444p10le"]
    graph = ["-vf", vf]
    if stickers:
        from PIL import Image
        parts, last = [f"[0:v]{vf}[b0]"], "b0"
        for i, st in enumerate(stickers, 1):
            w, h = Image.open(st["png"]).size
            t0, t1 = float(st["t0"]), float(st["t1"])
            inp += ["-loop", "1", "-framerate", str(fps), "-t", f"{duration:.3f}", "-i", str(st["png"])]
            parts.append(f"[{i}:v]format=rgba,fade=in:st={t0:.3f}:d=0.15:alpha=1,"
                         f"fade=out:st={max(t0, t1 - 0.15):.3f}:d=0.15:alpha=1[s{i}]")
            x, y = st["x"] - w / 2, st["y"] - h / 2
            parts.append(f"[{last}][s{i}]overlay=x={x:.1f}:y='{y:.1f}+{h * 0.35:.1f}*max(0,1-(t-{t0:.3f})/0.22)'"
                         f":enable='between(t,{t0:.3f},{t1:.3f})':format=auto[b{i}]")
            last = f"b{i}"
        fin = "format=yuva444p10le" if background is None else "format=rgb24"
        parts.append(f"[{last}]{fin}[out]")
        graph = ["-filter_complex", ";".join(parts), "-map", "[out]"]
    if frames:
        outs = [*graph, "-q:v", "3", "frame_%02d.jpg"] if background is not None else [*graph, "frame_%02d.png"]
    else:
        # QuickTime Animation (RGBA, lossless). ProRes 4444's alpha came out with black blocks left of the
        # graphics in Premiere (Adobe's decoder reads the start of each alpha row differently from ffmpeg).
        outs = [*graph, "-c:v", "qtrle", "-pix_fmt", "argb", out_path.name]
    args = [audio.FFMPEG, "-nostdin", "-y", *inp, *outs, "-progress", "pipe:1", "-nostats"]
    proc = subprocess.Popen(args, cwd=str(ass_file.parent), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace", creationflags=audio.NOWINDOW)
    tail: list[str] = []
    for line in proc.stdout:
        tail = (tail + [line])[-15:]
        m = re.match(r"out_time_ms=(\d+)", line)
        if m and progress and duration > 0:
            progress(min(0.99, int(m.group(1)) / 1e6 / duration))
    if proc.wait() != 0:
        raise RuntimeError("Caption render failed: " + "".join(tail)[-600:])
    return out_path


# ---------------------------------------------------------------- previews
PREVIEW_W, PREVIEW_H, PREVIEW_FPS, PREVIEW_DUR = 480, 250, 12, 2.6
PREVIEW_DIR = CACHE_DIR / "previews"


def checkerboard() -> Path:
    p = PREVIEW_DIR / "checker.png"
    if not p.exists():
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (PREVIEW_W, PREVIEW_H), (38, 40, 52))
        px = img.load()
        s = 16
        for y in range(PREVIEW_H):
            for x in range(PREVIEW_W):
                if (x // s + y // s) % 2:
                    px[x, y] = (48, 51, 66)
        img.save(p)
    return p


def sample_words(text: str) -> list[dict]:
    ws, t = [], 0.15
    for w in text.split():
        ws.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.27
    return ws


@lru_cache(maxsize=1)
def _code_hash() -> str:
    """Previews are cached; any change to this renderer invalidates them."""
    return hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:8]


def preview_frames(preset_id: str, preset: dict) -> Path:
    p = resolve(preset)
    digest = hashlib.sha1((json.dumps(preset, sort_keys=True) + _code_hash()).encode()).hexdigest()[:10]
    key = re.sub(r"\W", "_", preset_id) + "-" + digest
    d = PREVIEW_DIR / key
    if (d / "frame_01.jpg").exists():
        return d
    words = sample_words(p["sample"])
    # previews show one chunk with everything in it
    pp = dict(p)
    pp["maxWords"] = max(p["maxWords"], len(words)) if p["layout"] != "one" else p["maxWords"]
    pp["y"] = 0.5
    ass = build_ass(pp, words, PREVIEW_W, PREVIEW_H, hold_until=PREVIEW_DUR - 0.05, scale=2.5)
    render(ass, d, PREVIEW_W, PREVIEW_H, PREVIEW_FPS, PREVIEW_DUR, frames=True, background=checkerboard())
    return d


USER_PRESETS = APP_DIR / "presets.json"
