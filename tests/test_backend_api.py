"""Backend API integration tests against isolated fixtures and local exported benchmark."""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from backend.app import create_app
from backend.service import RepoSmithService
from fastapi.testclient import TestClient
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL, Settings, load_settings
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config


def _client_for(output_dir: Path, workspace_dir: Path) -> TestClient:
    settings = Settings(output_dir=output_dir, workspace_dir=workspace_dir)
    svc = RepoSmithService(settings=settings)
    return TestClient(create_app(service=svc, frontend_dist_dir=Path("nonexistent_dist")))


def _build_fixture_outputs(out_dir: Path) -> None:
    slug = "click-exception-structured-payload"
    tdir = out_dir / "export" / "tasks" / slug
    (tdir / "environment").mkdir(parents=True, exist_ok=True)
    (tdir / "solution").mkdir(parents=True, exist_ok=True)
    (tdir / "tests").mkdir(parents=True, exist_ok=True)

    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug=slug,
            description="Add structured to_dict payload support to Click exceptions.",
            base_commit=DEFAULT_BASE_COMMIT,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    (tdir / "task.toml").write_text(cfg.model_dump_toml(), encoding="utf-8")
    (tdir / "instruction.md").write_text("Implement ClickException.to_dict.\n", encoding="utf-8")
    (tdir / "environment" / "Dockerfile").write_text("FROM python:3.13-slim\n", encoding="utf-8")
    (tdir / "solution" / "solution.patch").write_text(
        "diff --git a/src/click/exceptions.py b/src/click/exceptions.py\n"
        "--- a/src/click/exceptions.py\n"
        "+++ b/src/click/exceptions.py\n"
        "@@ -1 +1,2 @@\n"
        "+def to_dict(self):\n"
        "+    return {}\n",
        encoding="utf-8",
    )
    (tdir / "tests" / f"test_feature_{slug.replace('-', '_')}.py").write_text(
        "def test_exception_to_dict() -> None:\n    assert True\n",
        encoding="utf-8",
    )
    (tdir / "tests" / "fail_to_pass.json").write_text(
        json.dumps(["test_exception_to_dict"]), encoding="utf-8"
    )
    (tdir / "tests" / "pass_to_pass.json").write_text(json.dumps([]), encoding="utf-8")

    (out_dir / "export" / "benchmark_quality_report.json").write_text(
        json.dumps(
            {
                "accepted_tasks": 1,
                "tasks": [
                    {
                        "task_slug": slug,
                        "feature_category": "click.exceptions",
                        "nop_rewards": [0.0],
                        "oracle_rewards": [1.0],
                        "feature_passed": 4,
                        "feature_total": 4,
                        "regression_passed": 556,
                        "regression_failed": 0,
                        "mutation_score_before": 0.6957,
                        "mutation_score_after": 1.0,
                        "mutants_killed": 23,
                        "mutants_survived": 0,
                        "accepted": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    mut_dir = out_dir / "evidence" / slug / "mutation"
    mut_dir.mkdir(parents=True, exist_ok=True)
    init_mut = mut_dir / "initial_mutation.json"
    final_mut = mut_dir / "final_mutation.json"
    init_mut.write_text(
        json.dumps(
            {
                "mutants": [
                    {
                        "mutant_id": "m1",
                        "file_path": "src/click/exceptions.py",
                        "symbol_name": "ClickException.to_dict",
                        "line_number": 10,
                        "category": "return_value",
                        "description": "Return empty dict",
                        "status": "survived",
                        "duration_sec": 0.4,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    final_mut.write_text(
        json.dumps(
            {
                "mutants": [
                    {
                        "mutant_id": "m1",
                        "file_path": "src/click/exceptions.py",
                        "symbol_name": "ClickException.to_dict",
                        "line_number": 10,
                        "category": "return_value",
                        "description": "Return empty dict",
                        "status": "killed",
                        "duration_sec": 0.4,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    imp_dir = out_dir / "evidence" / slug / "improvement" / "imp-test"
    imp_dir.mkdir(parents=True, exist_ok=True)
    (imp_dir / "test_improvement.patch").write_text("--- a/t.py\n+++ b/t.py\n", encoding="utf-8")
    (imp_dir / "improvement_report.json").write_text(
        json.dumps(
            {
                "run_id": "imp-test",
                "initial_mutation_score": 0.6957,
                "final_mutation_score": 1.0,
                "score_delta": 0.3043,
                "initial_killed": 16,
                "final_killed": 23,
                "initial_survived": 7,
                "final_survived": 0,
                "duration_sec": 12.0,
                "harbor_nop_rewards": [0.0],
                "harbor_oracle_rewards": [1.0],
                "initial_mutation_report_path": str(init_mut),
                "final_mutation_report_path": str(final_mut),
                "target_reached": True,
                "total_usage": {"total_tokens": 13241},
                "iterations": [
                    {
                        "iteration": 1,
                        "before_score_strict": 0.6957,
                        "after_score_strict": 0.6957,
                        "killed_before": 16,
                        "killed_after": 16,
                        "survived_before": 7,
                        "survived_after": 7,
                        "accepted": False,
                        "oracle_passed": False,
                        "baseline_failed_all": True,
                        "test_node_count": 4,
                        "duration_sec": 4.0,
                        "usage": {"total_tokens": 3500},
                    },
                    {
                        "iteration": 2,
                        "before_score_strict": 0.6957,
                        "after_score_strict": 0.6957,
                        "killed_before": 16,
                        "killed_after": 16,
                        "survived_before": 7,
                        "survived_after": 7,
                        "accepted": False,
                        "oracle_passed": False,
                        "baseline_failed_all": True,
                        "test_node_count": 4,
                        "duration_sec": 4.0,
                        "usage": {"total_tokens": 4800},
                    },
                    {
                        "iteration": 3,
                        "before_score_strict": 0.6957,
                        "after_score_strict": 1.0,
                        "killed_before": 16,
                        "killed_after": 23,
                        "survived_before": 7,
                        "survived_after": 0,
                        "accepted": True,
                        "oracle_passed": True,
                        "baseline_failed_all": True,
                        "test_node_count": 4,
                        "duration_sec": 4.0,
                        "usage": {"total_tokens": 4941},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    zip_path = out_dir / "reposmith-track1-benchmark.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(tdir / "task.toml", arcname=f"tasks/{slug}/task.toml")
        zf.writestr("benchmark_manifest.json", json.dumps({"task_slugs": [slug]}))


def test_backend_overview_tasks_and_usp_evidence(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    _build_fixture_outputs(out_dir)
    client = _client_for(out_dir, tmp_path / "workspaces" / "click")

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["tasks_available"] == 1

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    data = overview.json()
    assert len(data["tasks"]) == 1
    showcase = data["mutation_showcase"]
    assert showcase is not None
    assert showcase["task_slug"] == "click-exception-structured-payload"
    assert showcase["initial_mutation_score"] == 0.6957
    assert showcase["final_mutation_score"] == 1.0
    assert showcase["initial_killed"] == 16
    assert showcase["final_killed"] == 23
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


def test_backend_export_and_offline_demo_run(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    _build_fixture_outputs(out_dir)
    client = _client_for(out_dir, tmp_path / "workspaces" / "click")

    exp = client.get("/api/export/summary")
    assert exp.status_code == 200
    exp_json = exp.json()
    assert exp_json["archive_exists"] is True
    assert exp_json["archive_size_bytes"] > 100
    assert exp_json["quality_report"]["accepted_tasks"] == 1

    dl = client.get("/api/export/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"
    assert dl.content[:2] == b"PK"

    task_dl = client.get("/api/tasks/click-exception-structured-payload/download")
    assert task_dl.status_code == 200
    assert task_dl.headers["content-type"] == "application/zip"
    assert task_dl.content[:2] == b"PK"

    runs_dir = out_dir / "runs"
    (runs_dir / "run-stale").mkdir(parents=True, exist_ok=True)
    (runs_dir / "run-stale" / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "run-stale",
                "status": "running",
                "max_tasks": 5,
                "accepted_task_ids": ["a"],
                "rejected_task_ids": [],
                "budget": {"spent_tokens": 1200, "calls_made": 3},
            }
        ),
        encoding="utf-8",
    )
    (runs_dir / "run-done").mkdir(parents=True, exist_ok=True)
    (runs_dir / "run-done" / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "run-done",
                "status": "completed",
                "max_tasks": 1,
                "accepted_task_ids": ["b"],
                "rejected_task_ids": [],
                "budget": {"spent_tokens": 900, "calls_made": 2},
            }
        ),
        encoding="utf-8",
    )
    listed = {r["run_id"]: r for r in client.get("/api/runs").json()}
    assert listed["run-stale"]["status"] == "interrupted"
    assert listed["run-stale"]["is_active"] is False
    assert listed["run-stale"]["resumable"] is True
    assert listed["run-done"]["status"] == "completed"
    assert listed["run-done"]["resumable"] is False

    demo_resp = client.post("/api/runs/demo")
    assert demo_resp.status_code == 200
    demo = demo_resp.json()
    assert demo["mode"] == "demo"
    assert demo["is_historical"] is True
    run_id = demo["run_id"]

    polled: dict[str, Any] = {}
    for _ in range(25):
        polled = client.get(f"/api/runs/{run_id}").json()
        if not polled["is_active"]:
            break
        time.sleep(0.2)

    assert polled["status"] == "completed"
    assert len(polled["accepted_task_ids"]) == 1
    assert any("69.57%" in entry["message"] for entry in polled["logs"])


@pytest.mark.skipif(
    not (
        (load_settings().output_dir / "export" / "tasks").is_dir()
        and (load_settings().output_dir / "reposmith-track1-benchmark.zip").is_file()
    ),
    reason="Local exported benchmark artifacts not present in clean checkout",
)
def test_backend_real_exported_benchmark_if_present() -> None:
    svc = RepoSmithService(settings=load_settings())
    client = TestClient(create_app(service=svc, frontend_dist_dir=Path("nonexistent_dist")))

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["tasks_available"] == 5

    overview = client.get("/api/overview").json()
    assert len(overview["tasks"]) == 5
    assert overview["mutation_showcase"]["final_killed"] == 23
    assert client.get("/api/export/summary").json()["archive_exists"] is True
