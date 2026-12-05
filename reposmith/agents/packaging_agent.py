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
            "    && pip install --no-cache-dir -e /app pytest==9.2.0 pytest-json-ctrf==0.3.5 \\\n"
            "    && chown -R reposmith:reposmith /app\n\n"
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
        test_filename = Path(tests.test_file_path).name
        (task_dir / "tests" / test_filename).write_text(
            tests.test_code.replace("\r\n", "\n"),
            encoding="utf-8",
            newline="\n",
        )
        (task_dir / "tests" / "fail_to_pass.json").write_text(
            json.dumps(tests.fail_to_pass_ids, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (task_dir / "tests" / "pass_to_pass.json").write_text(
            json.dumps(tests.pass_to_pass_targets, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        test_sh = f"""#!/bin/bash
set -uo pipefail

export PYTHONDONTWRITEBYTECODE=1
mkdir -p /logs/verifier
cd /app

python3 - <<'PY'
import json
import subprocess
import sys
from pathlib import Path

f2p_raw = json.loads(Path("/tests/fail_to_pass.json").read_text(encoding="utf-8"))
f2p = [
    t.replace("{tests.test_file_path}", "/tests/{test_filename}", 1)
    if t.startswith("{tests.test_file_path}")
    else f"/tests/{{Path(t.split('::', 1)[0]).name}}::{{t.split('::', 1)[1]}}"
    if "::" in t
    else f"/tests/{test_filename}"
    for t in f2p_raw
]
p2p = json.loads(Path("/tests/pass_to_pass.json").read_text(encoding="utf-8"))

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
    report = Path(report_path)
    if not report.is_file():
        print(
            f"ERROR: Missing CTRF report at {{report_path}} (rc={{proc.returncode}})",
            file=sys.stderr,
        )
        sys.exit(2)
    data = json.loads(report.read_text(encoding="utf-8"))
    summary = data.get("results", {{}}).get("summary", {{}})
    passed = int(summary.get("passed", 0))
    failed = int(summary.get("failed", 0))
    errors = int(summary.get("other", 0))
    if passed + failed + errors == 0 and proc.returncode != 0:
        print(
            f"ERROR: Pytest crashed before running tests (rc={{proc.returncode}})",
            file=sys.stderr,
        )
        sys.exit(2)
    return passed, failed + errors, proc.returncode

f_pass, f_fail, _ = run_suite(f2p, "/logs/verifier/ctrf_feature.json")
r_pass, r_fail, r_rc = run_suite(p2p, "/logs/verifier/ctrf_regression.json")

f_total = len(f2p)
if r_fail > 0 or r_rc != 0:
    reward = 0.0
elif f_total > 0 and f_pass == f_total and f_fail == 0:
    reward = 1.0
elif f_total > 0:
    reward = f_pass / f_total
else:
    reward = 0.0

Path("/logs/verifier/reward.txt").write_text(f"{{reward}}\\n", encoding="utf-8")
print(f"Computed reward={{reward}} (feature={{f_pass}}/{{f_total}}, regression_fail={{r_fail}})")
PY
"""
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
