"""Controlled typed state machine orchestrating the RepoSmith task factory."""

from __future__ import annotations

import json
import logging
import re
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from harbor.models.task.config import TaskConfig

from reposmith.agents import (
    ArchitectProposal,
    FailureCategory,
    IndependentTestEngineer,
    NoveltyCritic,
    PackagingAgent,
    RepositoryAnalyst,
    SolutionEngineer,
    SpecificationAgent,
    TaskArchitect,
    TestAuthorContext,
    VerificationCoordinator,
)
from reposmith.agents.worktree_ops import WorktreeOpError, resolve_repo_test_python, sha256_text
from reposmith.config import Settings
from reposmith.intelligence.models import RepoKnowledgeGraph
from reposmith.pipeline.checkpoint import CheckpointStore
from reposmith.pipeline.diversity import check_candidate_diversity, check_patch_disjointness
from reposmith.pipeline.models import (
    FactoryRunManifest,
    StageRecord,
    TaskRunCheckpoint,
)
from reposmith.pipeline.test_improvement import TestImprovementPipeline
from reposmith.providers import BudgetExceededError, ProviderClient, ProviderError, TokenBudget
from reposmith.sandbox.git_workspace import GitWorkspaceManager
from reposmith.schemas import Candidate, TaskLifecycleState
from reposmith.validation.harbor_runner import HarborRunner

_PATCH_FILE_RE = re.compile(r"^\+\+\+\s+b/src/(.+)\.py$", re.M)

logger = logging.getLogger("reposmith.pipeline")


class PipelineCancelledError(RuntimeError):
    """Raised when cancellation is requested between pipeline stages."""


