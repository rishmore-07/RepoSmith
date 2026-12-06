"""RepoSmith command-line interface."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from reposmith import __version__
from reposmith.config import load_settings
from reposmith.intelligence import analyze_repository, retrieve_context
from reposmith.logging import configure_logging
from reposmith.pipeline import (
    TaskFactoryPipeline,
    TestImprovementPipeline,
    build_benchmark_quality_report,
    export_benchmark,
    replay_benchmark,
)
from reposmith.providers import ProviderError, TokenBudget, build_provider_client
from reposmith.sandbox.git_workspace import GitWorkspaceError
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.validation import HarborRunner, MutationRunner

app = typer.Typer(
    name="reposmith",
    help="Automated proof-carrying coding benchmark factory for Innodata Track 1.",
    no_args_is_help=True,
)
console = Console()


def _resolve_executable(name: str) -> str | None:
    found = shutil.which(name)
    if found is not None:
        return found
    venv_dir = Path(sys.executable).parent
    for suffix in ("", ".exe"):
        candidate = venv_dir / f"{name}{suffix}"
        if candidate.is_file():
            return str(candidate)
    return None


def _probe_cmd(args: list[str]) -> tuple[bool, str]:
    exe = _resolve_executable(args[0])
    if exe is None:
        return False, "not found on PATH"
    env = os.environ.copy()
    env.setdefault("HARBOR_TELEMETRY", "0")
    proc = run_hidden([exe, *args[1:]], env=env, timeout_sec=15.0)
    raw = (proc.stdout or proc.stderr) if proc.returncode == 0 else (proc.stderr or proc.stdout)
    output = raw.strip().splitlines()
    first_line = output[0] if output else f"exit {proc.returncode}"
    return proc.returncode == 0, first_line


@app.callback()
def main() -> None:
    """RepoSmith CLI root."""


@app.command("version")
def version_cmd() -> None:
    """Print RepoSmith version."""
    console.print(f"reposmith {__version__}")


@app.command("check-env")
def check_env_cmd() -> None:
    """Verify Git, Python, Docker, Harbor 0.25.x, and runtime LLM configuration."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())

    checks: list[tuple[str, bool, str]] = [
        ("Python", sys.version_info >= (3, 11), sys.version.split()[0]),
    ]
    for label, cmd in (
        ("Git", ["git", "--version"]),
        ("Docker", ["docker", "info", "--format", "{{.ServerVersion}} ({{.OSType}})"]),
        ("Harbor", ["harbor", "--version"]),
    ):
        ok, detail = _probe_cmd(cmd)
        checks.append((label, ok, detail))

    api_key = settings.active_api_key()
    checks.append(
        (
            f"LLM key ({settings.llm_provider})",
            api_key is not None,
            "configured" if api_key is not None else "missing (set in .env or environment)",
        )
    )

    table = Table(title="RepoSmith Phase 0 Environment Check")
    table.add_column("Component")
    table.add_column("Status")
    table.add_column("Details")
    for name, ok, detail in checks:
        status = "[green]OK[/green]" if ok else "[yellow]MISSING/FAIL[/yellow]"
        table.add_row(name, status, detail)
    console.print(table)

    hard_failures = [c for c in checks[:4] if not c[1]]
    if hard_failures:
        raise typer.Exit(code=1)


def _not_implemented(phase_name: str) -> None:
    console.print(f"[yellow]{phase_name} is scheduled for a later phase.[/yellow]")
    raise typer.Exit(code=2)


