"""Server-side run jobs (0.7.16, audit CF-019): cooperative cancellation and progress.

A run started with a job id is registered here; the workflow calls ``checkpoint(stage)`` between its steps (and inside
the longest loops). Cancel sets the job's flag and the run stops at its next checkpoint, releasing the CPU, instead of
running to the end after the window has stopped waiting. The stage and elapsed time are readable while it runs. Without a
job (tests, the command line, the AI tools) ``checkpoint`` does nothing.
"""

from __future__ import annotations

import contextvars
import threading
import time

_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()
_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("compsuite_job", default=None)
KEEP_S = 600.0


class Cancelled(Exception):
    """The run was cancelled at a checkpoint (not a ValueError: never reported as an input problem or cached)."""


def start(job_id: str, kind: str = "run") -> contextvars.Token:
    now = time.time()
    with _LOCK:
        for k in [k for k, j in _JOBS.items() if j["done"] and now - j["t1"] > KEEP_S]:
            _JOBS.pop(k, None)
        old = _JOBS.get(job_id)
        _JOBS[job_id] = {"id": job_id, "kind": kind, "stage": "Starting", "t0": now, "t1": 0.0, "done": False,
                         "cancel": threading.Event() if old is None or old["done"] else old["cancel"], "state": "running"}
    return _current.set(job_id)


def finish(job_id: str, token: contextvars.Token, state: str) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if j:
            j.update(done=True, t1=time.time(), state=state)
    _current.reset(token)


def cancel(job_id: str) -> dict:
    """Ask a job to stop; a job not started yet is cancelled before it starts."""
    with _LOCK:
        j = _JOBS.get(job_id)
        if j is None:
            j = _JOBS[job_id] = {"id": job_id, "kind": "run", "stage": "Cancelled before it started", "t0": time.time(),
                                 "t1": time.time(), "done": False, "cancel": threading.Event(), "state": "cancelling"}
        j["cancel"].set()
        if not j["done"]:
            j["state"] = "cancelling"
        return status(job_id, _locked=True)


def status(job_id: str, _locked: bool = False) -> dict:
    def read():
        j = _JOBS.get(job_id)
        if j is None:
            return {"id": job_id, "state": "unknown"}
        end = j["t1"] if j["done"] else time.time()
        return {"id": job_id, "state": j["state"], "stage": j["stage"], "elapsed_s": round(end - j["t0"], 1)}
    if _locked:
        return read()
    with _LOCK:
        return read()


def checkpoint(stage: str | None = None) -> None:
    """Record the stage and stop here if the current job was cancelled."""
    jid = _current.get()
    if jid is None:
        return
    j = _JOBS.get(jid)
    if j is None:
        return
    if stage:
        j["stage"] = stage
    if j["cancel"].is_set():
        raise Cancelled(f"Run cancelled during: {j['stage']}")
