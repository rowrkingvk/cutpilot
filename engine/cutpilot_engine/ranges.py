"""Time-range math shared by all tools. A range is (start, end) in seconds, end > start."""
from __future__ import annotations

from typing import Iterable

Range = tuple[float, float]
EPS = 1e-6


def normalize(ranges: Iterable[Range], gap: float = 0.0) -> list[Range]:
    """Sort, drop empty ranges, merge overlapping or touching (within `gap`) ranges."""
    rs = sorted((float(a), float(b)) for a, b in ranges if b - a > EPS)
    out: list[Range] = []
    for a, b in rs:
        if out and a <= out[-1][1] + gap + EPS:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def invert(ranges: Iterable[Range], start: float, end: float) -> list[Range]:
    """Complement of `ranges` inside [start, end]."""
    out: list[Range] = []
    t = start
    for a, b in normalize(ranges):
        a, b = max(a, start), min(b, end)
        if b <= a:
            continue
        if a > t + EPS:
            out.append((t, a))
        t = max(t, b)
    if end > t + EPS:
        out.append((t, end))
    return out


def clamp(ranges: Iterable[Range], start: float, end: float) -> list[Range]:
    return [(max(a, start), min(b, end)) for a, b in normalize(ranges) if min(b, end) - max(a, start) > EPS]


def intersect(a: Iterable[Range], b: Iterable[Range]) -> list[Range]:
    a, b = normalize(a), normalize(b)
    out: list[Range] = []
    i = j = 0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if hi > lo + EPS:
            out.append((lo, hi))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def subtract(a: Iterable[Range], b: Iterable[Range]) -> list[Range]:
    a = normalize(a)
    if not a:
        return []
    lo, hi = a[0][0], a[-1][1]
    return intersect(a, invert(b, lo, hi))


def shrink(ranges: Iterable[Range], left: float, right: float | None = None, min_len: float = 0.0) -> list[Range]:
    """Shrink each range by `left` at its start and `right` at its end (padding for cuts)."""
    right = left if right is None else right
    out = []
    for a, b in normalize(ranges):
        a2, b2 = a + left, b - right
        if b2 - a2 > max(min_len, EPS):
            out.append((a2, b2))
    return out


def total(ranges: Iterable[Range]) -> float:
    return sum(b - a for a, b in normalize(ranges))


def map_time(t: float, cuts: Iterable[Range]) -> float:
    """Where time `t` lands after removing `cuts` (rippled)."""
    shift = 0.0
    for a, b in normalize(cuts):
        if t >= b:
            shift += b - a
        elif t > a:
            shift += t - a
            break
        else:
            break
    return t - shift