@app.command("inspect")
def inspect_cmd(
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", help="Path to cloned upstream repository inside workspaces/."),
    ] = None,
    commit: Annotated[
        str | None,
        typer.Option("--commit", help="Pinned 40-character commit SHA."),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", help="Write machine-readable JSON analysis to this path."),
    ] = None,
    query: Annotated[
        str | None,
        typer.Option(
            "--query",
            help="Optional context retrieval query to preview bounded snippets.",
        ),
    ] = None,
    max_opportunities: Annotated[
        int,
        typer.Option("--max-opportunities", min=1, max=30, help="Maximum feature opportunities."),
    ] = 10,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Bypass commit-SHA analysis cache."),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit full machine-readable JSON to stdout."),
    ] = False,
) -> None:
    """Inspect pinned upstream repository and produce structured knowledge graph."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())

    target_workspace = workspace or settings.workspace_dir
    target_commit = commit or settings.base_commit
    workspaces_root = Path("workspaces").resolve()
    cache_root = settings.output_dir / "cache" / "intelligence"

    try:
        graph, cache_hit = analyze_repository(
            upstream_url=settings.upstream_url,
            base_commit=target_commit,
            workspaces_root=workspaces_root,
            workspace_dir=target_workspace,
            cache_root=cache_root,
            use_cache=not no_cache,
            max_opportunities=max_opportunities,
        )
    except (GitWorkspaceError, FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Inspection failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    out_path = output or (
        settings.output_dir / "evidence" / "intelligence" / f"{graph.snapshot.base_commit}.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")

    if json_output:
        typer.echo(graph.model_dump_json(indent=2))
        return

    console.print(
        f"[bold]Repository:[/bold] {graph.snapshot.upstream_url} @ {graph.snapshot.base_commit} "
        f"(tree={graph.snapshot.tree_hash[:12]}, cache_hit={cache_hit})"
    )
    console.print(
        f"[bold]Package:[/bold] {graph.package_name} | Modules: {len(graph.modules)} | "
        f"Public API: {len(graph.public_api)} | "
        f"Dependency edges: {len(graph.dependency_graph.edges)} | "
        f"Tests: {graph.test_mapping.total_test_functions} "
        f"across {len(graph.test_mapping.test_files)} files | "
        f"Docs: {len(graph.documentation.doc_files)} files "
        f"({len(graph.documentation.sections)} sections)"
    )

    comp_table = Table(title="Architectural Components")
    comp_table.add_column("Component")
    comp_table.add_column("Modules")
    comp_table.add_column("Public APIs", justify="right")
    comp_table.add_column("Depends On")
    comp_table.add_column("Key Symbols")
    for comp in graph.dependency_graph.components:
        comp_table.add_row(
            comp.component_name,
            ", ".join(m.split(".")[-1] for m in comp.modules),
            str(comp.public_api_count),
            ", ".join(comp.internal_dependencies) or "-",
            ", ".join(comp.key_symbols[:5]) or "-",
        )
    console.print(comp_table)

    opp_table = Table(title=f"Discovered Feature Opportunities ({len(graph.opportunities)})")
    opp_table.add_column("ID")
    opp_table.add_column("Component")
    opp_table.add_column("Title")
    opp_table.add_column("Novelty")
    opp_table.add_column("Evidence")
    for opp in graph.opportunities:
        opp_table.add_row(
            opp.opportunity_id,
            opp.target_component,
            opp.title,
            f"{opp.novelty.status.value} ({opp.novelty.overlap_score})",
            opp.evidence_paths[0] if opp.evidence_paths else "-",
        )
    console.print(opp_table)

    if query:
        resolved_ws = (
            target_workspace.resolve()
            if target_workspace.is_absolute()
            else (
                (workspaces_root.parent / target_workspace).resolve()
                if target_workspace.parts[:1] == (workspaces_root.name,)
                else (workspaces_root / target_workspace).resolve()
            )
        )
        bundle = retrieve_context(repo_root=resolved_ws, graph=graph, query=query)
        console.print(
            f"[bold]Context Bundle[/bold] (query={bundle.query!r}, "
            f"chars={bundle.total_chars}/{bundle.token_budget_chars}, "
            f"snippets={len(bundle.snippets)}, related_tests={len(bundle.related_tests)})"
        )
        for snip in bundle.snippets:
            console.print(
                f"  - {snip.file_path}:{snip.start_line}-{snip.end_line} "
                f"[{snip.symbol_name}] score={snip.score} ({snip.reason})"
            )

    console.print(f"[green]Analysis saved to:[/green] {out_path}")


@app.command("generate")
def generate_cmd(
    max_tasks: Annotated[
        int,
        typer.Option("--max-tasks", min=1, max=5, help="Target number of accepted tasks."),
    ] = 1,
    pool_size: Annotated[
        int,
        typer.Option("--pool-size", min=1, max=12, help="Candidate pool size from TaskArchitect."),
    ] = 5,
    max_retries: Annotated[
        int | None,
        typer.Option("--max-retries", min=1, max=5, help="Bounded retries per candidate."),
    ] = None,
    budget_tokens: Annotated[
        int,
        typer.Option("--budget-tokens", min=1000, help="Maximum total LLM token budget."),
    ] = 180_000,
    max_calls: Annotated[
        int | None,
        typer.Option("--max-calls", min=10, help="Maximum total LLM API calls (auto-scaled)."),
    ] = None,
    resume: Annotated[
        str | None,
        typer.Option("--resume", help="Resume an existing run_id from checkpoints."),
    ] = None,
    no_cache: Annotated[
        bool,
        typer.Option("--no-cache", help="Bypass repository intelligence cache."),
    ] = False,
    improve_tests: Annotated[
        bool,
        typer.Option(
            "--improve-tests/--no-improve-tests",
            help="Run AST mutation + adversarial test improvement gate on accepted tasks.",
        ),
    ] = False,
    target_score: Annotated[
        float,
        typer.Option("--target-score", min=0.5, max=1.0, help="Target strict mutation score."),
    ] = 0.90,
    run_harbor: Annotated[
        bool,
        typer.Option(
            "--harbor/--no-harbor",
            help="Run Harbor Docker NOP + Oracle validation gate on accepted tasks.",
        ),
    ] = False,
    harbor_repeats: Annotated[
        int,
        typer.Option("--harbor-repeats", min=1, max=5, help="Harbor -k repeats per task."),
    ] = 1,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", min=1, max=8, help="Mutation test worker concurrency."),
    ] = 4,
    avoid_existing: Annotated[
        bool,
        typer.Option(
            "--avoid-existing/--no-avoid-existing",
            help="Avoid duplicating already-packaged tasks under outputs/tasks.",
        ),
    ] = True,
    max_waves: Annotated[
        int,
        typer.Option("--max-waves", min=1, max=4, help="Maximum proposal waves to reach target."),
    ] = 2,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit FactoryRunManifest JSON to stdout."),
    ] = False,
) -> None:
    """Generate benchmark task package(s) from upstream repository using typed state machine."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    progress_cb = None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))

    try:
        effective_calls = max_calls if max_calls is not None else max(120, max_tasks * 45)
        budget = TokenBudget(max_total_tokens=budget_tokens, max_calls=effective_calls)
        client = build_provider_client(settings, budget=budget)
        client.progress_callback = progress_cb
        pipeline = TaskFactoryPipeline(settings=settings, client=client)
        manifest = (
            pipeline.resume_run(
                resume,
                improve_tests=improve_tests,
                target_mutation_score=target_score,
                validate_harbor=run_harbor,
                harbor_repeats=harbor_repeats,
                mutation_workers=workers,
                progress_callback=progress_cb,
            )
            if resume
            else pipeline.run(
                max_tasks=max_tasks,
                pool_size=pool_size,
                max_retries=max_retries,
                use_cache=not no_cache,
                improve_tests=improve_tests,
                target_mutation_score=target_score,
                validate_harbor=run_harbor,
                harbor_repeats=harbor_repeats,
                mutation_workers=workers,
                avoid_existing=avoid_existing,
                max_waves=max_waves,
                progress_callback=progress_cb,
            )
        )
    except (ProviderError, GitWorkspaceError, FileNotFoundError, ValueError) as exc:
        console.print(f"[red]Generation failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if json_output:
        typer.echo(manifest.model_dump_json(indent=2))
        return

    console.print(
        f"[bold]Run ID:[/bold] {manifest.run_id} | [bold]Status:[/bold] {manifest.status} | "
        f"Pool: {len(manifest.candidate_pool)} | Accepted: {len(manifest.accepted_task_ids)} | "
        f"Rejected: {len(manifest.rejected_task_ids)} | "
        f"Tokens: {manifest.budget.spent_tokens} ({manifest.budget.calls_made} calls, "
        f"{manifest.budget.cache_hits} cache hits)"
    )
    for task_id in manifest.task_ids:
        cp = pipeline.checkpoints.load_task(manifest.run_id, task_id)
        diag_summary = cp.diagnostic.summary if cp.diagnostic else "-"
        console.print(
            f"  - {task_id} [{cp.stage.value}] slug={cp.slug} "
            f"attempts={cp.attempt} dir={cp.packaged_task_dir or '-'}\n"
            f"    {diag_summary}"
        )
        if cp.lint_findings:
            console.print(f"    [yellow]harbor lint findings:[/yellow] {cp.lint_findings}")

    if not manifest.accepted_task_ids:
        raise typer.Exit(code=1)


@app.command("validate")
def validate_cmd(
    task_dir: Annotated[
        Path,
        typer.Argument(help="Path to a Harbor task package directory."),
    ],
    repeats: Annotated[
        int | None,
        typer.Option("--repeats", "-k", min=1, max=5, help="Harbor -k repeat count."),
    ] = None,
    delete_env: Annotated[
        bool,
        typer.Option(
            "--delete/--no-delete",
            help="Delete or retain built local Harbor images after trial completion.",
        ),
    ] = True,
    keep_containers: Annotated[
        bool,
        typer.Option(
            "--keep-containers",
            help="Retain stopped Docker containers for inspection (--ek keep_containers=true).",
        ),
    ] = False,
    timeout_sec: Annotated[
        float,
        typer.Option("--timeout-sec", min=1.0, help="Subprocess timeout per Harbor pass."),
    ] = 900.0,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit HarborValidationReport JSON to stdout."),
    ] = False,
) -> None:
    """Run real Harbor NOP and Oracle validations inside Docker containers."""
    settings = load_settings()
    secrets = settings.configured_secret_values()
    configure_logging(settings.log_level, secrets=secrets)

    k = repeats if repeats is not None else settings.validation_repeats
    runner = HarborRunner(evidence_root=settings.output_dir / "evidence", secrets=secrets)
    progress_cb = (
        None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))
    )
    report = runner.validate_task(
        task_dir,
        repeats=k,
        delete_env=delete_env,
        keep_containers=keep_containers,
        timeout_sec=timeout_sec,
        progress_callback=progress_cb,
    )

    if json_output:
        typer.echo(report.model_dump_json(indent=2))
    else:
        status_label = "[green]PASSED[/green]" if report.overall_passed else "[red]FAILED[/red]"
        console.print(f"[bold]Harbor Validation:[/bold] {status_label} — {report.summary}")
        console.print(
            f"  Task: {report.task_slug} @ {report.base_commit[:12]} | "
            f"Harbor: {report.harbor_version} | Category: {report.failure_category.value}"
        )
        if report.lint_findings:
            console.print(f"  [yellow]Lint findings:[/yellow] {report.lint_findings}")
        if report.security_findings:
            console.print(f"  [red]Security findings:[/red] {report.security_findings}")
        for t in [*report.nop_trials, *report.oracle_trials]:
            console.print(
                f"  - [{t.agent_name}] {t.trial_name}: reward={t.reward} "
                f"feature={t.feature_passed}/{t.feature_total} "
                f"reg_pass={t.regression_passed} reg_fail={t.regression_failed} "
                f"exc={t.exception_type or 'none'}"
            )
        console.print(f"[bold]Evidence manifest:[/bold] {report.manifest_path}")

    if not report.overall_passed:
        raise typer.Exit(code=1)


