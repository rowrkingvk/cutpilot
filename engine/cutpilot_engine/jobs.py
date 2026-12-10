"""Background job runner with progress reporting."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .config import LOG_DIR


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, tool: str, params: dict):
        self.id = uuid.uuid4().hex[:12]
        self.tool = tool
        self.params = params
        self.state = "queued"  # queued | running | done | error | cancelled
        self.progress = 0.0
        self.message = "Waiting…"
        self.result: Any = None
        self.error: str | None = None
        self.created = time.time()
        self.cancel_flag = threading.Event()
        self.changed = threading.Condition()
        self.version = 0

    def update(self, progress: float | None = None, message: str | None = None):
        if self.cancel_flag.is_set():
            raise Cancelled()
        with self.changed:
            if progress is not None:
                self.progress = max(0.0, min(1.0, float(progress)))
            if message is not None:
                self.message = message
            self.version += 1
            self.changed.notify_all()

    def finish(self, state: str, result: Any = None, error: str | None = None):
        with self.changed:
            self.state, self.result, self.error = state, result, error
            if state == "done":
                self.progress, self.message = 1.0, "Done"
            self.version += 1
            self.changed.notify_all()

    def to_dict(self, with_result: bool = True) -> dict:
        d = {"id": self.id, "tool": self.tool, "state": self.state, "progress": round(self.progress, 4),
             "message": self.message, "error": self.error}
        if with_result:
            d["result"] = self.result
        return d


class Ctx:
    """Passed to tools: report progress, sub-ranges of progress, check cancellation."""

    def __init__(self, job: Job, lo: float = 0.0, hi: float = 1.0):
        self.job, self.lo, self.hi = job, lo, hi

    def progress(self, frac: float, message: str | None = None):
        self.job.update(self.lo + (self.hi - self.lo) * frac, message)

    def step(self, lo: float, hi: float) -> "Ctx":
        return Ctx(self.job, self.lo + (self.hi - self.lo) * lo, self.lo + (self.hi - self.lo) * hi)

    def message(self, m: str):
        self.job.update(None, m)


class JobManager:
    def __init__(self, registry: dict[str, Callable[[dict, Ctx], Any]]):
        self.registry = registry
        self.jobs: dict[str, Job] = {}
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job")  # one GPU job at a time

    def submit(self, tool: str, params: dict) -> Job:
        if tool not in self.registry:
            raise KeyError(f"Unknown tool: {tool}")
        job = Job(tool, params)
        self.jobs[job.id] = job
        self._gc()
        self.pool.submit(self._run, job)
        return job

    def _run(self, job: Job):
        if job.cancel_flag.is_set():
            return job.finish("cancelled")
        job.state = "running"
        try:
            job.update(0.0, "Starting…")
            res = self.registry[job.tool](job.params, Ctx(job))
            job.finish("done", res)
        except Cancelled:
            job.finish("cancelled", error="Cancelled")
        except Exception as e:
            tb = traceback.format_exc()
            (LOG_DIR / "engine-errors.log").open("a", encoding="utf-8").write(
                f"\n=== {time.ctime()} {job.tool}\n{tb}")
            job.finish("error", error=str(e) or e.__class__.__name__)

    def cancel(self, job_id: str) -> bool:
        j = self.jobs.get(job_id)
        if not j:
            return False
        j.cancel_flag.set()
        return True

    def _gc(self):
        cutoff = time.time() - 6 * 3600
        for k in [k for k, j in self.jobs.items() if j.created < cutoff and j.state in ("done", "error", "cancelled")]:
            del self.jobs[k]
