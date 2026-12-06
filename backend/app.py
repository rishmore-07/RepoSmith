"""FastAPI web server exposing RepoSmith inspection, generation, Proof Lab, and export."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from reposmith.providers import ProviderError

from backend.schemas import (
    GenerateRunRequest,
    InspectRepoRequest,
    OverviewResponse,
    ResumeRunRequest,
    RunStatusView,
    TaskDetailView,
    TaskSummaryView,
)
from backend.service import RepoSmithService


def create_app(
    *,
    service: RepoSmithService | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Construct configured FastAPI app serving API routes and optional static React build."""
    os.environ.setdefault("HARBOR_TELEMETRY", "0")
    svc = service or RepoSmithService()
    dist_dir = (frontend_dist_dir or Path("frontend/dist")).resolve()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        svc.shutdown()

    app = FastAPI(
        title="RepoSmith Control Plane",
        version="0.1.0",
        description="Automated proof-carrying coding benchmark factory (Track 1)",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://localhost:8050",
            "http://127.0.0.1:8050",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        docker = svc._docker_status(timeout_sec=2.0)
        return {
            "status": "ok",
            "tasks_available": svc.quick_task_count(),
            "docker_connected": docker.connected,
            "harbor_telemetry": os.environ.get("HARBOR_TELEMETRY", "0"),
        }

    @app.get("/api/overview", response_model=OverviewResponse)
    def overview() -> OverviewResponse:
        return svc.overview()

    @app.get("/api/tasks", response_model=list[TaskSummaryView])
    def list_tasks() -> list[TaskSummaryView]:
        return svc.list_tasks()

    @app.get("/api/tasks/{slug}", response_model=TaskDetailView)
    def get_task(slug: str) -> TaskDetailView:
        try:
            return svc.get_task(slug)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/tasks/{slug}/download")
    def download_task(slug: str) -> Response:
        try:
            filename, content = svc.task_archive_bytes(slug)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/runs", response_model=list[RunStatusView])
    def list_runs(limit: int = Query(default=50, ge=1, le=100)) -> list[RunStatusView]:
        return svc.list_runs(limit=limit)

    @app.get("/api/runs/{run_id}", response_model=RunStatusView)
    def get_run(run_id: str) -> RunStatusView:
        try:
            return svc.get_run(run_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/runs/demo", response_model=RunStatusView)
    def start_demo() -> RunStatusView:
        return svc.start_demo()

    @app.post("/api/runs/generate", response_model=RunStatusView)
    def start_generate(req: GenerateRunRequest) -> RunStatusView:
        try:
            return svc.start_generate(req)
        except (ProviderError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/runs/{run_id}/resume", response_model=RunStatusView)
    def resume_run(run_id: str, req: ResumeRunRequest) -> RunStatusView:
        try:
            return svc.start_resume(run_id, req)
        except (FileNotFoundError, ProviderError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/runs/{run_id}/cancel", response_model=RunStatusView)
    def cancel_run(run_id: str) -> RunStatusView:
        try:
            return svc.cancel_run(run_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/runs/{run_id}/stream")
    async def stream_run(run_id: str) -> StreamingResponse:
        async def _event_stream() -> AsyncIterator[str]:
            last_seq = 0
            idle_ticks = 0
            while True:
                try:
                    view = svc.get_run(run_id)
                except FileNotFoundError:
                    yield f"event: error\ndata: {json.dumps({'detail': 'Run not found'})}\n\n"
                    return
                new_logs = [
                    entry.model_dump(mode="json") for entry in view.logs if entry.seq > last_seq
                ]
                if new_logs:
                    last_seq = int(new_logs[-1]["seq"])
                    idle_ticks = 0
                payload = {
                    "run": view.model_dump(mode="json", exclude={"logs"}),
                    "new_logs": new_logs,
                }
                yield f"event: snapshot\ndata: {json.dumps(payload)}\n\n"
                if not view.is_active:
                    yield f"event: done\ndata: {json.dumps({'status': view.status})}\n\n"
                    return
                idle_ticks += 1
                if idle_ticks % 10 == 0:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(0.6)

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/inspect-repo")
    def inspect_repo(req: InspectRepoRequest) -> dict[str, Any]:
        try:
            return svc.inspect_repo(req)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/export/summary")
    def export_summary() -> dict[str, Any]:
        return svc.export_summary()

    @app.post("/api/export/verify")
    def verify_export(run_harbor: bool = Query(default=False)) -> dict[str, Any]:
        try:
            return svc.verify_export(run_harbor=run_harbor)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/export/download")
    def download_archive() -> FileResponse:
        try:
            zpath = svc.archive_path()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(
            path=str(zpath),
            filename=zpath.name,
            media_type="application/zip",
        )

    @app.get("/api/export/quality-report/download")
    def download_quality_report() -> Response:
        try:
            md = svc.quality_report_markdown()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(
            content=md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="BENCHMARK_QUALITY_REPORT.md"'
            },
        )

    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir):
                return FileResponse(path=str(candidate))
            return FileResponse(path=str(dist_dir / "index.html"))

    return app


app = create_app()