@app.command("mutate")
def mutate_cmd(
    task_dir: Annotated[
        Path,
        typer.Argument(help="Path to a Harbor task package directory."),
    ],
    workers: Annotated[
        int | None,
        typer.Option("--workers", "-w", min=1, max=8, help="Parallel isolated workers."),
    ] = None,
    max_mutants: Annotated[
        int,
        typer.Option(
            "--max-mutants", "-m", min=1, max=100, help="Maximum AST mutants to evaluate."
        ),
    ] = 25,
    timeout_sec: Annotated[
        float,
        typer.Option("--timeout-sec", min=1.0, help="Per-mutant test timeout in seconds."),
    ] = 30.0,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit MutationReport JSON to stdout."),
    ] = False,
) -> None:
    """Run deterministic AST adversarial mutation testing on a packaged task."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    workspaces_root = settings.workspace_dir.resolve().parent

    runner = MutationRunner(
        evidence_root=settings.output_dir / "evidence",
        workspaces_root=workspaces_root,
    )
    progress_cb = (
        None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))
    )
    report = runner.run_task_mutation(
        task_dir,
        workers=workers,
        max_mutants=max_mutants,
        timeout_sec=timeout_sec,
        progress_callback=progress_cb,
    )

    if json_output:
        typer.echo(report.model_dump_json(indent=2))
    else:
        console.print(f"[bold]Mutation Testing:[/bold] {report.summary}")
        console.print(
            f"  Task: {report.task_slug} @ {report.base_commit[:12]} | "
            f"Workers: {report.workers} | Score (killed/executed): "
            f"{report.mutation_score_killed_over_executed:.2%} | "
            f"Score (strict): {report.mutation_score_strict:.2%}"
        )
        tbl = Table(title="Mutant Results")
        tbl.add_column("ID")
        tbl.add_column("Category")
        tbl.add_column("Symbol:Line")
        tbl.add_column("Status")
        tbl.add_column("Time", justify="right")
        tbl.add_column("Description")
        for m in report.mutants:
            tbl.add_row(
                m.mutant_id,
                m.category.value,
                f"{m.symbol_name}:{m.line_number}",
                m.status.value.upper(),
                f"{m.duration_sec:.2f}s",
                m.description,
            )
        console.print(tbl)
        if report.weaknesses:
            console.print(
                f"[yellow]Identified Test Weaknesses ({len(report.weaknesses)}):[/yellow]"
            )
            for w in report.weaknesses:
                console.print(
                    f"  - [{w.mutant_id}] {w.symbol_name}:{w.line_number} "
                    f"({w.category.value}): {w.description} -> {w.recommendation}"
                )
        console.print(f"[bold]Mutation report:[/bold] {report.report_path}")

    if not report.oracle_baseline_passed:
        raise typer.Exit(code=1)


@app.command("improve")
def improve_cmd(
    task_dir: Annotated[
        Path,
        typer.Argument(help="Path to a Harbor task package directory."),
    ],
    target_score: Annotated[
        float,
        typer.Option("--target-score", min=0.5, max=1.0, help="Target strict mutation score."),
    ] = 0.90,
    max_iterations: Annotated[
        int,
        typer.Option("--max-iterations", min=1, max=3, help="Max bounded repair iterations."),
    ] = 3,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", min=1, max=8, help="Parallel isolated workers."),
    ] = 4,
    max_mutants: Annotated[
        int,
        typer.Option("--max-mutants", "-m", min=1, max=100, help="Max AST mutants evaluated."),
    ] = 30,
    timeout_sec: Annotated[
        float,
        typer.Option("--timeout-sec", min=1.0, help="Per-mutant test timeout in seconds."),
    ] = 30.0,
    budget_tokens: Annotated[
        int,
        typer.Option("--budget-tokens", min=1000, help="LLM token budget for test repair."),
    ] = 80_000,
    run_harbor: Annotated[
        bool,
        typer.Option("--harbor/--no-harbor", help="Run final real Harbor NOP + Oracle validation."),
    ] = True,
    harbor_repeats: Annotated[
        int,
        typer.Option("--harbor-repeats", min=1, max=5, help="Final Harbor -k repeat count."),
    ] = 1,
    mutation_report: Annotated[
        Path | None,
        typer.Option("--mutation-report", help="Optional baseline mutation_report.json path."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit TestImprovementReport JSON to stdout."),
    ] = False,
) -> None:
    """Run bounded adversarial test improvement loop using AST mutation feedback."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    workspaces_root = settings.workspace_dir.resolve().parent

    try:
        budget = TokenBudget(max_total_tokens=budget_tokens)
        client = build_provider_client(settings, budget=budget)
        pipeline = TestImprovementPipeline(
            client=client,
            evidence_root=settings.output_dir / "evidence",
            workspaces_root=workspaces_root,
        )
        progress_cb = (
            None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))
        )
        report = pipeline.improve_task(
            task_dir,
            target_score=target_score,
            max_iterations=max_iterations,
            workers=workers,
            max_mutants=max_mutants,
            timeout_sec=timeout_sec,
            run_final_harbor=run_harbor,
            harbor_repeats=harbor_repeats,
            initial_mutation_report_path=mutation_report,
            progress_callback=progress_cb,
        )
    except ProviderError as exc:
        console.print(f"[red]LLM repair provider failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if json_output:
        typer.echo(report.model_dump_json(indent=2))
    else:
        console.print(f"[bold]Adversarial Test Improvement:[/bold] {report.summary}")
        console.print(
            f"  Tokens: {report.total_usage.total_tokens} | "
            f"Delta: {report.score_delta:+.2%} | "
            f"Harbor: {report.harbor_passed}"
        )
        console.print(f"  Before report: {report.initial_mutation_report_path}")
        console.print(f"  After report:  {report.final_mutation_report_path}")
        console.print(f"  Test diff:     {report.test_diff_path}")
        if report.harbor_manifest_path:
            console.print(f"  Harbor proof:  {report.harbor_manifest_path}")
        console.print(f"[bold]Improvement report:[/bold] {report.report_path}")

    if report.harbor_validated and report.harbor_passed is False:
        raise typer.Exit(code=1)


@app.command("replay")
def replay_cmd(
    tasks_dir: Annotated[
        Path | None,
        typer.Option("--tasks-dir", help="Directory containing Harbor task folders."),
    ] = None,
    run_harbor: Annotated[
        bool,
        typer.Option("--harbor/--no-harbor", help="Run real Harbor NOP + Oracle validation."),
    ] = True,
    repeats: Annotated[
        int,
        typer.Option("--repeats", "-k", min=1, max=5, help="Harbor -k repeat count."),
    ] = 1,
    skip_unchanged: Annotated[
        bool,
        typer.Option(
            "--skip-unchanged/--no-skip-unchanged",
            help="Reuse matching validated manifests when hashes and repeat count match.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit CrossTaskReplayReport JSON to stdout."),
    ] = False,
) -> None:
    """Cross-task replay verifying independence, disjoint patches, and Harbor execution."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    target_tasks = (tasks_dir or (settings.output_dir / "tasks")).resolve()
    workspaces_root = settings.workspace_dir.resolve().parent
    progress_cb = None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))

    report = replay_benchmark(
        target_tasks,
        evidence_root=settings.output_dir / "evidence",
        workspaces_root=workspaces_root,
        expected_base_commit=settings.base_commit,
        run_harbor=run_harbor,
        harbor_repeats=repeats,
        skip_unchanged_harbor=skip_unchanged,
        progress_callback=progress_cb,
    )
    if json_output:
        typer.echo(report.model_dump_json(indent=2))
    else:
        status_label = "[green]PASSED[/green]" if report.overall_passed else "[red]FAILED[/red]"
        console.print(f"[bold]Cross-Task Replay:[/bold] {status_label} — {report.summary}")
        for t in report.tasks:
            console.print(
                f"  - {t.task_slug}: passed={t.passed} patch_ok={t.patch_applies_independently} "
                f"nop={t.nop_rewards} oracle={t.oracle_rewards} ({t.duration_sec:.2f}s)"
            )
        console.print(f"[bold]Replay report:[/bold] {report.report_path}")

    if not report.overall_passed:
        raise typer.Exit(code=1)


@app.command("report")
def report_cmd(
    tasks_dir: Annotated[
        Path | None,
        typer.Option("--tasks-dir", help="Directory containing Harbor task folders."),
    ] = None,
    out_dir: Annotated[
        Path | None,
        typer.Option("--out-dir", help="Output directory for quality reports."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit BenchmarkQualityReport JSON to stdout."),
    ] = False,
) -> None:
    """Generate machine-readable JSON and Markdown benchmark quality reports."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    rep = build_benchmark_quality_report(
        (tasks_dir or (settings.output_dir / "tasks")).resolve(),
        evidence_root=settings.output_dir / "evidence",
        runs_dir=settings.output_dir / "runs",
        out_dir=(out_dir or (settings.output_dir / "evidence" / "benchmark")).resolve(),
    )
    if json_output:
        typer.echo(rep.model_dump_json(indent=2))
    else:
        console.print(
            f"[bold]Benchmark Quality Report:[/bold] "
            f"Accepted {rep.accepted_tasks}/{rep.total_tasks} | "
            f"Mean Mutation={rep.mean_mutation_score_after or 0:.2%} | "
            f"Disjoint={rep.patch_disjointness.is_disjoint}"
        )
        console.print(f"  JSON:     {rep.json_path}")
        console.print(f"  Markdown: {rep.markdown_path}")


