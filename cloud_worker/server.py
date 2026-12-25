"""Printivo cloud worker: cuts out the presenter on a rented NVIDIA machine or on another PC.

One clip at a time. Everything needs the bearer token. A clip arrives in numbered pieces, so a broken connection
continues where it stopped. The matte leaves as lossless FFV1 gray segments. The clip is deleted as soon as it was
processed, everything else when the app has fetched it (DELETE) or after the time limit.

    PRINTIVO_WORKER_TOKEN   required, at least 24 characters
    PRINTIVO_WORKER_DIR     work folder           (default: ./worker_data)
    PRINTIVO_WORKER_TTL_H   hours until deletion  (default: 24)
    PRINTIVO_WORKER_MAX_GB  largest clip          (default: 60)
    PRINTIVO_MODELS         models folder, same layout as in the app

Start:  python -m cloud_worker.server --host 127.0.0.1 --port 8765
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Callable

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

API_VERSION = 1
MAX_CHUNK = 32 * 1024 * 1024
JOB_ID = re.compile(r"[a-z0-9-]{8,64}")
FINAL = ("done", "failed", "cancelled")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
log = logging.getLogger("printivo.worker")


@dataclass
class Config:
    token: str
    folder: Path
    ttl_hours: float = 24.0
    max_bytes: int = 60 * 10 ** 9
    keep_free_bytes: int = 2 * 10 ** 9

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ
        return cls(env.get("PRINTIVO_WORKER_TOKEN", ""), Path(env.get("PRINTIVO_WORKER_DIR", "worker_data")),
                   float(env.get("PRINTIVO_WORKER_TTL_H", 24)), int(float(env.get("PRINTIVO_WORKER_MAX_GB", 60)) * 1e9))


class NewJob(BaseModel):
    job_id: str
    engine: str = Field(max_length=64)
    size: int = Field(gt=0)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    width: int = Field(ge=16, le=8192)
    height: int = Field(ge=16, le=8192)
    fps: str = Field(pattern=r"^\d{1,7}(/\d{1,7})?$")
    frames: int = Field(gt=0, le=2_000_000)
    segment_frames: int = Field(default=300, ge=1, le=100_000)


@dataclass
class Job:
    job_id: str
    engine: str
    size: int
    sha256: str
    width: int
    height: int
    fps: str
    frames: int
    segment_frames: int
    created: float
    status: str = "uploading"              # uploading, queued, running, done, failed, cancelled
    received: int = 0
    done: int = 0
    speed: float = 0.0
    seconds: float = 0.0
    error: str = ""
    device: str = ""                       # what the engine really runs on
    segments: list = field(default_factory=list)

    def public(self) -> dict:
        return {**asdict(self), "total": self.frames}


class Worker:
    """Holds the jobs and runs them, one after the other, in one thread."""

    def __init__(self, config: Config, create_engine: Callable | None = None, engine_list: Callable | None = None):
        if len(config.token) < 24:
            raise SystemExit("Set PRINTIVO_WORKER_TOKEN to a random text of at least 24 characters.")
        self.config, self._create_engine, self._engine_list = config, create_engine, engine_list
        self.folder = Path(config.folder).resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self._load()

    # --- files -----------------------------------------------------------------------------------------------------
    def path(self, job: Job, name: str = "") -> Path:
        return self.folder / job.job_id / name if name else self.folder / job.job_id

    def save(self, job: Job) -> None:
        target = self.path(job, "job.json")
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(job)), "utf-8")
        temp.replace(target)

    def _load(self) -> None:
        for folder in self.folder.iterdir():
            if not folder.is_dir() or not JOB_ID.fullmatch(folder.name):
                continue
            try:
                job = Job(**json.loads((folder / "job.json").read_text("utf-8")))
            except (OSError, ValueError, TypeError):
                shutil.rmtree(folder, ignore_errors=True)
                continue
            if job.status == "running":              # the machine restarted: begin this clip again
                job.status, job.done, job.segments = "queued", 0, []
            if job.status == "uploading":
                clip = folder / "clip.mp4"
                job.received = clip.stat().st_size if clip.exists() else 0
            self.jobs[job.job_id] = job

    def delete(self, job: Job) -> None:
        with self.lock:
            if job.status not in FINAL:
                job.status = "cancelled"
            self.jobs.pop(job.job_id, None)
        shutil.rmtree(self.path(job), ignore_errors=True)

    def sweep(self, now: float | None = None) -> int:
        limit = (now or time.time()) - self.config.ttl_hours * 3600
        old = [j for j in list(self.jobs.values()) if j.created < limit and j.status != "running"]
        for job in old:
            self.delete(job)
        for folder in self.folder.iterdir():         # left behind because a file was still open
            if folder.is_dir() and JOB_ID.fullmatch(folder.name) and folder.name not in self.jobs:
                shutil.rmtree(folder, ignore_errors=True)
        return len(old)

    # --- engines ---------------------------------------------------------------------------------------------------
    def engines(self) -> list[dict]:
        if self._engine_list:
            return self._engine_list()
        from printivo_studio.core.paths import models_dir
        from printivo_studio.engines.registry import ENGINES, missing_files
        return [{"key": s.key, "license": s.license, "temporal": s.temporal, "recommended": s.recommended,
                 "available": not missing_files(s, models_dir())} for s in ENGINES.values()]

    def _engine(self, key: str):
        if self._create_engine:
            return self._create_engine(key)
        from printivo_studio.engines.registry import create_engine
        return create_engine(key)

    # --- the processing thread -------------------------------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="matting", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(30)

    def wake(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        next_sweep = 0.0
        while not self._stop.is_set():
            if time.time() > next_sweep:
                self.sweep()
                next_sweep = time.time() + 300
            with self.lock:
                waiting = sorted((j for j in self.jobs.values() if j.status == "queued"), key=lambda j: j.created)
                job = waiting[0] if waiting else None
                if job:
                    job.status = "running"
            if job is None:
                self._wake.wait(5)
                self._wake.clear()
                continue
            self._run(job)

    def _run(self, job: Job) -> None:
        engine, started = None, time.time()
        try:
            self.save(job)
            engine = self._engine(job.engine)
            job.device = engine.device_name
            log.info("job %s: %d frames %dx%d on %s", job.job_id, job.frames, job.width, job.height, job.device)
            self._process(job, engine, started)
            with self.lock:
                if job.status == "running":
                    job.status = "done"
        except Exception as exc:
            log.exception("job failed")
            with self.lock:
                if job.status == "running":
                    job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"[:300]
        finally:
            if engine is not None:
                engine.close()
            job.seconds = round(time.time() - started, 3)
            if self.jobs.get(job.job_id) is not job:      # deleted while it was running
                shutil.rmtree(self.path(job), ignore_errors=True)
            elif self.path(job).exists():
                if job.status in FINAL:
                    (self.path(job, "clip.mp4")).unlink(missing_ok=True)      # the pictures of the person go first
                self.save(job)

    def _process(self, job: Job, engine, started: float) -> None:
        from printivo_studio.core.chunks import GrayWriter
        from printivo_studio.media.probe import probe
        from printivo_studio.media.video_io import read_frames
        info = probe(self.path(job, "clip.mp4"))
        frames = read_frames(info, job.width, job.height, fps=Fraction(job.fps), max_frames=job.frames)
        writer, count = None, 0
        try:
            for matte in engine.process(frames):
                if job.status != "running" or self._stop.is_set():
                    if self._stop.is_set() and job.status == "running":
                        job.status, job.done, job.segments = "queued", 0, []
                    return
                if matte.alpha.shape != (job.height, job.width):
                    raise ValueError(f"The engine returned {matte.alpha.shape}.")
                if writer is None:
                    path, count = self.path(job, f"seg_{len(job.segments):05d}.mkv"), 0
                    writer = GrayWriter(path, job.width, job.height, Fraction(job.fps))
                writer.write((np.clip(matte.alpha, 0, 1) * 255 + 0.5).astype(np.uint8))
                job.done, count = job.done + 1, count + 1
                job.speed = round(job.done / max(1e-6, time.time() - started), 3)
                if count == job.segment_frames or job.done == job.frames:
                    writer.close()
                    writer = None
                    job.segments.append({"index": len(job.segments), "name": path.name, "first_frame": job.done - count,
                                         "frames": count, "size": path.stat().st_size, "sha256": _sha256(path)})
                    self.save(job)
            if job.done != job.frames:
                raise ValueError(f"The clip has {job.done} frames, {job.frames} were announced.")
        finally:
            frames.close()
            if writer is not None:
                writer.abort()


def _sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def gpu_name() -> str:
    try:
        run = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
        return run.stdout.strip().splitlines()[0] if run.returncode == 0 and run.stdout.strip() else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def create_app(config: Config | None = None, create_engine: Callable | None = None,
               engine_list: Callable | None = None) -> FastAPI:
    worker = Worker(config or Config.from_env(), create_engine, engine_list)
    gpu = gpu_name()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker.start()
        yield
        await asyncio.to_thread(worker.stop)

    # no public docs pages: a stranger learns nothing about the server
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.worker = worker

    def allowed(request: Request) -> None:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), worker.config.token.encode()):
            raise HTTPException(401, "bad token")

    def find(job_id: str) -> Job:
        job = worker.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "unknown job")
        return job

    guard = [Depends(allowed)]

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/v1/health", dependencies=guard)
    def health():
        engines = worker.engines()
        usable = [e for e in engines if e["available"]]
        best = next((e["key"] for e in usable if e.get("recommended")), usable[0]["key"] if usable else "")
        return {"service": "printivo-cloud-worker", "api": API_VERSION, "gpu": gpu, "engines": engines,
                "default_engine": best, "ttl_hours": worker.config.ttl_hours, "max_bytes": worker.config.max_bytes,
                "free_bytes": shutil.disk_usage(worker.folder).free}

    @app.post("/v1/jobs", dependencies=guard)
    def create(new: NewJob):
        if not JOB_ID.fullmatch(new.job_id):
            raise HTTPException(422, "bad job_id")
        with worker.lock:
            old = worker.jobs.get(new.job_id)
            if old is not None:                      # asked twice: same job, never a second one
                if (old.sha256, old.size, old.frames) != (new.sha256, new.size, new.frames):
                    raise HTTPException(409, "job_id is used for another clip")
                return old.public()
            if new.engine not in [e["key"] for e in worker.engines() if e["available"]]:
                raise HTTPException(422, "engine is not available")
            free = shutil.disk_usage(worker.folder).free - worker.config.keep_free_bytes
            if new.size > worker.config.max_bytes or new.size > free:
                raise HTTPException(413, "clip too large")
            job = Job(**new.model_dump(), created=time.time())
            worker.path(job).mkdir(parents=True, exist_ok=True)
            worker.jobs[job.job_id] = job
            worker.save(job)
            return job.public()

    @app.put("/v1/jobs/{job_id}/clip", dependencies=guard)
    async def put_chunk(job_id: str, offset: int, request: Request):
        job = find(job_id)
        if job.status != "uploading":
            return JSONResponse({"received": job.received, "status": job.status}, 409)
        if offset != job.received:
            return JSONResponse({"received": job.received, "status": job.status}, 409)
        body = bytearray()
        async for block in request.stream():
            body += block
            if len(body) > MAX_CHUNK:
                raise HTTPException(413, "chunk too large")
        if offset + len(body) > job.size:
            raise HTTPException(413, "more data than announced")
        if hashlib.sha256(body).hexdigest() != request.headers.get("x-chunk-sha256", ""):
            raise HTTPException(422, "chunk damaged")

        def store() -> int:
            with worker.lock:
                if job.received != offset or job.status != "uploading":      # the same piece arrived twice
                    return job.received
                with open(worker.path(job, "clip.mp4"), "r+b" if offset else "wb") as f:
                    f.seek(offset)
                    f.write(body)
                    f.truncate()
                job.received = offset + len(body)
                return job.received
        return {"received": await asyncio.to_thread(store), "status": job.status}

    @app.post("/v1/jobs/{job_id}/start", dependencies=guard)
    def start(job_id: str):
        job = find(job_id)
        if job.status != "uploading":
            return job.public()
        if job.received != job.size:
            return JSONResponse({"received": job.received, "status": job.status}, 409)
        digest = _sha256(worker.path(job, "clip.mp4"))
        with worker.lock:
            if job.status == "uploading":
                if digest != job.sha256:
                    job.received = 0
                    raise HTTPException(422, "clip damaged")
                job.status = "queued"
                worker.save(job)
        worker.wake()
        return job.public()

    @app.get("/v1/jobs/{job_id}", dependencies=guard)
    def status(job_id: str):
        return find(job_id).public()

    @app.get("/v1/jobs/{job_id}/events", dependencies=guard)
    async def events(job_id: str, seconds: float = 60):
        """One JSON line per change. Ends after `seconds` (proxies cut long connections); just ask again."""
        job, end = find(job_id), time.time() + min(max(seconds, 1), 90)

        async def lines():
            last = None
            while time.time() < end:
                now = (job.status, job.done, len(job.segments))
                if now != last:
                    last = now
                    yield json.dumps({"status": job.status, "done": job.done, "total": job.frames,
                                      "fps": job.speed, "segments": len(job.segments)}) + "\n"
                if job.status in FINAL:
                    return
                await asyncio.sleep(0.25)
        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.get("/v1/jobs/{job_id}/segments/{index}", dependencies=guard)
    def segment(job_id: str, index: int):
        job = find(job_id)
        if not 0 <= index < len(job.segments):
            raise HTTPException(404, "unknown segment")
        return FileResponse(worker.path(job, job.segments[index]["name"]), media_type="video/x-matroska")

    @app.post("/v1/jobs/{job_id}/cancel", dependencies=guard)
    def cancel(job_id: str):
        job = find(job_id)
        with worker.lock:
            if job.status not in FINAL:
                was_running, job.status = job.status == "running", "cancelled"
                if not was_running:
                    worker.path(job, "clip.mp4").unlink(missing_ok=True)
                    worker.save(job)
        return job.public()

    @app.delete("/v1/jobs/{job_id}", dependencies=guard)
    def delete(job_id: str):
        job = worker.jobs.get(job_id)
        if job is not None:
            worker.delete(job)
        return {"deleted": True}

    return app


def load_cuda() -> None:
    """The CUDA libraries come from pip packages and must be loaded before the first session:
    https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#preload-dlls"""
    import onnxruntime as ort
    if "CUDAExecutionProvider" in ort.get_available_providers():
        ort.preload_dlls()


def main() -> None:
    import uvicorn
    parser = argparse.ArgumentParser(description="Printivo cloud worker")
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 only behind HTTPS")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cert", help="HTTPS certificate file")
    parser.add_argument("--key", help="HTTPS key file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_cuda()
    uvicorn.run(create_app(), host=args.host, port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key,
                server_header=False, access_log=False)


if __name__ == "__main__":
    main()
