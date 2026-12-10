"""Animated graphics library: original overlay templates (lower thirds, buttons, arrows, countdowns...).

Each template is drawn with ASS (the same libass renderer as the animated captions) and rendered to a transparent
ProRes 4444 overlay at the sequence's size, so it drops onto the timeline like any clip. Every template has text /
colour fields the editor can change before placing it.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from pathlib import Path

from . import captions_fx as fx
from .captions_fx import BS, ass_color, esc

# ---------------------------------------------------------------- catalog
TEMPLATES: list[dict] = [
    {"id": "lower-third", "name": "Lower third", "group": "Titles", "dur": 5.0,
     "fields": {"name": "Alex Rivera", "title": "Head Chef, Sunrise Cafe", "color": "#FF3B5C"}},
    {"id": "title-card", "name": "Title card", "group": "Titles", "dur": 3.5,
     "fields": {"title": "CHAPTER ONE", "subtitle": "How it all started", "color": "#FFD60A"}},
    {"id": "breaking", "name": "Breaking banner", "group": "Titles", "dur": 5.0,
     "fields": {"label": "BREAKING", "text": "Something big just happened", "color": "#E5262E"}},
    {"id": "subscribe", "name": "Subscribe button", "group": "Social", "dur": 3.5,
     "fields": {"text": "SUBSCRIBE", "done": "SUBSCRIBED", "color": "#FF0033"}},
    {"id": "like-share", "name": "Like · Comment · Share", "group": "Social", "dur": 3.5,
     "fields": {"a": "LIKE", "b": "COMMENT", "c": "SHARE", "color": "#2D8CFF"}},
    {"id": "handle", "name": "Social handle", "group": "Social", "dur": 4.0,
     "fields": {"text": "@yourchannel", "color": "#C13584"}},
    {"id": "cta", "name": "Call to action", "group": "Social", "dur": 3.5,
     "fields": {"text": "LINK IN BIO", "color": "#00C2A8"}},
    {"id": "arrow", "name": "Pointing arrow", "group": "Callouts", "dur": 3.0,
     "fields": {"label": "LOOK HERE", "color": "#FFD60A"}},
    {"id": "circle", "name": "Circle highlight", "group": "Callouts", "dur": 2.5, "fields": {"color": "#FF3B30"}},
    {"id": "callout", "name": "Callout box", "group": "Callouts", "dur": 3.5,
     "fields": {"text": "Pro tip: save this!", "color": "#FFFFFF"}},
    {"id": "sticker", "name": "\"New\" sticker", "group": "Callouts", "dur": 3.0,
     "fields": {"text": "NEW", "color": "#FF2D95"}},
    {"id": "countdown", "name": "Countdown 3-2-1", "group": "Timing", "dur": 3.0, "fields": {"color": "#FFFFFF"}},
    {"id": "wait", "name": "Wait for it…", "group": "Timing", "dur": 3.0,
     "fields": {"text": "WAIT FOR IT", "color": "#FFFFFF"}},
    {"id": "progress", "name": "Progress bar", "group": "Timing", "dur": 10.0, "fields": {"color": "#FFD60A"}},
    {"id": "hook", "name": "Hook title", "group": "Titles", "dur": 3.0,
     "fields": {"text": "You won't believe this biryani", "color": "#FFD60A"}},
    {"id": "quote", "name": "Quote card", "group": "Titles", "dur": 5.0,
     "fields": {"text": "Cook with love, serve with pride.", "author": "— Alex", "color": "#FF7A1A"}},
    {"id": "stat", "name": "Big number", "group": "Titles", "dur": 3.5,
     "fields": {"number": "1000", "suffix": "+", "label": "HAPPY CUSTOMERS", "color": "#FFD60A"}},
    {"id": "location", "name": "Location pin", "group": "Titles", "dur": 4.0,
     "fields": {"place": "Sunrise Cafe", "sub": "Your City", "color": "#FF3B30"}},
    {"id": "chapter-tag", "name": "Chapter tag", "group": "Titles", "dur": 3.5,
     "fields": {"number": "01", "text": "THE BEGINNING", "color": "#FF7A1A"}},
    {"id": "follow", "name": "Follow button", "group": "Social", "dur": 3.5,
     "fields": {"handle": "@yourchannel", "text": "FOLLOW", "color": "#FF2D55"}},
    {"id": "comment", "name": "Comment bubble", "group": "Social", "dur": 4.0,
     "fields": {"user": "@viewer", "text": "This looks so tasty!", "color": "#FFFFFF"}},
    {"id": "rating", "name": "5-star rating", "group": "Social", "dur": 3.0, "fields": {"label": "MUST TRY", "color": "#FFC23D"}},
    {"id": "swipe-up", "name": "Swipe up", "group": "Social", "dur": 3.0, "fields": {"text": "SWIPE UP", "color": "#FFFFFF"}},
    {"id": "underline", "name": "Brush underline", "group": "Callouts", "dur": 3.0,
     "fields": {"text": "THIS IS IMPORTANT", "color": "#FF7A1A"}},
    {"id": "checklist", "name": "Checklist", "group": "Callouts", "dur": 4.5,
     "fields": {"a": "Fresh ingredients", "b": "Slow cooked", "c": "Served hot", "color": "#34C759"}},
    {"id": "vs", "name": "Versus split", "group": "Callouts", "dur": 3.5,
     "fields": {"a": "SPICY", "b": "CREAMY", "color": "#FF3B30", "color2": "#2D8CFF"}},
    {"id": "price", "name": "Price tag", "group": "Callouts", "dur": 3.5,
     "fields": {"price": "₹299", "label": "ONLY", "color": "#FFD60A"}},
]
BY_ID = {t["id"]: t for t in TEMPLATES}


# ---------------------------------------------------------------- drawing helpers
def _fs(font: str, em: float) -> float:
    return em / fx.font_metrics(font)["em"]


def _text(t0, t1, x, y, em, font, color, txt, layer=5, an=5, extra="", bord=0.0, shad=True):
    fs = _fs(font, em)
    tags = (f"{BS}an{an}{BS}pos({x:.1f},{y:.1f}){BS}fn{fx.FONTS[font][0]}{BS}fs{fs:.1f}{BS}b0{BS}c{ass_color(color)}"
            f"{BS}bord{bord:.1f}{BS}3c&H000000&{BS}shad0{extra}")
    out = []
    if shad:
        out.append(fx._dl(layer - 1, t0, t1, tags.replace(f"{BS}c{ass_color(color)}", f"{BS}c&H000000&")
                          .replace(f"{BS}pos({x:.1f},{y:.1f})", f"{BS}pos({x + em * 0.03:.1f},{y + em * 0.06:.1f})")
                          + f"{BS}alpha&H90&{BS}blur{em * 0.08:.1f}", esc(txt)))
    out.append(fx._dl(layer, t0, t1, tags, esc(txt)))
    return out


def _shape(t0, t1, x, y, draw, color, layer=2, an=7, extra="", alpha="00"):
    return fx._dl(layer, t0, t1, f"{BS}an{an}{BS}pos({x:.1f},{y:.1f}){BS}p1{BS}bord0{BS}shad0"
                                 f"{BS}c{ass_color(color)}{BS}alpha&H{alpha}&{extra}", draw)


def _tw(font, em, txt):
    return fx.em_width(font, em, txt)


def _pop(ms=260, over=112):
    return f"{BS}fscx0{BS}fscy0{BS}t(0,{int(ms * 0.65)},{BS}fscx{over}{BS}fscy{over}){BS}t({int(ms * 0.65)},{ms},{BS}fscx100{BS}fscy100)"


def _out(D, ms=220):
    end = int(D * 1000)
    return f"{BS}t({end - ms},{end},{BS}fscx0{BS}fscy0)"


def _fadeout(D, ms=250):
    end = int(D * 1000)
    return f"{BS}fad(0,{ms})" if end > ms else ""


def _poly(pts):
    return "m " + " l ".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def _ellipse(rx, ry, n=48):
    return _poly([(rx + rx * math.cos(2 * math.pi * k / n), ry + ry * math.sin(2 * math.pi * k / n)) for k in range(n)])


# ---------------------------------------------------------------- templates
def _events(tid: str, f: dict, W: int, H: int, D: float) -> list[str]:
    u = min(W, H) / 1080 * (1.25 if H > W * 1.2 else 1.0)  # size unit; bigger on vertical video
    c = f.get("color", "#FFFFFF")
    ev: list[str] = []
    if tid == "lower-third":
        em1, em2 = 64 * u, 38 * u
        x0, y0 = W * 0.06, H * 0.78
        w1 = _tw("poppins-black", em1, f["name"]) + 60 * u
        w2 = _tw("poppins-semi", em2, f["title"]) + 44 * u
        h1, h2 = em1 * 1.15, em2 * 1.35
        grow = f"{BS}fscx0{BS}t(0,350,0.5,{BS}fscx100)"
        shrink = f"{BS}t({int(D * 1000) - 350},{int(D * 1000)},2,{BS}fscx0)"
        ev.append(_shape(0, D, x0, y0, fx._rrect(14 * u, h1 + h2, 3 * u), c, 3, 7, f"{BS}fscy0{BS}t(0,250,{BS}fscy100)" + shrink))
        ev.append(_shape(0.1, D, x0 + 14 * u, y0, fx._rrect(w1, h1, 0), "#111111", 2, 7, grow + shrink, "10"))
        ev.append(_shape(0.25, D, x0 + 14 * u, y0 + h1, fx._rrect(w2, h2, 0), c, 2, 7, grow + shrink))
        clipA = f"{BS}clip({x0:.0f},{y0:.0f},{W:.0f},{y0 + h1:.0f})"
        ev += _text(0.3, D - 0.25, x0 + 44 * u, y0 + h1 / 2, em1, "poppins-black", "#FFFFFF", f["name"], 6, 4,
                    clipA + f"{BS}fad(200,200)", shad=False)
        ev += _text(0.45, D - 0.25, x0 + 36 * u, y0 + h1 + h2 / 2, em2, "poppins-semi", "#111111", f["title"], 6, 4,
                    f"{BS}fad(200,200)", shad=False)
    elif tid == "title-card":
        em1, em2 = 150 * u, 46 * u
        cx, cy = W / 2, H * 0.46
        ev += _text(0, D, cx, cy, em1, "anton", "#FFFFFF", f["title"], 6, 5,
                    f"{BS}fscx160{BS}fscy160{BS}blur8{BS}t(0,240,{BS}fscx100{BS}fscy100{BS}blur0){BS}fad(120,300)")
        bw = min(W * 0.8, _tw("anton", em1, f["title"]))
        ev.append(_shape(0.25, D, cx, cy + em1 * 0.5, fx._rrect(bw, 10 * u, 5 * u), c, 3, 8,
                         f"{BS}fscx0{BS}t(0,350,0.5,{BS}fscx100){BS}fad(0,300)"))
        ev += _text(0.45, D, cx, cy + em1 * 0.5 + em2 * 1.2, em2, "poppins-semi", "#FFFFFF", f["subtitle"], 6, 5,
                    f"{BS}fad(250,300)")
    elif tid == "breaking":
        em = 48 * u
        y = H * 0.82
        lw = _tw("poppins-black", em, f["label"]) + 50 * u
        h = em * 1.6
        ev.append(_shape(0, D, 0, y, fx._rrect(W, h, 0), "#FFFFFF", 2, 4, f"{BS}fscx0{BS}t(0,400,0.5,{BS}fscx100){BS}fad(0,250)"))
        ev.append(_shape(0, D, 0, y, fx._rrect(lw, h, 0), c, 3, 4, f"{BS}fscy0{BS}t(0,200,{BS}fscy100){BS}fad(0,250)"))
        ev += _text(0.15, D, lw / 2, y, em, "poppins-black", "#FFFFFF", f["label"], 6, 5, f"{BS}fad(150,250)", shad=False)
        # ticker: the text slides from the right edge across the white bar, shrunk to fit narrow frames
        room = W - lw - 60 * u
        tw = _tw("poppins-semi", em, f["text"])
        tem = em * min(1.0, room / max(1.0, tw))
        ev.append(fx._dl(6, 0.35, D, f"{BS}an4{BS}move({W:.0f},{y:.1f},{lw + 30 * u:.1f},{y:.1f},0,700)"
                                     f"{BS}fn{fx.FONTS['poppins-semi'][0]}{BS}fs{_fs('poppins-semi', tem):.1f}{BS}bord0{BS}shad0"
                                     f"{BS}c&H111111&{BS}clip({lw:.0f},0,{W},{H}){BS}fad(0,250)", esc(f["text"])))
        _ = tw
    elif tid == "subscribe":
        em = 54 * u
        cx, cy = W / 2, H * 0.8
        bw, bh = _tw("poppins-black", em, f["text"]) + 90 * u, em * 1.9
        click = 1.4
        ev.append(_shape(0, click, cx, cy, fx._rrect(bw, bh, bh / 2), c, 2, 5, _pop()))
        ev += _text(0, click, cx, cy, em, "poppins-black", "#FFFFFF", f["text"], 6, 5, _pop(), shad=False)
        dw = _tw("poppins-black", em, f["done"]) + 90 * u
        ev.append(_shape(click, D, cx, cy, fx._rrect(dw, bh, bh / 2), "#3A3A3A", 2, 5,
                         f"{BS}fscx92{BS}fscy92{BS}t(0,120,{BS}fscx100{BS}fscy100)" + _out(D - click)))
        ev += _text(click, D, cx, cy, em, "poppins-black", "#DDDDDD", f["done"], 6, 5, _out(D - click), shad=False)
        # cursor: white dot that glides in and clicks
        cur = _ellipse(14 * u, 14 * u)
        ev.append(fx._dl(8, 0.5, click + 0.4, f"{BS}an5{BS}move({cx + bw * 0.9:.1f},{cy + bh * 1.6:.1f},{cx + bw * 0.25:.1f},{cy + 4 * u:.1f},0,800)"
                                                f"{BS}p1{BS}bord{3 * u:.1f}{BS}3c&H000000&{BS}shad0{BS}c&HFFFFFF&"
                                                f"{BS}t(850,950,{BS}fscx70{BS}fscy70){BS}t(950,1050,{BS}fscx100{BS}fscy100){BS}fad(150,200)", cur))
    elif tid == "like-share":
        em = 44 * u
        items = [f["a"], f["b"], f["c"]]
        widths = [_tw("poppins-black", em, t) + 64 * u for t in items]
        gap = 24 * u
        x = W / 2 - (sum(widths) + gap * 2) / 2
        cy = H * 0.82
        for k, (t, w) in enumerate(zip(items, widths)):
            t0 = 0.15 + k * 0.3
            col = c if k == 0 else ("#FFFFFF" if k == 1 else "#FFD60A")
            txt_col = "#FFFFFF" if k == 0 else "#111111"
            ev.append(_shape(t0, D, x + w / 2, cy, fx._rrect(w, em * 1.8, em * 0.9), col, 2, 5, _pop() + _out(D - t0)))
            ev += _text(t0, D, x + w / 2, cy, em, "poppins-black", txt_col, t, 6, 5, _pop() + _out(D - t0), shad=False)
            x += w + gap
    elif tid == "handle":
        em = 50 * u
        x0, y0 = W * 0.06, H * 0.12
        h = em * 1.8
        w = _tw("poppins-black", em, f["text"]) + h + 50 * u
        ev.append(_shape(0, D, x0, y0, fx._rrect(w, h, h / 2), "#FFFFFF", 2, 4,
                         f"{BS}fscx0{BS}t(0,350,0.5,{BS}fscx100)" + f"{BS}t({int(D * 1000) - 300},{int(D * 1000)},2,{BS}fscx0)"))
        ev.append(_shape(0.1, D, x0 + 6 * u + h / 2 - 3 * u, y0, _ellipse(h / 2 - 6 * u, h / 2 - 6 * u), c, 3, 5, _pop() + _out(D - 0.1)))
        ev += _text(0.1, D, x0 + 6 * u + h / 2 - 3 * u, y0, em * 0.9, "poppins-black", "#FFFFFF", "@", 6, 5, _pop() + _out(D - 0.1), shad=False)
        ev += _text(0.35, D - 0.2, x0 + h + 14 * u, y0, em, "poppins-black", "#111111", f["text"], 6, 4, f"{BS}fad(200,150)", shad=False)
    elif tid == "cta":
        em = 56 * u
        cx, cy = W / 2, H * 0.84
        w, h = _tw("poppins-black", em, f["text"]) + 100 * u, em * 1.9
        mv = f"{BS}move({cx:.1f},{H + h:.1f},{cx:.1f},{cy:.1f},0,420)"
        ev.append(fx._dl(2, 0, D, f"{BS}an5{mv}{BS}p1{BS}bord0{BS}shad0{BS}c{ass_color(c)}{_fadeout(D)}", fx._rrect(w, h, h / 2)))
        ev.append(fx._dl(6, 0, D, f"{BS}an5{mv}{BS}fn{fx.FONTS['poppins-black'][0]}{BS}fs{_fs('poppins-black', em):.1f}"
                                  f"{BS}bord0{BS}shad0{BS}c&HFFFFFF&{_fadeout(D)}", esc(f["text"])))
        # bouncing chevron under it
        ch = _poly([(0, 0), (40 * u, 0), (20 * u, 26 * u)])
        for k in range(int(D / 0.5)):
            t0 = 0.5 + k * 0.5
            if t0 + 0.5 > D:
                break
            ev.append(fx._dl(3, t0, t0 + 0.5, f"{BS}an5{BS}move({cx:.1f},{cy + h * 0.85:.1f},{cx:.1f},{cy + h * 1.05:.1f})"
                                              f"{BS}p1{BS}bord0{BS}shad0{BS}c&HFFFFFF&{BS}fad(80,80)", ch))
    elif tid == "arrow":
        em = 52 * u
        cx, cy = W * 0.5, H * 0.42
        L, T = 170 * u, 34 * u
        arrow = _poly([(0, 0), (T, 0), (T, L), (T * 2, L), (T / 2, L + T * 2), (-T, L), (0, L)])
        for k in range(int(D / 0.6) + 1):
            t0 = k * 0.6
            if t0 >= D:
                break
            t1 = min(D, t0 + 0.6)
            ev.append(fx._dl(3, t0, t1, f"{BS}an2{BS}move({cx:.1f},{cy:.1f},{cx:.1f},{cy + 40 * u:.1f},0,300)"
                                        f"{BS}t(300,600,{BS}fscx100){BS}p1{BS}bord{5 * u:.1f}{BS}3c&H000000&{BS}shad0"
                                        f"{BS}c{ass_color(c)}" + (f"{BS}fad(150,0)" if k == 0 else ""), arrow))
        ev += _text(0, D, cx, cy - L - T * 2 - em * 0.4, em, "poppins-black", c, f["label"], 6, 5,
                    _pop() + _out(D), bord=4 * u)
    elif tid == "circle":
        rx, ry = 230 * u, 150 * u
        ring = _ellipse(rx, ry)
        pulse = "".join(f"{BS}t({600 + k * 700},{950 + k * 700},{BS}fscx108{BS}fscy108){BS}t({950 + k * 700},{1300 + k * 700},{BS}fscx100{BS}fscy100)"
                        for k in range(int(D)))
        ev.append(fx._dl(3, 0, D, f"{BS}an5{BS}pos({W / 2:.1f},{H / 2:.1f}){BS}p1{BS}1a&HFF&{BS}bord{12 * u:.1f}"
                                  f"{BS}3c{ass_color(c)}{BS}shad0" + _pop(320, 115) + pulse + _out(D), ring))
    elif tid == "callout":
        em = 46 * u
        w = _tw("poppins-black", em, f["text"]) + 80 * u
        h = em * 2.1
        cx, cy = W * 0.5, H * 0.3
        tail = _poly([(w * 0.3, h - 2), (w * 0.3 + 46 * u, h - 2), (w * 0.3 + 10 * u, h + 40 * u)])
        ev.append(fx._dl(2, 0, D, f"{BS}an7{BS}pos({cx - w / 2:.1f},{cy - h / 2:.1f}){BS}org({cx:.1f},{cy:.1f}){BS}p1{BS}bord0{BS}shad0"
                                  f"{BS}c{ass_color(c)}" + _pop() + _out(D), fx._rrect(w, h, 26 * u) + " " + tail))
        txt = "#111111" if c.upper() in ("#FFFFFF", "#FFD60A", "#FFF") else "#FFFFFF"
        ev += _text(0, D, cx, cy, em, "poppins-black", txt, f["text"], 6, 5, _pop() + _out(D), shad=False)
    elif tid == "sticker":
        em = 70 * u
        r1, r2, n = 150 * u, 118 * u, 14
        star = _poly([(r1 + (r1 if k % 2 == 0 else r2) * math.cos(math.pi * k / n), r1 + (r1 if k % 2 == 0 else r2) * math.sin(math.pi * k / n)) for k in range(2 * n)])
        cx, cy = W * 0.78, H * 0.2
        spin = f"{BS}frz-12{BS}t(0,{int(D * 1000)},{BS}frz18)"
        ev.append(fx._dl(2, 0, D, f"{BS}an5{BS}pos({cx:.1f},{cy:.1f}){BS}p1{BS}bord{5 * u:.1f}{BS}3c&HFFFFFF&{BS}shad0"
                                  f"{BS}c{ass_color(c)}" + _pop(300, 120) + spin + _out(D), star))
        ev += _text(0, D, cx, cy, em, "lilita", "#FFFFFF", f["text"], 6, 5, _pop(300, 120) + f"{BS}frz-12" + _out(D))
    elif tid == "countdown":
        em = 380 * u
        for k, num in enumerate(("3", "2", "1")):
            t0 = k * D / 3
            t1 = t0 + D / 3
            ev += _text(t0, t1, W / 2, H / 2, em, "anton", c, num, 6, 5,
                        f"{BS}fscx180{BS}fscy180{BS}t(0,260,{BS}fscx100{BS}fscy100){BS}fad(60,200)")
            ev.append(_shape(t0, t1, W / 2, H / 2, _ellipse(em * 0.62, em * 0.62), c, 2, 5,
                             f"{BS}1a&HFF&{BS}bord{10 * u:.1f}{BS}3c{ass_color(c)}{BS}fscx60{BS}fscy60"
                             f"{BS}t(0,{int(D / 3 * 1000)},{BS}fscx110{BS}fscy110{BS}3a&HFF&)"))
    elif tid == "wait":
        em = 96 * u
        ev += _text(0, D, W / 2, H * 0.5, em, "anton", c, f["text"], 6, 5,
                    _pop() + "".join(f"{BS}t({400 + k * 500},{650 + k * 500},{BS}fscx106{BS}fscy106){BS}t({650 + k * 500},{900 + k * 500},{BS}fscx100{BS}fscy100)"
                                     for k in range(int(D * 2))) + _out(D), bord=4 * u)
        dot = _ellipse(12 * u, 12 * u)
        base_x = W / 2 - 50 * u
        for k in range(3):
            t0 = 0.5 + k * 0.35
            if t0 < D:
                ev.append(_shape(t0, D, base_x + k * 50 * u, H * 0.5 + em * 0.75, dot, c, 3, 5, _pop(200) + _out(D - t0)))
    elif tid == "hook":
        em = 72 * u
        cx, y = W / 2, H * 0.17
        maxw = W * 0.82
        lines, cur = [], ""
        for w in str(f["text"]).split():  # wrap to the frame width
            cand = (cur + " " + w).strip()
            if cur and _tw("poppins-black", em, cand.upper()) > maxw - 60 * u:
                lines.append(cur); cur = w
            else:
                cur = cand
        lines.append(cur)
        lh = em * 1.3
        for k, ln in enumerate(lines[:3]):
            t0 = 0.08 * k
            lw = _tw("poppins-black", em, ln.upper()) + 50 * u
            yy = y + k * (lh + 10 * u)
            ev.append(_shape(t0, D, cx, yy, fx._rrect(lw, lh, 14 * u), c if k % 2 == 0 else "#FFFFFF", 3, 8,
                             f"{BS}frz{-2 if k % 2 == 0 else 1.5}" + _pop(280, 115) + _out(D - t0)))
            ev += _text(t0 + 0.05, D, cx, yy + lh / 2, em, "poppins-black", "#111111", ln.upper(), 6, 5,
                        f"{BS}frz{-2 if k % 2 == 0 else 1.5}" + _pop(280, 115) + _out(D - t0 - 0.05), shad=False)
    elif tid == "quote":
        em, ema = 58 * u, 34 * u
        cx, cy = W / 2, H * 0.45
        bw = min(W * 0.84, _tw("poppins-semi", em, f["text"]) + 120 * u)
        lines = 1 if _tw("poppins-semi", em, f["text"]) < W * 0.72 else 2
        bh = em * 1.35 * lines + ema * 2.2 + 80 * u
        ev.append(_shape(0, D, cx, cy, fx._rrect(bw, bh, 28 * u), "#101010", 2, 5,
                         f"{BS}fscx70{BS}fscy70{BS}t(0,300,{BS}fscx100{BS}fscy100){BS}fad(200,250)", "28"))
        ev.append(_shape(0.1, D, cx, cy - bh / 2, _ellipse(46 * u, 46 * u), c, 4, 5, _pop(300) + _fadeout(D)))
        ev += _text(0.1, D, cx, cy - bh / 2 + 22 * u, 120 * u, "georgia", "#FFFFFF", "“", 6, 5,
                    _pop(300) + _fadeout(D), shad=False)
        ev.append(fx._dl(6, 0.25, D, f"{BS}an5{BS}pos({cx:.1f},{cy - ema * 0.6:.1f}){BS}q0{BS}fn{fx.FONTS['poppins-semi'][0]}"
                         f"{BS}fs{_fs('poppins-semi', em):.1f}{BS}c&HFFFFFF&{BS}bord0{BS}shad0{BS}fad(250,250)"
                         f"{BS}clip(0,0,{W},{H})", esc(f["text"])))
        ev += _text(0.6, D, cx, cy + bh / 2 - ema * 1.3, ema, "poppins-med", c, f["author"], 6, 5, f"{BS}fad(250,250)", shad=False)
    elif tid == "stat":
        em, eml = 190 * u, 44 * u
        cx, cy = W / 2, H * 0.45
        digits = re.sub(r"[^0-9]", "", f["number"]) or "0"
        target = int(digits)
        steps = 18
        for k in range(steps + 1):  # count up over 0.9 s
            t0 = k * 0.05
            t1 = D if k == steps else (k + 1) * 0.05
            val = f["number"].replace(digits, str(round(target * (1 - (1 - k / steps) ** 3))))
            ev += _text(t0, t1, cx, cy, em, "anton", c, val + f["suffix"], 6, 5,
                        (f"{BS}fscx80{BS}fscy80{BS}t(0,200,{BS}fscx100{BS}fscy100)" if k == 0 else "")
                        + (_fadeout(D - t0) if k == steps else ""), shad=k == steps)
        ev += _text(0.5, D, cx, cy + em * 0.62, eml, "poppins-black", "#FFFFFF", f["label"], 6, 5, f"{BS}fad(250,250)")
    elif tid == "location":
        em1, em2 = 54 * u, 34 * u
        x0, y0 = W * 0.07, H * 0.12
        pin = f"m {22 * u:.1f} {64 * u:.1f} " + " ".join(f"l {22 * u + 24 * u * math.cos(a):.1f} {24 * u + 24 * u * math.sin(a):.1f}"
                                    for a in [math.pi * (0.75 + k / 16) for k in range(25)]) + f" l {22 * u:.1f} {64 * u:.1f}"
        ev.append(_shape(0, D, x0, y0 - 10 * u, pin, c, 4, 7, f"{BS}fscy0{BS}t(0,300,0.4,{BS}fscy100){BS}fad(0,250)"))
        ev.append(_shape(0.1, D, x0 + 12 * u, y0 + 4 * u, _ellipse(10 * u, 10 * u), "#FFFFFF", 5, 7, _pop(220) + f"{BS}fad(0,250)"))
        ev += _text(0.25, D, x0 + 70 * u, y0 + 18 * u, em1, "poppins-black", "#FFFFFF", f["place"], 6, 4,
                    f"{BS}clip({x0 + 60 * u:.0f},0,{W},{H}){BS}fscx0{BS}t(0,300,{BS}fscx100){BS}fad(0,250)")
        ev += _text(0.45, D, x0 + 72 * u, y0 + 18 * u + em1 * 0.95, em2, "poppins-med", "#FFFFFF", f["sub"], 6, 4, f"{BS}fad(250,250)")
    elif tid == "chapter-tag":
        em1, em2 = 46 * u, 40 * u
        x0, y0 = W * 0.06, H * 0.08
        nw = _tw("anton", em1, f["number"]) + 36 * u
        tw = _tw("poppins-black", em2, f["text"]) + 44 * u
        h = em1 * 1.4
        ev.append(_shape(0, D, x0, y0, fx._rrect(nw, h, 10 * u), c, 3, 7, _pop(240) + _out(D)))
        ev += _text(0.05, D, x0 + nw / 2, y0 + h / 2, em1, "anton", "#111111", f["number"], 6, 5, _pop(240) + _out(D), shad=False)
        ev.append(_shape(0.15, D, x0 + nw + 8 * u, y0, fx._rrect(tw, h, 10 * u), "#111111", 2, 7,
                         f"{BS}fscx0{BS}t(0,300,0.5,{BS}fscx100)" + _out(D - 0.15), "20"))
        ev += _text(0.3, D - 0.2, x0 + nw + 8 * u + 22 * u, y0 + h / 2, em2, "poppins-black", "#FFFFFF", f["text"], 6, 4,
                    f"{BS}fad(200,150)", shad=False)
    elif tid == "follow":
        em = 44 * u
        cx, cy = W / 2, H * 0.72
        hw = _tw("poppins-semi", em, f["handle"])
        bw = _tw("poppins-black", em, f["text"]) + 60 * u
        h = em * 1.7
        total = 64 * u + 16 * u + hw + 24 * u + bw
        x0 = cx - total / 2
        ev.append(_shape(0, D, x0 - 20 * u, cy - h / 2 - 12 * u, fx._rrect(total + 40 * u, h + 24 * u, (h + 24 * u) / 2),
                         "#FFFFFF", 2, 7, _pop(300) + _out(D), "10"))
        ev.append(_shape(0.1, D, x0, cy - 32 * u, _ellipse(32 * u, 32 * u), c, 3, 7, _pop(260) + _out(D - 0.1)))
        ev += _text(0.15, D, x0 + 32 * u, cy, em * 0.9, "poppins-black", "#FFFFFF", f["handle"][1:2].upper() or "@", 6, 5,
                    _pop(260) + _out(D - 0.15), shad=False)
        ev += _text(0.2, D, x0 + 80 * u, cy, em, "poppins-semi", "#111111", f["handle"], 6, 4, f"{BS}fad(200,200)", shad=False)
        bx = x0 + 80 * u + hw + 24 * u
        ev.append(_shape(0.3, 1.3, bx, cy - h / 2, fx._rrect(bw, h, h / 2), c, 3, 7, _pop(240)))
        ev += _text(0.3, 1.3, bx + bw / 2, cy, em, "poppins-black", "#FFFFFF", f["text"], 6, 5, _pop(240), shad=False)
        ev.append(_shape(1.3, D, bx, cy - h / 2, fx._rrect(bw, h, h / 2), "#DDDDDD", 3, 7, _out(D - 1.3)))
        ev += _text(1.3, D, bx + bw / 2, cy, em, "poppins-black", "#555555", "✓ " + f["text"].title() + "ing"
                    if f["text"].upper() == "FOLLOW" else "✓", 6, 5, f"{BS}fscx120{BS}fscy120{BS}t(0,150,{BS}fscx100{BS}fscy100)" + _out(D - 1.3), shad=False)
    elif tid == "comment":
        emu, emt = 32 * u, 42 * u
        x0, y0 = W * 0.08, H * 0.62
        tw = min(W * 0.8, max(_tw("poppins-semi", emt, f["text"]), _tw("poppins-black", emu, f["user"])) + 70 * u)
        h = emu * 1.5 + emt * 1.6 + 30 * u
        ev.append(_shape(0, D, x0, y0, fx._rrect(tw, h, 26 * u), f.get("color", "#FFFFFF"), 2, 7,
                         f"{BS}org({x0:.0f},{y0 + h:.0f}){BS}fscx0{BS}fscy0{BS}t(0,260,{BS}fscx104{BS}fscy104){BS}t(260,360,{BS}fscx100{BS}fscy100)" + _out(D)))
        ev.append(_shape(0, D, x0 + 30 * u, y0 + h - 2 * u, _poly([(0, 0), (36 * u, 0), (0, 30 * u)]), f.get("color", "#FFFFFF"), 2, 7,
                         f"{BS}fad(150,200)"))
        ev += _text(0.25, D - 0.2, x0 + 34 * u, y0 + 20 * u + emu * 0.6, emu, "poppins-black", "#888888", f["user"], 6, 4, f"{BS}fad(150,150)", shad=False)
        ev += _text(0.35, D - 0.2, x0 + 34 * u, y0 + 20 * u + emu * 1.5 + emt * 0.7, emt, "poppins-semi", "#111111", f["text"], 6, 4,
                    f"{BS}fad(150,150)", shad=False)
    elif tid == "rating":
        r = 46 * u
        cx, cy = W / 2, H * 0.42
        star = _poly([(r + r * (1 if k % 2 == 0 else 0.45) * math.cos(-math.pi / 2 + k * math.pi / 5),
                       r + r * (1 if k % 2 == 0 else 0.45) * math.sin(-math.pi / 2 + k * math.pi / 5)) for k in range(10)])
        for k in range(5):
            t0 = 0.1 + k * 0.15
            ev.append(_shape(t0, D, cx + (k - 2) * 2.3 * r, cy, star, c, 4, 5, _pop(260, 130) + _out(D - t0)))
        ev += _text(0.9, D, cx, cy + r * 2.1, 50 * u, "poppins-black", "#FFFFFF", f["label"], 6, 5, f"{BS}fad(200,200)")
    elif tid == "swipe-up":
        em = 46 * u
        cx, cy = W / 2, H * 0.8
        chev = _poly([(0, 30 * u), (40 * u, -10 * u), (80 * u, 30 * u), (66 * u, 44 * u), (40 * u, 18 * u), (14 * u, 44 * u)])
        for k in range(2):
            ev.append(fx._dl(4, 0, D, f"{BS}an5{BS}move({cx:.1f},{cy - 40 * u - k * 46 * u:.1f},{cx:.1f},{cy - 70 * u - k * 46 * u:.1f},0,{int(D * 1000)})"
                                      f"{BS}p1{BS}bord0{BS}shad0{BS}c{ass_color(c)}{BS}fad(200,250)"
                                      + "".join(f"{BS}t({i * 500},{i * 500 + 250},{BS}alpha&H00&){BS}t({i * 500 + 250},{i * 500 + 500},{BS}alpha&H90&)" for i in range(int(D * 2))),
                             chev))
        ev += _text(0.1, D, cx, cy + 20 * u, em, "poppins-black", c, f["text"], 6, 5, f"{BS}fad(200,250)")
    elif tid == "underline":
        em = 70 * u
        cx, cy = W / 2, H * 0.5
        tw = _tw("poppins-black", em, f["text"])
        ev += _text(0, D, cx, cy, em, "poppins-black", "#FFFFFF", f["text"], 6, 5, _pop(260) + _out(D))
        stroke = _poly([(0, 10 * u), (tw * 0.3, 2 * u), (tw * 0.7, 6 * u), (tw + 20 * u, 0), (tw + 14 * u, 18 * u),
                        (tw * 0.7, 22 * u), (tw * 0.3, 20 * u), (6 * u, 26 * u)])
        ev.append(_shape(0.35, D, cx - tw / 2 - 10 * u, cy + em * 0.55, stroke, c, 4, 7,
                         f"{BS}clip({cx - tw / 2 - 10 * u:.0f},0,{cx - tw / 2 - 10 * u:.0f},{H})"
                         f"{BS}t(0,350,0.6,{BS}clip({cx - tw / 2 - 10 * u:.0f},0,{cx + tw / 2 + 30 * u:.0f},{H}))" + _fadeout(D - 0.35)))
    elif tid == "checklist":
        em = 50 * u
        x0, y0 = W * 0.12, H * 0.36
        box = fx._rrect(48 * u, 48 * u, 10 * u)
        tick = _poly([(8 * u, 26 * u), (20 * u, 38 * u), (42 * u, 10 * u), (46 * u, 15 * u), (20 * u, 46 * u), (4 * u, 30 * u)])
        for k, key in enumerate(("a", "b", "c")):
            y = y0 + k * em * 1.7
            t0 = 0.2 + k * 0.9
            ev.append(_shape(t0, D, x0, y, box, "#FFFFFF", 3, 7, _pop(220) + _out(D - t0), "20"))
            ev.append(_shape(t0 + 0.4, D, x0, y - 6 * u, tick, c, 5, 7, _pop(220, 130) + _out(D - t0 - 0.4)))
            ev += _text(t0 + 0.1, D, x0 + 72 * u, y + 24 * u, em, "poppins-black", "#FFFFFF", f[key], 6, 4,
                        f"{BS}fad(200,200)")
    elif tid == "vs":
        em = 96 * u
        c2 = f.get("color2", "#2D8CFF")
        ev.append(_shape(0, D, 0, 0, _poly([(0, 0), (W * 0.56, 0), (W * 0.44, H), (0, H)]), c, 2, 7,
                         f"{BS}move({-W * 0.6:.0f},0,0,0,0,300){BS}fad(0,250)", "40"))
        ev.append(_shape(0, D, 0, 0, _poly([(W * 0.56, 0), (W, 0), (W, H), (W * 0.44, H)]), c2, 2, 7,
                         f"{BS}move({W * 0.6:.0f},0,0,0,0,300){BS}fad(0,250)", "40"))
        ev += _text(0.25, D, W * 0.26, H * 0.5, em, "anton", "#FFFFFF", f["a"], 6, 5, _pop(260) + _out(D))
        ev += _text(0.35, D, W * 0.74, H * 0.5, em, "anton", "#FFFFFF", f["b"], 6, 5, _pop(260) + _out(D))
        ev.append(_shape(0.5, D, W / 2, H / 2, _ellipse(70 * u, 70 * u), "#111111", 5, 5, _pop(260, 125) + _out(D - 0.5)))
        ev += _text(0.55, D, W / 2, H / 2, 70 * u, "anton", "#FFFFFF", "VS", 7, 5, _pop(260, 125) + _out(D - 0.55), shad=False)
    elif tid == "price":
        em1, em2 = 110 * u, 36 * u
        cx, cy = W * 0.72, H * 0.3
        pw = _tw("anton", em1, f["price"]) + 90 * u
        ph = em1 * 1.25
        tag = _poly([(0, ph / 2), (40 * u, 0), (pw, 0), (pw, ph), (40 * u, ph)])
        ev.append(_shape(0, D, cx, cy, tag, c, 3, 5, f"{BS}frz-8{BS}fscx0{BS}fscy0{BS}t(0,260,{BS}fscx110{BS}fscy110){BS}t(260,360,{BS}fscx100{BS}fscy100)"
                         + "".join(f"{BS}t({500 + i * 700},{850 + i * 700},{BS}frz-4){BS}t({850 + i * 700},{1200 + i * 700},{BS}frz-8)" for i in range(int(D)))
                         + _out(D)))
        ev += _text(0.15, D, cx + 15 * u, cy, em1, "anton", "#111111", f["price"], 6, 5, f"{BS}frz-8" + _pop(260) + _out(D - 0.15), shad=False)
        ev += _text(0.3, D, cx - pw * 0.25, cy - ph * 0.62, em2, "poppins-black", "#FFFFFF", f["label"], 6, 5, f"{BS}frz-8{BS}fad(200,200)")
    elif tid == "progress":
        h = 16 * u
        y = H - h
        ev.append(_shape(0, D, 0, y, fx._rrect(W, h, 0), "#000000", 2, 7, "", "80"))
        ev.append(fx._dl(3, 0, D, f"{BS}an7{BS}pos(0,{y:.1f}){BS}p1{BS}bord0{BS}shad0{BS}c{ass_color(c)}"
                                  f"{BS}fscx0{BS}t(0,{int(D * 1000)},{BS}fscx100)", fx._rrect(W, h, 0)))
    return ev


def build_ass(tid: str, fields: dict, W: int, H: int, D: float) -> str:
    t = BY_ID[tid]
    f = {**t["fields"], **{k: v for k, v in (fields or {}).items() if v not in (None, "")}}
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        "Style: CP,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    return head + "\n".join(_events(tid, f, W, H, D)) + "\n"


def render(tid: str, fields: dict, W: int, H: int, fps: float, D: float | None, out_dir: Path) -> Path:
    if tid not in BY_ID:
        raise ValueError(f"Unknown graphic: {tid}")
    D = float(D or BY_ID[tid]["dur"])
    out = out_dir / f"graphic-{tid}-{int(time.time() * 1000)}.mov"
    fx.render(build_ass(tid, fields, W, H, D), out, W, H, fps, D)
    return out


def preview_frames(tid: str) -> Path:
    """Animated card preview (cached; re-made when this file changes)."""
    digest = hashlib.sha1(tid.encode() + Path(__file__).read_bytes()).hexdigest()[:10]
    d = fx.PREVIEW_DIR / f"gfx-{re.sub(r'[^\\w-]', '_', tid)}-{digest}"
    if (d / "frame_01.jpg").exists():
        return d
    W, H = fx.PREVIEW_W * 2, fx.PREVIEW_H * 2
    D = min(BY_ID[tid]["dur"], 3.0)
    fx.render(build_ass(tid, {}, W, H, D), d, W, H, fx.PREVIEW_FPS, D, frames=True,
              background=_checker(W, H))
    return d


def _checker(W: int, H: int) -> Path:
    from PIL import Image
    p = fx.PREVIEW_DIR / f"checker-{W}x{H}.png"
    if not p.exists():
        fx.PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (W, H), (38, 40, 52))
        px = img.load()
        for y in range(H):
            for x in range(W):
                if (x // 24 + y // 24) % 2:
                    px[x, y] = (48, 51, 66)
        img.save(p)
    return p


def catalog() -> list[dict]:
    return json.loads(json.dumps(TEMPLATES))