def _read_test_style_sample(repo_root: Path, graph: RepoKnowledgeGraph) -> str:
    for rel in graph.test_mapping.test_files:
        if rel.endswith("test_options.py") or rel.endswith("test_basic.py"):
            lines = (repo_root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()
            return "\n".join(lines[:45])
    if graph.test_mapping.test_files:
        rel = graph.test_mapping.test_files[0]
        lines = (repo_root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[:45])
    return "from click.testing import CliRunner\n"


class TaskFactoryPipeline:
    """Controlled state machine coordinating generation, isolation, verification, and packaging."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: ProviderClient,
        workspaces_root: Path | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.workspaces_root = (workspaces_root or Path("workspaces")).resolve()
        self.git_mgr = GitWorkspaceManager(self.workspaces_root)
        self.checkpoints = CheckpointStore(settings.output_dir / "runs")
        self.python_exe = resolve_repo_test_python(
            self.workspaces_root, Path(settings.workspace_dir)
        )
        self.analyst = RepositoryAnalyst(
            upstream_url=settings.upstream_url,
            base_commit=settings.base_commit,
            workspaces_root=self.workspaces_root,
            workspace_dir=settings.workspace_dir,
            cache_root=settings.output_dir / "cache" / "intelligence",
            allow_unapproved=settings.allow_custom_repos,
        )
        self.architect = TaskArchitect(client)
        self.critic = NoveltyCritic(client)
        self.spec_agent = SpecificationAgent(client)
        self.solution_engineer = SolutionEngineer(client)
        self.test_engineer = IndependentTestEngineer(client)
        self.packager = PackagingAgent()

    def _check_cancelled(self, run_id: str) -> None:
        if self.checkpoints.is_cancelled(run_id):
            raise PipelineCancelledError(f"Run {run_id} was cancelled via checkpoint flag.")

    def _record_stage(
        self,
        cp: TaskRunCheckpoint,
        *,
        stage: TaskLifecycleState,
        role: str,
        status: str,
        started_at: datetime,
        tokens: int = 0,
        hashes: dict[str, str] | None = None,
        details: str = "",
    ) -> None:
        finished = datetime.now(UTC)
        used_model = self.client.model
        if used_model and used_model not in cp.models_used:
            cp.models_used.append(used_model)
        cp.stage_records.append(
            StageRecord(
                stage=stage,
                agent_role=role,
                attempt=cp.attempt,
                status=status,
                started_at=started_at,
                finished_at=finished,
                duration_sec=round((finished - started_at).total_seconds(), 3),
                tokens_used=tokens,
                cache_hits=self.client.budget.cache_hits,
                model_used=used_model,
                artifact_hashes=hashes or {},
                details=details,
            )
        )

    def _execute_task_state_machine(
        self,
        *,
        cp: TaskRunCheckpoint,
        manifest: FactoryRunManifest,
        graph: RepoKnowledgeGraph,
        repo_root: Path,
        progress_callback: Callable[[str], None] | None = None,
    ) -> TaskRunCheckpoint:
        assert cp.proposal is not None
        proposal = cp.proposal
        verifier = VerificationCoordinator(
            workspaces_root=self.workspaces_root,
            base_repo_dir=self.settings.workspace_dir,
            base_commit=graph.snapshot.base_commit,
        )
        style_sample = _read_test_style_sample(repo_root, graph)
        regression_files = list(graph.test_mapping.test_files) or ["tests/test_basic.py"]

        spec_feedback: str | None = None
        sol_feedback: str | None = None
        test_feedback: str | None = None
        prev_test_code: str | None = None

        while cp.stage not in {TaskLifecycleState.ACCEPTED, TaskLifecycleState.REJECTED}:
            self._check_cancelled(cp.run_id)

            # Stage 1: DISCOVERED -> SPECIFIED
            if cp.stage == TaskLifecycleState.DISCOVERED or cp.spec is None:
                started = datetime.now(UTC)
                bundle = self.analyst.retrieve(
                    repo_root=repo_root,
                    graph=graph,
                    query=f"{proposal.retrieval_query} {' '.join(proposal.target_symbols)}",
                    token_budget_chars=10_000,
                    max_snippets=6,
                )
                next_ver = (cp.spec.version + 1) if cp.spec is not None else 1
                try:
                    spec, spec_draft, spec_res = self.spec_agent.specify(
                        task_id=cp.task_id,
                        version=next_ver,
                        proposal=proposal,
                        context_bundle=bundle,
                        diagnostic_feedback=spec_feedback,
                    )
                except BudgetExceededError:
                    raise
                except ProviderError as exc:
                    cp.error_history.append(f"attempt {cp.attempt} spec error: {exc}")
                    self._record_stage(
                        cp,
                        stage=TaskLifecycleState.SPECIFIED,
                        role="specification_agent",
                        status="error",
                        started_at=started,
                        details=str(exc),
                    )
                    if cp.attempt >= cp.max_retries:
                        cp.stage = TaskLifecycleState.REJECTED
                        self.checkpoints.save_task(cp)
                        break
                    cp.attempt += 1
                    if progress_callback:
                        progress_callback(
                            f"[{cp.task_id}] [retry] Attempt {cp.attempt}/{cp.max_retries} "
                            "-> target=specification"
                        )
                    spec_feedback = str(exc)
                    self.checkpoints.save_task(cp)
                    continue
                cp.spec = spec
                cp.slug = spec_draft.slug
                cp.invalidate_from_spec()
                cp.stage = TaskLifecycleState.SPECIFIED
                self._record_stage(
                    cp,
                    stage=TaskLifecycleState.SPECIFIED,
                    role="specification_agent",
                    status="ok",
                    started_at=started,
                    tokens=spec_res.usage.total_tokens,
                    hashes={"spec_hash": spec.frozen_hash},
                    details=f"slug={cp.slug}",
                )
                self.checkpoints.save_task(cp)

            self._check_cancelled(cp.run_id)

            # Stage 2: SPECIFIED -> ARTIFACTS_READY (strictly separated solution & tests)
            if cp.stage == TaskLifecycleState.SPECIFIED or cp.solution is None or cp.tests is None:
                assert cp.spec is not None
                assert cp.slug is not None
                context_bundle = self.analyst.retrieve(
                    repo_root=repo_root,
                    graph=graph,
                    query=f"{proposal.retrieval_query} {' '.join(proposal.target_symbols)}",
                    token_budget_chars=6_000,
                    max_snippets=3,
                )

                if cp.solution is None:
                    sol_started = datetime.now(UTC)
                    wt_sol_rel = Path("_agent_work") / f"{cp.run_id}-{cp.task_id}-sol-{cp.attempt}"
                    wt_sol = self.git_mgr.create_isolated_worktree(
                        base_repo_dir=self.settings.workspace_dir,
                        worktree_dir=wt_sol_rel,
                        base_commit=graph.snapshot.base_commit,
                    )
                    try:
                        sol_out = self.solution_engineer.implement(
                            spec=cp.spec,
                            context_bundle=context_bundle,
                            worktree_dir=wt_sol,
                            python_exe=self.python_exe,
                            diagnostic_feedback=sol_feedback,
                            target_symbols=proposal.target_symbols,
                            progress_callback=progress_callback,
                        )
                        cp.solution = sol_out
                        self._record_stage(
                            cp,
                            stage=TaskLifecycleState.ARTIFACTS_READY,
                            role="solution_engineer",
                            status="ok",
                            started_at=sol_started,
                            tokens=sol_out.usage.total_tokens,
                            hashes={"solution_patch_hash": sol_out.patch_hash},
                            details=f"modified={sol_out.modified_files}",
                        )
                    except (WorktreeOpError, ProviderError) as exc:
                        cp.error_history.append(f"attempt {cp.attempt} solution error: {exc}")
                        self._record_stage(
                            cp,
                            stage=TaskLifecycleState.ARTIFACTS_READY,
                            role="solution_engineer",
                            status="error",
                            started_at=sol_started,
                            details=str(exc),
                        )
                        if cp.attempt >= cp.max_retries:
                            cp.stage = TaskLifecycleState.REJECTED
                            self.checkpoints.save_task(cp)
                            break
                        cp.attempt += 1
                        if progress_callback:
                            progress_callback(
                                f"[{cp.task_id}] [retry] Attempt {cp.attempt}/{cp.max_retries} "
                                "-> target=solution (edit/syntax)"
                            )
                        sol_feedback = str(exc)
                        self.checkpoints.save_task(cp)
                        continue
                    finally:
                        try:
                            self.git_mgr.remove_isolated_worktree(
                                base_repo_dir=self.settings.workspace_dir,
                                worktree_dir=wt_sol_rel,
                            )
                        except Exception:
                            shutil.rmtree(wt_sol, ignore_errors=True)

                if cp.tests is None:
                    test_started = datetime.now(UTC)
                    wt_test_rel = (
                        Path("_agent_work") / f"{cp.run_id}-{cp.task_id}-test-{cp.attempt}"
                    )
                    wt_test = self.git_mgr.create_isolated_worktree(
                        base_repo_dir=self.settings.workspace_dir,
                        worktree_dir=wt_test_rel,
                        base_commit=graph.snapshot.base_commit,
                    )
                    try:
                        # Strict isolation: TestAuthorContext excludes ALL solution data
                        author_ctx = TestAuthorContext(
                            spec=cp.spec,
                            repository_url=graph.snapshot.upstream_url,
                            base_commit=graph.snapshot.base_commit,
                            package_name=graph.package_name,
                            context_bundle=context_bundle,
                            existing_test_style_sample=style_sample,
                            candidate_regression_files=regression_files,
                            diagnostic_feedback=test_feedback,
                            previous_test_code=prev_test_code,
                        )
                        test_out = self.test_engineer.author_tests(
                            author_ctx=author_ctx,
                            slug=cp.slug,
                            worktree_dir=wt_test,
                            python_exe=self.python_exe,
                        )
                        cp.tests = test_out
                        self._record_stage(
                            cp,
                            stage=TaskLifecycleState.ARTIFACTS_READY,
                            role="independent_test_engineer",
                            status="ok",
                            started_at=test_started,
                            tokens=test_out.usage.total_tokens,
                            hashes={"tests_hash": test_out.test_code_hash},
                            details=f"fail_to_pass={len(test_out.fail_to_pass_ids)}",
                        )
                    except (WorktreeOpError, ProviderError) as exc:
                        cp.error_history.append(f"attempt {cp.attempt} test error: {exc}")
                        self._record_stage(
                            cp,
                            stage=TaskLifecycleState.ARTIFACTS_READY,
                            role="independent_test_engineer",
                            status="error",
                            started_at=test_started,
                            details=str(exc),
                        )
                        if cp.attempt >= cp.max_retries:
                            cp.stage = TaskLifecycleState.REJECTED
                            self.checkpoints.save_task(cp)
                            break
                        cp.attempt += 1
                        if progress_callback:
                            progress_callback(
                                f"[{cp.task_id}] [retry] Attempt {cp.attempt}/{cp.max_retries} "
                                "-> target=tests"
                            )
                        test_feedback = str(exc)
                        self.checkpoints.save_task(cp)
                        continue
                    finally:
                        try:
                            self.git_mgr.remove_isolated_worktree(
                                base_repo_dir=self.settings.workspace_dir,
                                worktree_dir=wt_test_rel,
                            )
                        except Exception:
                            shutil.rmtree(wt_test, ignore_errors=True)

                cp.stage = TaskLifecycleState.ARTIFACTS_READY
                self.checkpoints.save_task(cp)

            self._check_cancelled(cp.run_id)

            # Stage 3: ARTIFACTS_READY -> VALIDATING -> ACCEPTED / RETRY / REJECTED
            if cp.stage in {TaskLifecycleState.ARTIFACTS_READY, TaskLifecycleState.VALIDATING}:
                assert cp.spec is not None
                assert cp.slug is not None
                assert cp.solution is not None
                assert cp.tests is not None

                cp.stage = TaskLifecycleState.VALIDATING
                if progress_callback:
                    progress_callback(
                        f"[{cp.task_id}] [diff-val] Attempt {cp.attempt}/{cp.max_retries}: "
                        "running fast isolated differential pytest..."
                    )
                val_started = datetime.now(UTC)
                diag = verifier.verify_differential(
                    run_id=cp.run_id,
                    solution=cp.solution,
                    tests=cp.tests,
                )
                if diag.revised_test_code and diag.revised_fail_to_pass_ids:
                    cp.tests = cp.tests.model_copy(
                        update={
                            "test_code": diag.revised_test_code,
                            "test_code_hash": sha256_text(diag.revised_test_code),
                            "fail_to_pass_ids": diag.revised_fail_to_pass_ids,
                        }
                    )
                cp.diagnostic = diag
                self._record_stage(
                    cp,
                    stage=TaskLifecycleState.VALIDATING,
                    role="verification_coordinator",
                    status="passed" if diag.passed else "failed",
                    started_at=val_started,
                    details=diag.summary,
                )

                if diag.passed:
                    pkg_started = datetime.now(UTC)
                    packaged = self.packager.assemble(
                        output_tasks_root=self.settings.output_dir / "tasks",
                        slug=cp.slug,
                        snapshot=graph.snapshot,
                        spec=cp.spec,
                        solution=cp.solution,
                        tests=cp.tests,
                    )
                    cp.packaged_task_dir = str(packaged.task_dir)
                    cp.artifacts = packaged.artifacts
                    cp.lint_findings = packaged.lint_findings
                    cp.harbor_docker_verified = False
                    cp.stage = TaskLifecycleState.ACCEPTED
                    self._record_stage(
                        cp,
                        stage=TaskLifecycleState.ACCEPTED,
                        role="packaging_agent",
                        status="ok" if not packaged.lint_findings else "lint_warnings",
                        started_at=pkg_started,
                        hashes={"package_hash": packaged.artifacts.package_hash},
                        details=f"dir={packaged.task_dir}, lint={len(packaged.lint_findings)}",
                    )
                    self.checkpoints.save_task(cp)
                    break

                cp.error_history.append(
                    f"attempt {cp.attempt} [{diag.failure_category.value}]: {diag.summary}"
                )
                if (
                    diag.retry_target == "solution"
                    and len(cp.error_history) >= 2
                    and cp.error_history[-1] == cp.error_history[-2]
                ):
                    diag = diag.model_copy(update={"retry_target": "tests"})
                if cp.attempt >= cp.max_retries:
                    cp.stage = TaskLifecycleState.REJECTED
                    self.checkpoints.save_task(cp)
                    break

                cp.attempt += 1
                if progress_callback:
                    progress_callback(
                        f"[{cp.task_id}] [retry] Attempt {cp.attempt}/{cp.max_retries} "
                        f"-> target={diag.retry_target} ({diag.failure_category.value})"
                    )
                if diag.retry_target == "solution":
                    sol_feedback = f"{diag.summary}\n{diag.details}"
                    cp.solution = None
                    cp.stage = TaskLifecycleState.SPECIFIED
                elif diag.retry_target == "tests":
                    test_feedback = f"{diag.summary}\n{diag.details}"
                    prev_test_code = cp.tests.test_code
                    cp.tests = None
                    cp.stage = TaskLifecycleState.SPECIFIED
                else:
                    spec_feedback = f"{diag.summary}\n{diag.details}"
                    cp.invalidate_from_spec()
                    cp.stage = TaskLifecycleState.DISCOVERED
                self.checkpoints.save_task(cp)

        manifest.models_used = list(self.client.models_used)
        manifest.budget = self.client.budget
        self.checkpoints.save_manifest(manifest)
        return cp

    def _load_existing_task_avoidance(
        self,
    ) -> tuple[list[str], list[ArchitectProposal], dict[str, str], set[str]]:
        """Discover packaged tasks and prior rejected task fingerprints to prevent repeats."""
        tasks_root = self.settings.output_dir / "tasks"
        avoid_titles: list[str] = []
        existing_props: list[ArchitectProposal] = []
        existing_patches: dict[str, str] = {}
        covered_modules: set[str] = set()
        if tasks_root.is_dir():
            for tdir in sorted(p for p in tasks_root.iterdir() if p.is_dir()):
                inst = tdir / "instruction.md"
                patch_p = tdir / "solution" / "solution.patch"
                toml_p = tdir / "task.toml"
                if not (inst.is_file() and patch_p.is_file() and toml_p.is_file()):
                    continue
                inst_text = inst.read_text(encoding="utf-8", errors="ignore").strip()
                patch_text = patch_p.read_text(encoding="utf-8", errors="ignore")
                first_line = inst_text.splitlines()[0] if inst_text else tdir.name
                avoid_titles.append(f"{tdir.name}: {first_line[:140]}")
                existing_patches[tdir.name] = patch_text

                matched_mods = [
                    m.replace("/", ".") for m in _PATCH_FILE_RE.findall(patch_text)
                ]
                target_module = matched_mods[0] if matched_mods else "unknown"
                covered_modules.add(target_module)
                target_comp = target_module.split(".")[-1]
                sym_re = r"\b(?:class|def)\s+([A-Za-z_][A-Za-z0-9_]*)"
                symbols = sorted(set(re.findall(sym_re, patch_text)))
                try:
                    cfg = TaskConfig.model_validate_toml(toml_p.read_text(encoding="utf-8"))
                    summary = str(cfg.metadata.get("name", tdir.name))
                except Exception:
                    summary = tdir.name

                existing_props.append(
                    ArchitectProposal(
                        candidate_id=f"existing-{tdir.name[:16]}",
                        title=f"{tdir.name} ({summary})",
                        feature_summary=inst_text[:280],
                        target_component=target_comp,
                        target_module=target_module,
                        target_symbols=symbols or [target_comp],
                        proposed_identifiers=symbols[:4] or [tdir.name.replace("-", "_")],
                        rationale="Already packaged task.",
                        retrieval_query=target_comp,
                    )
                )

        if covered_modules:
            avoid_titles.insert(
                0,
                "COVERED MODULES (DO NOT propose these again; pick an uncovered module from "
                "the repository map): "
                + ", ".join(sorted(covered_modules)),
            )

        runs_root = self.settings.output_dir / "runs"
        if runs_root.is_dir():
            seen_rejected: set[str] = set()
            rejected_notes: list[str] = []
            for rdir in sorted(
                (p for p in runs_root.iterdir() if p.is_dir()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:5]:
                tdir_sub = rdir / "tasks"
                if not tdir_sub.is_dir():
                    continue
                for tf in sorted(tdir_sub.glob("task-*.json")):
                    try:
                        data = json.loads(tf.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    if data.get("stage") != "REJECTED":
                        continue
                    prop = data.get("proposal") or {}
                    title = str(prop.get("title", "")).strip()
                    mod = str(prop.get("target_module", "")).strip()
                    fp = f"{mod}:{title.lower()}"
                    if title and fp not in seen_rejected:
                        seen_rejected.add(fp)
                        rejected_notes.append(f"[prior-rejected] {title} ({mod})")
                        if len(rejected_notes) >= 10:
                            break
                if len(rejected_notes) >= 10:
                    break
            avoid_titles.extend(rejected_notes)

        return avoid_titles, existing_props, existing_patches, covered_modules

    def _run_post_package_gates(
        self,
        *,
        final_cp: TaskRunCheckpoint,
        existing_patches: dict[str, str],
        improve_tests: bool,
        target_mutation_score: float,
        validate_harbor: bool,
        harbor_repeats: int,
        mutation_workers: int,
        progress_callback: Callable[[str], None] | None,
    ) -> bool:
        """Apply disjointness check, optional adversarial repair, and Harbor Docker gates."""
        if final_cp.stage != TaskLifecycleState.ACCEPTED or not final_cp.packaged_task_dir:
            return False

        pkg_dir = Path(final_cp.packaged_task_dir)
        slug = pkg_dir.name
        patch_p = pkg_dir / "solution" / "solution.patch"
        patch_text = patch_p.read_text(encoding="utf-8") if patch_p.is_file() else ""

        disjoint = check_patch_disjointness({**existing_patches, slug: patch_text})
        if not disjoint.is_disjoint:
            final_cp.stage = TaskLifecycleState.REJECTED
            final_cp.error_history.append(
                f"Patch conflicts with existing task(s): {disjoint.overlapping_hunks}"
            )
            shutil.rmtree(pkg_dir, ignore_errors=True)
            self.checkpoints.save_task(final_cp)
            return False

        if improve_tests:
            imp_started = datetime.now(UTC)
            improver = TestImprovementPipeline(
                client=self.client,
                evidence_root=self.settings.output_dir / "evidence",
                workspaces_root=self.workspaces_root,
            )
            try:
                imp_rep = improver.improve_task(
                    pkg_dir,
                    target_score=target_mutation_score,
                    max_iterations=3,
                    workers=mutation_workers,
                    run_final_harbor=False,
                    progress_callback=progress_callback,
                )
            except BudgetExceededError:
                shutil.rmtree(pkg_dir, ignore_errors=True)
                raise
            except (ProviderError, OSError, RuntimeError, ValueError) as exc:
                final_cp.stage = TaskLifecycleState.REJECTED
                final_cp.error_history.append(f"Mutation/repair failed: {exc}")
                shutil.rmtree(pkg_dir, ignore_errors=True)
                self.checkpoints.save_task(final_cp)
                return False
            self._record_stage(
                final_cp,
                stage=TaskLifecycleState.ACCEPTED,
                role="adversarial_test_repair",
                status="ok" if imp_rep.target_reached else "below_target",
                started_at=imp_started,
                tokens=imp_rep.total_usage.total_tokens,
                details=imp_rep.summary,
            )
            if not imp_rep.target_reached:
                final_cp.stage = TaskLifecycleState.REJECTED
                final_cp.error_history.append(
                    f"Mutation score {imp_rep.final_mutation_score:.2%} < "
                    f"{target_mutation_score:.0%} gate after repair loop"
                )
                self.checkpoints.save_task(final_cp)
                return False
            self.checkpoints.save_task(final_cp)

        if validate_harbor:
            hb_started = datetime.now(UTC)
            runner = HarborRunner(
                evidence_root=self.settings.output_dir / "evidence",
                secrets=self.settings.configured_secret_values(),
            )
            h_rep = runner.validate_task(
                pkg_dir,
                repeats=harbor_repeats,
                delete_env=True,
                timeout_sec=900.0,
                progress_callback=progress_callback,
            )
            final_cp.harbor_docker_verified = h_rep.overall_passed
            self._record_stage(
                final_cp,
                stage=TaskLifecycleState.ACCEPTED,
                role="harbor_docker_validation",
                status="ok" if h_rep.overall_passed else "failed",
                started_at=hb_started,
                details=h_rep.summary,
            )
            if not h_rep.overall_passed:
                final_cp.error_history.append(
                    f"Harbor validation failed [{h_rep.failure_category.value}]: {h_rep.summary}"
                )
                if h_rep.failure_category != FailureCategory.HARNESS_ERROR:
                    final_cp.stage = TaskLifecycleState.REJECTED
                    self.checkpoints.save_task(final_cp)
                    return False
                self.checkpoints.save_task(final_cp)
            self.checkpoints.save_task(final_cp)

        existing_patches[slug] = patch_text
        return True

    def run(
        self,
        *,
        max_tasks: int = 1,
        pool_size: int = 6,
        max_retries: int | None = None,
        run_id: str | None = None,
        use_cache: bool = True,
        improve_tests: bool = False,
        target_mutation_score: float = 0.90,
        validate_harbor: bool = False,
        harbor_repeats: int = 1,
        mutation_workers: int = 4,
        avoid_existing: bool = True,
        max_waves: int = 2,
        progress_callback: Callable[[str], None] | None = None,
    ) -> FactoryRunManifest:
        """Execute end-to-end candidate discovery, filtering, generation, and packaging."""
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        effective_run_id = run_id or f"run-{stamp}-{uuid4().hex[:6]}"
        retries = max_retries or self.settings.max_candidate_retries

        if progress_callback:
            progress_callback(f"[analyst] Analyzing repository ({self.settings.workspace_dir})...")
        graph, report = self.analyst.analyze(use_cache=use_cache, max_opportunities=15)
        repo_root = self.git_mgr.resolve_workspace_path(self.settings.workspace_dir)

        avoid_titles: list[str] = []
        accepted_proposals: list[ArchitectProposal] = []
        existing_patches: dict[str, str] = {}
        covered_modules: set[str] = set()
        if avoid_existing:
            avoid_titles, accepted_proposals, existing_patches, covered_modules = (
                self._load_existing_task_avoidance()
            )
            if progress_callback and avoid_titles:
                progress_callback(
                    f"[pipeline] Loaded {len(existing_patches)} packaged task(s), "
                    f"{len(covered_modules)} covered module(s), and prior failed fingerprints"
                )

        manifest = FactoryRunManifest(
            run_id=effective_run_id,
            snapshot=graph.snapshot,
            max_tasks=max_tasks,
            pool_size=pool_size,
            llm_model=self.client.model,
            models_used=list(self.client.models_used),
            budget=self.client.budget,
        )
        self.checkpoints.save_manifest(manifest)

        global_idx = 0
        rejected_in_run: list[ArchitectProposal] = []
        try:
            for wave in range(1, max_waves + 1):
                if len(manifest.accepted_task_ids) >= max_tasks:
                    break
                self._check_cancelled(effective_run_id)
                if progress_callback:
                    progress_callback(
                        f"[architect] Wave {wave}/{max_waves}: proposing {pool_size} candidate(s)"
                    )
                candidates, valid_proposals, _ = self.architect.propose_pool(
                    graph=graph,
                    report=report,
                    pool_size=pool_size,
                    avoid_titles=avoid_titles,
                )
                manifest.candidate_pool.extend(valid_proposals)

                wave_accepted: list[ArchitectProposal] = []
                wave_diversity_baseline = list(accepted_proposals)
                for prop in valid_proposals:
                    self._check_cancelled(effective_run_id)
                    avoid_titles.append(f"{prop.candidate_id}: {prop.title} ({prop.target_module})")
                    try:
                        decision, _ = self.critic.evaluate(proposal=prop, graph=graph)
                    except BudgetExceededError:
                        raise
                    except ProviderError as exc:
                        logger.warning(
                            "Critic failed for %s (%s); skipping proposal.",
                            prop.candidate_id,
                            exc,
                        )
                        continue
                    manifest.critic_decisions.append(decision)
                    if not decision.accepted:
                        continue
                    dup_rejected = check_candidate_diversity(
                        prop, rejected_in_run, similarity_threshold=0.68
                    )
                    if not dup_rejected.is_diverse:
                        manifest.critic_decisions[-1] = decision.model_copy(
                            update={
                                "accepted": False,
                                "rejection_reason": (
                                    "Matches prior rejected proposal in this run: "
                                    + "; ".join(dup_rejected.reasons)
                                ),
                            }
                        )
                        continue
                    if prop.target_module in covered_modules and any(
                        p.target_module not in covered_modules for p in valid_proposals
                    ):
                        manifest.critic_decisions[-1] = decision.model_copy(
                            update={
                                "accepted": False,
                                "rejection_reason": (
                                    f"Module {prop.target_module} already covered; "
                                    "preferring uncovered Click component"
                                ),
                            }
                        )
                        continue
                    div = check_candidate_diversity(prop, wave_diversity_baseline)
                    if not div.is_diverse:
                        manifest.critic_decisions[-1] = decision.model_copy(
                            update={
                                "accepted": False,
                                "rejection_reason": "; ".join(div.reasons),
                            }
                        )
                        continue
                    wave_diversity_baseline.append(prop)
                    wave_accepted.append(prop)

                self.checkpoints.save_manifest(manifest)

                for prop in wave_accepted:
                    if len(manifest.accepted_task_ids) >= max_tasks:
                        break
                    global_idx += 1
                    task_id = f"task-{global_idx:02d}-{prop.candidate_id}"
                    if progress_callback:
                        progress_callback(
                            f"[{task_id}] Generating & validating '{prop.title}' "
                            f"({prop.target_module})..."
                        )
                    cand = next(
                        (c for c in candidates if c.candidate_id == prop.candidate_id),
                        Candidate(
                            candidate_id=prop.candidate_id,
                            title=prop.title,
                            feature_summary=prop.feature_summary,
                            affected_symbols=prop.target_symbols,
                            accepted=True,
                        ),
                    ).model_copy(update={"accepted": True})

                    cp = TaskRunCheckpoint(
                        run_id=effective_run_id,
                        task_id=task_id,
                        stage=TaskLifecycleState.DISCOVERED,
                        max_retries=retries,
                        candidate=cand,
                        proposal=prop,
                    )
                    manifest.task_ids.append(task_id)
                    self.checkpoints.save_task(cp)
                    manifest.models_used = list(self.client.models_used)
                    manifest.budget = self.client.budget
                    self.checkpoints.save_manifest(manifest)

                    final_cp = self._execute_task_state_machine(
                        cp=cp,
                        manifest=manifest,
                        graph=graph,
                        repo_root=repo_root,
                        progress_callback=progress_callback,
                    )
                    passed_all = self._run_post_package_gates(
                        final_cp=final_cp,
                        existing_patches=existing_patches,
                        improve_tests=improve_tests,
                        target_mutation_score=target_mutation_score,
                        validate_harbor=validate_harbor,
                        harbor_repeats=harbor_repeats,
                        mutation_workers=mutation_workers,
                        progress_callback=progress_callback,
                    )
                    if passed_all:
                        accepted_proposals.append(prop)
                        manifest.accepted_task_ids.append(task_id)
                        if progress_callback:
                            progress_callback(
                                f"[{task_id}] ACCEPTED "
                                f"({len(manifest.accepted_task_ids)}/{max_tasks})"
                            )
                    else:
                        rejected_in_run.append(prop)
                        avoid_titles.append(
                            f"[DO NOT REPEAT - pick DIFFERENT module/symbols]: {prop.title} "
                            f"(module={prop.target_module}, symbols={prop.target_symbols})"
                        )
                        manifest.rejected_task_ids.append(task_id)
                        if progress_callback:
                            progress_callback(
                                f"[{task_id}] REJECTED: {final_cp.error_history[-1:]}"
                            )
                    manifest.models_used = list(self.client.models_used)
                    manifest.budget = self.client.budget
                    self.checkpoints.save_manifest(manifest)

            manifest.status = (
                "completed"
                if len(manifest.accepted_task_ids) >= max_tasks
                else "completed_partial"
            )
        except PipelineCancelledError:
            manifest.status = "cancelled"
            manifest.cancel_requested = True
        except BudgetExceededError as exc:
            logger.warning("Token budget reached: %s", exc)
            manifest.status = "budget_exhausted"

        manifest.models_used = list(self.client.models_used)
        manifest.budget = self.client.budget
        self.checkpoints.save_manifest(manifest)
        return manifest

    def resume_run(
        self,
        run_id: str,
        *,
        improve_tests: bool = False,
        target_mutation_score: float = 0.90,
        validate_harbor: bool = False,
        harbor_repeats: int = 1,
        mutation_workers: int = 4,
        progress_callback: Callable[[str], None] | None = None,
    ) -> FactoryRunManifest:
        """Resume an interrupted run from its saved manifest and per-task checkpoints."""
        manifest = self.checkpoints.load_manifest(run_id)
        if manifest.cancel_requested or self.checkpoints.is_cancelled(run_id):
            manifest.status = "cancelled"
            self.checkpoints.save_manifest(manifest)
            return manifest

        graph, _ = self.analyst.analyze(use_cache=True)
        repo_root = self.git_mgr.resolve_workspace_path(self.settings.workspace_dir)
        restored_budget = TokenBudget.model_validate(manifest.budget.model_dump())
        restored_budget.max_total_tokens = max(
            restored_budget.max_total_tokens, self.client.budget.max_total_tokens
        )
        restored_budget.max_calls = max(
            restored_budget.max_calls, self.client.budget.max_calls
        )
        self.client.budget = restored_budget
        _, _, existing_patches, _ = self._load_existing_task_avoidance()

        try:
            for task_id in manifest.task_ids:
                if len(manifest.accepted_task_ids) >= manifest.max_tasks:
                    break
                cp = self.checkpoints.load_task(run_id, task_id)
                if cp.stage in {TaskLifecycleState.ACCEPTED, TaskLifecycleState.REJECTED}:
                    continue
                if progress_callback:
                    prop_title = cp.proposal.title if cp.proposal else task_id
                    progress_callback(f"[{task_id}] Resuming '{prop_title}' ({cp.stage.value})...")
                final_cp = self._execute_task_state_machine(
                    cp=cp,
                    manifest=manifest,
                    graph=graph,
                    repo_root=repo_root,
                    progress_callback=progress_callback,
                )
                passed_all = self._run_post_package_gates(
                    final_cp=final_cp,
                    existing_patches=existing_patches,
                    improve_tests=improve_tests,
                    target_mutation_score=target_mutation_score,
                    validate_harbor=validate_harbor,
                    harbor_repeats=harbor_repeats,
                    mutation_workers=mutation_workers,
                    progress_callback=progress_callback,
                )
                if passed_all and task_id not in manifest.accepted_task_ids:
                    manifest.accepted_task_ids.append(task_id)
                    if progress_callback:
                        progress_callback(
                            f"[{task_id}] ACCEPTED ({len(manifest.accepted_task_ids)}/"
                            f"{manifest.max_tasks})"
                        )
                elif not passed_all and task_id not in manifest.rejected_task_ids:
                    manifest.rejected_task_ids.append(task_id)
                    if progress_callback:
                        progress_callback(
                            f"[{task_id}] REJECTED: {final_cp.error_history[-1:]}"
                        )
                self.checkpoints.save_manifest(manifest)

            manifest.status = (
                "completed"
                if len(manifest.accepted_task_ids) >= manifest.max_tasks
                else "completed_partial"
            )
        except PipelineCancelledError:
            manifest.status = "cancelled"
            manifest.cancel_requested = True
        except BudgetExceededError as exc:
            logger.warning("Token budget reached on resume: %s", exc)
            manifest.status = "budget_exhausted"

        manifest.models_used = list(self.client.models_used)
        manifest.budget = self.client.budget
        self.checkpoints.save_manifest(manifest)
        return manifest
