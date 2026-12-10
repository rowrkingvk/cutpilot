"""Disk cache keyed by source file identity plus parameters."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable

from .config import CACHE_DIR


def file_key(path: str) -> str:
    st = os.stat(path)
    return f"{os.path.abspath(path).lower()}|{st.st_size}|{int(st.st_mtime)}"


def key(kind: str, path: str | None, params: Any = None) -> str:
    raw = json.dumps([kind, file_key(path) if path else None, params], sort_keys=True, default=str)
    return f"{kind}-{hashlib.sha1(raw.encode()).hexdigest()[:20]}"


def cache_path(k: str, ext: str = "json") -> Path:
    return CACHE_DIR / f"{k}.{ext}"


def get_json(k: str) -> Any | None:
    p = cache_path(k)
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception:
            return None
    return None


def put_json(k: str, value: Any) -> Any:
    p = cache_path(k)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value), "utf-8")
    os.replace(tmp, p)
    return value


def memo(kind: str, path: str | None, params: Any, fn: Callable[[], Any]) -> Any:
    k = key(kind, path, params)
    v = get_json(k)
    if v is None:
        v = put_json(k, fn())
    return v
