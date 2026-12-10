"""Repeat: remove bad takes (a sentence restarted or repeated) and optional filler words."""
from __future__ import annotations

from rapidfuzz import fuzz

from .. import llm
from .. import ranges as R
from ..jobs import Ctx
from ..text import norm
from .common import sentences

FILLERS = {"um", "uh", "erm", "uhm", "umm", "hmm", "ah", "er", "mm"}


def _ntext(s: dict) -> str:
    return " ".join(n for n in (norm(w["text"]) for w in s["words"]) if n)


def find_retakes(sents: list[dict], window: int = 3, threshold: float = 72.0) -> list[dict]:
    """A sentence is a bad take if a later sentence (within `window`) starts the same way."""
    bad = []
    for i, s in enumerate(sents):
        a = _ntext(s)
        if len(a.split()) < 2:
            continue
        for j in range(i + 1, min(len(sents), i + 1 + window)):
            b = _ntext(sents[j])
            if not b:
                continue
            # compare s with the same-length prefix of the later sentence (restart detection)
            prefix = " ".join(b.split()[: max(len(a.split()), 2) + 1])
            score = max(fuzz.ratio(a, prefix), fuzz.partial_ratio(a, b) if len(a) > 12 else 0)
            if score >= threshold:
                bad.append({"index": i, "start": s["start"], "end": sents[j]["start"], "text": s["text"],
                            "retake": sents[j]["text"], "score": round(score, 1)})
                break
    return bad


def llm_confirm(sents: list[dict], cands: list[dict]) -> list[dict]:
    if not cands:
        return cands
    items = [{"id": k, "take": c["text"], "next": c["retake"]} for k, c in enumerate(cands)]
    sys = ("You review a video transcript. For each pair, decide if `take` is a failed attempt that the speaker "
           "redoes in `next` (so `take` should be cut). Reply as JSON: {\"cut\": [ids]}.")
    try:
        out = llm.chat_json(sys, str(items))
        keep = set(int(x) for x in (out.get("cut", []) if isinstance(out, dict) else out))
        return [c for k, c in enumerate(cands) if k in keep]
    except Exception:
        return cands


def run(params: dict, ctx: Ctx) -> dict:
    sents = sentences(params, ctx.step(0, 0.85))
    ctx.progress(0.88, "Finding repeated takes…")
    cands = find_retakes(sents, window=int(params.get("window", 3)),
                         threshold=float(params.get("sensitivity", 72)))
    if params.get("useAI"):
        ctx.progress(0.9, "Asking the local AI to check takes…")
        cands = llm_confirm(sents, cands)
    cuts = [(c["start"], c["end"]) for c in cands]
    fillers = []
    if params.get("fillers", True):
        for s in sents:
            for w in s["words"]:
                if norm(w["text"]) in FILLERS:
                    fillers.append({"start": w["start"], "end": w["end"], "text": w["text"]})
                    cuts.append((w["start"] - 0.02, w["end"] + 0.02))
    cuts = R.normalize(cuts)
    return {
        "cuts": [[round(a, 3), round(b, 3)] for a, b in cuts],
        "retakes": cands, "fillers": fillers, "removed": round(R.total(cuts), 2),
        "sentences": [{k: s[k] for k in ("index", "start", "end", "text")} for s in sents],
    }
