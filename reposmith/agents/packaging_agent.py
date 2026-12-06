"""PackagingAgent: assembles compliant Harbor 0.25.x Track 1 benchmark folders."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from harbor.lint import lint_task

from reposmith.agents.contracts import PackagedTaskResult, SolutionWorkOutput, TestWorkOutput
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config
from reposmith.schemas import ArtifactSet, RepositorySnapshot, TaskSpec, ensure_within_root

PINNED_PYTHON_IMAGE = (
    "python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
)


def _task_keywords(upstream_url: str) -> tuple[str, ...]:
    name = upstream_url.rstrip("/").split("/")[-1] or "library"
    if name == "click":
        return ("python", "click", "cli")
    return ("python", name, "feature")


def _hash_tree(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(p.read_bytes())
    return h.hexdigest()


class PackagingAgent:
    """Assembles a Harbor 0.25.x task package and runs static `harbor lint` checks."""

    def assemble(
        self,
        *,
        output_tasks_root: Path,
        slug: str,
        snapshot: RepositorySnapshot,
        spec: TaskSpec,
        solution: SolutionWorkOutput,
        tests: TestWorkOutput,
    ) -> PackagedTaskResult:
        task_dir = ensure_within_root(output_tasks_root.resolve(), Path(slug))
        (task_dir / "environment").mkdir(parents=True, exist_ok=True)
        (task_dir / "solution").mkdir(parents=True, exist_ok=True)
        (task_dir / "tests").mkdir(parents=True, exist_ok=True)

        # 1. instruction.md (the ONLY file visible to the evaluated AI agent)
        (task_dir / "instruction.md").write_text(
            spec.instruction_md.replace("\r\n", "\n").rstrip() + "\n",
            encoding="utf-8",
            newline="\n",
        )

        # 2. task.toml
        cfg = build_task_config(
            TaskTomlSpec(
                org="reposmith",
                slug=slug,
                description=spec.title,
                base_commit=snapshot.base_commit,
                repository_url=snapshot.upstream_url,
                license_name=snapshot.license_name,
                keywords=_task_keywords(snapshot.upstream_url),
            )
        )
        (task_dir / "task.toml").write_text(
            cfg.model_dump_toml().replace("\r\n", "\n"),
            encoding="utf-8",
            newline="\n",
        )

        # 3. environment/Dockerfile (no tests/ or solution/ copied; pinned digest & tools)
        dockerfile = (
            f"FROM {PINNED_PYTHON_IMAGE}\n\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends git less \\\n"
            "    && rm -rf /var/lib/apt/lists/*\n\n"
            "RUN useradd -m -u 1000 reposmith\n"
            "WORKDIR /app\n"
            f"RUN git clone --no-checkout {snapshot.upstream_url}.git /app \\\n"
            f"    && git -C /app checkout --detach {snapshot.base_commit} \\\n"
            "    && pip install --no-cache-dir pytest==9.2.0 pytest-json-ctrf==0.3.5 \\\n"
            "    && pip install --no-cache-dir /app \\\n"
            "    && chown -R reposmith:reposmith /app\n\n"
            "ENV PYTHONPATH=/app/src\n"
            "USER reposmith\n"
        )
        (task_dir / "environment" / "Dockerfile").write_text(
            dockerfile, encoding="utf-8", newline="\n"
        )

        # 4. solution/ (patch + solve.sh)
        (task_dir / "solution" / "solution.patch").write_text(
            solution.patch_text.replace("\r\n", "\n"),
            encoding="utf-8",
            newline="\n",
        )
        solve_sh = (
            "#!/bin/bash\n"
            "set -euo pipefail\n\n"
            "cd /app\n"
            "git apply --ignore-whitespace --whitespace=nowarn /solution/solution.patch\n"
        )
        (task_dir / "solution" / "solve.sh").write_text(
            solve_sh, encoding="utf-8", newline="\n"
        )

        # 5. tests/ (feature tests, fail_to_pass.json, pass_to_pass.json, test.sh)
        host_test_path = tests.test_file_path.replace("\\", "/")
        test_filename = Path(host_test_path).name
        (task_dir / "tests" / test_filename).write_text(
            tests.test_code.replace("\r\n", "\n"),
            encoding="utf-8",
            newline="\n",
        )
        fail_ids = [node.replace("\\", "/") for node in tests.fail_to_pass_ids]
        pass_targets = [node.replace("\\", "/") for node in tests.pass_to_pass_targets]
        (task_dir / "tests" / "fail_to_pass.json").write_text(
            json.dumps(fail_ids, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (task_dir / "tests" / "pass_to_pass.json").write_text(
            json.dumps(pass_targets, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        verifier_py = """import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

