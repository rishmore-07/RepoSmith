"""Tests for normalized tar Docker build context builder (OneDrive reparse workaround)."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

from scripts.docker_context import collect_context_files, write_normalized_tar


def test_docker_context_honors_dockerignore_and_excludes_secrets(tmp_path: Path) -> None:
    (tmp_path / ".dockerignore").write_text(
        "\n".join(
            [
                ".env",
                ".env.*",
                "!.env.example",
                "*.pem",
                "*.key",
                ".venv/",
                "frontend/node_modules/",
                "outputs/runs/",
                "outputs/cache/",
            ]
        ),
        encoding="utf-8",
    )
    (tmp_path / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (tmp_path / ".env").write_text("GEMINI_API_KEY=secret\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("GEMINI_API_KEY=\n", encoding="utf-8")
    (tmp_path / "cert.pem").write_text("PRIVATE\n", encoding="utf-8")
    (tmp_path / "priv.key").write_text("PRIVATE\n", encoding="utf-8")
    (tmp_path / ".venv" / "Scripts").mkdir(parents=True)
    (tmp_path / ".venv" / "Scripts" / "python.exe").write_bytes(b"exe")
    (tmp_path / "frontend" / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "frontend" / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")
    (tmp_path / "frontend" / "src").mkdir(parents=True)
    (tmp_path / "frontend" / "src" / "main.tsx").write_text("export {}\n", encoding="utf-8")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "__init__.py").write_text('"""backend"""\n', encoding="utf-8")
    (tmp_path / "outputs" / "runs" / "r1").mkdir(parents=True)
    (tmp_path / "outputs" / "runs" / "r1" / "run.json").write_text("{}", encoding="utf-8")
    (tmp_path / "outputs" / "export").mkdir(parents=True)
    (tmp_path / "outputs" / "export" / "benchmark_quality.json").write_text("{}", encoding="utf-8")

    files, pruned = collect_context_files(tmp_path)
    rels = {f.relative_to(tmp_path).as_posix() for f in files}

    assert "Dockerfile" in rels
    assert "backend/__init__.py" in rels
    assert "frontend/src/main.tsx" in rels
    assert ".env.example" in rels
    assert "outputs/export/benchmark_quality.json" in rels

    assert ".env" not in rels
    assert ".env.local" not in rels
    assert "cert.pem" not in rels
    assert "priv.key" not in rels
    assert ".venv/Scripts/python.exe" not in rels
    assert "frontend/node_modules/pkg/index.js" not in rels
    assert "outputs/runs/r1/run.json" not in rels
    assert ".venv" in pruned
    assert "frontend/node_modules" in pruned

    buf = io.BytesIO()
    count, total_bytes = write_normalized_tar(tmp_path, buf)
    assert count == len(rels)
    assert total_bytes > 0
    buf.seek(0)
    with tarfile.open(fileobj=buf, mode="r:*") as tf:
        names = {m.name for m in tf.getmembers() if m.isfile()}
        assert names == rels
        for m in tf.getmembers():
            assert "\\" not in m.name
            assert m.uid == 0 and m.gid == 0
