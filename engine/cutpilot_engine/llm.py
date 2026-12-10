"""Local LLM calls through Ollama, returning parsed JSON."""
from __future__ import annotations

import json
import re

import httpx

from .config import load_settings


class LLMError(RuntimeError):
    pass


def models() -> list[str]:
    s = load_settings()
    try:
        r = httpx.get(f"{s['ollama_url']}/api/tags", timeout=3)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return []


def status() -> dict:
    s = load_settings()
    if s.get("ai_provider") == "gemini":
        return {"reachable": bool(s.get("gemini_key")), "models": models(), "selected": f"Gemini ({s.get('gemini_model')})",
                "provider": "gemini"}
    ms = models()
    return {"reachable": bool(ms) or _ping(), "models": ms, "selected": pick_model(ms), "provider": "local"}


def _ping() -> bool:
    try:
        httpx.get(load_settings()["ollama_url"], timeout=2)
        return True
    except Exception:
        return False


def pick_model(ms: list[str] | None = None) -> str | None:
    s = load_settings()
    if s.get("ollama_model"):
        return s["ollama_model"]
    ms = models() if ms is None else ms
    # prefer general instruct models over embedding / vision-only ones
    pref = [m for m in ms if not re.search(r"embed|vision|llava|moondream|whisper", m)]
    pref.sort(key=lambda m: (("coder" in m) or ("code" in m), "instruct" not in m and "chat" not in m))
    return (pref or ms or [None])[0]


def obj_list(key: str, props: dict[str, str], required: list[str] | None = None) -> dict:
    """JSON schema {key: [ {props...} ]} for Ollama structured output (props: name -> json type)."""
    return {"type": "object", "required": [key], "properties": {key: {"type": "array", "items": {
        "type": "object", "required": required or list(props), "properties": {k: {"type": t} for k, t in props.items()}}}}}


def chat_json(system: str, user: str, temperature: float = 0.2, timeout: float = 600,
              schema: dict | None = None) -> dict | list:
    """Ask the local model for JSON. With `schema`, Ollama constrains the answer to that exact shape (structured
    output), so small models can't drift into other field names or formats."""
    s = load_settings()
    if s.get("ai_provider") == "gemini":
        from . import gemini
        try:
            return gemini.generate_json(system, user, schema, temperature)
        except gemini.GeminiError as e:
            raise LLMError(str(e)) from e
    model = pick_model()
    if not model:
        raise LLMError("No Ollama model found. Install one, e.g. `ollama pull qwen2.5:7b`.")
    body = {
        "model": model, "stream": False, "format": schema or "json",
        "options": {"temperature": temperature, "num_ctx": 16384},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    try:
        r = httpx.post(f"{s['ollama_url']}/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise LLMError(f"Ollama request failed: {e}") from e
    content = r.json().get("message", {}).get("content", "")
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", content, re.S)
        if m:
            return json.loads(m.group(0))
        raise LLMError("The model did not return JSON.")