@app.command("export")
def export_cmd(
    tasks_dir: Annotated[
        Path | None,
        typer.Option("--tasks-dir", help="Directory containing Harbor task folders."),
    ] = None,
    export_dir: Annotated[
        Path | None,
        typer.Option("--export-dir", help="Submission export directory."),
    ] = None,
    verify: Annotated[
        bool,
        typer.Option("--verify/--no-verify", help="Verify exported artifacts directly."),
    ] = True,
    verify_harbor: Annotated[
        bool,
        typer.Option(
            "--verify-harbor/--no-verify-harbor",
            help="Run Harbor Docker replay on exported task copies.",
        ),
    ] = True,
    harbor_repeats: Annotated[
        int,
        typer.Option("--repeats", "-k", min=1, max=5, help="Harbor replay repeats on export."),
    ] = 1,
    archive: Annotated[
        bool,
        typer.Option("--archive/--no-archive", help="Build deterministic zip archive."),
    ] = True,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit BenchmarkExportManifest JSON to stdout."),
    ] = False,
) -> None:
    """Assemble and verify submission-ready benchmark bundle under outputs/export."""
    settings = load_settings()
    configure_logging(settings.log_level, secrets=settings.configured_secret_values())
    progress_cb = None if json_output else (lambda msg: console.print(f"[dim]{escape(msg)}[/dim]"))
    manifest = export_benchmark(
        (tasks_dir or (settings.output_dir / "tasks")).resolve(),
        export_dir=(export_dir or (settings.output_dir / "export")).resolve(),
        evidence_root=settings.output_dir / "evidence",
        runs_dir=settings.output_dir / "runs",
        workspaces_root=settings.workspace_dir.resolve().parent,
        verify_exported=verify,
        verify_harbor_replay=verify_harbor,
        harbor_repeats=harbor_repeats,
        create_archive=archive,
        expected_base_commit=settings.base_commit,
        declared_model=settings.llm_model,
        progress_callback=progress_cb,
    )
    if json_output:
        typer.echo(manifest.model_dump_json(indent=2))
    else:
        status = (
            "[green]VERIFIED[/green]"
            if manifest.export_verification_passed
            else "[red]FAILED[/red]"
        )
        console.print(f"[bold]Benchmark Export:[/bold] {status} — {len(manifest.task_slugs)} tasks")
        console.print(f"  Export dir:     {manifest.export_dir}")
        console.print(f"  Archive:        {manifest.archive_path or '-'}")
        console.print(f"  Manifest:       {manifest.manifest_path}")
        console.print(f"  Quality JSON:   {manifest.quality_report_json}")
        console.print(f"  Quality MD:     {manifest.quality_report_md}")
        console.print(f"  Replay guide:   {manifest.replay_guide_path}")
        if manifest.export_replay_report_path:
            console.print(f"  Replay proof:   {manifest.export_replay_report_path}")

    if verify and not manifest.export_verification_passed:
        raise typer.Exit(code=1)
