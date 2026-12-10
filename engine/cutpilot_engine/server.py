"""HTTP API used by the CutPilot panel. Binds to 127.0.0.1 only."""
from __future__ import annotations

import asyncio
import json
import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import __version__, config, llm, transcribe
from .config import LOG_DIR
from .jobs import JobManager
from .tools import REGISTRY
from .tools import library, styled
from . import captions_fx as fx

app = FastAPI(title="CutPilot engine", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
jobs = JobManager(REGISTRY)


class JobIn(BaseModel):
    tool: str
    params: dict = {}


def _latest_panel() -> dict | None:
    """Newest panel package built on this PC (build\cutpilot-X.Y.Z.ccx), so the panel can offer the update."""
    from pathlib import Path
    build = Path(__file__).resolve().parents[2] / "build"
    best = None
    for f in build.glob("cutpilot-*.ccx"):
        try:
            v = tuple(int(x) for x in f.stem.split("-", 1)[1].split("."))
        except ValueError:
            continue
        if best is None or v > best[0]:
            best = (v, f)
    return {"version": ".".join(map(str, best[0])), "path": str(best[1])} if best else None


@app.get("/health")
def health():
    return {
        "ok": True, "version": __version__, "tools": sorted(REGISTRY),
        "whisper": transcribe.status(), "ollama": llm.status(), "panel_latest": _latest_panel(),
    }


@app.get("/settings")
def get_settings():
    return config.public_settings()


@app.post("/settings")
def set_settings(patch: dict):
    config.save_settings(patch)
    return config.public_settings()


@app.post("/jobs")
def create_job(j: JobIn):
    try:  # keep the last sequence snapshot per tool: the first thing to read when a result looks wrong
        (config.LOG_DIR / f"last-seq-{j.tool}.json").write_text(json.dumps(j.params.get("seq"), indent=1), "utf-8")
    except Exception:
        pass
    try:
        job = jobs.submit(j.tool, j.params)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return job.to_dict(with_result=False)


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return job.to_dict()


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    return {"ok": jobs.cancel(job_id)}


@app.get("/jobs/{job_id}/events")
async def job_events(job_id: str):
    job = jobs.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")

    async def gen():
        last = -1
        while True:
            if job.version != last:
                last = job.version
                yield f"data: {json.dumps(job.to_dict(with_result=job.state == 'done'))}\n\n"
            if job.state in ("done", "error", "cancelled"):
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/log")
def panel_log(entry: dict):
    """The panel posts diagnostics here (it cannot write files outside its sandbox easily)."""
    name = str(entry.get("name") or "panel").replace("/", "_").replace("\\", "_")[:40]
    with (LOG_DIR / f"{name}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), **entry}) + "\n")
    return {"ok": True}


@app.get("/library")
def get_library():
    return library.catalog()


@app.get("/graphics")
def get_graphics():
    from . import graphics
    return graphics.catalog()


@app.get("/graphics/preview/{tid}/{n}.jpg")
def graphic_preview(tid: str, n: int):
    from . import graphics
    if tid not in graphics.BY_ID:
        raise HTTPException(404, "no such graphic")
    d = graphics.preview_frames(tid)
    f = d / f"frame_{max(1, n):02d}.jpg"
    if not f.exists():
        files = sorted(d.glob("frame_*.jpg"))
        if not files:
            raise HTTPException(404, "no preview")
        f = files[-1]
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


# ---------------------------------------------------------------- caption preset library
@app.get("/captions/presets")
def caption_presets():
    return {"presets": styled.all_presets(), "fonts": sorted(fx.FONTS),
            "frames": int(fx.PREVIEW_FPS * fx.PREVIEW_DUR), "still": int(fx.PREVIEW_FPS * fx.PREVIEW_DUR * 0.8)}


def _preview_dir(pid: str, preset: dict | None = None):
    p = preset or styled.get_preset(pid)
    return fx.preview_frames(pid, p)


@app.get("/captions/preview/{pid}/{n}.jpg")
def caption_preview(pid: str, n: int):
    d = _preview_dir(pid)
    f = d / f"frame_{max(1, n):02d}.jpg"
    if not f.exists():
        files = sorted(d.glob("frame_*.jpg"))
        if not files:
            raise HTTPException(404, "no preview")
        f = files[-1]
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


_drafts: dict[str, dict] = {}


@app.post("/captions/draft")
def caption_draft(preset: dict):
    """Preview an unsaved (edited) preset: returns an id usable with /captions/preview/{id}/{n}.jpg."""
    import hashlib
    did = "draft-" + hashlib.sha1(json.dumps(preset, sort_keys=True).encode()).hexdigest()[:12]
    _drafts[did] = preset
    fx.preview_frames(did, preset)
    return {"id": did}


@app.post("/captions/presets")
def caption_save(preset: dict):
    return styled.save_user_preset(preset)


@app.delete("/captions/presets/{pid}")
def caption_delete(pid: str):
    return {"ok": styled.delete_user_preset(pid)}


@app.post("/captions/favorite")
def caption_favorite(body: dict):
    return {"favorites": styled.set_favorite(str(body.get("id")), bool(body.get("on")))}