feature_src = Path("/tests/__FEATURE_FILENAME__")
feature_dst = Path("/app/__FEATURE_REL__")
feature_dst.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(feature_src, feature_dst)

f2p = json.loads(Path("/tests/fail_to_pass.json").read_text(encoding="utf-8"))
p2p = json.loads(Path("/tests/pass_to_pass.json").read_text(encoding="utf-8"))

def pytest_counts(stdout: str) -> tuple[int, int]:
    summary = ""
    for line in stdout.splitlines():
        if " in " in line and re.search(r"\\d+ (passed|failed|error)", line):
            summary = line
    def grab(kind: str) -> int:
        match = re.search(rf"(\\d+) {kind}", summary)
        return int(match.group(1)) if match else 0
    return grab("passed"), grab("failed") + grab("error") + grab("errors")

def stamp_ctrf(path: str, passed: int, failed: int) -> None:
    report = Path(path)
    data: dict = {"results": {"summary": {}}}
    if report.is_file():
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {"results": {"summary": {}}}
    summary = data.setdefault("results", {}).setdefault("summary", {})
    summary["passed"] = passed
    summary["failed"] = failed
    summary["other"] = 0
    report.write_text(json.dumps(data), encoding="utf-8")

def run_suite(targets, report_path):
    if not targets:
        return 0, 0, 0
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "--ctrf", report_path, *targets],
        cwd="/app",
        capture_output=True,
        text=True,
    )
    print(proc.stdout)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr)
    passed, failed = pytest_counts(proc.stdout)
    if passed + failed == 0 and proc.returncode != 0:
        print(f"ERROR: Pytest crashed before running tests (rc={proc.returncode})", file=sys.stderr)
        failed = len(targets)
    stamp_ctrf(report_path, passed, failed)
    return passed, failed, proc.returncode

f_pass, f_fail, _ = run_suite(f2p, "/logs/verifier/ctrf_feature.json")
_r_pass, r_fail, r_rc = run_suite(p2p, "/logs/verifier/ctrf_regression.json")

executed = f_pass + f_fail
if r_fail > 0 or r_rc != 0 or executed == 0:
    reward = 0.0
elif f_fail == 0:
    reward = 1.0
else:
    reward = f_pass / executed

Path("/logs/verifier/reward.txt").write_text(f"{reward}\\n", encoding="utf-8")
print(
    f"Computed reward={reward} "
    f"(feature={f_pass} passed, {f_fail} failed, regression_fail={r_fail})"
)
"""
        verifier_py = verifier_py.replace("__FEATURE_FILENAME__", test_filename).replace(
            "__FEATURE_REL__", host_test_path
        )
        test_sh = (
            "#!/bin/bash\n"
            "set -uo pipefail\n\n"
            "export PYTHONDONTWRITEBYTECODE=1\n"
            "mkdir -p /logs/verifier\n"
            "cd /app\n\n"
            "python3 - <<'PY'\n"
            + verifier_py
            + "PY\n"
        )
        (task_dir / "tests" / "test.sh").write_text(test_sh, encoding="utf-8", newline="\n")

        findings = lint_task(task_dir)
        finding_strs = [f"[{f.rule}] {f.path}: {f.message}" for f in findings]

        artifacts = ArtifactSet(
            task_id=spec.task_id,
            spec_hash=spec.frozen_hash,
            solution_patch_hash=solution.patch_hash,
            tests_hash=tests.test_code_hash,
            package_hash=_hash_tree(task_dir),
        )
        return PackagedTaskResult(
            task_dir=task_dir,
            artifacts=artifacts,
            lint_findings=finding_strs,
        )
