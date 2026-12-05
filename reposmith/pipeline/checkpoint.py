"""Atomic checkpoint persistence, cancellation markers, and resume helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from reposmith.pipeline.models import FactoryRunManifest, TaskRunCheckpoint
from reposmith.schemas import ensure_within_root


class CheckpointStore:
    """Persists run manifests and per-task checkpoints under `outputs/runs/<run_id>/`."""

    def __init__(self, runs_root: Path) -> None:
        self.runs_root = runs_root.resolve()
        self.runs_root.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: str) -> Path:
        return ensure_within_root(self.runs_root, Path(run_id))

    def manifest_path(self, run_id: str) -> Path:
        return ensure_within_root(self.run_dir(run_id), Path("manifest.json"))

    def task_path(self, run_id: str, task_id: str) -> Path:
        return ensure_within_root(self.run_dir(run_id), Path("tasks") / f"{task_id}.json")

    def cancel_flag_path(self, run_id: str) -> Path:
        return ensure_within_root(self.run_dir(run_id), Path("CANCEL"))

    def save_manifest(self, manifest: FactoryRunManifest) -> Path:
        manifest.updated_at = datetime.now(UTC)
        path = self.manifest_path(manifest.run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)
        return path

    def load_manifest(self, run_id: str) -> FactoryRunManifest:
        path = self.manifest_path(run_id)
        if not path.is_file():
            raise FileNotFoundError(f"Run manifest not found: {path}")
        return FactoryRunManifest.model_validate_json(path.read_text(encoding="utf-8"))

    def save_task(self, checkpoint: TaskRunCheckpoint) -> Path:
        checkpoint.updated_at = datetime.now(UTC)
        path = self.task_path(checkpoint.run_id, checkpoint.task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(checkpoint.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)
        return path

    def load_task(self, run_id: str, task_id: str) -> TaskRunCheckpoint:
        path = self.task_path(run_id, task_id)
        if not path.is_file():
            raise FileNotFoundError(f"Task checkpoint not found: {path}")
        return TaskRunCheckpoint.model_validate_json(path.read_text(encoding="utf-8"))

    def request_cancel(self, run_id: str) -> Path:
        flag = self.cancel_flag_path(run_id)
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text(datetime.now(UTC).isoformat(), encoding="utf-8")
        return flag

    def is_cancelled(self, run_id: str) -> bool:
        return self.cancel_flag_path(run_id).is_file()
