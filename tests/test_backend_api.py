"""Backend API integration tests against real exported benchmark tasks & demo mode."""

from __future__ import annotations

import time
from pathlib import Path

from backend.app import create_app
from backend.service import RepoSmithService
from fastapi.testclient import TestClient
from reposmith.config import load_settings


def _client() -> TestClient:
    svc = RepoSmithService(settings=load_settings())
    return TestClient(create_app(service=svc, frontend_dist_dir=Path("nonexistent_dist")))


def test_backend_overview_tasks_and_usp_evidence() -> None:
    client = _client()

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["tasks_available"] == 5

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    data = overview.json()
    assert len(data["tasks"]) == 5
    showcase = data["mutation_showcase"]
    assert showcase is not None
    assert showcase["task_slug"] == "click-exception-structured-payload"
    assert showcase["initial_mutation_score"] == 0.6957
    assert showcase["final_mutation_score"] == 1.0
    assert showcase["initial_killed"] == 16
    assert showcase["final_killed"] == 23
    assert showcase["initial_survived"] == 7
    assert showcase["final_survived"] == 0
    assert len(showcase["iterations"]) == 3
    assert showcase["is_historical"] is True

    detail = client.get("/api/tasks/click-exception-structured-payload")
    assert detail.status_code == 200
    det = detail.json()
    assert det["harbor_nop_rewards"] == [0.0]
    assert det["harbor_oracle_rewards"] == [1.0]
    assert det["solution_patch"].startswith("diff --git")
    assert "def test_" in det["test_code"]
    assert det["mutants"]

    missing = client.get("/api/tasks/does-not-exist-task")
    assert missing.status_code == 404


def test_backend_export_and_offline_demo_run() -> None:
    client = _client()

    exp = client.get("/api/export/summary")
    assert exp.status_code == 200
    exp_json = exp.json()
    assert exp_json["archive_exists"] is True
    assert exp_json["archive_size_bytes"] > 1000
    assert exp_json["quality_report"]["accepted_tasks"] == 5

    dl = client.get("/api/export/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"
    assert dl.content[:2] == b"PK"

    demo_resp = client.post("/api/runs/demo")
    assert demo_resp.status_code == 200
    demo = demo_resp.json()
    assert demo["mode"] == "demo"
    assert demo["is_historical"] is True
    run_id = demo["run_id"]

    # Wait briefly for deterministic demo steps to finish cleanly
    for _ in range(25):
        polled = client.get(f"/api/runs/{run_id}").json()
        if not polled["is_active"]:
            break
        time.sleep(0.25)

    assert polled["status"] == "completed"
    assert len(polled["accepted_task_ids"]) == 5
    assert any("69.57%" in entry["message"] for entry in polled["logs"])

